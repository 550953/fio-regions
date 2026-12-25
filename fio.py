#!/usr/bin/env python3
"""Всё в одном: ФИО по регионам из реестра МСП ФНС (только ИП).

  python fio.py build архив.zip [ещё.zip ...] [--test]   загрузить в fio.db
  python fio.py stat                                     частоты по регионам (CSV)
  python fio.py uniq                                     уникальные ФИО с регионом (CSV)
  python fio.py ask "93 амвросиевский благодатное" [м|ж] [сколько]
--test берёт только первые 20 XML из каждого архива.
"""
import csv, hashlib, math, random, re, sqlite3, sys, zipfile
from itertools import groupby
import xml.etree.ElementTree as ET

DB, K, A = "fio.db", 30, 100

def norm(s):
    return (s or "").strip().upper().replace("Ё", "Е")

def sex(ot):
    if ot.endswith(("ИЧ", "ОГЛЫ", "УЛЫ", "УУЛУ")):
        return "м"
    if ot.endswith(("НА", "КЫЗЫ", "ГЫЗЫ")):
        return "ж"
    return "?"

def date_key(path):
    m = re.search(r"data-(\d\d)(\d\d)(\d{4})", path)
    return (m[3], m[2], m[1]) if m else ("", "", "")

def records(src, test):
    with zipfile.ZipFile(src) as z:
        files = [n for n in z.namelist() if n.lower().endswith(".xml")]
        files = files[:20] if test else files
        for i, name in enumerate(files, 1):
            with z.open(name) as f:
                for _, el in ET.iterparse(f):
                    if el.tag != "Документ":
                        continue
                    ip, fio, place = el.find("ИПВклМСП"), el.find(".//ФИОИП"), el.find(".//СведМН")
                    if fio is not None and place is not None:
                        yield ip.get("ИННФЛ") if ip is not None else None, fio, place
                    el.clear()
            if i % 500 == 0:
                print(f"  {i}/{len(files)}", flush=True)

def build(archives, test):
    db = sqlite3.connect(DB)
    db.executescript("""DROP TABLE IF EXISTS ip; DROP TABLE IF EXISTS seen;
        CREATE TABLE ip(fam TEXT, im TEXT, ot TEXT, pol TEXT, reg TEXT, rayon TEXT, punkt TEXT);
        CREATE TABLE seen(h BLOB PRIMARY KEY) WITHOUT ROWID;""")
    total = 0
    for src in sorted(archives, key=date_key, reverse=True):  # сначала свежий
        print(src)
        for inn, fio, place in records(src, test):
            if inn:  # один ИП берём один раз, из самого свежего архива
                h = hashlib.sha1(inn.encode()).digest()
                if not db.execute("INSERT OR IGNORE INTO seen VALUES(?)", (h,)).rowcount:
                    continue
            def place_name(tag):
                el = place.find(tag)
                return norm(el.get("Наим")) if el is not None else ""
            rayon, city = place_name("Район"), place_name("Город")
            punkt = place_name("НаселПункт") or (city if rayon else "")
            fam, im, ot = (norm(fio.get(a)) for a in ("Фамилия", "Имя", "Отчество"))
            db.execute("INSERT INTO ip VALUES(?,?,?,?,?,?,?)",
                       (fam, im, ot, sex(ot), place.get("КодРегион", ""), rayon or city, punkt))
            total += 1
        db.commit()
    print("Индексы...")
    db.executescript("""DROP TABLE seen;
        CREATE INDEX i_loc ON ip(reg, rayon, punkt, pol);
        CREATE INDEX i_fio ON ip(fam, im, ot);""")
    print(f"Готово: {total} ИП в {DB}")

