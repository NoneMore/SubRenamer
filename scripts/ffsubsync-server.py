"""SubRenamer's line-oriented sync server using the FFsubsync API."""
import json
import os
import shlex
import sys
from multiprocessing import freeze_support
from ffsubsync.constants import SUBSYNC_RESOURCES_ENV_MAGIC
from ffsubsync.ffsubsync import main, make_parser, run

os.environ.setdefault(SUBSYNC_RESOURCES_ENV_MAGIC, getattr(sys, "_MEIPASS", ""))

def status(value, **fields):
    print("[SERVER] " + json.dumps({"status": value, **fields}, ensure_ascii=True), flush=True)

def serve():
    queue = []
    status("ready")
    for line in sys.stdin:
        command = line.rstrip("\r\n")
        if command == "exit":
            status("exit")
            return 0
        if command.startswith("add:"):
            queue.append(command[4:].strip())
            status("added")
        elif command == "start":
            for i, task in enumerate(queue):
                status("running", command=task, percent=i * 100 // len(queue))
                try:
                    args = make_parser().parse_args(shlex.split(task))
                    result = run(args)
                    success = result["retval"] == 0 and result.get("sync_was_successful", True)
                    print("[OK] Subtitle sync completed." if success else "[FAIL] Subtitle sync failed.", flush=True)
                    status("done" if success else "fail", command=task)
                except (Exception, SystemExit) as exc:
                    print(f"[FAIL] Subtitle sync failed: {exc}", flush=True)
                    status("fail", command=task, message=str(exc))
            queue.clear()
            status("ready")
    return 0

if __name__ == "__main__":
    freeze_support()
    sys.exit(serve() if "--server" in sys.argv else main())
