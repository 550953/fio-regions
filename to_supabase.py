#!/usr/bin/env python3
"""Заливает pool.csv (синтетика) в Postgres/Supabase, схема fio_synth.

  set DATABASE_URL=postgresql://...        (Supabase -> Connect -> Session pooler)
  python to_supabase.py --reg 93           только один регион, для проверки
  python to_supabase.py --max 100          не больше 100 на каждое село и пол
Пересоздаёт схему fio_synth: очередь и указатели начинаются заново.
"""
import argparse, csv, os, random
from collections import defaultdict
import psycopg

SCHEMA = """
DROP SCHEMA IF EXISTS fio_synth CASCADE;
CREATE SCHEMA fio_synth;
-- повторяющиеся строки лежат по одному разу, в очереди только номера
CREATE TABLE fio_synth.place(id int, reg text, rayon text, punkt text, pos int DEFAULT 0);
CREATE TABLE fio_synth.fam(id int, fam text);
CREATE TABLE fio_synth.name(id int, im text, ot text, pol text);
CREATE TABLE fio_synth.queue(place int, rn int, fam int, name int);
"""
FINISH = """
ALTER TABLE fio_synth.place ADD PRIMARY KEY (id), ADD UNIQUE (reg, rayon, punkt);
ALTER TABLE fio_synth.fam ADD PRIMARY KEY (id);
ALTER TABLE fio_synth.name ADD PRIMARY KEY (id);
ALTER TABLE fio_synth.queue ADD PRIMARY KEY (place, rn);
ALTER TABLE fio_synth.place ENABLE ROW LEVEL SECURITY;
ALTER TABLE fio_synth.fam ENABLE ROW LEVEL SECURITY;
ALTER TABLE fio_synth.name ENABLE ROW LEVEL SECURITY;
ALTER TABLE fio_synth.queue ENABLE ROW LEVEL SECURITY;
CREATE FUNCTION fio_synth.take(p_reg text, p_rayon text, p_punkt text, p_n int DEFAULT 1)
RETURNS TABLE(fam text, im text, ot text, pol text)
LANGUAGE sql SET search_path = fio_synth AS $$
  WITH step AS (
    UPDATE place SET pos = pos + least(greatest(p_n, 1), 1000)
    WHERE reg = p_reg AND rayon = p_rayon AND punkt = p_punkt
    RETURNING id, pos - least(greatest(p_n, 1), 1000) AS start, pos AS stop
  )
  SELECT f.fam, n.im, n.ot, n.pol
  FROM step JOIN queue q ON q.place = step.id AND q.rn > step.start AND q.rn <= step.stop
  JOIN fam f ON f.id = q.fam JOIN name n ON n.id = q.name
  ORDER BY q.rn
$$;
REVOKE ALL ON FUNCTION fio_synth.take(text, text, text, int) FROM PUBLIC;
"""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reg")
    ap.add_argument("--max", type=int)
    a = ap.parse_args()
    places, taken = defaultdict(list), defaultdict(int)
    with open("pool.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if a.reg and r["reg"] != a.reg:
                continue
            place = (r["reg"], r["rayon"], r["punkt"])
            if a.max:
                if taken[place, r["pol"]] >= a.max:
                    continue
                taken[place, r["pol"]] += 1
            places[place].append((r["fam"], r["im"], r["ot"], r["pol"]))
    total, fams, names = 0, {}, {}
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute(SCHEMA)
        cur = db.cursor()
        with cur.copy("COPY fio_synth.queue FROM STDIN") as cp:
            for pid, rows in enumerate(places.values(), 1):
                random.shuffle(rows)  # перемешано заранее: временные таблицы не нужны
                for rn, (fam, im, ot, pol) in enumerate(rows, 1):
                    cp.write_row((pid, rn, fams.setdefault(fam, len(fams) + 1),
                                  names.setdefault((im, ot, pol), len(names) + 1)))
                total += len(rows)
        with cur.copy("COPY fio_synth.place(id, reg, rayon, punkt) FROM STDIN") as cp:
            for pid, place in enumerate(places, 1):
                cp.write_row((pid, *place))
        with cur.copy("COPY fio_synth.fam FROM STDIN") as cp:
            for v, i in fams.items():
                cp.write_row((i, v))
        with cur.copy("COPY fio_synth.name FROM STDIN") as cp:
            for v, i in names.items():
                cp.write_row((i, *v))
        db.execute(FINISH)
        size = db.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()[0]
    print(f"Залито: {total}, размер всей базы: {size}")

if __name__ == "__main__":
    main()
