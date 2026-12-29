"""Carnet : liste des grosses annonces (regroupées par thème) et stockage des fiches, thèses, trades et weeklys."""
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

import sources as S

KINDS = ("event", "thesis", "trade", "week", "bpcve")

# pays : (devise, « de … », « à … »)
PLACE = {
    "united-states": ("USD", "des États-Unis", "aux États-Unis"), "euro-area": ("EUR", "de la zone euro", "en zone euro"),
    "germany": ("EUR", "de l'Allemagne", "en Allemagne"), "france": ("EUR", "de la France", "en France"),
    "italy": ("EUR", "de l'Italie", "en Italie"), "spain": ("EUR", "de l'Espagne", "en Espagne"),
    "united-kingdom": ("GBP", "du Royaume-Uni", "au Royaume-Uni"), "japan": ("JPY", "du Japon", "au Japon"),
    "switzerland": ("CHF", "de la Suisse", "en Suisse"), "canada": ("CAD", "du Canada", "au Canada"),
    "australia": ("AUD", "de l'Australie", "en Australie"), "new-zealand": ("NZD", "de la Nouvelle-Zélande", "en Nouvelle-Zélande"),
}
HOME = {"USD": "united-states", "EUR": "euro-area", "GBP": "united-kingdom", "JPY": "japan", "CHF": "switzerland",
        "CAD": "canada", "AUD": "australia", "NZD": "new-zealand"}
BANK = {"USD": "de la Fed", "EUR": "de la BCE", "GBP": "de la Banque d'Angleterre", "JPY": "de la Banque du Japon",
        "CHF": "de la BNS", "CAD": "de la Banque du Canada", "AUD": "de la RBA", "NZD": "de la RBNZ"}
FAMILY = [  # ordre = priorité
    ("banque", r"interest-rate-decision|rate-decision|deposit-facility|official-bank-rate|cash-rate"),
    ("inflation", r"inflation-rate|cpi|pce-price|harmonised"),
    ("emploi", r"payroll|unemployment-rate|employment-change|average-hourly|participation-rate|jolts"),
    ("pib", r"gdp-(growth|mom|yoy|3-month)"),
    ("activite", r"pmi|tankan"),
    ("conso", r"retail-sales|household-spending"),
]
LEAD = {"inflation": ["inflation-rate-yoy", "core-inflation-rate-yoy", "inflation-rate-mom", "core-inflation-rate-mom"],
        "emploi": ["non-farm-payrolls", "employment-change", "unemployment-rate", "average-hourly-earnings-mom"],
        "banque": [], "pib": ["gdp-growth-rate-qoq", "gdp-mom", "gdp-growth-rate-yoy"],
        "activite": ["ism-services-pmi", "ism-manufacturing-pmi"], "conso": ["retail-sales-mom"]}
LABEL = {**S.LABEL, "inflation-rate-mom": "Inflation (m/m)", "core-inflation-rate-mom": "Inflation sous-jacente (m/m)",
         "average-hourly-earnings-mom": "Salaire horaire (m/m)", "average-hourly-earnings-yoy": "Salaire horaire (a/a)",
         "gdp-growth-rate-yoy": "PIB (a/a)", "participation-rate": "Taux d'activité",
         "inflation-rate-qoq": "Inflation (t/t)", "core-pce-price-index-mom": "PCE sous-jacent (m/m)",
         "core-pce-price-index-yoy": "PCE sous-jacent (a/a)", "pce-price-index-yoy": "PCE (a/a)"}
RANK = {"High": 3, "Medium": 2, "Low": 1, "": 1}
OTHER = {"fomc-minutes": "Minutes de la Fed", "initial-jobless-claims": "Inscriptions au chômage aux États-Unis"}


def family(slug):
    return next((f for f, p in FAMILY if re.search(p, slug)), None)


def title(fam, ccy, place, name):
    gen, loc = PLACE.get(place, (ccy, "", ""))[1:]
    return {"banque": f"Décision {BANK[ccy]}", "inflation": f"Inflation {gen}", "emploi": f"Emploi {loc}",
            "pib": f"PIB {gen}", "activite": f"Activité des entreprises {loc}", "conso": f"Consommation {loc}"}.get(fam, name)


def split_unit(s):
    """'3.7%' -> (3.7, '%') ; '-6K' -> (-6.0, 'K') ; sinon (None, '')"""
    m = re.match(r"^\s*([-−]?[\d,]*\.?\d+)\s*(%|[KMBT])?", str(s or ""))
    if not m:
        return None, ""
    return float(m.group(1).replace(",", "").replace("−", "-")), m.group(2) or ""


