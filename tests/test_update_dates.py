from theaxiom import source_activity as activity


def test_local_update_dates_follow_exact_staged_transfer_and_installed_history(tmp_path, monkeypatch):
    path = tmp_path / "activity.sqlite"
    monkeypatch.setattr(activity, "path", lambda: path)
    sid = "fixture"
    assert activity.update_dates({sid}, {sid: "new"}) == ({}, {})
    assert not path.exists()
    activity.record(sid, "updated", name="Example")
    activity.record(sid, "staged", name="Example", key=activity.event_id(sid, "old", "staged"))
    installed, staged = activity.update_dates({sid}, {sid: "new"})
    assert installed[sid]["action"] == "updated" and installed[sid]["timestamp"]
    assert not staged
    activity.record(sid, "staged", name="Example", key=activity.event_id(sid, "new", "staged"))
    assert activity.update_dates({sid}, {sid: "new"})[1][sid]
    activity.record(sid, "rolled_back", name="Example")
    assert activity.update_dates({sid}, {}) == ({}, {})
