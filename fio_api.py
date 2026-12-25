#!/usr/bin/env python3
"""API статистики имён. Отдаёт только счётчики, полных ФИО в нём нет.

1) python fio_api.py                      сделать stats.db из fio.db
2) set API_KEY=длинный_случайный_ключ     (32+ символа)
3) uvicorn fio_api:app --port 8000        документация: /docs
"""
import hmac, os, sqlite3
from contextlib import closing
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query

MIN = 5  # значения реже этого не публикуются: редкое может указывать на человека
Kind = Literal["familii", "imena", "otchestva"]
COL = {"familii": "fam", "imena": "im", "otchestva": "ot"}

def norm(s):
    return s.strip().upper().replace("Ё", "Е")

def build():
    with closing(sqlite3.connect("stats.db")) as db:
        db.execute("ATTACH 'fio.db' AS src")
        db.executescript("""DROP TABLE IF EXISTS s; DROP TABLE IF EXISTS t;
            CREATE TABLE s(kind TEXT, reg TEXT, rayon TEXT, pol TEXT, val TEXT, n INT);
            CREATE TABLE t(kind TEXT, reg TEXT, n INT);""")
        for kind, col in COL.items():
            print(kind, flush=True)
            for rayon, group in (("''", "reg,pol"), ("rayon", "reg,rayon,pol")):
                where = "" if rayon == "''" else "WHERE rayon != ''"
                db.execute(f"""INSERT INTO s SELECT '{kind}', reg, {rayon}, pol, {col}, COUNT(*)
                    FROM src.ip {where} GROUP BY {group},{col} HAVING COUNT(*) >= {MIN}""")
            db.execute(f"INSERT INTO t SELECT '{kind}', reg, COUNT(*) FROM src.ip GROUP BY reg")
        db.executescript("""CREATE INDEX i1 ON s(kind,reg,rayon,pol,n DESC);
            CREATE INDEX i2 ON s(kind,val,rayon);""")
        db.commit()
    print("stats.db готова")

def auth(x_api_key: str = Header(default="")):
    key = os.environ.get("API_KEY", "")
    if len(key) < 32 or not hmac.compare_digest(x_api_key.encode(), key.encode()):
        raise HTTPException(401, "unauthorized")

def query(sql, *args):
    with closing(sqlite3.connect("file:stats.db?mode=ro", uri=True)) as db:  # только чтение
        return db.execute(sql, args).fetchall()

app = FastAPI(title="Статистика имён")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/top/{kind}", dependencies=[Depends(auth)])
def top(kind: Kind, reg: str, rayon: str = "", pol: Literal["м", "ж"] = "м",
        limit: int = Query(20, ge=1, le=100)):
    rows = query("SELECT val,n FROM s WHERE kind=? AND reg=? AND rayon=? AND pol=? ORDER BY n DESC LIMIT ?",
                 kind, reg, norm(rayon), pol, limit)
    return [{"value": v, "count": n} for v, n in rows]

@app.get("/where/{kind}", dependencies=[Depends(auth)])
def where(kind: Kind, value: str):
    rows = query("""SELECT s.reg, SUM(s.n), SUM(s.n)*1000.0/t.n AS share FROM s
        JOIN t ON t.kind=s.kind AND t.reg=s.reg
        WHERE s.kind=? AND s.val=? AND s.rayon='' GROUP BY s.reg ORDER BY share DESC""", kind, norm(value))
    return [{"region": r, "count": n, "per_1000": round(p, 3)} for r, n, p in rows]

if __name__ == "__main__":
    build()
