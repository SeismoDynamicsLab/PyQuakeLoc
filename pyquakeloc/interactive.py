"""Start the full-screen terminal launcher without importing Qt."""
import sys


def main(config):
    try:
        from launcher.terminal import TerminalApp
    except ImportError as exc:
        print(f'Terminal dependencies are missing: {exc}\nInstall: python -m pip install -r requirements-terminal.txt', file=sys.stderr)
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print('Open this launcher in an interactive terminal. For scripts, use python -m pyquakeloc run --config ...', file=sys.stderr)
        return 1
    return TerminalApp(config).run()
