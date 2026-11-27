#!/usr/bin/env python3
"""
Fake `osascript` for notification-open-job.sh tests.

The opener invokes each AppleScript as `osascript - <args...>` with the
script on stdin. Each script starts with a `-- cb:<marker>` comment. This
fake reads that marker, logs the call (marker + the positional args after
the leading "-"), and returns a scripted result, so the opener's control
flow can be tested without a real iTerm2.

Env:
  SB_FAKE_LOG          append one line per call: "<marker>\t<arg1>\t<arg2>..."
  SB_FAKE_OWN_WINDOW   stdout for the find-own-window script
  SB_FAKE_TARGET       stdout for the pick-target-window script
  SB_FAKE_OPENTAB_RC   exit code for the open-tab script (default 0)
  SB_FAKE_CREATE_RC    exit code for the create-window script (default 0)
"""
import os
import sys

data = sys.stdin.read()
marker = ""
for line in data.splitlines():
    line = line.strip()
    if line.startswith("-- cb:"):
        marker = line[len("-- cb:"):].strip().split()[0]
        break

# argv after the leading "-": osascript - a b c  ->  ['a', 'b', 'c']
args = sys.argv[1:]
if args and args[0] == "-":
    args = args[1:]

log = os.environ.get("SB_FAKE_LOG")
if log:
    with open(log, "a") as f:
        f.write(marker + "\t" + "\t".join(args) + "\n")

if marker == "find-own-window":
    print(os.environ.get("SB_FAKE_OWN_WINDOW", ""))
    sys.exit(0)
if marker == "pick-target-window":
    print(os.environ.get("SB_FAKE_TARGET", ""))
    sys.exit(0)
if marker == "open-tab":
    sys.exit(int(os.environ.get("SB_FAKE_OPENTAB_RC", "0")))
if marker == "create-window":
    sys.exit(int(os.environ.get("SB_FAKE_CREATE_RC", "0")))
if marker == "close-window":
    sys.exit(0)

# Unknown script: behave like osascript with an empty result.
sys.exit(0)
