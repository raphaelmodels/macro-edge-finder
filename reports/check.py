"""Vérifie un rapport avant publication, puis met l'index à jour : python3 reports/check.py 2027-S01"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import reports  # noqa: E402

w = sys.argv[1]
with open(os.path.join(HERE, w + ".json"), encoding="utf-8") as f:
    r = json.load(f)
bad = reports.problems(r)
if r.get("semaine") != w:
    bad.append("« semaine » ne correspond pas au nom du fichier")
with open(os.path.join(HERE, "taux.json"), encoding="utf-8") as f:
    if not reports.rates(json.load(f)):
        bad.append("taux.json : une devise manque ou est mal écrite")
mots = len(json.dumps([r.get(k) for k in ("chapo", "retenir", "recap", "contexte", "actifs", "watch")], ensure_ascii=False).split())
if mots < 1800:
    bad.append(f"trop court : {mots} mots, vise 2 500 à 4 500")
if len({s.get("n") for s in r.get("sources", []) if isinstance(s, dict)}) < 6:
    bad.append("moins de 6 médias ou institutions différents dans les sources")
if bad:
    sys.exit("À corriger :\n- " + "\n- ".join(bad))
p = os.path.join(HERE, "index.json")
with open(p, encoding="utf-8") as f:
    idx = [i for i in json.load(f) if i["w"] != w]
idx = sorted([{"w": w, "titre": r["titre"], "ecrit": r.get("ecrit", "")}, *idx], key=lambda i: i["w"], reverse=True)
with open(p, "w", encoding="utf-8") as f:
    json.dump(idx, f, ensure_ascii=False, indent=1)
print(f"OK : {mots} mots, {len(r['sources'])} sources, index à jour.")
