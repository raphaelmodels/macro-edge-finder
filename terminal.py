"""Calculs du terminal : force des devises, tendance, micro (volatilité, corrélations), saisons, COT, divergences, pricing Fed.

Fonctions pures : données en cache -> tableaux prêts à afficher. Une source absente donne une rubrique à None.
"""
import calendar
import math
import traceback
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from statistics import mean, pstdev

import sources
from feeds import MAJ, UNIV
from model import CCY, PAIRS, cot_stats

HZ = {"24H": 1, "3J": 3, "1S": 7, "1M": 30, "3M": 91, "1A": 365}


def r4(x, d=4):
    return None if x is None or not math.isfinite(x) else round(x, d)


def corr(a, b):
    n = len(a)
    if n < 20:
        return None
    ma, mb = mean(a), mean(b)
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else None


# ------------------------------------------------------------------ FX : force de chaque devise face aux sept autres
def strength(q):
    """{devise: [[t, prix]]} (cotation Yahoo) -> (temps, {devise: log-indice contre la moyenne des 7 autres})."""
    ts = sorted({t for c in MAJ for t, _ in q[c]})
    start = max(q[c][0][0] for c in MAJ)
    ts = [t for t in ts if t >= start]
    v = {"USD": [0.0] * len(ts)}
    for c, (_, s) in MAJ.items():
        k = [t for t, _ in q[c]]
        v[c] = [s * math.log(q[c][bisect_right(k, t) - 1][1]) for t in ts]
    m = [sum(v[c][i] for c in CCY) / 8 for i in range(len(ts))]
    return ts, {c: [(v[c][i] - m[i]) * 8 / 7 for i in range(len(ts))] for c in CCY}


