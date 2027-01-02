"""Weekly écrit par Claude chaque dimanche matin, déposé dans le dossier reports/ du dépôt GitHub de l'app.

L'app ne fait que lire : un index, le rapport demandé, et les taux directeurs relevés à la main (secours si Myfxbook refuse)."""
import json
import os
import re

from sources import CCY, SourceError, get

BASE = os.environ.get("MEF_REPORTS_URL", "https://raw.githubusercontent.com/raphaelmodels/macro-edge-finder/main/reports/")
WEEK = re.compile(r"^20\d\d-S\d\d$")
BIAS = {"bull", "bear", "neutre"}
MUST = ("semaine", "titre", "chapo", "chiffres", "retenir", "recap", "contexte", "actifs", "watch", "agenda", "pourquoi", "sources")


def clean(x, deep=0):
    """Texte simple, listes et objets seulement, tailles bornées, liens https uniquement."""
    if deep > 7:
        return None
    if isinstance(x, str):
        return x[:4000]
    if isinstance(x, (int, float, bool)) or x is None:
        return x
    if isinstance(x, list):
        return [clean(v, deep + 1) for v in x[:80]]
    if isinstance(x, dict):
        return {str(k)[:40]: clean(v, deep + 1) for k, v in list(x.items())[:80]
                if k != "url" or (isinstance(v, str) and v.startswith("https://"))}
    return None


def problems(r):
    """Ce qui empêche d'afficher un rapport. Sert à l'app et à la vérification avant publication."""
    if not isinstance(r, dict):
        return ["ce n'est pas un objet JSON"]
    out = [f"rubrique manquante : {k}" for k in MUST if not r.get(k)]
    if out:
        return out
    if not WEEK.match(str(r["semaine"])):
        out.append("semaine attendue au format 2027-S01")
    for k in ("chapo", "chiffres", "retenir", "recap", "contexte", "actifs", "watch", "agenda", "sources"):
        if not isinstance(r[k], list):
            out.append(f"{k} doit être une liste")
    if out:
        return out
    for k in ("recap", "contexte"):
        for s in r[k]:
            if not isinstance(s, dict) or not s.get("t") or not isinstance(s.get("p"), list):
                out.append(f"{k} : chaque partie a un titre « t » et des paragraphes « p »")
    for k in ("actifs", "watch"):
        for s in r[k]:
            if not isinstance(s, dict) or not s.get("k") or s.get("biais") not in BIAS or not isinstance(s.get("p"), list):
                out.append(f"{k} : il faut « k », « biais » (bull, bear ou neutre) et « p »")
    for s in r["sources"]:
        if not isinstance(s, dict) or not str(s.get("url", "")).startswith("https://") or not s.get("n"):
            out.append("sources : il faut « n », « t » et une « url » en https")
    n = len(r["sources"])
    for m in re.findall(r"\[(\d+)\]", json.dumps({k: v for k, v in r.items() if k != "sources"}, ensure_ascii=False)):
        if not 1 <= int(m) <= n:
            out.append(f"renvoi [{m}] sans source")
    if not isinstance(r["pourquoi"], dict):
        out.append("pourquoi doit être un objet actif -> phrase")
    return list(dict.fromkeys(out))


def one(w, base=None):
    if not WEEK.match(w):
        raise SourceError("semaine inconnue")
    r = json.loads(get((base or BASE) + w + ".json", 20))
    bad = problems(r)
    if bad:
        raise SourceError("rapport illisible (" + bad[0] + ")")
    return clean(r)


def rates(t):
    """{devise: {bank, rate, prev, last, next}} ou None si le fichier n'est pas complet."""
    out = {}
    for c in CCY:
        r = (t.get("taux") or {}).get(c)
        if not isinstance(r, dict) or not all(isinstance(r.get(k), (int, float)) for k in ("rate", "prev")):
            return None
        if not all(r.get(k) is None or re.match(r"^\d{4}-\d\d-\d\d$", str(r[k])) for k in ("last", "next")):
            return None
        out[c] = {"bank": str(r.get("bank", ""))[:80], "rate": r["rate"], "prev": r["prev"], "last": r.get("last"), "next": r.get("next"),
                  "next_t": None, "slug": None}
    return out


def fetch():
    out = {"index": [], "last": None, "taux": None, "vu": None, "warn": []}
    try:
        t = json.loads(get(BASE + "taux.json", 20))
        out["taux"], out["vu"] = rates(t), str(t.get("vu", ""))[:10]
    except (SourceError, ValueError):
        out["warn"].append("taux directeurs de secours illisibles")
    idx = json.loads(get(BASE + "index.json", 20))
    out["index"] = [{"w": i["w"], "titre": str(i.get("titre", ""))[:200], "ecrit": str(i.get("ecrit", ""))[:25]}
                    for i in idx if isinstance(i, dict) and WEEK.match(str(i.get("w", "")))][:120]
    out["index"].sort(key=lambda i: i["w"], reverse=True)
    if out["index"]:
        out["last"] = one(out["index"][0]["w"])
    return out
