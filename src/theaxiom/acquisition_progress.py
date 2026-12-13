"""Bounded, advisory samples. Durable jobs alone control eligibility and recovery."""
from contextlib import contextmanager
from threading import Lock
from time import monotonic

_lock = Lock()
_active = {}


class Meter:
    def __init__(self):
        self.started = monotonic()
        self.sample = {}
        self.report("connecting", 0, None)

    def report(self, phase, received, total, **extra):
        now = monotonic()
        with _lock:
            previous = self.sample
            if previous.get("phase") != phase or received < previous["received"]:
                self.baseline = now, received
                self.changed = now
            elif received > previous["received"]:
                self.changed = now
            self.sample = dict(phase=phase, received=received, total=total, **extra)

    def snapshot(self):
        with _lock:
            now = monotonic()
            start, offset = self.baseline
            sample = dict(self.sample, elapsed_seconds=now-self.started)
            if sample["phase"] == "downloading":
                age = now-self.changed
                sample["last_progress_age_seconds"] = age
                if age < 15 and self.changed-start >= 1:
                    rate = (sample["received"]-offset)/(self.changed-start)
                    if rate > 0:
                        sample["speed_bytes_per_second"] = rate
                        if sample["total"] and sample["total"] > sample["received"]:
                            sample["eta_seconds"] = (sample["total"]-sample["received"])/rate
            return sample


@contextmanager
def measure(sid):
    meter = Meter()
    with _lock:
        _active[sid] = meter
    try:
        yield meter.report
    finally:
        with _lock:
            if _active.get(sid) is meter:
                del _active[sid]


def document(sid):
    with _lock:
        meter = _active.get(sid)
    if meter is None:
        return None
    sample = meter.snapshot()
    phase = sample.pop("phase")
    state = {"connecting": "preparing", "installing": "publishing"}.get(phase, phase)
    return dict(state=state, active=True, downloaded_bytes=sample.pop("received"),
                expected_bytes=sample.pop("total"), **sample)
