#!/usr/bin/env python3
"""Обзор базы fio_synth. Только читает, указатели очереди не двигает."""
import os
import psycopg

def table(db, title, sql):
    cur = db.execute(sql)
    head = [c.name for c in cur.description]
    rows = [[str(v) for v in r] for r in cur.fetchall()]
    w = [max(map(len, col)) for col in zip(head, *rows)]
    line = "+".join("-" * (n + 2) for n in w)
    fmt = lambda r: "|".join(f" {v:<{n}} " for v, n in zip(r, w))
    print(f"\n{title}\n{line}\n{fmt(head)}\n{line}")
    for r in rows:
        print(fmt(r))
    print(line)

with psycopg.connect(os.environ["DATABASE_URL"]) as db:
    table(db, "ОБЩЕЕ", """SELECT
        (SELECT count(*) FROM fio_synth.queue) AS fio,
        (SELECT count(*) FROM fio_synth.place) AS mest,
        (SELECT count(*) FROM fio_synth.fam) AS familiy,
        pg_size_pretty(pg_database_size(current_database())) AS razmer""")
    table(db, "ТОП-10 РЕГИОНОВ", """SELECT p.reg AS region, count(*) AS fio,
        count(DISTINCT p.id) AS mest
        FROM fio_synth.queue q JOIN fio_synth.place p ON p.id = q.place
        GROUP BY p.reg ORDER BY fio DESC LIMIT 10""")
    table(db, "ТОП-10 ФАМИЛИЙ", """SELECT f.fam, t.n AS kolichestvo FROM
        (SELECT fam, count(*) AS n FROM fio_synth.queue GROUP BY fam ORDER BY n DESC LIMIT 10) t
        JOIN fio_synth.fam f ON f.id = t.fam ORDER BY t.n DESC""")
    table(db, "ПРИМЕР: АМВРОСИЕВСКИЙ РАЙОН", """SELECT p.punkt, f.fam, n.im, n.ot
        FROM fio_synth.place p
        JOIN fio_synth.queue q ON q.place = p.id
        JOIN fio_synth.fam f ON f.id = q.fam
        JOIN fio_synth.name n ON n.id = q.name
        WHERE p.reg = '93' AND p.rayon = 'АМВРОСИЕВСКИЙ'
        ORDER BY random() LIMIT 10""")
