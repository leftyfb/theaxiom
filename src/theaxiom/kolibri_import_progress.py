"""Process-local instrumentation of the pinned native disk lesson importer.

Executed by Kolibri's own virtualenv Python. The original CLI, arguments,
error handling and importer remain responsible for all content mutations.
"""
import json
import os
from pathlib import Path
import time


def instrument(manager, annotation, emit):
    original_start = manager.start_progress
    original_update = manager.update_progress
    original_visibility = annotation.set_content_visibility

    def sample(instance, phase, force=False):
        tracker = instance.progresstracker
        if tracker is not None:
            if phase == "copying" and instance.total_bytes_to_transfer > 0:
                emit(phase, min(tracker.progress, instance.total_bytes_to_transfer),
                     instance.total_bytes_to_transfer, force)
            else:
                emit(phase, tracker.progress, tracker.total, force)

    def start(instance, *args, **kwargs):
        nonlocal current
        current = instance
        result = original_start(instance, *args, **kwargs)
        sample(instance, "copying", True)
        return result

    phase = "copying"
    current = None

    def update(instance, *args, **kwargs):
        nonlocal current
        current = instance
        result = original_update(instance, *args, **kwargs)
        sample(instance, phase)
        return result

    def visibility(*args, **kwargs):
        nonlocal phase
        phase = "annotating"
        if current is not None:
            sample(current, phase, True)
        else:
            emit(phase, None, None, True)
        return original_visibility(*args, **kwargs)

    manager.start_progress = start
    manager.update_progress = update
    annotation.set_content_visibility = visibility


def main():
    from kolibri.utils.cli import main as cli
    from kolibri.utils.cli import manage
    path = Path(os.environ.pop("AXIOM_NATIVE_PROGRESS_FILE"))
    last = 0.0

    def emit(phase, done, total, force=False):
        nonlocal last
        now = time.monotonic()
        if not force and now - last < .25 and done != total:
            return
        last = now
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(dict(phase=phase, done=done, total=total)))
        os.replace(temporary, path)

    original = manage.callback

    def callback(*args, **kwargs):
        from kolibri.core.content.utils import annotation, resource_import
        instrument(resource_import.DiskChannelResourceImportManager, annotation, emit)
        emit("preparing", None, None, True)
        return original(*args, **kwargs)

    manage.callback = callback
    cli()


if __name__ == "__main__":
    main()