def page_offset(ind):
    """Décalage horaire des pages d'indicateurs, déduit du NFP et du CPI US (toujours publiés à 8 h 30 à New York)."""
    for s in ind:
        if s["ccy"] == "USD" and s["id"] in ("non-farm-payrolls", "inflation-rate-yoy", "unemployment-rate"):
            for d, h, *_ in s.get("rel", []):
                y, m, dd = map(int, d.split("-"))
                if m in (3, 11) or not h:  # changement d'heure : ambigu
                    continue
                utc = 12.5 if 4 <= m <= 10 else 13.5
                shown = int(h[:2]) + int(h[3:]) / 60
                return round(((shown - utc + 12) % 24 - 12) * 2) / 2
    return None


def _fig(slug, name, prev, cons, act, ref):
    unit = next((u for v, u in (split_unit(x) for x in (act, cons, prev)) if v is not None and u), "")
    gap, hist = None, []
    if ref:
        k = {"K": 1e3, "M": 1e6, "B": 1e9}.get(unit, 1)
        hist = [[r[0], *(None if x is None else x / k for x in r[1:4])] for r in ref["rows"][:10]]
        d = [abs(r[3] - r[2]) for r in hist if r[2] is not None and r[3] is not None]
        if len(d) >= 4:
            g = sum(d) / len(d)
            gap = round(g) if g >= 10 else max(round(g, 1), 0.1)
    v = [split_unit(x)[0] for x in (prev, cons, act)]
    return {"slug": slug, "label": LABEL.get(slug, name), "unit": unit, "prev": v[0], "cons": v[1], "act": v[2],
            "gap": gap, "sign": -1 if "unemployment" in slug or "jobless" in slug else 1, "hist": hist}


# --- Forex Factory : intitulés -> mêmes clés que Myfxbook, pour réunir les deux calendriers ---
_FFP = {"german": "germany", "french": "france", "italian": "italy", "spanish": "spain"}
_RATE = re.compile(r"^(federal funds rate|main refinancing rate|official bank rate|boj policy rate|snb policy rate|overnight rate|cash rate|official cash rate)$")
_BANK = re.compile(r"press conference|rate statement|monetary policy (statement|summary|report|assessment)|fomc (statement|economic projections)|mpc official bank rate votes|boj outlook report")
_WORDS = [(r"\b(prelim|flash|final|advance|revised|second estimate|estimate|s a|sa)\b", " "), (r"\bcpi\b", "inflation rate"), (r"\bgdp q/q", "gdp growth rate q/q"), (r"\bgdp y/y", "gdp growth rate y/y"),
          (r"\bm/m\b", "mom"), (r"\bq/q\b", "qoq"), (r"\by/y\b", "yoy"), (r"^non-farm employment change", "non farm payrolls"),
          (r"^unemployment claims", "initial jobless claims"), (r"^fomc meeting minutes", "fomc minutes")]


def ff_key(ccy, name, rates):
    n = name.lower()
    first = n.split(" ")[0]
    place = _FFP.get(first, HOME.get(ccy, "")) if ccy == "EUR" else HOME.get(ccy, "")
    if place != HOME.get(ccy):
        n = n[len(first) + 1:]
    if _RATE.match(n):
        return place, (rates.get(ccy) or {}).get("slug") or "interest-rate-decision"
    for p, r in _WORDS:
        n = re.sub(p, r, n)
    return place, re.sub(r"[^a-z0-9]+", "-", n).strip("-")


def _time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _key(e, rates):
    path = e.get("path") or ""
    if path.count("/") == 1:
        return tuple(path.split("/"))
    return ff_key(e["ccy"], re.sub(r"\s*\([^)]*\)$", "", e["event"]), rates)


def _same(f, fk, m, mk):
    """Force du lien entre une ligne Forex Factory et une ligne Myfxbook (0 = publications différentes)."""
    if f["ccy"] != m["ccy"] or abs((_time(f["t"]) - _time(m["t"])).total_seconds()) > 900 or fk[0] != mk[0]:
        return 0
    if fk[1] == mk[1]:
        return 10
    a, b = (set(k[1].split("-")) for k in (fk, mk))
    per = {"mom", "yoy", "qoq"}
    if (a & per) and (b & per) and (a & per) != (b & per) or ("core" in a) != ("core" in b):
        return 0
    a, b = a - per, b - per
    j = len(a & b) / max(1, len(a | b))
    num = sum(split_unit(f[k])[0] is not None and split_unit(f[k]) == split_unit(m[k]) for k in ("prev", "cons"))
    return j * 4 + num if j >= 0.5 or (num == 2 and j > 0) else 0