def window(ts, s, start, n=170):
    """Variation en % depuis `start`, réduite à n points environ."""
    i = max(0, bisect_right(ts, start) - 1)
    idx = list(range(i, len(ts)))
    step = max(1, len(idx) // n)
    keep = sorted(set(idx[::step] + [len(ts) - 1])) if idx else []
    return {"t": [ts[j] for j in keep], "v": {c: [round((s[c][j] - s[c][i]) * 100, 3) for j in keep] for c in s}}


def fx(data):
    U = (data.get("univ") or {}).get("q")
    if not U or any(c not in U for c in MAJ):
        return None
    dts, d = strength({c: U[c]["h"] for c in MAJ})
    out = {"win": {}, "src": {}}
    last = date.fromisoformat(dts[-1])
    ch = {c: {} for c in CCY}

    def since(ts, s, start):
        i = max(0, bisect_right(ts, start) - 1)
        return {c: s[c][-1] - s[c][i] for c in CCY}
    for h in ("3M", "1A"):
        for c, x in since(dts, d, (last - timedelta(days=HZ[h])).isoformat()).items():
            ch[c][h] = x
    out["win"]["ANNÉE"] = window(dts, d, (last - timedelta(days=365)).isoformat())
    if data.get("hourly"):
        ts, s = strength(data["hourly"]["q"])
        for h, name in (("1S", "SEMAINE"), ("1M", "MOIS")):
            a = ts[-1] - HZ[h] * 86400
            out["win"][name] = window(ts, s, a)
            for c, x in since(ts, s, a).items():
                ch[c][h] = x
        if len(ts) > 73:  # 72 heures de cotation, week-end non compté
            for c in CCY:
                ch[c]["3J"] = s[c][-1] - s[c][-73]
    if data.get("intra"):
        ts, s = strength(data["intra"]["q"])
        a = ts[-1] - 86400
        # dimanche soir ou lundi matin : on remonte au vendredi
        if bisect_right(ts, a) and ts[-1] - ts[bisect_right(ts, a) - 1] > 1.5 * 86400:
            a = ts[bisect_right(ts, a) - 1] - 86400
        out["win"]["JOUR"] = window(ts, s, a)
        for c, x in since(ts, s, a).items():
            ch[c]["24H"] = x
        out["t"] = ts[-1]
    step = {c: [b - a for a, b in zip(d[c][-61:], d[c][-60:])] for c in CCY}
    rows, marks = [], []
    for c in CCY:
        sd = pstdev(step[c]) or 1e-9
        yr, mo = d[c][-252:], d[c][-22:]
        x = ch[c].get("24H")
        mark = "Haut 1A" if yr[-1] >= max(yr) else "Bas 1A" if yr[-1] <= min(yr) else "Haut 1M" if mo[-1] >= max(mo) else "Bas 1M" if mo[-1] <= min(mo) else ""
        # tendance : dans les trois premières (ou dernières) sur 24 h, une semaine et un mois à la fois
        rk = [sorted(CCY, key=lambda o: -(ch[o].get(h) or 0)).index(c) for h in ("24H", "1S", "1M")]
        side = 0 if any(h not in ch[c] for h in ("24H", "1S", "1M")) else 1 if max(rk) <= 2 else -1 if min(rk) >= 5 else 0
        rows.append({"c": c, "ch": {h: r4(v * 100, 3) for h, v in ch[c].items()}, "sig": r4(abs(x) / sd, 2) if x is not None else None,
                     "mark": mark, "side": side})
        # journées inhabituelles des 30 derniers jours : 2 écarts types et plus
        for i in range(max(61, len(dts) - 23), len(dts) - 1):
            z = (d[c][i] - d[c][i - 1]) / sd
            if abs(z) >= 2:
                t = datetime.fromisoformat(dts[i] + "T21:00:00+00:00").timestamp()
                marks.append({"c": c, "t": t, "z": r4(z, 1)})
    rows.sort(key=lambda r: -(r["ch"].get("24H") or 0))
    out["marks"] = sorted(marks, key=lambda m: -abs(m["z"]))[:14]
    out["rows"] = rows
    # écart type quotidien de chaque croisement, pour repérer les mouvements inhabituels
    out["sd"] = {p: round(pstdev([a - b for a, b in zip(step[p[:3]], step[p[3:]])]) * 7 / 8 * 100, 4) for p in PAIRS}
    return out


# ------------------------------------------------------------------ séries quotidiennes de tous les actifs
def series(data):
    """{clé: (dates, prix)} : univers et 28 paires reconstruites depuis les 7 majeures."""
    U = (data.get("univ") or {}).get("q") or {}
    out = {k: ([d for d, _ in U[k]["h"]], [p for _, p in U[k]["h"]]) for k in UNIV if k in U}
    if all(c in U for c in MAJ):
        ds = sorted(set.intersection(*(set(d for d, _ in U[c]["h"]) for c in MAJ)))
        v = {c: {d: (p if s > 0 else 1 / p) for d, p in U[c]["h"]} for c, (_, s) in MAJ.items()}
        v["USD"] = {d: 1.0 for d in ds}
        for p in PAIRS:
            out[p] = (ds, [v[p[:3]][d] / v[p[3:]][d] for d in ds])
    return out


def control(data):
    """Contrôle indépendant des prix : devises face à la BCE, grands marchés face aux séries de la Fed de Saint-Louis, même jour."""
    e, U = data.get("ecb"), (data.get("univ") or {}).get("q") or {}
    out = {"rows": [], "bad": []}

    def add(k, d, ours, ref, gap, tol, src):
        out["rows"].append({"k": k, "d": d, "a": r4(ours, 4), "b": r4(ref, 4), "gap": r4(gap, 2), "tol": tol, "src": src})
        if abs(gap) > tol:
            out["bad"].append(k)
    if e and all(c in U for c in MAJ):
        v = {"USD": 1.0}
        for c, (_, s) in MAJ.items():
            p = dict(U[c]["h"]).get(e["d"])
            if p:
                v[c] = p if s > 0 else 1 / p
        if "EUR" in v:
            for c, x in e["q"].items():
                if c in v:
                    add("EUR" + c, e["d"], v["EUR"] / v[c], x, (v["EUR"] / v[c] / x - 1) * 100, 1.5, "BCE")
    for k, obs in ((data.get("ctl") or {}).get("q") or {}).items():
        h = dict(U[k]["h"]) if k in U else {}
        for d, x in reversed(obs):
            if d in h and x:
                add(k, d, h[d], x, (h[d] - x) * 100 if is_rate(k) else (h[d] / x - 1) * 100, sources.FRED_CTL[k][1], "FRED")
                break
    return out if out["rows"] else None


def is_rate(k):
    return k in UNIV and UNIV[k][2] == "Taux"


def rets(k, p):
    return [b - a if is_rate(k) else math.log(b / a) for a, b in zip(p, p[1:])]


def perf(k, ds, p):
    """Variations en % (ou en points de base pour un taux)."""
    last = date.fromisoformat(ds[-1])
    out = {}
    for h, n in HZ.items():
        i = len(p) - 2 if h == "24H" else len(p) - 4 if h == "3J" else bisect_right(ds, (last - timedelta(days=n)).isoformat()) - 1
        if i >= 0:
            out[h] = r4((p[-1] - p[i]) * 100, 1) if is_rate(k) else r4((p[-1] / p[i] - 1) * 100, 3)
    i = bisect_right(ds, f"{last.year - 1}-12-31") - 1
    if i >= 0:
        out["AN"] = r4((p[-1] - p[i]) * 100, 1) if is_rate(k) else r4((p[-1] / p[i] - 1) * 100, 3)
    return out


def price_score(k, p):
    """Tendance du prix, −100 à +100 : distance aux moyennes 20, 50 et 200 séances, en écarts types."""
    if len(p) < 210:
        return None, None
    x = p if is_rate(k) else [math.log(v) for v in p]
    sd = pstdev([b - a for a, b in zip(x[-61:], x[-60:])]) or 1e-9
    z = mean((x[-1] - mean(x[-n:])) / (sd * math.sqrt(n / 3)) for n in (20, 50, 200))
    return 100 * math.tanh(z / 1.5), 100 * math.tanh((x[-1] - x[-21]) / (sd * math.sqrt(20)) / 1.5)


W_TREND = {"prix": 40, "elan": 20, "macro": 20, "cot": 10, "saison": 10}


def cot_key(k):
    return UNIV[k][4] if k in UNIV else None


def trend(data, S, board, cots, seas):
    bp = {p["pair"]: p for p in (board or {}).get("pairs", []) + (board or {}).get("indices", [])}
    out = []
    for k, (ds, p) in S.items():
        a, e = price_score(k, p)
        if a is None:
            continue
        past, _ = price_score(k, p[:-20])
        f = {"prix": a, "elan": e}
        m = bp.get(k) or bp.get({"SPX": "S&P 500", "DJI": "Dow Jones"}.get(k))
        if m:
            f["macro"] = m["score"] * 10
        ck = cot_key(k)
        if ck in cots:
            f["cot"] = (cots[ck]["pct"] - 50) * 2
        elif k in PAIRS and k[:3] in cots and k[3:] in cots:
            f["cot"] = cots[k[:3]]["pct"] - cots[k[3:]]["pct"]
        if k in seas and seas[k].get("z") is not None:
            f["saison"] = 100 * math.tanh(seas[k]["z"] / 2)
        tot = sum(W_TREND[x] for x in f)
        sc = sum(W_TREND[x] * v for x, v in f.items()) / tot
        st = "–"
        if past is not None:
            up = a >= past
            st = ("Se renforce" if up else "S'essouffle") if a >= 0 else ("Se redresse" if up else "Se creuse")
        out.append({"k": k, "score": round(sc), "f": {x: round(v) for x, v in f.items()}, "d": round(a - past) if past is not None else None,
                    "state": st})
    return sorted(out, key=lambda r: -r["score"])


# ------------------------------------------------------------------ micro : régimes de volatilité, corrélations, décalages
VH = (5, 20, 60, 120)


def rolling_vol(r, n):
    s, s2, out = 0.0, 0.0, []
    for i, x in enumerate(r):
        s, s2 = s + x, s2 + x * x
        if i >= n:
            s, s2 = s - r[i - n], s2 - r[i - n] ** 2
        if i >= n - 1:
            out.append(math.sqrt(max(0.0, s2 / n - (s / n) ** 2)))
    return out


def common(S, keys, n=250):
    ds = sorted(set.intersection(*(set(S[k][0]) for k in keys)))[-n - 1:]
    out = {}
    for k in keys:
        ix = dict(zip(*S[k]))
        out[k] = rets(k, [ix[d] for d in ds])
    return ds, out


REF = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCHF", "USDCAD", "EURJPY", "DXY", "SPX", "NDX", "DAX", "NKY", "VIX", "US10Y",
       "XAU", "XAG", "HG", "WTI", "NG", "BTC"]


