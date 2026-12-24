"""Offline agent fixture exercising the local process contract."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


if len(sys.argv) > 1 and sys.argv[1] == "child":
    if len(sys.argv) > 2:
        beat = Path(sys.argv[2])
        while True:
            with beat.open("ab") as stream:
                stream.write(b"x")
            time.sleep(0.02)
    time.sleep(60)
    raise SystemExit(0)

payload = json.load(sys.stdin)
mode = payload.get("mode", "echo")
work_dir = Path(os.environ["AGENTHUB_WORK_DIR"])
if mode == "echo":
    (work_dir / "created.txt").write_text("temporary", encoding="utf-8")
    print("agent log", file=sys.stderr)
    print(
        json.dumps(
            {
                "value": payload.get("value"),
                "run_id": os.environ["AGENTHUB_RUN_ID"],
                "work_dir": str(work_dir),
                "secret_seen": os.environ.get("DEV_TEST_SECRET"),
            },
            ensure_ascii=False,
        )
    )
elif mode == "nonzero":
    print("agent failed", file=sys.stderr)
    raise SystemExit(7)
elif mode == "invalid":
    sys.stdout.write("not json")
elif mode == "array":
    sys.stdout.write("[]")
elif mode == "double":
    sys.stdout.write("{}{}")
elif mode == "nan":
    sys.stdout.write('{"value": NaN}')
elif mode == "bad_utf8":
    sys.stdout.buffer.write(b"\xff")
elif mode == "huge":
    sys.stdout.write("x" * (2 * 1024 * 1024))
    sys.stdout.flush()
    time.sleep(60)
elif mode == "stderr_flood":
    sys.stderr.write("x" * (256 * 1024))
    print("{}")
elif mode == "stderr_huge":
    sys.stderr.write("x" * (2 * 1024 * 1024))
    sys.stderr.flush()
    time.sleep(60)
elif mode == "sleep":
    print("ready", file=sys.stderr, flush=True)
    time.sleep(60)
elif mode == "child":
    child = subprocess.Popen([sys.executable, __file__, "child"])
    (work_dir / "child.pid").write_text(str(child.pid))
    print("ready", file=sys.stderr, flush=True)
    time.sleep(60)
elif mode == "beat":
    subprocess.run([sys.executable, __file__, "child", payload["value"]])
elif mode == "big_frame":
    print(json.dumps({"value": "x" * (300 * 1024)}))
elif mode == "surrogate":
    print('{"value": "\\ud800"}')
elif mode == "deadline":
    deadline = datetime.fromisoformat(os.environ["AGENTHUB_DEADLINE_AT"])
    left = (deadline - datetime.now(timezone.utc)).total_seconds()
    print(json.dumps({"left": left}))
elif mode == "progress":
    print("AGENTHUB_PROGRESS not json", file=sys.stderr, flush=True)
    print('AGENTHUB_PROGRESS {"percent": 900}', file=sys.stderr, flush=True)
    for step in range(50):
        line = json.dumps({"percent": step * 2, "message": f"step\x00 {step}"})
        print("AGENTHUB_PROGRESS " + line, file=sys.stderr, flush=True)
        time.sleep(0.01)
    print("{}")
elif mode == "orphan":
    child = subprocess.Popen([sys.executable, __file__, "child", payload["value"]])
    print(json.dumps({"child_pid": child.pid}))
else:
    raise ValueError(mode)
