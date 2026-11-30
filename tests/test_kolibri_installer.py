"""Fresh installer isolates the executable runtime permissions from private state."""
from pathlib import Path
import subprocess


def test_installer_runtime_umask_is_scoped():
    script = Path(__file__).parents[1] / "scripts/install_kolibri_optional.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    text = script.read_text()
    assert text.index("umask 077") < text.index('install -d -m 0700')
    assert '(\n  umask 022\n  python3 -m venv "$venv"\n' in text
    assert 'install -d -m 0755 -o root -g root "$runtime"' in text
    activation = text.index("systemctl enable --now kolibri.service")
    for check in ('test -x "$runtime"', 'test -x "$venv/bin/kolibri"',
                  'test ! -w "$runtime"', 'test ! -w "$venv"',
                  'test ! -w "$venv/bin"', 'test ! -w "$venv/bin/kolibri"'):
        assert text.index("runuser -u theaxiom -- " + check) < activation
    assert text.index('runuser -u theaxiom -- "$venv/bin/python" -c') < activation


def test_isolated_runtime_creation_with_restrictive_parent_umask(tmp_path):
    """Exercise actual venv creation under the installer's scoped umask."""
    import os
    import stat
    import sys

    runtime = tmp_path / "runtime"
    private = tmp_path / "private"
    subprocess.run(["bash", "-ec", '''
        umask 077
        mkdir "$1"
        mkdir -m 0755 "$2"
        (umask 022; "$3" -m venv --without-pip "$2/venv")
    ''', "isolated", str(private), str(runtime), sys.executable], check=True)
    assert stat.S_IMODE(private.stat().st_mode) == 0o700
    for directory in (runtime, runtime/"venv", runtime/"venv/bin"):
        mode = stat.S_IMODE(directory.stat().st_mode)
        assert mode & 0o055 == 0o055
        assert not mode & 0o022
    python = runtime/"venv/bin/python"
    assert os.access(python, os.X_OK)
    subprocess.run([str(python), "-c", "import sys; assert sys.prefix != sys.base_prefix"], check=True)