def micro(S):
    ref = [k for k in REF if k in S]
    if len(ref) < 5:
        return None
    ds, R = common(S, ref)
    if len(ds) < 100:
        return None
    n = min(60, len(ds) - 1)
    rows = []
    for k, (_, p) in S.items():
        r = rets(k, p)
        reg = {}
        for h in VH:
            v = rolling_vol(r, h)
            if len(v) < 100:
                continue
            pct = sum(x <= v[-1] for x in v) / len(v) * 100
            reg[str(h)] = [r4(v[-1] * math.sqrt(252) * 100, 1), round(pct)]
        if len(reg) < 2:
            continue
        v5, v60 = reg.get("5", [None])[0], reg.get("60", [None])[0]
        row = {"k": k, "reg": reg, "ratio": r4(v5 / v60, 2) if v5 and v60 else None}
        if k in R:
            co = sorted(((o, corr(R[k][-n:], R[o][-n:])) for o in ref if o != k), key=lambda x: -abs(x[1] or 0))[:4]
            row["with"] = [[o, r4(c, 2)] for o, c in co if c is not None]
            lead, h = [], len(R[k]) // 2
            for o in ref:
                if o == k:
                    continue
                x, y = R[o][:-1], R[k][1:]
                c = corr(x, y)
                a, b = corr(x[:h], y[:h]), corr(x[h:], y[h:])
                # seuil élevé et même signe sur les deux moitiés : sinon c'est surtout du bruit
                if None not in (c, a, b) and abs(c) >= 0.2 and a * b > 0 and min(abs(a), abs(b)) >= 0.12:
                    lead.append([o, r4(c, 2)])
            row["lead"] = sorted(lead, key=lambda x: -abs(x[1]))[:3]
        rows.append(row)
    m = {a: {b: r4(corr(R[a][-n:], R[b][-n:]), 2) for b in ref} for a in ref}
    return {"rows": rows, "ref": ref, "m": m, "n": n}


