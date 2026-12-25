#!/usr/bin/env python3
"""Make server/hearthside/stations.tsv: the stations of Japan, how they are read, and the city each is in (JMA's class20 code).

The weather is forecast by city; people also ask with a station's name (天王寺, 梅田). From Wikidata (CC0) and JMA's list
of areas. Run by hand when the table should be renewed; nothing but these fixed queries is sent.
  python3 scripts/station-table.py [area.json]
"""
import collections
import csv
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server", "hearthside", "stations.tsv")
AREA = "https://www.jma.go.jp/bosai/common/const/area.json"
OPEN = "SELECT DISTINCT ?s WHERE { ?s wdt:P31/wdt:P279* wd:Q55488 ; wdt:P17 wd:Q17 . FILTER NOT EXISTS { ?s wdt:P3999|wdt:P576 ?closed } }"
# names that are also ordinary words, or say nothing of where
WORDS = set("公園 公園上 公園下 公園前 駅前 市場 市場前 大学 大学前 中学校 学校前 東海 朝日 平和 国道 県庁前 高原 大通 本町 新町 運動公園 運動公園前 動物園前 市役所前 市立病院前 公立病院前 球場前 競馬場前 市民公園前 東区役所前 港区役所".split())


def get(url, data=None):
    r = urllib.request.Request(url, data, {"User-Agent": "station-table/1.0", "Accept": "text/csv, application/json"})
    with urllib.request.urlopen(r, timeout=90) as f:
        return f.read().decode("utf-8")


def ask(what, where):
    time.sleep(3)
    q = f"SELECT DISTINCT {what} WITH {{ {OPEN} }} AS %i WHERE {{ INCLUDE %i {where} }}"
    for wait in (20, 60, 0):  # the service is now and then too busy
        try:
            return list(csv.DictReader(io.StringIO(get("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": q}).encode()))))
        except OSError:
            if not wait:
                raise
            time.sleep(wait)


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            area = json.load(f)
    else:
        area = json.loads(get(AREA))
    cities = area["class20s"]

    def jma(code):
        """JMA's areas for a municipality's code: itself, its parts, or the city a ward is in."""
        head = code[:5]
        own = [k for k in cities if k[:5] == head]
        if own or code[2] != "1":
            return own
        if head.endswith("00"):
            return [k for k in cities if k[:3] == head[:3]]
        above = [k for k in sorted(cities) if k[:3] == head[:3] and k[:5] < head and "市" in cities[k]["name"]]
        return [k for k in above if k[:5] == above[-1][:5]]

    codes = {}
    for up in ("?s wdt:P131 ?m", "?s wdt:P131 ?a . ?a wdt:P131 ?m", "?s wdt:P131 ?a . ?a wdt:P131 ?b . ?b wdt:P131 ?m"):  # the nearest municipality above
        got = collections.defaultdict(list)
        for r in ask("?s ?code", up + " . ?m wdt:P429 ?code ."):
            if r["code"][2:5] != "000" and r["s"] not in codes:
                got[r["s"]].append(r["code"])
        codes.update(got)
    table, kana = collections.defaultdict(dict), {}
    for r in ask("?s ?name ?kana", "?s rdfs:label ?name . FILTER(LANG(?name) = 'ja') OPTIONAL { ?s wdt:P1814 ?kana }"):
        name = re.fullmatch(r"(.+?)(?:停留場|駅)?(?: ?[(（].*)?", r["name"])[1]
        if len(name) < 2 or name in WORDS or re.search(r"信号場|貨物|\s", name):
            continue
        for k in sorted(k for c in codes.get(r["s"], []) for k in jma(c)):
            table[name].setdefault(area["class10s"][area["class15s"][cities[k]["parent"]]["parent"]]["parent"], k)  # one for an office
        y = re.sub(r"(?:えき|ていりゅうじょう)$", "", r["kana"] or "")
        if re.fullmatch(r"[ぁ-んー]{2,}", y):
            kana[name] = y
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("# 駅名・読み・気象庁の市区町村の番号。scripts/station-table.py で作る。出典: Wikidata (CC0)、気象庁ホームページ\n")
        for n in sorted(table):
            f.write(f"{n}\t{kana.get(n, '')}\t{','.join(sorted(table[n].values()))}\n")
    print(len(table), "stations")


if __name__ == "__main__":
    main()
