#!/usr/bin/env python3
"""Из fio.db делает pool.csv: синтетические ФИО, столько же на каждое село, сколько в базе.
Совпадения с реальными и повторы отбрасываются.  Запуск: python pool.py
"""
import csv, random, sqlite3
from collections import defaultdict

K = 30
db = sqlite3.connect("fio.db")
levels = defaultdict(list)   # (пол, уровень...) -> [(фамилия, (имя, отчество))]
need = defaultdict(int)      # (пол, регион, район, село) -> сколько
real = set()
for fam, im, ot, pol, reg, rayon, punkt in db.execute("SELECT * FROM ip"):
    rec = (fam, (im, ot))
    real.add((fam, im, ot))
    loc = (reg, rayon, punkt)
    need[pol, loc] += 1
    for d in {0, 1, 2, 3}:
        levels[pol, loc[:d]].append(rec)

def pick(pol, loc, part, start):
    for d in range(start, -1, -1):
        rows = levels[pol, loc[:d]]
        if d == 0 or random.random() < len(rows) / (len(rows) + K):
            return random.choice(rows)[part]

used, total, short = set(), 0, 0
with open("pool.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["fam", "im", "ot", "pol", "reg", "rayon", "punkt"])
    for (pol, loc), n in need.items():
        made = 0
        for attempt in range(n * 30):
            start = 3 if attempt < n * 10 else 1   # не хватает сочетаний: берём шире
            fam = pick(pol, loc, 0, start)
            im, ot = pick(pol, loc, 1, start)
            key = (fam, im, ot)
            if key in real or key in used:
                continue
            used.add(key)
            w.writerow([*key, pol, *loc])
            made += 1
            if made == n:
                break
        total += made
        short += n - made
print(f"pool.csv: {total} строк, не добрано: {short}")
