"""Install a desktop entry pointing to this package's current location."""
from pathlib import Path
import argparse
import os
import shlex


def quoted(value):
    value = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
    return '"' + value + '"'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, help='Override the application menu directory')
    args = parser.parse_args()
    package = Path(__file__).resolve().parents[1]
    destination = args.directory or Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share'))) / 'applications'
    destination.mkdir(parents=True, exist_ok=True)
    entry = destination / 'pyquakeloc-1.0.desktop'
    command = 'exec bash ' + shlex.quote(str(package / 'start_launcher.sh')) + ' --desktop'
    entry.write_text('[Desktop Entry]\nVersion=1.0\nType=Application\nName=PyQuakeLoc 1.0\nComment=Configure and run earthquake location workflows\nExec=/bin/sh -c ' + quoted(command) + '\nIcon=' + str(package / 'launcher/icon.svg') + '\nTerminal=false\nCategories=Science;Geoscience;\n', encoding='utf-8')
    entry.chmod(0o755)
    print(entry)


if __name__ == '__main__':
    main()
