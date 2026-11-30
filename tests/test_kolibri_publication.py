import sqlite3

import pytest

from theaxiom.kolibri_publication import Registry

CID = "a"*32
DIGEST = "b"*64
CHECKSUM = "c"*32
SOURCE = {"school": {"channel_id": CID, "version": 5, "manifest_sha256": DIGEST}}


def fixture(tmp_path):
    db = tmp_path / "db.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
        CREATE TABLE content_channelmetadata (id, version, root_id);
        CREATE TABLE content_contentnode (id, available);
        CREATE TABLE content_file (local_file_id, contentnode_id);
        CREATE TABLE content_localfile (id, extension, available);
        """)
        conn.execute("INSERT INTO content_channelmetadata VALUES (?,5,?)", (CID,"f"*32))
        conn.execute("INSERT INTO content_contentnode VALUES ('node',1)")
        conn.execute("INSERT INTO content_file VALUES (?,'node')", (CHECKSUM,))
        conn.execute("INSERT INTO content_localfile VALUES (?,?,1)", (CHECKSUM,"mp4"))
    return Registry(tmp_path/"private", db)


def test_both_origins_and_transactions(tmp_path):
    registry = fixture(tmp_path)
    assert not registry.authorize("/kolibri/en/learn/")
    with registry.transaction() as acknowledge:
        assert not registry.authorize("/kolibri/en/learn/")
        acknowledge(SOURCE)
        assert not registry.authorize("/content/static/sandbox/test.html", alternate=True)
    assert registry.acknowledged() == SOURCE
    assert registry.channel_link(CID) == "/kolibri/viewcontent?node_id="+"f"*32
    assert registry.authorize("/kolibri/en/learn/")
    assert registry.authorize("/content/static/sandbox/test.html", alternate=True)
    assert registry.authorize(f"/kolibri/content/storage/c/c/{CHECKSUM}.mp4")
    assert not registry.authorize(f"/kolibri/content/storage/c/c/{'d'*32}.mp4")
    assert not registry.authorize("/kolibri/content/databases/anything.sqlite3")
    assert not registry.authorize("/kolibri/api/content/contentnode/?no_available_filtering=true")
    assert not registry.authorize("/kolibri/api/content/contentnode/?no_available_%66iltering=true")
    with sqlite3.connect(registry.database) as conn:
        conn.execute("INSERT INTO content_channelmetadata VALUES ('unacknowledged',5,'other')")
    assert not registry.authorize("/kolibri/en/learn/")


def test_failed_transaction_stays_closed(tmp_path):
    registry = fixture(tmp_path)
    with pytest.raises(ValueError):
        with registry.transaction() as acknowledge:
            acknowledge({})
    assert registry.pending.exists()
    assert not registry.authorize("/kolibri/en/learn/")
    with pytest.raises(ValueError):
        with registry.transaction():
            pass


def test_native_installed_visibility_requires_exact_hidden_state(tmp_path):
    registry = fixture(tmp_path)
    hidden = "d"*32
    with sqlite3.connect(registry.database) as conn:
        conn.execute("ALTER TABLE content_contentnode ADD COLUMN channel_id")
        conn.execute("UPDATE content_contentnode SET channel_id=?", (CID,))
        conn.execute("INSERT INTO content_channelmetadata VALUES (?,5,?)", (hidden, "e"*32))
        conn.execute("INSERT INTO content_contentnode VALUES ('hidden',0,?)", (hidden,))
        conn.execute("INSERT INTO content_localfile VALUES (?,?,1)", ("d"*32, "mp4"))
        conn.execute("INSERT INTO content_file VALUES (?,'hidden')", ("d"*32,))
    installed = dict(SOURCE, hidden={"channel_id": hidden, "version": 5, "manifest_sha256": DIGEST})
    with registry.transaction() as acknowledge:
        acknowledge(SOURCE, installed=installed)
    assert registry.read_state() == (installed, SOURCE)
    assert registry.authorize("/kolibri/en/learn/")
    assert not registry.authorize(f"/kolibri/content/storage/d/d/{'d'*32}.mp4")
    with sqlite3.connect(registry.database) as conn:
        conn.execute("UPDATE content_contentnode SET available=1 WHERE id='hidden'")
    assert not registry.acknowledged()
    assert not registry.authorize("/kolibri/en/learn/")