def merge(data):
    """Un seul calendrier : Forex Factory pour la semaine qu'il publie (avec les chiffres réels de Myfxbook), Myfxbook pour le reste."""
    rates = data.get("rates") or {}
    mfx = [{**e, "key": _key(e, rates), "src": "mfx"} for e in (data.get("calendar") or {}).get("events", [])]
    ff = [{**e, "key": _key(e, rates), "src": "ff"} for e in (data.get("ff") or {}).get("events", [])]
    if not ff:
        return mfx, None
    t0 = _time(min(e["t"] for e in ff))
    t0 = t0.replace(hour=0, minute=0, second=0) - timedelta(days=(t0.weekday() + 1) % 7)
    span = (t0 + timedelta(hours=5), t0 + timedelta(days=7, hours=5))  # semaine de New York
    pairs = sorted(((s, i, j) for i, f in enumerate(ff) if f["ccy"] in HOME and f["impact"] != "Holiday" for j, m in enumerate(mfx)
                    if (s := _same(f, f["key"], m, m["key"]))), reverse=True)
    fi, mj = set(), set()
    for _, i, j in pairs:
        if i in fi or j in mj:
            continue
        fi.add(i)
        mj.add(j)
        f, m = ff[i], mfx[j]
        f.update(key=m["key"], act=m["act"], prev=f["prev"] or m["prev"], cons=f["cons"] or m["cons"], maj=m["impact"] == "High")
    rest = [m for j, m in enumerate(mfx) if j not in mj and (m["impact"] == "High" or not span[0] <= _time(m["t"]) < span[1])]
    return sorted(ff + rest, key=lambda e: e["t"]), [x.strftime("%Y-%m-%dT%H:%M:%SZ") for x in span]


def announcements(data, now=None):
    return build(data, now)[0]


def build(data, now=None):
    """(annonces, calendrier). Une annonce = une fiche par thème, pays et jour ; imp : High, Medium ou Low."""
    now = now or datetime.now(timezone.utc)
    ind = (data.get("surprises") or {}).get("ind", [])
    ref = {(HOME[s["ccy"]], s["id"]): s for s in ind}
    raw = {}  # (pays, slug, jour) -> publication
    fixed = set()  # jours couverts par Forex Factory : son niveau d'impact fait foi

    def add(place, slug, t, exact, ccy, name, prev, cons, act, impact):
        key = (place, slug, t.strftime("%Y-%m-%d"))
        cur = raw.setdefault(key, {"t": t, "exact": exact, "ccy": ccy, "name": name, "prev": "", "cons": "", "act": "", "impact": impact})
        if exact and not cur["exact"]:
            cur["t"], cur["exact"] = t, True
        for k, v in (("prev", prev), ("cons", cons), ("act", act)):
            if split_unit(v)[0] is not None:
                cur[k] = v
        if key not in fixed and RANK[impact] > RANK[cur["impact"]]:
            cur["impact"] = impact
        return key

    cal, span = merge(data)
    for e in cal:
        if e["ccy"] not in HOME or e["impact"] == "Holiday":
            continue
        place, slug = e["key"]
        name = re.sub(r"\s*\([^)]*\)$", "", e["event"])
        big = e.get("maj") or (place, slug) in ref
        imp = e["impact"] or "Low"
        if big:
            imp = "High" if e["src"] == "mfx" else "Medium" if imp == "Low" else imp
        e["raw"] = add(place, slug, _time(e["t"]), True, e["ccy"], name, e["prev"], e["cons"], e["act"], imp)
        if e["src"] == "ff":
            fixed.add(e["raw"])
    off = page_offset(ind)
    for s in ind:
        rel = s.get("rel", [])
        for i, (d, h, prev, cons, act) in enumerate(rel[:3]):
            ok = off is not None and bool(h)
            t = datetime.fromisoformat(f"{d}T{h if ok else '12:00'}:00+00:00") - timedelta(hours=off if ok else 0)
            if split_unit(prev)[0] is None and i + 1 < len(rel):
                prev = rel[i + 1][4]  # la prochaine publication a pour précédent le dernier chiffre réel
            add(HOME[s["ccy"]], s["id"], t, ok, s["ccy"], s["label"], prev, cons, act, "High")
    for c, r in (data.get("rates") or {}).items():
        slug = r.get("slug") or "interest-rate-decision"
        if r.get("next_t"):
            t = datetime.fromisoformat(r["next_t"] + "+00:00")
            add(HOME[c], slug, t, t.hour + t.minute > 0, c, "Taux directeur", f"{r['rate']}%", "", "", "High")
        if r.get("last"):
            add(HOME[c], slug, datetime.fromisoformat(r["last"] + "T12:00:00+00:00"), False, c, "Taux directeur",
                f"{r['prev']}%" if r["prev"] is not None else "", "", f"{r['rate']}%", "High")

    groups, gid = {}, {}
    for (place, slug, d), x in raw.items():
        if x["t"] < now - timedelta(days=21):
            continue
        fam = "banque" if place == HOME[x["ccy"]] and _BANK.search(x["name"].lower()) else family(slug)
        gid[(place, slug, d)] = f"{x['ccy']}|{place}|{fam or slug}|{d}"
        groups.setdefault((x["ccy"], place, fam or slug, d), []).append((slug, x))
    out = []
    for (ccy, place, fam, d), items in groups.items():
        order = LEAD.get(fam, [])
        top = max(RANK[y["impact"]] for _, y in items)
        if top > 1:  # les publications mineures ne chargent pas la fiche d'une grosse annonce
            items = [i for i in items if RANK[i[1]["impact"]] > 1]
        items.sort(key=lambda i: (order.index(i[0]) if i[0] in order else 99, not family(i[0]), -RANK[i[1]["impact"]], i[0]))
        slug, x = items[0]
        best = next((i[1] for i in items if i[1]["exact"]), x)
        f = family(slug) or (fam if fam == "banque" else None)
        figs = [_fig(s, "Taux directeur" if f == "banque" else y["name"], y["prev"], y["cons"], y["act"], ref.get((place, s)))
                for s, y in items[:5]]
        if f == "banque":
            figs = figs[:1]
            figs[0].update(label="Taux directeur", gap=0.25)
        out.append({"id": f"{ccy}|{place}|{fam}|{d}", "ccy": ccy, "fam": f or "autre", "imp": {3: "High", 2: "Medium"}.get(top, "Low"),
                    "title": OTHER.get(slug) or title(f, ccy, place, x["name"]),
                    "t": best["t"].strftime("%Y-%m-%dT%H:%M:%SZ"), "exact": best["exact"],
                    "figs": [g for g in figs if f or any(g[k] is not None for k in ("prev", "cons", "act"))]})
    out.sort(key=lambda e: e["t"])
    rows = [{k: e[k] for k in ("t", "ccy", "event", "impact", "prev", "cons", "act", "src")} | {"id": gid.get(e.get("raw"))} for e in cal]
    return out, {"events": rows, "ff": span}