# ------------------------------------------------------------------ saisons
def at(ds, lp, d):
    i = bisect_right(ds, d.isoformat()) - 1
    return lp[i] if i >= 0 and (d - date.fromisoformat(ds[i])).days <= 14 else None


def _on(y, base):
    try:
        return base.replace(year=y)
    except ValueError:
        return date(y, 2, 28)


def seasons(L, today):
    """Sur les années passées : mois par mois, prochaines fenêtres, chemin moyen de l'année."""
    out = {}
    for k, h in L.items():
        h = [x for x in h if x[1] and x[1] > 0]
        if len(h) < 60:
            continue
        ds, lp = [d for d, _ in h], [math.log(p) for _, p in h]
        years = [y for y in range(int(ds[0][:4]) + 1, today.year) if at(ds, lp, date(y, 1, 1)) is not None]
        if len(years) < 5:
            continue

        def ret(y, a, n):
            s = _on(y, a)
            u, v = at(ds, lp, s), at(ds, lp, s + timedelta(days=n))
            return v - u if u is not None and v is not None and (s + timedelta(days=n)).isoformat() <= ds[-1] else None

        def stats(v):
            v = [x for x in v if x is not None]
            return None if len(v) < 5 else [r4((math.exp(mean(v)) - 1) * 100, 2), round(sum(x > 0 for x in v) / len(v) * 100), len(v)]
        months = [stats([ret(y, date(today.year, m, 1), calendar.monthrange(y, m)[1]) for y in years]) for m in range(1, 13)]
        # prochaines fenêtres : début dans les 5 semaines, durée 2 à 8 semaines
        win = []
        for off in range(0, 36, 7):
            a = today + timedelta(days=off)
            for n in (14, 21, 28, 42, 56):
                v = [x for y in years if (x := ret(y, a, n)) is not None]
                if len(v) < 8:
                    continue
                up = sum(x > 0 for x in v)
                hit = max(up, len(v) - up) / len(v)
                sd = pstdev(v) or 1e-9
                win.append({"a": a.isoformat(), "b": (a + timedelta(days=n)).isoformat(), "m": r4((math.exp(mean(v)) - 1) * 100, 2),
                            "hit": round(hit * 100), "won": max(up, len(v) - up), "n": len(v), "t": mean(v) / sd * math.sqrt(len(v)),
                            "worst": r4((min(v) if mean(v) > 0 else max(v)) * 100, 1)})
        best = max((w for w in win if w["hit"] >= 70 and abs(w["t"]) >= 1.5), key=lambda w: abs(w["t"]), default=None)
        v = [x for y in years if (x := ret(y, today, 28)) is not None]
        z = mean(v) / ((pstdev(v) or 1e-9) / math.sqrt(len(v)) + 0.003) if len(v) >= 5 else None
        path, now = [], []
        for w in range(53):
            v = [ret(y, date(today.year, 1, 1), 7 * w) for y in years]
            v = [x for x in v if x is not None]
            path.append(r4(mean(v) * 100, 2) if v else None)
            d = date(today.year, 1, 1) + timedelta(days=7 * w)
            b, c = at(ds, lp, date(today.year, 1, 1)), at(ds, lp, d)
            now.append(r4((c - b) * 100, 2) if d <= today and b is not None and c is not None else None)
        if best:
            best["t"] = r4(best["t"], 1)
        out[k] = {"months": months, "best": best, "z": r4(z, 2), "path": path, "now": now, "years": len(years)}
    return out


