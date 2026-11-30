"""Process-local instrumentation of the pinned native disk lesson importer.

Executed by Kolibri's own virtualenv Python. The original CLI, arguments,
error handling and importer remain responsible for all content mutations.
"""
import json
import os
from pathlib import Path
import time


def instrument(manager, annotation, emit, transfer_phase="copying"):
    original_start = manager.start_progress
    original_update = manager.update_progress
    original_visibility = annotation.set_content_visibility

    def sample(instance, phase, force=False):
        tracker = instance.progresstracker
        if tracker is not None:
            if phase == transfer_phase:
                emit(phase, min(tracker.progress, instance.total_bytes_to_transfer),
                     instance.total_bytes_to_transfer, force)
            else:
                emit(phase, tracker.progress, tracker.total, force)

    def start(instance, *args, **kwargs):
        nonlocal current
        current = instance
        result = original_start(instance, *args, **kwargs)
        sample(instance, transfer_phase, True)
        return result

    phase = transfer_phase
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
    transfer_done = None
    transfer_total = None

    def emit(phase, done, total, force=False):
        nonlocal last, transfer_done, transfer_total
        if phase == "downloading":
            transfer_done, transfer_total = done, total
        now = time.monotonic()
        if not force and now - last < .25 and done != total:
            return
        last = now
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(dict(phase=phase, done=done, total=total,
                                            transfer_done=transfer_done, transfer_total=transfer_total)))
        os.replace(temporary, path)

    original = manage.callback

    def callback(*args, **kwargs):
        from kolibri.core.content.utils import annotation, resource_import
        import sys
        if "network" in sys.argv:
            publisher = os.environ.pop("AXIOM_NATIVE_PUBLISHER_BASE", None)
            if publisher:
                from kolibri_publisher_guard import install
                install(publisher)
            instrument(resource_import.RemoteChannelResourceImportManager, annotation, emit,
                       transfer_phase="downloading")
        else:
            instrument(resource_import.DiskChannelResourceImportManager, annotation, emit)
        emit("preparing", None, None, True)
        return original(*args, **kwargs)

    manage.callback = callback
    cli()


if __name__ == "__main__":
    main()
