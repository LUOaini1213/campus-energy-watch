"""直接查数据库。

    python scripts/sql.py "SELECT meter, count(*) FROM daily GROUP BY 1"
    python scripts/sql.py my_query.sql
"""
import sys
from pathlib import Path

import _path  # noqa: F401
from energywatch.db import connect

if len(sys.argv) != 2:
    sys.exit(__doc__)
query = Path(sys.argv[1]).read_text(encoding="utf-8") if sys.argv[1].endswith(".sql") else sys.argv[1]
sys.stdout.reconfigure(encoding="utf-8")
connect(read_only=True).sql(query).show(max_rows=60, max_width=200)