def long_series(data):
    L = dict((data.get("long") or {}).get("q") or {})
    if all(c in L for c in MAJ):
        ds = sorted(set.intersection(*(set(d for d, _ in L[c]) for c in MAJ)))
        v = {c: {d: (p if s > 0 else 1 / p) for d, p in L[c]} for c, (_, s) in MAJ.items()}
        v["USD"] = {d: 1.0 for d in ds}
        for p in PAIRS:
            L[p] = [[d, v[p[:3]][d] / v[p[3:]][d]] for d in ds]
    for c in MAJ:
        L.pop(c, None)
    return L


# ------------------------------------------------------------------ COT
COT_NAME = {"USD": ("Dollar", "Devises"), "EUR": ("Euro", "Devises"), "GBP": ("Livre", "Devises"), "JPY": ("Yen", "Devises"),
            "CHF": ("Franc suisse", "Devises"), "CAD": ("Dollar canadien", "Devises"), "AUD": ("Dollar australien", "Devises"),
            "NZD": ("Dollar néo-zélandais", "Devises"), "UST10": ("Obligation US 10 ans", "Taux")}


def cot(data, today):
    out = {}
    names = {**COT_NAME, **{v[4]: (v[1], v[2]) for v in UNIV.values() if v[4] and v[4] not in COT_NAME}}
    for k, rows in (data.get("cot") or {}).items():
        s = cot_stats(rows, today.isoformat())
        if not s or k not in names:
            continue
        w = rows[-1]
        s.update(name=names[k][0], cls=names[k][1], long=w[1], short=w[2], oi=w[3], net=r4(s["net"], 1), d1=r4(s["d1"], 1),
                 d4=r4(s["d4"], 1), pct=round(s["pct"]))
        if len(w) >= 6 and w[4] is not None:
            s["comm"] = r4((w[4] - w[5]) / w[3] * 100, 1)
        if len(rows) > 4:  # qui a bougé en 4 semaines : les acheteurs ou les vendeurs ?
            s["dl"], s["ds"] = round(w[1] - rows[-5][1]), round(w[2] - rows[-5][2])
        s["from"] = rows[-len(s["hist"])][0]
        out[k] = s
    return out


# ------------------------------------------------------------------ pricing de la Fed par les futures Fed funds
# Jours de décision (2e jour). 2027 : calendrier révisé du 12 novembre 2026, sans décision en octobre.
FOMC = ["2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-11-17", "2028-01-26"]


def _next(m):
    y, k = int(m[:4]), int(m[5:])
    return f"{y + k // 12}-{k % 12 + 1:02d}"


def pricing(fut, today):
    """Taux moyen attendu après chaque réunion, et probabilité d'un geste de 25 pb. Méthode mensuelle classique."""
    px = (fut or {}).get("px") or {}
    has = {d[:7] for d in FOMC}
    avg = {m: 100 - p for m, p in px.items()}
    out, r0 = [], None
    for d in FOMC:
        if d < today.isoformat():
            continue
        m, day = d[:7], int(d[8:])
        n = calendar.monthrange(int(m[:4]), int(m[5:]))[1]
        if m not in avg:
            break
        nx = _next(m)
        clean = nx in avg and nx not in has
        if r0 is None:
            if not clean:
                break
            r0 = (avg[m] * n - avg[nx] * (n - day)) / day
        if clean:
            r1 = avg[nx]
        elif n - day >= 8:
            r1 = (avg[m] * n - r0 * day) / (n - day)
        else:
            break
        mv = (r1 - r0) / 0.25
        lo = math.floor(mv + 1e-9)
        fr = mv - lo
        prob = {}
        for step, pr in ((lo, 1 - fr), (lo + 1, fr)):
            if pr > 0.004:
                prob[str(step * 25)] = round(pr * 100, 1)
        out.append({"d": d, "before": r4(r0, 3), "after": r4(r1, 3), "bp": r4((r1 - r0) * 100, 1), "prob": prob})
        r0 = r1
    base = out[0]["before"] if out else None
    for x in out:
        x["cum"] = r4((x["after"] - base) * 100, 1)
    return out or None


