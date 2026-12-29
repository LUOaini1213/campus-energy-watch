"""留出期每看一次记一笔。"""
import json
import subprocess
from datetime import datetime

from . import config


def note(why):
    log = config.RESULTS / "holdout_log.json"
    runs = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.ROOT, capture_output=True,
                            text=True).stdout.strip()
    runs.append({"n": len(runs) + 1, "when": datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": commit, "why": why})
    log.write_text(json.dumps(runs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
