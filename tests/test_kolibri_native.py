"""Offline fixtures for native disk acquisition, including exercises."""
from contextlib import contextmanager
import hashlib
import io
import sqlite3

import pytest

from theaxiom import kolibri_native as native, kolibri_scope as scope

CID = "c" * 32
ROOT = "a" * 32
TOPIC = "b" * 32
VIDEO = "d" * 32
EXERCISE = "e" * 32
OTHER = "f" * 32


@pytest.fixture
def source(tmp_path, monkeypatch):
    db = tmp_path / "publisher.sqlite3"
    payloads = {"mp4": b"test-video", "vtt": b"WEBVTT\n", "perseus": b"native exercise", "png": b"not selected"}
    files = [(hashlib.md5(data, usedforsecurity=False).hexdigest(), ext, len(data))
             for ext, data in payloads.items()]
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE content_channelmetadata (id, name, version, root_id);
            CREATE TABLE content_contentnode
                (id, channel_id, parent_id, title, kind, tree_id, lft, rght, license_name);
            CREATE TABLE content_file (contentnode_id, local_file_id);
            CREATE TABLE content_localfile (id, extension, file_size_bigint);
        """)
        conn.execute("INSERT INTO content_channelmetadata VALUES (?,?,?,?)", (CID,"Education",5,ROOT))
        conn.executemany("INSERT INTO content_contentnode VALUES (?,?,?,?,?,?,?,?,?)", [
            (ROOT,CID,None,"Root","topic",1,1,10,None),
            (TOPIC,CID,ROOT,"Math","topic",1,2,7,None),
            (VIDEO,CID,TOPIC,"Video","video",1,3,4,"CC BY"),
            (EXERCISE,CID,TOPIC,"Practice","exercise",1,5,6,"Special Permissions"),
            (OTHER,CID,ROOT,"Not selected","video",1,8,9,None),
        ])
        conn.executemany("INSERT INTO content_localfile VALUES (?,?,?)", files)
        conn.executemany("INSERT INTO content_file VALUES (?,?)",
            [(node, f[0]) for node,f in zip([VIDEO,VIDEO,EXERCISE,OTHER],files)])
    metadata = db.read_bytes()
    urls = {native.metadata_url(CID,5):metadata}
    for checksum,ext,_ in files:
        urls[native.STUDIO+"storage/"+scope.ResourceFile(checksum,ext,len(payloads[ext])).storage_path] = payloads[ext]
    requested = []
    @contextmanager
    def transport(url, **kwargs):
        requested.append(url)
        yield io.BytesIO(urls[url])
    monkeypatch.setattr(native.pdf_transport,"open_pdf",transport)
    selected = native.Selection(CID,(TOPIC,),5,hashlib.sha256(metadata).hexdigest(),
                                sum(len(payloads[x]) for x in ("mp4","vtt","perseus")))
    return selected, urls, requested


def test_native_package_includes_exercises_and_no_unselected_files(source,tmp_path):
    selection,urls,requested=source
    root=tmp_path/"package"
    progress=[]
    digest=native.acquire(root,selection,progress=lambda n,t:progress.append((n,t)))
    samples=[]
    scanned=[]
    plan=native.verify(root,selection,digest,progress=lambda n,t:samples.append((n,t)),
                       scan_progress=lambda n,t:scanned.append((n,t)))
    assert scanned[0] == (0, len(plan.files)+2)
    assert scanned[-1] == (len(plan.files)+2, len(plan.files)+2)
    assert samples[0][0]==0
    assert samples[-1][0]==samples[-1][1]
    assert samples[-1][1]==selection.media_bytes+native._database(root,CID).stat().st_size
    assert [n for n,_ in samples]==sorted(n for n,_ in samples)
    assert len(samples)>len(plan.files)
    assert plan.resource_count==2
    assert {item.extension for item in plan.files}=={"mp4","vtt","perseus"}
    assert len(requested)==4
    assert progress[-1]==(selection.media_bytes,selection.media_bytes)
    commands=native.import_commands("/opt/kolibri/bin/kolibri",root,selection)
    assert commands[0][-3:]==["disk",CID,str(root)]
    assert commands[1][3:]==["--node_ids",TOPIC,"--fail-on-error","disk",CID,str(root)]


def test_metadata_pin_and_media_integrity(source,tmp_path):
    selection,urls,requested=source
    urls[native.metadata_url(CID,5)]+=b"changed"
    with pytest.raises(scope.ScopeError,match="metadata changed"):
        native.acquire(tmp_path/"bad",selection)
    assert not (tmp_path/"bad"/native.MANIFEST).exists()


def test_corrupt_media_rejected(source,tmp_path):
    selection,urls,requested=source
    url=next(u for u in urls if u.endswith(".perseus"))
    urls[url]=b"x"*len(urls[url])
    with pytest.raises(scope.ScopeError,match="checksum mismatch"):
        native.acquire(tmp_path/"bad",selection)
    assert not (tmp_path/"bad"/native.MANIFEST).exists()


@pytest.mark.parametrize("mode",["tamper","extra","link","manifest"])
def test_verified_package_fails_closed(source,tmp_path,mode):
    selection,_,_=source
    root=tmp_path/"package"
    digest=native.acquire(root,selection)
    file=next((root/"content"/"storage").rglob("*.perseus"))
    if mode=="tamper":
        file.write_bytes(b"x"*file.stat().st_size)
    elif mode=="extra":
        (file.parent/"extra").write_bytes(b"extra")
    elif mode=="link":
        target=tmp_path/"outside"
        target.write_bytes(file.read_bytes())
        file.unlink()
        file.symlink_to(target)
    else:
        (root/native.MANIFEST).write_text("{}")
    with pytest.raises(scope.ScopeError):
        native.verify(root,selection,digest)


def test_no_unreviewed_full_or_invalid_selection(source,tmp_path):
    selection,_,_=source
    for nodes in [(),("../etc",)]:
        with pytest.raises(scope.ScopeError):
            native.Selection(CID,nodes,5,selection.metadata_sha256,selection.media_bytes)
    with pytest.raises(scope.ScopeError,match="Full-channel"):
        native.acquire(tmp_path/"full",native.Selection(CID,(ROOT,),5,
            selection.metadata_sha256,selection.media_bytes))


def test_resume_reuses_verified_resources_and_replaces_corruption(source, tmp_path):
    selected, urls, requested = source
    root = tmp_path / "package"
    digest = native.acquire(root, selected)
    (root / native.MANIFEST).unlink()
    corrupt = next(root.rglob("*.perseus"))
    corrupt.write_bytes(b"?" * corrupt.stat().st_size)
    requested.clear()
    progress = []
    recovered = native.acquire(root, selected, resume=True,
                               progress=lambda n, t: progress.append(n))
    assert recovered == digest
    assert requested == [next(u for u in urls if u.endswith(".perseus"))]
    assert 0 < progress[0] < selected.media_bytes
    assert progress == sorted(progress)
    native.verify(root, selected, recovered)


def test_retry_preserves_other_resources_and_progress(source, tmp_path, monkeypatch):
    selected, urls, requested = source
    broken = next(u for u in urls if u.endswith(".mp4"))
    attempts = []
    original = native.pdf_transport.open_pdf

    @contextmanager
    def flaky(url, **kwargs):
        if url == broken:
            attempts.append(url)
            if len(attempts) == 1:
                class Interrupted(io.BytesIO):
                    def read(self, size):
                        if self.tell():
                            raise native.pdf_transport.RetryableDownloadError("temporary")
                        return super().read(2)
                yield Interrupted(urls[url])
                return
        with original(url, **kwargs) as stream:
            yield stream

    monkeypatch.setattr(native.pdf_transport, "open_pdf", flaky)
    monkeypatch.setattr(native.pdf_transport, "RETRY_DELAYS", (0,))
    progress = []
    root = tmp_path / "package"
    digest = native.acquire(root, selected, progress=lambda n,t: progress.append(n))
    assert len(attempts) == 2
    assert progress == sorted(progress)
    assert progress[-1] == selected.media_bytes
    assert len(requested) == 4
    native.verify(root, selected, digest)


def test_concurrent_resources_overlap(source, tmp_path, monkeypatch):
    import threading
    selected, _, _ = source
    original = native.pdf_transport.open_pdf
    barrier = threading.Barrier(3, timeout=5)

    @contextmanager
    def overlapping(url, **kwargs):
        with original(url, **kwargs) as stream:
            if "/storage/" in url:
                barrier.wait()
            yield stream

    monkeypatch.setattr(native.pdf_transport, "open_pdf", overlapping)
    digest = native.acquire(tmp_path/"package", selected, workers=4)
    native.verify(tmp_path/"package", selected, digest)


def test_guard_batches_short_network_reads(tmp_path, monkeypatch):
    payload = b"x" * (native.CHUNK * 2)
    checks = []

    class ShortReads(io.BytesIO):
        def read(self, size):
            return super().read(min(size, 16384))

    @contextmanager
    def transport(*args, **kwargs):
        yield ShortReads(payload)

    monkeypatch.setattr(native.pdf_transport, "open_pdf", transport)
    native._download("unused", tmp_path/"file", len(payload), guard=checks.append)
    assert sum(checks) == len(payload)
    assert len(checks) == 2


def test_cancelled_resume_retains_verified_resources(source, tmp_path):
    selected, _, requested = source
    root = tmp_path/"package"
    cancelled = False

    def progress(n, total):
        nonlocal cancelled
        cancelled = n > 0

    with pytest.raises(native.pdf_transport.Cancelled):
        native.acquire(root, selected, workers=1, progress=progress, stop=lambda: cancelled)
    assert not (root/native.MANIFEST).exists()
    assert len(requested) == 2
    requested.clear()
    digest = native.acquire(root, selected, resume=True)
    assert len(requested) == 2
    native.verify(root, selected, digest)


def test_storage_guard_failure_prevents_completion(source, tmp_path):
    selected, _, _ = source

    def guard(n):
        if n == selected.media_bytes:
            raise ValueError("storage changed")

    root = tmp_path/"package"
    with pytest.raises(ValueError, match="storage changed"):
        native.acquire(root, selected, guard=guard)
    assert not (root/native.MANIFEST).exists()


def test_operation_receipt_does_not_rehash_unchanged_package(source, tmp_path, monkeypatch):
    selection, _, _ = source
    root = tmp_path/"package"
    digest = native.acquire(root, selection)
    original = native._hash
    hashed = []
    def count_hash(path, size, **kwargs):
        hashed.append(path)
        return original(path, size, **kwargs)
    monkeypatch.setattr(native, "_hash", count_hash)
    receipt = native.verify(root, selection, digest, capture=True)
    assert len(hashed) == 4  # metadata and three media files
    scans = []
    native.recheck(root, selection, digest, receipt, progress=lambda n,t: scans.append((n,t)))
    assert len(hashed) == 4
    assert scans[0] == (0, 5) and scans[-1] == (5, 5)
    # A subsequent operation always requires fresh full hashes.
    native.verify(root, selection, digest, capture=True)
    assert len(hashed) == 8


@pytest.mark.parametrize("change", ["same-size-write", "replacement", "extra", "link", "manifest", "missing"])
def test_operation_receipt_rejects_changed_package(source, tmp_path, change):
    import os
    selection, _, _ = source
    root = tmp_path/"package"
    digest = native.acquire(root, selection)
    receipt = native.verify(root, selection, digest, capture=True)
    file = next(root.rglob("*.perseus"))
    if change == "same-size-write":
        original = file.stat()
        file.write_bytes(b"x" * original.st_size)
        os.utime(file, ns=(original.st_atime_ns, original.st_mtime_ns))
    elif change == "replacement":
        other = tmp_path/"replacement"
        other.write_bytes(file.read_bytes())
        other.replace(file)
    elif change == "extra":
        (file.parent/"extra").write_bytes(b"x")
    elif change == "link":
        other = tmp_path/"outside"
        other.write_bytes(file.read_bytes())
        file.unlink()
        file.symlink_to(other)
    elif change == "manifest":
        (root/native.MANIFEST).write_text("{}")
    else:
        file.unlink()
    with pytest.raises(scope.ScopeError):
        native.recheck(root, selection, digest, receipt)


def test_operation_receipt_rejects_wrong_identity_and_mutation_during_hash(source, tmp_path, monkeypatch):
    selection, _, _ = source
    root = tmp_path/"package"
    digest = native.acquire(root, selection)
    receipt = native.verify(root, selection, digest, capture=True)
    with pytest.raises(scope.ScopeError, match="receipt does not match"):
        native.recheck(root, selection, "0"*64, receipt)
    with pytest.raises(scope.ScopeError, match="receipt does not match"):
        native.recheck(tmp_path/"different", selection, digest, receipt)
    with pytest.raises(scope.ScopeError, match="receipt does not match"):
        native.recheck(root, selection, digest, None)
    original = native._hash
    def mutate_after_hash(path, size, **kwargs):
        result = original(path, size, **kwargs)
        if path.suffix == ".perseus":
            path.write_bytes(b"x"*size)
        return result
    monkeypatch.setattr(native, "_hash", mutate_after_hash)
    with pytest.raises(scope.ScopeError, match="changed since verification"):
        native.verify(root, selection, digest, capture=True)


def test_incremental_acquisition_copies_verified_resources(source, tmp_path):
    selection, _, requested = source
    installed = tmp_path/"installed"
    digest = native.acquire(installed, selection)
    staged = tmp_path/"staged"
    requested.clear()
    counts = []
    staged_digest = native.acquire(staged, selection, reuse=(installed, digest),
                                   transfer=lambda *args: counts.append(args))
    assert len(requested) == 0  # same metadata and all resources independently reused
    assert counts[-1] == (selection.media_bytes, 0)
    native.verify(staged, selection, staged_digest)
    native.verify(installed, selection, digest)
    for path in (installed/"content"/"storage").rglob("*.*"):
        copied = staged/path.relative_to(installed)
        assert path.stat().st_ino != copied.stat().st_ino


def test_incremental_acquisition_redownloads_corrupt_resource(source, tmp_path):
    selection, _, requested = source
    installed = tmp_path/"installed"
    digest = native.acquire(installed, selection)
    path = next((installed/"content"/"storage").rglob("*.perseus"))
    size = path.stat().st_size
    path.write_bytes(b"x"*size)
    requested.clear()
    counts = []
    staged = tmp_path/"staged"
    staged_digest = native.acquire(staged, selection, reuse=(installed, digest),
                                   transfer=lambda *args: counts.append(args))
    assert len(requested) == 1
    assert counts[-1] == (selection.media_bytes-size, size)
    native.verify(staged, selection, staged_digest)
    assert path.read_bytes() == b"x"*size


def test_incremental_new_version_downloads_only_new_selection(source, tmp_path):
    from dataclasses import replace
    selection, urls, requested = source
    installed = tmp_path/"installed"
    digest = native.acquire(installed, selection)
    changed = tmp_path/"version6.sqlite3"
    changed.write_bytes(urls[native.metadata_url(CID, 5)])
    with sqlite3.connect(changed) as conn:
        conn.execute("UPDATE content_channelmetadata SET version=6")
        conn.execute("UPDATE content_contentnode SET license_name='CC BY' WHERE id=?", (OTHER,))
    metadata = changed.read_bytes()
    urls[native.metadata_url(CID, 6)] = metadata
    plan = scope.plan_scope(changed, CID, (TOPIC, OTHER))
    updated = replace(selection, nodes=(TOPIC, OTHER), version=6,
                      metadata_sha256=hashlib.sha256(metadata).hexdigest(), media_bytes=plan.total_bytes)
    requested.clear()
    counts = []
    staged = tmp_path/"staged"
    staged_digest = native.acquire(staged, updated, reuse=(installed, digest),
                                   transfer=lambda *args: counts.append(args))
    assert len(requested) == 2  # new edition metadata and newly selected PNG
    assert counts[-1] == (selection.media_bytes, len(metadata)+plan.total_bytes-selection.media_bytes)
    native.verify(staged, updated, staged_digest)
    native.verify(installed, selection, digest)


def test_native_delta_plans_from_live_resource_identities(source, tmp_path):
    from theaxiom import kolibri_lifecycle
    from theaxiom.kolibri_publication import Registry
    from dataclasses import replace

    selection, urls, _ = source
    publisher = tmp_path/"publisher.sqlite3"
    plan = scope.plan_scope(publisher, CID, selection.nodes)
    db = tmp_path/"native.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE content_localfile (id, extension, available);
            CREATE TABLE content_contentnode (id, channel_id, available, kind);
        """)
        conn.execute("INSERT INTO content_contentnode VALUES (?,?,1,'video')", (VIDEO, CID))
        conn.executemany("INSERT INTO content_localfile VALUES (?,?,1)",
                         [(item.checksum, item.extension) for item in plan.files])
    content = tmp_path/"live"
    kept = [item for item in plan.files if item.extension != "perseus"]
    for item in kept:
        path = content/"storage"/item.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(urls[native.STUDIO+"storage/"+item.storage_path])
    registry = Registry(tmp_path/"registry", db)
    delta = kolibri_lifecycle.plan_delta(publisher, selection, registry, content)
    assert delta.added_nodes == {EXERCISE}
    assert not delta.removed_nodes
    assert delta.reusable_bytes == sum(item.size for item in kept)
    assert [item.extension for item in delta.missing_files] == ["perseus"]
    assert delta.network_bytes + delta.reusable_bytes == selection.media_bytes
    # A native DB availability flag is not enough when the file is missing or
    # has been replaced by a symlink (including within the configured content store).
    item = kept[0]
    file = content/"storage"/item.storage_path
    file.unlink()
    file.symlink_to(publisher)
    invalid = kolibri_lifecycle.plan_delta(publisher, selection, registry, content)
    assert item in invalid.missing_files
    with pytest.raises(scope.ScopeError, match="differs"):
        kolibri_lifecycle.plan_delta(publisher, replace(selection, metadata_sha256="0"*64),
                                     registry, content)


