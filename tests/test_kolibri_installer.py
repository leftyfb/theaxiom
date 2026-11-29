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