def save(name, header, rows):
    with open(name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        w.writerows(rows)
    print(name)

def stat():
    db = sqlite3.connect(DB)
    for name, cols in (("familii", "fam"), ("imena", "im"), ("otchestva", "ot"), ("fio", "fam,im,ot")):
        rows = db.execute(f"SELECT reg,pol,{cols},COUNT(*) n FROM ip GROUP BY reg,pol,{cols} ORDER BY reg,n DESC")
        save(name + ".csv", ["region", "pol", *cols.split(","), "kolichestvo"], rows)

def uniq():
    db = sqlite3.connect(DB)
    total = db.execute("SELECT COUNT(*) FROM ip").fetchone()[0]
    region = dict(db.execute("SELECT reg,COUNT(*) FROM ip GROUP BY reg"))
    parts, local = [], []  # счётчики в памяти: намного быстрее запросов на каждую строку
    for c in ("fam", "im", "ot"):
        print("Считаю", c, flush=True)
        parts.append(dict(db.execute(f"SELECT {c}, COUNT(*) FROM ip GROUP BY {c}")))
        local.append({(r, v): n for r, v, n in db.execute(f"SELECT reg, {c}, COUNT(*) FROM ip GROUP BY reg, {c}")})

    def affinity(key, reg):
        s = 0.0
        for i, v in enumerate(key):
            p = parts[i][v] / total
            s += math.log((local[i][reg, v] + A * p) / (region[reg] + A) / p)
        return s

    def rows():
        print("Группирую ФИО, это несколько минут...", flush=True)
        cur = db.execute("SELECT fam,im,ot,pol,reg,COUNT(*) FROM ip GROUP BY fam,im,ot,reg ORDER BY fam,im,ot")
        for num, (key, group) in enumerate(groupby(cur, key=lambda r: r[:3]), 1):
            if num % 200000 == 0:
                print(f"  уникальных: {num}", flush=True)
            g = list(group)
            aff = {r[4]: affinity(key, r[4]) for r in g}
            best = max(g, key=lambda r: math.log(r[5] / region[r[4]]) + aff[r[4]])
            yield [*key, best[3], best[4], round(math.exp(aff[best[4]]), 2), sum(r[5] for r in g), len(g)]

    save("unikalnye.csv", ["familiya", "imya", "otchestvo", "pol", "region", "privyazka", "vsego", "regionov"], rows())

def ask(query, pol="м", count=10):
    db = sqlite3.connect(DB)
    words = norm(query).split()
    found = set()
    for loc in db.execute("SELECT DISTINCT reg,rayon,punkt FROM ip"):
        for depth in (1, 2, 3):
            part = loc[:depth]
            text = " ".join(part)
            if part[-1] and all(w == part[0] if w.isdigit() else w in text for w in words):
                found.add(part)
                break
    if not found:
        sys.exit("Локация не найдена")
    top = min(map(len, found))
    best = [p for p in found if len(p) == top]
    if len(best) > 1:
        sys.exit("Уточните:\n" + "\n".join(" ".join(p) for p in sorted(best)[:40]))
    loc = best[0]

    def load(cols):
        data = []
        for depth in range(len(loc), -1, -1):  # место, район, регион, вся страна
            where = "".join(f" AND {c}=?" for c in ("reg", "rayon", "punkt")[:depth])
            rows = db.execute(f"SELECT {cols},COUNT(*) FROM ip WHERE pol=?{where} GROUP BY {cols}",
                              (pol, *loc[:depth])).fetchall()
            if rows:
                data.append(([r[:-1] for r in rows], [r[-1] for r in rows], depth))
        return data

    def pick(data):
        for i, (vals, ns, _) in enumerate(data):
            total = sum(ns)
            if i == len(data) - 1 or random.random() < total / (total + K):
                return random.choices(vals, ns)[0]

    fams, names = load("fam"), load("im,ot")
    if not fams:
        sys.exit("Нет данных для этого пола")
    local = sum(fams[0][1]) if fams[0][2] == len(loc) else 0
    print(f"Локация: {' '.join(loc)}, записей на месте: {local}")
    result = set()
    for _ in range(count * 50):
        (fam,), (im, ot) = pick(fams), pick(names)
        if not db.execute("SELECT 1 FROM ip WHERE fam=? AND im=? AND ot=?", (fam, im, ot)).fetchone():
            result.add(f"{fam} {im} {ot}".strip())
        if len(result) >= count:
            break
    print("\n".join(sorted(result)))

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--test"]
    cmd = args[0] if args else ""
    if cmd == "build" and len(args) > 1:
        build(args[1:], "--test" in sys.argv)
    elif cmd == "stat":
        stat()
    elif cmd == "uniq":
        uniq()
    elif cmd == "ask" and len(args) > 1:
        ask(args[1], args[2] if len(args) > 2 else "м", int(args[3]) if len(args) > 3 else 10)
    else:
        sys.exit(__doc__)
