from theaxiom import acquisition_progress as samples, admin_api


def test_live_document_samples_are_isolated_and_expire(monkeypatch):
    now = [100.]
    monkeypatch.setattr(samples, "monotonic", lambda: now[0])
    with samples.measure("guide") as report, samples.measure("other") as second:
        report("downloading", 0, 100)
        second("downloading", 9, None)
        now[0] += 2
        report("downloading", 40, 100)
        first = samples.document("guide")
        assert first["speed_bytes_per_second"] == 20
        assert first["eta_seconds"] == 3
        assert samples.document("other")["downloaded_bytes"] == 9
        assert "eta_seconds" not in samples.document("other")
        now[0] += 32
        stalled = samples.document("guide")
        assert stalled["last_progress_age_seconds"] == 32
        assert "speed_bytes_per_second" not in stalled and "eta_seconds" not in stalled
        report("retrying", 0, None)
        report("downloading", 0, 200)
        assert "speed_bytes_per_second" not in samples.document("guide")
        report("verifying", 200, 200)
        assert samples.document("guide")["state"] == "verifying"
        assert "eta_seconds" not in samples.document("guide")
    assert samples.document("guide") is None


def test_only_current_attempt_supplies_resume_evidence():
    job = dict(state="downloading", active=True, downloaded_bytes=50,
               attempt_history=[dict(started_at=1, resume_offset=30, source_url="private")])
    result = admin_api._public_acquisition(job)
    assert result["resume_offset"] == 30 and result["elapsed_seconds"] > 0
    assert result["attempt_history"] == []
    job["downloaded_bytes"] = 20
    assert "resume_offset" not in admin_api._public_acquisition(job)
    job["attempt_history"][0]["finished_at"] = 2
    assert "elapsed_seconds" not in admin_api._public_acquisition(job)
