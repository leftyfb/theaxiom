"""Structured job diagnostics; never emit arbitrary exception payloads."""
import logging
import os
import re
import subprocess
import time
import traceback
from uuid import uuid4
from contextlib import contextmanager
from urllib.error import HTTPError, URLError

LOG = logging.getLogger("theaxiom.jobs")


def configure():
    level = os.environ.get("AXIOM_LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        level = "INFO"
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="%(levelname)s %(name)s %(message)s")


def token(value):
    value = str(value or "-")
    return value if re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", value) else "-"


def http_status(exc):
    # Transport errors carry a numeric status, never parse arbitrary messages.
    value = exc.code if isinstance(exc, HTTPError) else getattr(exc, "http_status", None)
    return value if type(value) is int and 100 <= value <= 599 else None


def category(exc, stage):
    if http_status(exc) is not None or isinstance(exc, HTTPError):
        return "http"
    if isinstance(exc, (URLError, ConnectionError, TimeoutError, subprocess.TimeoutExpired)) or type(exc).__name__ in {"DownloadError", "RetryableDownloadError", "ResumeRangeRejected"}:
        return "network"
    if isinstance(exc, PermissionError):
        return "permission"
    if isinstance(exc, FileNotFoundError) and stage == "conversion":
        return "missing-dependency"
    if isinstance(exc, OSError):
        return "storage"
    if isinstance(exc, subprocess.SubprocessError) or stage == "conversion":
        return "conversion"
    if stage in {"verification", "checksum"}:
        return "integrity"
    return "unexpected"


class JobLog:
    def __init__(self, source, job, operation, *, clock=time.monotonic):
        self.context = "source=%s job=%s operation=%s" % tuple(
            token(v) for v in (source, job or uuid4().hex, operation))
        self.clock = clock
        self.stage = None
        self.last = float("-inf")

    def progress(self, stage, current=None, total=None):
        now = self.clock()
        if stage != self.stage or now - self.last >= 60:
            self.stage, self.last = stage, now
            LOG.info("%s stage=%s current=%s total=%s", self.context,
                     token(stage), current if isinstance(current, int) else "-",
                     total if isinstance(total, int) else "-")

    def finish(self, state):
        LOG.info("%s stage=%s outcome=%s", self.context,
                 token(self.stage), token(state))

    def failure(self, exc):
        # Stack locations are useful without exception messages, source lines,
        # locals, request headers, URLs, or subprocess output carrying secrets.
        frames = traceback.extract_tb(exc.__traceback__)
        stack = " > ".join("%s:%d:%s" % (token(os.path.basename(f.filename)),
                          f.lineno, token(f.name)) for f in frames)
        code = http_status(exc)
        if code is None:
            code = getattr(exc, "errno", None)
        LOG.error("%s stage=%s category=%s error_type=%s code=%s stack=%s",
                  self.context, token(self.stage), category(exc, self.stage),
                  token(type(exc).__name__), code if isinstance(code, int) else "-", stack)


def transfer_stage(metadata):
    if metadata.get("conversion_stage"):
        return "conversion"
    if "checksum_bytes" in metadata:
        return "checksum"
    if "index_rows" in metadata:
        return "indexing"
    return "verification" if metadata.get("verifying") else "download"


@contextmanager
def operation(source, job, name, stage, *, cancelled=()):
    diagnostic = JobLog(source, job, name)
    diagnostic.progress(stage)
    try:
        yield diagnostic
    except cancelled:
        diagnostic.finish("cancelled")
        raise
    except Exception as exc:
        diagnostic.failure(exc)
        diagnostic.finish("failed")
        raise
    else:
        diagnostic.finish("completed")