def test_native_delta_command_arguments(source):
    from dataclasses import replace
    from theaxiom import kolibri_lifecycle

    selected, _, _ = source
    assert kolibri_lifecycle.import_arguments(selected) == (
        "importcontent", "--node_ids", TOPIC, "--fail-on-error",
        "network", CID, "--baseurl", native.STUDIO.removesuffix("/content/"))
    retained = replace(selected, nodes=(VIDEO,))
    assert kolibri_lifecycle.remove_arguments(selected, retained) == (
        "deletecontent", "--node_ids", TOPIC, "--exclude_node_ids", VIDEO, CID)
    with pytest.raises(scope.ScopeError, match="same channel edition"):
        kolibri_lifecycle.remove_arguments(selected, replace(retained, version=6))


def test_direct_native_jobs_use_metadata_only_and_no_channel_reimport(source, tmp_path):
    from dataclasses import replace
    from theaxiom.kolibri_direct_jobs import DirectJobs
    from theaxiom.kolibri_publication import Registry

    expanded, _, requested = source
    publisher = tmp_path/"publisher.sqlite3"
    video = replace(expanded, nodes=(VIDEO,),
                    media_bytes=scope.plan_scope(publisher, CID, (VIDEO,)).total_bytes)
    database = tmp_path/"live.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.executescript("""
            CREATE TABLE content_channelmetadata (id, version, root_id);
            CREATE TABLE content_contentnode (id, channel_id, available, kind);
            CREATE TABLE content_localfile (id, extension, available);
        """)
    registry = Registry(tmp_path/"registry", database)
    commands = []
    fail_next_import = [False]

    def run(command, **kwargs):
        args = command[2:]
        commands.append(args)
        assert registry.pending.exists()
        with sqlite3.connect(database) as conn:
            if args[0] == "importchannel":
                conn.execute("INSERT INTO content_channelmetadata VALUES (?,5,?)", (CID, ROOT))
                conn.executemany("INSERT INTO content_contentnode VALUES (?,?,0,?)",
                                 [(VIDEO,CID,"video"), (EXERCISE,CID,"exercise")])
            elif args[0] == "importcontent":
                if fail_next_import[0]:
                    fail_next_import[0] = False
                    raise RuntimeError("Interrupted native import")
                chosen = args[args.index("--node_ids")+1].split(",")
                selected = {VIDEO,EXERCISE} if TOPIC in chosen else set(chosen)
                for node in selected:
                    conn.execute("UPDATE content_contentnode SET available=1 WHERE id=?", (node,))
                for item in scope.plan_scope(publisher,CID,tuple(selected)).files:
                    path = tmp_path/"live"/"storage"/item.storage_path
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes(source[1][native.STUDIO+"storage/"+item.storage_path])
                    if not conn.execute("SELECT 1 FROM content_localfile WHERE id=?", (item.checksum,)).fetchone():
                        conn.execute("INSERT INTO content_localfile VALUES (?,?,1)",(item.checksum,item.extension))
            elif args[0] == "shell":
                if "LocalFile.objects.filter" in args[-1]:
                    return
                if "set_content_invisible" in args[-1]:
                    conn.execute("UPDATE content_contentnode SET available=0 WHERE channel_id=?", (CID,))
                else:
                    for node in (VIDEO,EXERCISE):
                        if node in args[-1] or TOPIC in args[-1]:
                            conn.execute("UPDATE content_contentnode SET available=1 WHERE id=?", (node,))
            elif args[0] == "deletecontent":
                retained = args[args.index("--exclude_node_ids")+1].split(",")
                for node in (VIDEO, EXERCISE):
                    if node not in retained and TOPIC not in retained:
                        conn.execute("UPDATE content_contentnode SET available=0 WHERE id=?", (node,))
            elif args[0] == "deletechannel":
                conn.execute("DELETE FROM content_contentnode WHERE channel_id=?", (CID,))
                conn.execute("DELETE FROM content_channelmetadata WHERE id=?", (CID,))
            else:
                raise AssertionError(args)

    jobs = DirectJobs(tmp_path/"jobs", tmp_path/"packages", registry, "/bin/kolibri",
                      tmp_path/"home", runner=run)
    jobs.direct_download("school", video)
    assert not registry.acknowledged()
    assert "school" in registry.read_state()[0]
    first = jobs.read("school")["installed"]
    assert first["native_only"]
    assert not (jobs._package("school", first)/"content/storage").exists()
    jobs.direct_visibility("school", True)
    assert registry.acknowledged()
    jobs.direct_download("school", expanded, update=True, edit_topics=True)
    assert registry.acknowledged()
    assert [args[0] for args in commands].count("importchannel") == 1
    assert [args[0] for args in commands].count("importcontent") == 2
    assert not any(args[0] == "deletechannel" for args in commands)
    assert jobs.read("school")["installed"]["selection"]["nodes"] == [TOPIC]
    jobs.direct_visibility("school", False)
    assert not registry.acknowledged()
    assert len(requested) == 1  # unchanged metadata is reused; native runner owns media retrieval
    fail_next_import[0] = True
    with pytest.raises(RuntimeError, match="Interrupted native import"):
        jobs.download("school", video, update=True, edit_topics=True)
    assert registry.pending.exists()
    assert not registry.acknowledged()
    assert jobs.read("school")["native_pending"]
    jobs.recover()
    assert not registry.pending.exists()
    assert jobs.read("school")["installed"]["selection"]["nodes"] == [VIDEO]
    assert not registry.acknowledged()
    assert [args[0] for args in commands].count("importchannel") == 1
    jobs.delete("school")
    assert registry.read_state() == ({}, {})
    assert not jobs.read("school").get("installed")


def test_native_publisher_guard_restricts_origin_and_public_resolution():
    import socket
    from theaxiom import kolibri_publisher_guard as guard

    host = guard.publisher_host("https://publisher.example.com")
    guard.validate_target("https://publisher.example.com/content/storage/file", host)
    for url in ("http://publisher.example.com/content", "https://other.example.com/content",
                "https://publisher.example.com:8443/content"):
        with pytest.raises(ValueError):
            guard.validate_target(url, host)
    public = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8",443))]
    assert guard.public_addresses(host, resolve=lambda *a, **kw: public) == public
    with pytest.raises(ValueError):
        guard.public_addresses(host, resolve=lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1",443))])


def test_native_delta_checks_shared_directories_once_and_reports_progress(source, tmp_path, monkeypatch):
    from pathlib import Path
    from theaxiom import kolibri_lifecycle
    from theaxiom.kolibri_publication import Registry

    selection, urls, _ = source
    publisher = tmp_path/"publisher.sqlite3"
    plan = scope.plan_scope(publisher, CID, selection.nodes)
    database = tmp_path/"native.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.executescript("CREATE TABLE content_localfile (id,extension,available);"
                           "CREATE TABLE content_contentnode (id,channel_id,available,kind);")
        conn.executemany("INSERT INTO content_localfile VALUES (?,?,1)",
                         [(item.checksum,item.extension) for item in plan.files])
    content = tmp_path/"live"
    for item in plan.files:
        path = content/"storage"/item.storage_path
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(urls[native.STUDIO+"storage/"+item.storage_path])
    original = Path.lstat
    calls = []
    def track(path, *args, **kwargs):
        calls.append(path)
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"lstat",track)
    progress = []
    delta = kolibri_lifecycle.plan_delta(publisher,selection,Registry(tmp_path/"registry",database),
        content,progress=lambda n,t:progress.append((n,t)),validate_paths=True)
    assert not delta.missing_files
    assert calls.count(content) == calls.count(content/"storage") == 1
    assert progress == [(index,len(plan.files)) for index in range(len(plan.files)+1)]
    bad = content/"storage"/plan.files[0].storage_path
    bad.unlink()
    bad.symlink_to(publisher)
    with pytest.raises(scope.ScopeError,match="Unsafe native content store file"):
        kolibri_lifecycle.plan_delta(publisher,selection,Registry(tmp_path/"registry",database),
            content,validate_paths=True)
