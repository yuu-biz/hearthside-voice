#!/usr/bin/env python3
"""Make server/hearthside/wards.tsv: the wards of the designated cities (大阪市天王寺区, 大阪市北区), how they are read, and the
city each is in (JMA's class20 code).

JMA forecasts for 大阪市 as a whole and has no 天王寺区 in its list, so 「天王寺区の天気は？」 found nothing (2026-12-17).
Tokyo's 23 wards are towns of their own in JMA's list and are not here. From Wikidata (CC0) and JMA's list of areas.
Run by hand when the table should be renewed; nothing but this fixed query is sent.
  python3 scripts/ward-table.py [area.json]
"""
import collections
import csv
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server", "hearthside", "wards.tsv")
AREA = "https://www.jma.go.jp/bosai/common/const/area.json"
# Q137773: ward of a designated city. P429: the municipality's code (6 digits). Those abolished (P576) are left out.
QUERY = ("SELECT DISTINCT ?w ?name ?kana ?code WHERE { ?w wdt:P31 wd:Q137773 ; wdt:P429 ?code ; rdfs:label ?name . "
         "FILTER(LANG(?name) = 'ja') OPTIONAL { ?w wdt:P1814 ?kana } FILTER NOT EXISTS { ?w wdt:P576 ?gone } }")


def get(url, data=None):
    r = urllib.request.Request(url, data, {"User-Agent": "ward-table/1.0", "Accept": "text/csv, application/json"})
    with urllib.request.urlopen(r, timeout=90) as f:
        return f.read().decode("utf-8")


def city_of(code, cities):
    """JMA's areas of the city a ward is in: the nearest city's code below the ward's (27109 -> 27100, 大阪市)."""
    head = code[:5]
    above = [k for k in sorted(cities) if k[:3] == head[:3] and k[:5] < head and "市" in cities[k]["name"]]
    return [k for k in above if k[:5] == above[-1][:5]] if above else []


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            area = json.load(f)
    else:
        area = json.loads(get(AREA))
    cities = area["class20s"]
    rows = list(csv.DictReader(io.StringIO(get("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": QUERY}).encode()))))
    table, kana = collections.defaultdict(dict), {}
    for r in rows:
        name, code = r["name"].strip(), r["code"]
        if not re.fullmatch(r"\S{1,6}区", name) or len(code) < 5 or code[2] != "1" or any(k[:5] == code[:5] for k in cities):
            continue  # not a ward's, or a town of its own in JMA's list (Tokyo's)
        for k in city_of(code, cities):
            table[name][k] = k  # 北区 is in many cities, 緑区 in two of 神奈川's (Places keeps the first of an office)
        y = r.get("kana") or ""
        if re.fullmatch(r"[ぁ-んー]{2,}く", y):
            kana[name] = y
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("# 政令指定都市の区・読み・気象庁の市区町村の番号。scripts/ward-table.py で作る。出典: Wikidata (CC0)、気象庁ホームページ\n")
        for n in sorted(table):
            f.write(f"{n}\t{kana.get(n, '')}\t{','.join(sorted(table[n].values()))}\n")
    print(len(table), "ward names,", sum(map(len, table.values())), "codes of JMA")


if __name__ == "__main__":
    main()
