#!/usr/bin/env python3
"""Wait for a cliw worker's turn to end, and also return when its output stalls.

usage: worker_wait.py CLIW ID [--timeout SECONDS] [--stall SECONDS]

Prints one line and exits: ENDED (0), FAILED (1, the CLI exited with an error), STALLED (3) or TIMEOUT (8).
A long test run also writes no output, so STALLED means "go and look", not "stop it".
"""
import argparse
import re
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("cliw")
parser.add_argument("id")
parser.add_argument("--timeout", type=int, default=1200)
parser.add_argument("--stall", type=int, default=240)
args = parser.parse_args()

STEP = 15
start = changed = time.monotonic()
last = None
while True:
    began = time.monotonic()
    done = subprocess.run([args.cliw, "wait", args.id, "--until", "turn_end", "--timeout", str(STEP)], capture_output=True, text=True)
    now = time.monotonic()
    if done.returncode == 0:
        failed = re.search(r"turn=\d+/exit_[1-9]", done.stdout + done.stderr)
        print(f"{'FAILED' if failed else 'ENDED'} after {now - start:.0f}s: {(done.stdout + done.stderr).strip()}")
        sys.exit(1 if failed else 0)
    # The last line alone is often the same "(tool result)"; the lines before it carry timestamps.
    log = subprocess.run([args.cliw, "log", args.id, "--tail", "20"], capture_output=True, text=True).stdout
    if log != last:
        last, changed = log, now
    if now - changed >= args.stall:
        print(f"STALLED: no new output for {now - changed:.0f}s. Last: {log.strip()[-300:]}")
        sys.exit(3)
    if now - start >= args.timeout:
        print(f"TIMEOUT after {now - start:.0f}s. Last: {log.strip()[-300:]}")
        sys.exit(8)
    # cliw wait can fail at once (unknown id); do not spin.
    if now - began < 1:
        time.sleep(STEP)
