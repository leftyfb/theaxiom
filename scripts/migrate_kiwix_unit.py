#!/usr/bin/env python3
"""Rename the existing shared Kiwix unit under the guarded deployment lock.

This is deliberately a name-only migration. Do not change the runtime directory,
user, library, reader endpoint, or publication state. The caller must hold the
same exclusive deployment lock used for normal application deployments and
verify that no acquisition or publication would be interrupted.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess

OLD = "theaxiom-kiwix.service"
NEW = "kiwix.service"
UNIT_DIR = Path("/etc/systemd/system")
TEMPLATE = Path(__file__).resolve().parents[1] / "templates/kiwix-serve.service"


def command(*args, check=True):
    return subprocess.run(args, text=True, capture_output=True, check=check, timeout=120)


def unit_info(run, unit):
    result = run("systemctl", "show", "--no-pager",
                 "--property=LoadState,ActiveState,UnitFileState,FragmentPath,MainPID,DropInPaths",
                 unit, check=False)
    info = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if result.returncode and info.get("LoadState") != "not-found":
        raise RuntimeError(f"Cannot inspect {unit}")
    if not {"LoadState", "ActiveState", "MainPID"} <= info.keys():
        raise RuntimeError(f"Incomplete systemd status for {unit}")
    return info


def listeners(run):
    return run("ss", "-H", "-ltnp", "sport = :8081").stdout.splitlines()


def verify_active(run, unit, path):
    info = unit_info(run, unit)
    if (info.get("LoadState") != "loaded" or info.get("ActiveState") != "active"
            or info.get("UnitFileState") != "enabled"
            or info.get("FragmentPath") != str(path) or info.get("DropInPaths")):
        raise RuntimeError(f"{unit} is not the expected active, enabled local unit")
    pid = info["MainPID"]
    rows = listeners(run)
    fields = rows[0].split() if len(rows) == 1 else []
    if (not pid.isdecimal() or int(pid) <= 0 or len(fields) < 6
            or fields[3] != "127.0.0.1:8081"
            or not re.search(r"\bpid=" + re.escape(pid) + r"(?:,|\))", rows[0])):
        raise RuntimeError("Expected exactly one loopback Kiwix listener owned by the unit")


def verify_absent(run, unit, path):
    info = unit_info(run, unit)
    if (os.path.lexists(path) or info.get("LoadState") != "not-found"
            or info.get("ActiveState") != "inactive" or info.get("MainPID") != "0"):
        raise RuntimeError(f"{unit} already exists or has ambiguous state")


def migrate(*, rollback=False, run=command, unit_dir=UNIT_DIR, template=TEMPLATE):
    """Apply (or reverse) the migration, restoring the input state on failure."""
    source, target = (NEW, OLD) if rollback else (OLD, NEW)
    src, dst = unit_dir / source, unit_dir / target
    expected = template.read_bytes()
    # Refuse third-party/vendor units, aliases, drop-ins, unexpected local edits,
    # disabled services, duplicate listeners and already migrated installations.
    if src.is_symlink() or not src.is_file() or src.read_bytes() != expected:
        raise RuntimeError(f"{source} does not match the reviewed shared unit")
    verify_active(run, source, src)
    verify_absent(run, target, dst)
    moved = False
    try:
        run("systemctl", "stop", source)
        if unit_info(run, source)["ActiveState"] != "inactive" or listeners(run):
            raise RuntimeError("Original reader did not stop cleanly")
        run("systemctl", "disable", source)
        # Both paths are in the same systemd directory; the outer deployment
        # lock excludes other Axiom deployment writers.
        if os.path.lexists(dst):
            raise RuntimeError("Destination appeared during migration")
        src.rename(dst)
        moved = True
        run("systemctl", "daemon-reload")
        verify_absent(run, source, src)
        run("systemctl", "enable", "--now", target)
        verify_active(run, target, dst)
        verify_absent(run, source, src)
    except Exception as failure:
        try:
            if moved:
                # Never start the old unit until the replacement is stopped.
                run("systemctl", "daemon-reload")
                run("systemctl", "stop", target)
                if unit_info(run, target)["ActiveState"] != "inactive" or listeners(run):
                    raise RuntimeError("Replacement reader did not stop cleanly")
                run("systemctl", "disable", target)
                if os.path.lexists(src):
                    raise RuntimeError("Original unit path unexpectedly exists")
                dst.rename(src)
                run("systemctl", "daemon-reload")
                verify_absent(run, target, dst)
            else:
                # No file was moved. Do not start alongside any foreign reader.
                info = unit_info(run, source)
                if info["ActiveState"] == "active":
                    # Enable first if disable had partly succeeded.
                    run("systemctl", "enable", source)
                    verify_active(run, source, src)
                elif info["ActiveState"] == "inactive" and not listeners(run):
                    run("systemctl", "enable", "--now", source)
                else:
                    raise RuntimeError("Original reader state is ambiguous")
            run("systemctl", "enable", "--now", source)
            verify_active(run, source, src)
            verify_absent(run, target, dst)
        except Exception as recovery:
            raise RuntimeError(
                f"Migration failed ({failure}); rollback failed ({recovery}); "
                "stop deployment and inspect both units"
            ) from recovery
        raise RuntimeError(f"Migration failed; original reader restored: {failure}") from failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "rollback"))
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("must run as root inside the authorized deployment transaction")
    migrate(rollback=args.action == "rollback")
    print("Kiwix service name migration verified")


if __name__ == "__main__":
    main()
