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

# ---------- пара «родитель + ребенок» (синтетика для тестов) ----------
OSOBYE = {"ПАВЕЛ": "ПАВЛ", "ЛЕВ": "ЛЬВ", "МИХАИЛ": "МИХАЙЛ", "ЯКОВ": "ЯКОВЛЕ"}

POLNYE = {"РОМА": "РОМАН", "САША": "АЛЕКСАНДР", "ДИМА": "ДМИТРИЙ", "СЕРЕЖА": "СЕРГЕЙ",
          "МИША": "МИХАИЛ", "КОЛЯ": "НИКОЛАЙ", "ВОВА": "ВЛАДИМИР", "НАСТЯ": "АНАСТАСИЯ",
          "КАТЯ": "ЕКАТЕРИНА", "МАША": "МАРИЯ", "ЛЕНА": "ЕЛЕНА", "ОЛЯ": "ОЛЬГА"}

def otchestvo(otec, pol):
    hvost = "ИЧ" if pol == "м" else "НА"
    if otec == "ИЛЬЯ":
        return "ИЛЬИЧ" if pol == "м" else "ИЛЬИНИЧНА"
    if otec == "ЯКОВ":
        return "ЯКОВЛЕВ" + hvost
    if otec in OSOBYE:
        return OSOBYE[otec] + "ОВ" + hvost
    if otec.endswith(("А", "Я")):
        return otec[:-1] + ("ИЧ" if pol == "м" else "ИЧНА")
    if otec == "ДМИТРИЙ":
        return "ДМИТРИЕВ" + hvost
    if otec.endswith("ИЙ"):
        return otec[:-2] + "ЬЕВ" + hvost
    if otec.endswith(("Й", "Ь")):
        return otec[:-1] + "ЕВ" + hvost
    if otec.endswith(("Ж", "Ш", "Ч", "Щ", "Ц")):
        return otec + "ЕВ" + hvost
    return otec + "ОВ" + hvost

def familiya(fam, pol):
    if pol == "ж":
        if fam.endswith(("ОВ", "ЕВ", "ИН", "ЫН")):
            return fam + "А"
        if fam.endswith(("ИЙ", "ЫЙ", "ОЙ")):
            return fam[:-2] + "АЯ"
    else:
        if fam.endswith(("ОВА", "ЕВА", "ИНА", "ЫНА")):
            return fam[:-1]
        if fam.endswith("АЯ"):
            return fam[:-2] + ("ИЙ" if fam[-3] in "КГХ" else "ЫЙ")
    return fam

@app.post("/pair", dependencies=[Depends(auth)])
def pair(reg: str, rayon: str = "", punkt: str = ""):
    people = take(reg, rayon, punkt, 2)
    if len(people) < 2:
        raise HTTPException(404, "не хватает свободных ФИО для пары")
    parent, child = people
    fam, name = parent["fio"].split()[:2]
    if parent["pol"] != "м":  # мать: имя отца берем из справочника
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db:
            # имя мужчины из того же района: частые имена выпадают чаще редких
            row = db.execute("""SELECT n.im FROM fio_synth.place p
                JOIN fio_synth.queue q ON q.place = p.id
                JOIN fio_synth.name n ON n.id = q.name
                WHERE p.reg=%s AND p.rayon=%s AND n.pol='м'
                ORDER BY random() LIMIT 1""", (reg, norm(rayon))).fetchone()
        name = row[0] if row else "АЛЕКСАНДР"
    pol = "ж" if child["pol"] == "ж" else "м"
    child_fio = f"{familiya(fam, pol)} {POLNYE.get(child['fio'].split()[1], child['fio'].split()[1])} {otchestvo(POLNYE.get(name, name), pol)}"
    return [{**parent, "role": "родитель"},
            {**child, "fio": child_fio, "pol": pol, "role": "ребенок"}]
