#!/usr/bin/env python3
"""Stand-in for `devin -p` used by the claude-chain end-to-end tests.

Env: FAKE_DEVIN_OUT (dir for prompt.txt/argv.txt/pids.txt), CB_AGENTS_DEVIN_DATA_DIR,
FAKE_DEVIN_SID, FAKE_DEVIN_GREET, FAKE_DEVIN_ASK, FAKE_DEVIN_SLEEP, FAKE_DEVIN_EXIT.

FAKE_DEVIN_ASK=1 records an unanswered ask_user_question as the newest node
right away (the "pending" signal) and then sleeps, like a session blocked on
the user. Every launch appends its pid to pids.txt so tests can check that
the chain reaped it.
"""

import json
import os
import sqlite3
import sys
import time
from pathlib import Path

GREETING = "I'm all set up and ready to help. What would you like to work on?"


def main():
    argv = sys.argv[1:]
    if "-p" not in argv:
        # the helper falls back to `devin list` while sessions.db is missing
        print("[]")
        sys.exit(0)
    prompt = argv[argv.index("-p") + 1]

    out_dir = Path(os.environ["FAKE_DEVIN_OUT"])
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "prompt.txt").write_text(prompt)
    (out_dir / "argv.txt").write_text("\n".join(argv) + "\n")
    with open(out_dir / "pids.txt", "a") as f:
        f.write(f"{os.getpid()}\n")

    sid = os.environ.get("FAKE_DEVIN_SID", "fake-session")
    data_dir = Path(os.environ["CB_AGENTS_DEVIN_DATA_DIR"])
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "session_locks").mkdir(exist_ok=True)

    now = int(time.time())
    con = sqlite3.connect(data_dir / "sessions.db")
    con.execute(
        "CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT,"
        " working_directory TEXT NOT NULL, last_activity_at INTEGER NOT NULL,"
        " hidden INTEGER NOT NULL DEFAULT 0, metadata TEXT)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS message_nodes (row_id INTEGER PRIMARY KEY"
        " AUTOINCREMENT, session_id TEXT NOT NULL, node_id INTEGER NOT NULL,"
        " parent_node_id INTEGER, chat_message TEXT NOT NULL,"
        " created_at INTEGER NOT NULL, metadata TEXT)"
    )
    late = os.environ.get("FAKE_DEVIN_LATE_META") == "1"
    meta = json.dumps({"total_acu_cost": 0.42})
    con.execute(
        "INSERT INTO sessions (id, title, working_directory, last_activity_at,"
        " hidden, metadata) VALUES (?, ?, ?, ?, 0, ?)",
        (sid, "fake", os.getcwd(), now, None if late else meta),
    )
    (data_dir / "session_locks" / f"{sid}.lock").write_text(str(os.getpid()))
    content = GREETING if os.environ.get("FAKE_DEVIN_GREET") == "1" else "done"
    ask = os.environ.get("FAKE_DEVIN_ASK") == "1"
    if ask:
        con.execute(
            "INSERT INTO message_nodes (session_id, node_id, parent_node_id,"
            " chat_message, created_at) VALUES (?, 1, NULL, ?, ?)",
            (sid, json.dumps({"role": "assistant", "content": "",
                              "tool_calls": [{"name": "ask_user_question"}]}),
             now),
        )
        con.commit()

    def write_final():
        con.execute("UPDATE sessions SET metadata = ? WHERE id = ?", (meta, sid))
        con.execute(
            "INSERT INTO message_nodes (session_id, node_id, parent_node_id,"
            " chat_message, created_at) VALUES (?, 1, NULL, ?, ?)",
            (sid, json.dumps({"role": "assistant", "content": content,
                              "tool_calls": []}), now),
        )
        con.commit()

    if not late and not ask:
        write_final()
    con.commit()

    time.sleep(float(os.environ.get("FAKE_DEVIN_SLEEP", "2")))
    if late:
        write_final()
    con.close()
    print("done")
    sys.exit(int(os.environ.get("FAKE_DEVIN_EXIT", "0")))


main()