class Notes:
    """Fiches de l'utilisateur, dans la même base que le cache. Une sauvegarde par jour, 14 gardées."""

    def __init__(self, store):
        self.s = store
        with store.lock:
            store.db.execute("create table if not exists note(kind text, id text, t real, v text, primary key(kind, id))")
            store.db.commit()

    def all(self):
        with self.s.lock:
            out = {k: {} for k in KINDS}
            for k, i, v in self.s.db.execute("select kind,id,v from note"):
                if k in out:
                    out[k][i] = json.loads(v)
            return out

    @staticmethod
    def check(kind, nid, v):
        if kind not in KINDS or not isinstance(nid, str) or not 0 < len(nid) <= 160 or not isinstance(v, dict):
            raise ValueError("fiche invalide")

    def put(self, kind, nid, v):
        self.check(kind, nid, v)
        with self.s.lock:
            self.s.db.execute("insert or replace into note values(?,?,?,?)", (kind, nid, time.time(), json.dumps(v)))
            self.s.db.commit()

    def delete(self, kind, nid):
        with self.s.lock:
            self.s.db.execute("delete from note where kind=? and id=?", (kind, nid))
            self.s.db.commit()

    def load(self, dump):
        """Restauration : ajoute ou remplace, sans rien supprimer."""
        rows = [(k, i, v) for k in KINDS for i, v in (dump.get(k) or {}).items()]
        for r in rows:
            self.check(*r)
        with self.s.lock:
            self.s.db.executemany("insert or replace into note values(?,?,?,?)",
                                  [(k, i, time.time(), json.dumps(v)) for k, i, v in rows])
            self.s.db.commit()
        return len(rows)

    def backup(self, folder):
        import os
        d = self.all()
        if not any(d.values()):
            return
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"carnet-{date.today().isoformat()}.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        for old in sorted(x for x in os.listdir(folder) if x.startswith("carnet-"))[:-14]:
            os.remove(os.path.join(folder, old))
