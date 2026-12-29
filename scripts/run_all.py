"""从下载到网页，全部重算一遍。结果已经存在时，留出期只核对是不是一样，不算又看了一次。"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
done = (HERE.parent / "results" / "holdout.json").exists()
STEPS = [["download.py"], ["select_site.py"], ["build_db.py"], ["tune.py"],
         ["evaluate.py", "--period", "holdout", *(["--replay"] if done else ["--why", "第一次"])],
         ["first_step.py", *(["--replay"] if done else [])], ["make_alarms.py"], ["report.py"], ["render_docs.py"]]
for step in STEPS:
    print("==", " ".join(step), flush=True)
    subprocess.run([sys.executable, str(HERE / step[0]), *step[1:]], check=True)
