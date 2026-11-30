"""Exercise name migration/rollback with fake systemd, never live services."""
import importlib.util
from pathlib import Path
from subprocess import CompletedProcess

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "migrate_kiwix_unit", ROOT / "scripts/migrate_kiwix_unit.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class Host:
    def __init__(self, directory):
        self.directory = directory
        self.template = ROOT / "templates/kiwix-serve.service"
        self.active = migration.OLD
        self.enabled = {migration.OLD}
        self.commands = []
        self.fail_start = None
        self.extra_listener = False
        (directory / migration.OLD).write_bytes(self.template.read_bytes())

    def run(self, *args, check=True):
        self.commands.append(args)
        output = ""
        if args[0] == "ss":
            if self.active:
                output = 'LISTEN 0 128 127.0.0.1:8081 0.0.0.0:* users:(("kiwix-serve",pid=42,fd=3))\n'
            if self.extra_listener:
                output += "LISTEN 0 128 0.0.0.0:8081 0.0.0.0:*\n"
        elif args[1] == "show":
            name = args[-1]
            path = self.directory / name
            exists = path.exists()
            output = "\n".join([
                "LoadState=" + ("loaded" if exists else "not-found"),
                "ActiveState=" + ("active" if self.active == name else "inactive"),
                "UnitFileState=" + ("enabled" if name in self.enabled else "disabled"),
                "MainPID=" + ("42" if self.active == name else "0"),
                "FragmentPath=" + (str(path) if exists else ""),
                "DropInPaths=",
            ])
        elif args[1] == "stop":
            if self.active == args[-1]:
                self.active = None
        elif args[1] == "disable":
            self.enabled.discard(args[-1])
        elif args[1] == "enable":
            name = args[-1]
            self.enabled.add(name)
            if "--now" in args:
                if self.fail_start == name:
                    self.fail_start = None
                    raise RuntimeError("simulated start failure")
                assert self.active in (None, name), "duplicate reader"
                self.active = name
        elif args[1] != "daemon-reload":
            raise AssertionError(args)
        return CompletedProcess(args, 0, output, "")

    def migrate(self, rollback=False):
        migration.migrate(rollback=rollback, run=self.run,
                          unit_dir=self.directory, template=self.template)


def test_migrate_and_reverse_preserve_unit_and_single_listener(tmp_path):
    host = Host(tmp_path)
    host.migrate()
    assert host.active == migration.NEW
    assert host.enabled == {migration.NEW}
    assert not (tmp_path / migration.OLD).exists()
    assert (tmp_path / migration.NEW).read_bytes() == host.template.read_bytes()
    assert host.commands.index(("systemctl", "stop", migration.OLD)) < host.commands.index(
        ("systemctl", "enable", "--now", migration.NEW))
    host.migrate(rollback=True)
    assert host.active == migration.OLD
    assert host.enabled == {migration.OLD}
    assert not (tmp_path / migration.NEW).exists()


def test_failed_activation_restores_original_reader(tmp_path):
    host = Host(tmp_path)
    host.fail_start = migration.NEW
    with pytest.raises(RuntimeError, match="original reader restored"):
        host.migrate()
    assert host.active == migration.OLD
    assert host.enabled == {migration.OLD}
    assert (tmp_path / migration.OLD).read_bytes() == host.template.read_bytes()
    assert not (tmp_path / migration.NEW).exists()


@pytest.mark.parametrize("conflict", ["existing_unit", "extra_listener", "modified_unit", "disabled_unit"])
def test_conflict_refuses_before_mutation(tmp_path, conflict):
    host = Host(tmp_path)
    if conflict == "existing_unit":
        (tmp_path / migration.NEW).write_text("other service")
    elif conflict == "extra_listener":
        host.extra_listener = True
    elif conflict == "modified_unit":
        (tmp_path / migration.OLD).write_text("modified service")
    else:
        host.enabled.clear()
    with pytest.raises(RuntimeError):
        host.migrate()
    assert host.active == migration.OLD
    assert all(args[0] == "ss" or args[1] == "show" for args in host.commands)
