"""打开 DuckDB、按文件名跑 sql/ 里的查询。"""
import duckdb

from . import config


def connect(path=None, read_only=False):
    con = duckdb.connect(str(path or config.DB), read_only=read_only)
    con.execute("SET memory_limit='1500MB'; SET threads=2; SET preserve_insertion_order=false")
    return con


def sql_text(name):
    return (config.SQL / name).read_text(encoding="utf-8")


def run_sql(con, name, **params):
    """sql 文件里用 $名字 表示要传进去的数；没用到的不传。"""
    text = sql_text(name)
    used = {k: v for k, v in params.items() if f"${k}" in text}
    return con.execute(text, used) if used else con.execute(text)


def rows(con, query, params=None):
    cur = con.execute(query, params) if params else con.execute(query)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]
