#!/usr/bin/env python3
"""API очереди синтетических ФИО. Каждое ФИО выдаётся один раз.

  set DATABASE_URL=postgresql://postgres:пароль@localhost/fio
  set API_KEY=ключ_не_короче_32_символов
  uvicorn queue_api:app --port 8001
"""
import hmac, os

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query

def norm(s):
    return s.strip().upper().replace("Ё", "Е")

def auth(x_api_key: str = Header(default="")):
    key = os.environ.get("API_KEY", "")
    if len(key) < 32 or not hmac.compare_digest(x_api_key.encode(), key.encode()):
        raise HTTPException(401, "unauthorized")

app = FastAPI(title="Синтетические ФИО")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/places", dependencies=[Depends(auth)])
def places(reg: str, q: str = ""):
    """Найти, как называются районы и сёла. Указатель не двигает."""
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        like = f"%{norm(q)}%"
        rows = db.execute("""SELECT rayon, punkt FROM fio_synth.place
            WHERE reg=%s AND (rayon LIKE %s OR punkt LIKE %s)
            ORDER BY rayon, punkt LIMIT 200""", (reg, like, like)).fetchall()
    return [{"rayon": r, "punkt": p} for r, p in rows]

@app.post("/take", dependencies=[Depends(auth)])  # POST: запрос сдвигает указатель
def take(reg: str, rayon: str = "", punkt: str = "", n: int = Query(1, ge=1, le=100)):
    rayon, punkt = norm(rayon), norm(punkt)
    items = []
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
        def grab(p, level):
            rows = db.execute("SELECT * FROM fio_synth.take(%s,%s,%s,%s)", (reg, rayon, p, n - len(items)))
            items.extend({"fio": " ".join(filter(None, r[:3])), "pol": r[3], "reg": reg, "rayon": rayon, "punkt": p, "level": level} for r in rows)

        grab(punkt, "punkt" if punkt else "rayon")
        if len(items) < n and rayon:  # не хватило: добираем из соседних мест того же района
            others = db.execute("""SELECT p.punkt FROM fio_synth.place p
                WHERE p.reg=%s AND p.rayon=%s AND p.punkt<>%s
                  AND EXISTS (SELECT 1 FROM fio_synth.queue q WHERE q.place=p.id AND q.rn>p.pos)
                ORDER BY random()""", (reg, rayon, punkt)).fetchall()
            for (other,) in others:
                grab(other, "rayon")
                if len(items) >= n:
                    break
    if not items:
        raise HTTPException(404, "нет свободных ФИО для этой локации")
    return items