def fed_shift(fut, today):
    """Variation sur 5 séances du taux attendu dans six mois environ, en points de base."""
    a, b = (fut or {}).get("px") or {}, (fut or {}).get("px5") or {}
    ks = sorted(k for k in a if k in b and k > today.strftime("%Y-%m"))[:6]
    return r4((b[ks[-1]] - a[ks[-1]]) * 100, 1) if len(ks) >= 3 else None


# ------------------------------------------------------------------ explications : liens mesurés avec les grands moteurs
DRIVERS = ["US10Y", "DXY", "SPX", "NDX", "VIX", "WTI", "HG", "XAU", "ZC", "BTC"]


def links_to_drivers(S, n=60):
    """Corrélation quotidienne sur 60 séances de chaque actif, et de chaque devise, avec les grands moteurs."""
    D = {d: dict(zip(S[d][0][1:], rets(d, S[d][1]))) for d in DRIVERS if d in S}
    R = {k: dict(zip(ds[1:], rets(k, p))) for k, (ds, p) in S.items()}
    if all(p in R for p in PAIRS):
        for c in CCY:  # panier : moyenne des paires de la devise
            ps = [(p, 1 if p[:3] == c else -1) for p in PAIRS if c in (p[:3], p[3:])]
            R[c] = {d: sum(s * R[p][d] for p, s in ps) / 7 for d in R[ps[0][0]]}
    out = {}
    for k, r in R.items():
        o = {}
        for d, x in D.items():
            if d != k:
                ds = sorted(set(r) & set(x))[-n:]
                c = corr([r[i] for i in ds], [x[i] for i in ds])
                if c is not None and abs(c) >= 0.15:
                    o[d] = round(c, 2)
        out[k] = o
    return out


# ------------------------------------------------------------------ divergences
LINKS = [("AUDUSD", "HG", 1, "L'Australie exporte des métaux"), ("USDCAD", "WTI", -1, "Le Canada exporte du pétrole"),
         ("USDJPY", "US10Y", 1, "Le yen suit l'écart de taux avec les États-Unis"), ("XAU", "DXY", -1, "L'or se paie en dollars"),
         ("XAU", "US10Y", -1, "L'or ne rapporte pas d'intérêt"), ("XAG", "XAU", 1, "Deux métaux précieux"), ("HG", "SPX", 1, "Deux paris sur la croissance"),
         ("SPX", "VIX", -1, "La peur monte quand les actions baissent"), ("RUT", "SPX", 1, "Petites et grandes valeurs américaines"),
         ("DAX", "SPX", 1, "Actions allemandes et américaines"), ("NZDUSD", "AUDUSD", 1, "Deux devises liées à l'Asie"),
         ("EURUSD", "GBPUSD", 1, "Deux devises européennes"), ("AUDJPY", "SPX", 1, "La paire de l'appétit pour le risque"),
         ("BRENT", "WTI", 1, "Deux pétroles"), ("BTC", "NDX", 1, "Deux actifs de croissance"), ("USDCHF", "EURUSD", -1, "Le franc suit l'euro")]


