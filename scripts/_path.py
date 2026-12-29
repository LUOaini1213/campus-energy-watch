"""让 scripts/ 里的脚本找得到 energywatch。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
