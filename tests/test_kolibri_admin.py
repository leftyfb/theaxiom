from theaxiom import kolibri_admin, kolibri_native, update_discovery_config


def test_generic_channel_discovery():
    channel = "a"*32
    config = {"format":"kolibri","kolibri_channel_id":channel,"update_policy":"notify"}
    assert update_discovery_config.settings(config) == {
        "method":"kolibri", "endpoint":kolibri_native.metadata_url(channel), "periodic":True}
    assert not update_discovery_config.settings(dict(config, update_policy="disabled"))["periodic"]
    assert kolibri_admin.channel({"configuration":config}) == channel


def test_native_update_check_persists_candidate_against_installed_manifest(monkeypatch):
    from types import SimpleNamespace

    channel = "a" * 32
    manifest = "b" * 64
    metadata = "c" * 64
    old = SimpleNamespace(version=5, nodes=("d" * 32,), allow_full=False, channel_id=channel)
    selected = SimpleNamespace(version=6, base_url=kolibri_native.STUDIO)
    review = {"metadata_sha256": metadata, "total_bytes": 4096, "missing_license_count": 0}

    class Manager:
        def read(self, source_id):
            assert source_id == "education"
            return {"installed": {"manifest_sha256": manifest}}

        @staticmethod
        def _selection(artifact):
            return old

    saved = []
    monkeypatch.setattr(kolibri_admin, "refresh",
                        lambda manager, record: {"channel": {"version": 6}})
    monkeypatch.setattr(kolibri_admin, "selection",
                        lambda manager, record, nodes, allow_full: (selected, review))
    monkeypatch.setattr(kolibri_admin.update_check_store, "save",
                        lambda *args: saved.append(args))

    result = kolibri_admin.check_update(Manager(), {
        "source_id": "education",
        "configuration": {"format": "kolibri", "kolibri_channel_id": channel},
    })
    assert result["state"] == "update_available"
    assert result["installed_edition"] == "5"
    assert result["candidate_edition"] == "6"
    assert result["candidate_sha256"] == metadata
    assert result["candidate_url"] == kolibri_native.metadata_url(channel, 6)
    assert saved == [("education", manifest, result)]


def test_native_update_check_reports_equal_publisher_version(monkeypatch):
    from types import SimpleNamespace

    channel = "a" * 32
    manifest = "b" * 64
    old = SimpleNamespace(version=5, nodes=("d" * 32,), allow_full=False, channel_id=channel)

    class Manager:
        def read(self, source_id):
            return {"installed": {"manifest_sha256": manifest}}

        @staticmethod
        def _selection(artifact):
            return old

    saved = []
    monkeypatch.setattr(kolibri_admin, "refresh",
                        lambda manager, record: {"channel": {"version": 5}})
    monkeypatch.setattr(kolibri_admin.update_check_store, "save",
                        lambda *args: saved.append(args))
    result = kolibri_admin.check_update(Manager(), {
        "source_id": "education",
        "configuration": {"format": "kolibri", "kolibri_channel_id": channel},
    })
    assert result == {"installed_edition": "5", "state": "up_to_date",
                      "evidence": "Compared the current official channel version."}
    assert saved == [("education", manifest, result)]

def test_configured_publisher_base():
    import pytest
    cid = "b"*32
    config = {"format":"kolibri","kolibri_channel_id":cid,
              "source_url":"https://publisher.example.org/kolibri/content/databases/"+cid+".sqlite3"}
    assert kolibri_native.source_base(config) == "https://publisher.example.org/kolibri/content/"
    assert update_discovery_config.settings(config)["endpoint"] == config["source_url"]
    with pytest.raises(ValueError):
        kolibri_native.source_base(dict(config, source_url="http://publisher.example.org/content/databases/"+cid+".sqlite3"))
