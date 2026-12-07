import logging
from urllib.error import HTTPError, URLError

import pytest

from theaxiom import admin_api, job_logging


@pytest.mark.parametrize("exc,stage,expected", [
    (HTTPError("https://example.org/?token=secret", 503, "secret", {}, None), "download", "http"),
    (URLError("secret"), "download", "network"),
    (PermissionError(13, "secret"), "download", "permission"),
    (OSError(28, "secret"), "download", "storage"),
    (FileNotFoundError(2, "secret"), "conversion", "missing-dependency"),
    (ValueError("secret"), "checksum", "integrity"),
    (RuntimeError("secret"), "conversion", "conversion"),
    (RuntimeError("secret"), "download", "unexpected"),
])
def test_failure_context_without_exception_payload(caplog, exc, stage, expected):
    diagnostic = job_logging.JobLog("test-source", "test-job", "acquire")
    diagnostic.progress(stage)
    try:
        raise exc
    except Exception as error:
        diagnostic.failure(error)
    assert "source=test-source job=test-job operation=acquire" in caplog.text
    assert f"stage={stage} category={expected}" in caplog.text
    assert f"error_type={type(exc).__name__}" in caplog.text
    assert "test_job_logging.py:" in caplog.text
    assert "secret" not in caplog.text
    assert caplog.records[-1].levelno == logging.ERROR


def test_progress_rate_and_stage_change(caplog):
    now = [0]
    caplog.set_level(logging.INFO)
    diagnostic = job_logging.JobLog("source", "job", "acquire", clock=lambda: now[0])
    diagnostic.progress("download", 0, 100)
    for n in range(1, 60):
        now[0] = n
        diagnostic.progress("download", n, 100)
    now[0] = 60
    diagnostic.progress("download", 60, 100)
    diagnostic.progress("checksum", 0, 100)
    diagnostic.finish("completed")
    assert len(caplog.records) == 4
    assert "current=60" in caplog.text
    assert "stage=checksum outcome=completed" in caplog.text


def test_request_timings_debug_and_slow_warning(caplog):
    caplog.set_level(logging.INFO)
    admin_api._report_admin_timing("/api/sources", {"total": 2})
    admin_api._report_admin_timing("/api/sources", {"total": 12})
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    admin_api._report_admin_timing("/api/sources", {"total": 2, "profile_documents": 0.3})
    assert [r.levelno for r in caplog.records] == [logging.DEBUG]
    assert "route=/api/sources total;dur=2000.0, profile_documents;dur=300.0" in caplog.text


def test_operation_keeps_exception_and_logs_outcome(caplog):
    caplog.set_level(logging.INFO)
    with pytest.raises(ValueError, match="original"):
        with job_logging.operation("source", "job", "rollback", "rollback"):
            raise ValueError("original")
    assert "outcome=failed" in caplog.text
    assert "original" not in caplog.text


def test_transfer_stage():
    assert job_logging.transfer_stage({}) == "download"
    assert job_logging.transfer_stage({"verifying": True}) == "verification"
    assert job_logging.transfer_stage({"checksum_bytes": 1}) == "checksum"
    assert job_logging.transfer_stage({"conversion_stage": "convert"}) == "conversion"
    assert job_logging.transfer_stage({"index_rows": 5}) == "indexing"


@pytest.mark.parametrize("error", [BrokenPipeError, ConnectionResetError, ConnectionAbortedError])
@pytest.mark.parametrize("location", ["end_headers", "write"])
def test_disconnected_json_response_is_not_application_error(caplog, error, location):
    from unittest.mock import Mock

    handler = Mock()
    handler.close_connection = False
    target = handler.end_headers if location == "end_headers" else handler.wfile.write
    target.side_effect = error("client disconnected")
    caplog.set_level(logging.DEBUG)
    admin_api.AdminAPIHandler._send_json(handler, 200, {"jobs": []})
    assert handler.close_connection is True
    handler.send_response.assert_called_once_with(200)
    assert "Client disconnected during JSON response" in caplog.text
    assert all(record.levelno == logging.DEBUG for record in caplog.records)


def test_json_response_does_not_hide_unrelated_io_error():
    from unittest.mock import Mock

    handler = Mock()
    handler.wfile.write.side_effect = OSError(5, "unrelated I/O failure")
    with pytest.raises(OSError):
        admin_api.AdminAPIHandler._send_json(handler, 200, {"jobs": []})


@pytest.mark.parametrize("enabled,action", [(True, "publish"), (False, "unpublish")])
def test_explicit_publication_diagnostics(monkeypatch, caplog, enabled, action):
    from theaxiom import publication
    calls = []
    monkeypatch.setattr(publication, "_save", lambda sid, value: calls.append((sid, value)))
    caplog.set_level(logging.INFO)
    publication.save("map-trails-test", enabled)
    assert calls == [("map-trails-test", enabled)]
    assert f"operation={action} stage=publication" in caplog.text
    assert "outcome=completed" in caplog.text
    assert "source=map-trails-test" in caplog.text


def test_publication_failure_is_logged_and_propagated(monkeypatch, caplog):
    from theaxiom import publication
    def fail(*args):
        raise PermissionError(13, "private-marker")
    monkeypatch.setattr(publication, "_save", fail)
    caplog.set_level(logging.INFO)
    with pytest.raises(PermissionError):
        publication.save("map-trails-test", True)
    assert "operation=publish stage=publication category=permission" in caplog.text
    assert "outcome=failed" in caplog.text
    assert "private-marker" not in caplog.text


@pytest.mark.parametrize("error", [BrokenPipeError, ConnectionResetError, ConnectionAbortedError])
def test_request_boundary_handles_client_disconnect(monkeypatch, caplog, error):
    from http.server import BaseHTTPRequestHandler
    def disconnected(self):
        raise error("private-marker")
    monkeypatch.setattr(BaseHTTPRequestHandler, "handle_one_request", disconnected)
    handler = object.__new__(admin_api.AdminAPIHandler)
    handler.close_connection = False
    caplog.set_level(logging.DEBUG)
    handler.handle_one_request()
    assert handler.close_connection is True
    assert "Client disconnected during HTTP request" in caplog.text
    assert "private-marker" not in caplog.text
    assert all(record.levelno == logging.DEBUG for record in caplog.records)


def test_request_boundary_preserves_other_io_errors(monkeypatch):
    from http.server import BaseHTTPRequestHandler
    def fail(self):
        raise OSError(5, "unrelated I/O failure")
    monkeypatch.setattr(BaseHTTPRequestHandler, "handle_one_request", fail)
    handler = object.__new__(admin_api.AdminAPIHandler)
    with pytest.raises(OSError):
        handler.handle_one_request()
