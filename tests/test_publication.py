from theaxiom import publication, storage_settings


def test_publication_intent_is_private_and_persists_across_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_settings, "SETTINGS_PATH", tmp_path / "storage.json")
    publication.save("example", True)
    assert publication.load() == {"example": True}
    publication.save("example", False)
    assert not publication.load().get("example", False)
    assert publication.state_path().stat().st_mode & 0o777 == 0o600


def test_reader_names_snapshot_preserves_bounded_validation(monkeypatch):
    from unittest.mock import Mock

    route = {"port": 8081, "path": "/zim/"}
    first = "first." + "a" * 64
    second = "second." + "b" * 64
    response = Mock(status=200)
    connection = Mock()
    connection.getresponse.return_value = response
    monkeypatch.setattr(publication.http.client, "HTTPConnection", lambda *a, **k: connection)

    def feed(*entries):
        response.read.return_value = ('<feed xmlns="http://www.w3.org/2005/Atom">' +
            ''.join('<entry>' + ''.join('<link href="' + link + '"/>' for link in links)
                    + '</entry>' for links in entries) + '</feed>').encode()

    feed(["/zim/content/" + first + "/"], ["/zim/content/" + second + "/"])
    assert publication.reader_names(route) == {first, second}
    connection.request.assert_called_once_with("GET", "/zim/catalog/v2/entries?count=101")
    assert publication.reader_location(route, first) == "/zim/viewer#" + first + "/"
    assert publication.reader_location(route) is None
    feed(["/zim/content/" + first, "/zim/content/" + second])
    assert publication.reader_names(route) is None
    feed(["https://example.com/zim/content/" + first])
    assert publication.reader_names(route) is None
    response.read.return_value = b"x" * 262145
    assert publication.reader_names(route) is None
