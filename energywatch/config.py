"""所有写死的数都在这里。含义和来由见 docs/design.md。"""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "energy.duckdb"
SQL = ROOT / "sql"
RESULTS = ROOT / "results"

# 选站点
CANDIDATE_SITES = ["Bull", "Eagle", "Fox", "Hog", "Cockatoo"]
BAD_SHARE_MAX = 0.05
WEATHER_SHARE_MIN = 0.95
MIN_QUALIFIED = 20

# 时间怎么切
DATA_START, DATA_END = date(2016, 1, 1), date(2017, 12, 31)
TUNE_START, TUNE_END = date(2017, 3, 1), date(2017, 8, 31)
HOLD_START, HOLD_END = date(2017, 9, 1), date(2017, 12, 31)

METERS = ["electricity", "chilledwater", "heat"]
METER_CN = {"electricity": "电", "chilledwater": "冷冻水", "heat": "热力"}

# 钱：电价、气价有出处，后三个是假设
USD_PER_KWH_ELEC = 0.1066
USD_PER_MCF_GAS = 7.88
KWH_PER_MCF_GAS = 303.6
KWH_ELEC_PER_KWH_COOL = 0.25
STEAM_EFFICIENCY = 0.75
USD_PER_KWH = {
    "electricity": USD_PER_KWH_ELEC,
    "chilledwater": USD_PER_KWH_ELEC * KWH_ELEC_PER_KWH_COOL,
    "heat": USD_PER_MCF_GAS / KWH_PER_MCF_GAS / STEAM_EFFICIENCY,
}

# 报警
BUDGET = 0.2          # 每栋楼每周最多几个报警日
BUDGETS_ALSO = [0.1, 0.5]
SCALE_FLOOR = 0.03    # 离差最低取近期日用量的 3%
SMALL_EXPECTED = 0.05  # 算全园共同变化时，预期值不到近一年平均 5% 的表不参加

# 假故障
FAULT_KINDS = ["night", "allday", "drift", "weekend"]
FAULT_CN = {"night": "夜里没关", "allday": "全天多用", "drift": "慢慢变差", "weekend": "周末没停"}
FAULT_SIZES = [0.10, 0.20, 0.40]
FAULT_DAYS = {"night": 14, "allday": 14, "drift": 28, "weekend": 14}
SEED_TUNE, SEED_HOLD, SEED_BOOT, SEED_RANK = 101, 202, 303, 404