def divergences(S, board, cots, tr):
    links = []
    for a, b, sg, why in LINKS:
        if a not in S or b not in S:
            continue
        ds, R = common(S, [a, b], 250)
        x, y = R[b], R[a]
        if len(x) < 150:
            continue
        c = corr(x[-120:], y[-120:])
        vx = pstdev(x)
        beta = (corr(x, y) or 0) * pstdev(y) / vx if vx else 0
        res = [v - beta * u for u, v in zip(x, y)]
        roll = [sum(res[i - 20:i]) for i in range(20, len(res) + 1)]
        z = (roll[-1] - mean(roll)) / (pstdev(roll) or 1e-9)
        ca, cb = 0.0, 0.0
        pa, pb, sa, sb = [], [], pstdev(y) or 1, vx or 1
        for u, v in zip(x[-60:], y[-60:]):
            ca, cb = ca + v / sa, cb + u / sb * sg
            pa.append(round(ca, 2))
            pb.append(round(cb, 2))
        links.append({"a": a, "b": b, "sg": sg, "why": why, "rho": r4(c, 2), "z": r4(z, 1), "ok": c is not None and c * sg >= 0.25,
                      "pa": pa, "pb": pb, "t": ds[-60:]})
    links.sort(key=lambda r: (not r["ok"], -abs(r["z"])))
    model, retail, pos = [], [], []
    T = {t["k"]: t for t in tr}
    for p in (board or {}).get("pairs", []):
        k = p["pair"]
        if k not in S:
            continue
        pf = perf(k, *S[k])
        if abs(p["score"]) >= 2.5 and pf.get("1M") is not None and pf["1M"] * p["score"] < 0:
            model.append({"k": k, "score": p["score"], "ch": pf["1M"]})
        if p.get("retail") and k in T:
            lo = p["retail"]["long"]
            if (lo >= 65 and T[k]["f"]["prix"] < -25) or (lo <= 35 and T[k]["f"]["prix"] > 25):
                retail.append({"k": k, "long": lo, "prix": T[k]["f"]["prix"]})
    for k in S:
        ck = cot_key(k)
        if ck not in cots:
            continue
        pf, c = perf(k, *S[k]), cots[ck]
        if pf.get("1M") is not None and pf["1M"] * c["d4"] < 0 and abs(c["d4"]) >= 3:
            pos.append({"k": k, "ch": pf["1M"], "d4": c["d4"], "pct": c["pct"]})
    model.sort(key=lambda r: -abs(r["score"]))
    pos.sort(key=lambda r: -abs(r["d4"]))
    return {"links": links, "model": model, "retail": retail, "pos": pos}


# ------------------------------------------------------------------ assemblage
def names():
    return {k: {"n": v[1], "cls": v[2], "d": v[3]} for k, v in UNIV.items()}


def part(fn, default):
    """Un calcul annexe qui échoue ne doit pas priver l'app de toutes les pages."""
    try:
        return fn()
    except Exception:
        traceback.print_exc()
        return default


def build(data, board, today=None):
    today = today or datetime.now(timezone.utc).date()
    S = series(data)
    assets = {}
    for k, (ds, p) in S.items():
        r = rets(k, p)
        sd = pstdev(r[-60:]) if len(r) >= 60 else None
        assets[k] = {"last": p[-1], "ch": perf(k, ds, p), "sig": r4(abs(r[-1]) / sd, 1) if sd else None, "sd": r4(sd * 100, 4) if sd else None, "sp": [float(f"{x:.6g}") for x in p[-60:]],
                     "date": ds[-1], "hi": max(p[-252:]), "lo": min(p[-252:])}
    seas = part(lambda: seasons(long_series(data), today), {}) if data.get("long") else {}
    cots = cot(data, today)
    tr = trend(data, S, board, cots, seas) if S else []
    comm = {}
    for k in ("XAU", "XAG", "HG", "PL", "WTI", "BRENT", "NG", "ZC", "ZW", "ZS", "KC", "SB", "CC"):
        if k in S and "DXY" in S:
            _, R = common(S, [k, "DXY"], 60)
            comm[k] = r4(corr(R[k], R["DXY"]), 2)
    ratio = {}
    for n, a, b, mul in (("Or / argent", "XAU", "XAG", 1), ("Cuivre / or", "HG", "XAU", 1000), ("Brent − WTI", "BRENT", "WTI", None), ("Or / WTI", "XAU", "WTI", 1)):
        if a in S and b in S:
            A, B = dict(zip(*S[a])), dict(zip(*S[b]))
            ds = sorted(set(A) & set(B))[-252:]
            v = [A[d] - B[d] if mul is None else A[d] / B[d] * mul for d in ds]
            ratio[n] = {"t": ds[::3] + [ds[-1]], "v": [r4(x, 3) for x in v[::3] + [v[-1]]], "pct": round(sum(x <= v[-1] for x in v) / len(v) * 100)}
    return {"names": names(), "assets": assets, "fx": fx(data), "trend": tr, "micro": part(lambda: micro(S), None) if S else None, "seas": seas, "cot": cots,
            "div": part(lambda: divergences(S, board, cots, tr), None) if S else None, "price": pricing(data.get("fedfut"), today), "comm": comm, "ratio": ratio, "rho": part(lambda: links_to_drivers(S), {}) if S else {}, "dfed": fed_shift(data.get("fedfut"), today),
            "news": (data.get("news") or {}).get("items") or []}
