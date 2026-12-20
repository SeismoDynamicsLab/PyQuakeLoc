"""Relay a CLI process and stop its complete POSIX process group on request."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cwd', required=True)
    parser.add_argument('--log', required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('A CLI command is required')
    requested = [False]
    def stop(signum, frame):
        requested[0] = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    env = dict(os.environ, PYTHONUNBUFFERED='1', MPLBACKEND='Agg')
    child = subprocess.Popen(command, cwd=args.cwd, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, start_new_session=True)
    state = Path(args.log).with_suffix('.process.json')
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({'pid':child.pid,'pgid':child.pid,'state':'running'}))
    selector = selectors.DefaultSelector()
    selector.register(child.stdout, selectors.EVENT_READ)
    began = None
    sent = set()
    try:
        with Path(args.log).open('wb') as log:
            while True:
                if requested[0]:
                    if began is None:
                        began = time.monotonic()
                    elapsed = time.monotonic() - began
                    for after, sig in [(0,signal.SIGINT),(5,signal.SIGTERM),(10,signal.SIGKILL)]:
                        if elapsed >= after and sig not in sent:
                            try:os.killpg(child.pid,sig)
                            except ProcessLookupError:pass
                            sent.add(sig)
                for key, _ in selector.select(.1):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if chunk:
                        log.write(chunk);log.flush()
                        sys.stdout.buffer.write(chunk);sys.stdout.buffer.flush()
                    else:
                        selector.unregister(key.fileobj)
                if child.poll() is not None and not selector.get_map():
                    break
            code = child.wait()
    finally:
        if requested[0] or child.poll() is None:
            try:os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:pass
        child.wait()
        selector.close()
    state.write_text(json.dumps({'pid':child.pid,'pgid':child.pid,
                                'state':'stopped' if requested[0] else 'finished','exit_code':code}))
    return 130 if requested[0] else code


if __name__ == '__main__':
    raise SystemExit(main())
