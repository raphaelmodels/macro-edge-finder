"""Moteur de score. Fonctions pures : données brutes -> piliers -> devises -> paires.

Architecture (blocs stratégique / tactique, z-scores entre devises, accord des blocs) inspirée des principes
publics de fx-macro-edge-finder v2.1 (OptiWealthSolutions). Les formules et les poids ci-dessous sont propres
à cette application : ce sont des choix lisibles et modifiables, pas ceux du modèle d'origine.
"""
import math
from bisect import bisect_right
from datetime import date, datetime, timedelta
from statistics import mean, median, pstdev

from sources import CCY, FX, INDICES

ORDER = ["EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY"]  # convention de cotation
PAIRS = [a + b for i, a in enumerate(ORDER) for b in ORDER[i + 1:]]
TARGET = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 2, "CHF": 1, "CAD": 2, "AUD": 2.5, "NZD": 2}

PILLARS = {
    "monetaire": ("S", "Politique monétaire", 30),
    "inflation": ("S", "Inflation", 15),
    "croissance": ("S", "Croissance et emploi", 15),
    "valeur": ("S", "Valeur", 15),
    "surprises": ("T", "Surprises éco", 25),
    "ecart_taux": ("T", "Écart taux / change", 20),
    "cot": ("T", "Positionnement COT", 20),
    "retail": ("T", "Sentiment retail", 15),
    "risque": ("T", "Régime de risque", 15),
    "saison": ("T", "Saisonnalité", 5),
}
DEFAULT_WEIGHTS = {k: v[2] for k, v in PILLARS.items()}


def clip(x, a, b):
    return max(a, min(b, x))


def xs_z(raw, lim=2.5, min_n=5):
    """z-score entre devises, à une date donnée. Vide si trop peu de devises."""
    v = {c: x for c, x in raw.items() if x is not None and math.isfinite(x)}
    if len(v) < min_n:
        return {}
    m, s = mean(v.values()), pstdev(v.values())
    if s < 1e-12:
        return {c: 0.0 for c in v}
    return {c: clip((x - m) / s, -lim, lim) for c, x in v.items()}


def usd_values(q, key="last"):
    """Valeur en USD d'une unité de chaque devise."""
    out = {"USD": 1.0}
    for c, (_, s) in FX.items():
        p = q[c][key]
        out[c] = p if s > 0 else 1 / p
    return out


def aligned(hist):
    """{devise: [(date, prix)]} -> (dates, {devise: [log valeur USD]}) avec report du dernier prix connu."""
    dates = sorted(set(d for c in FX for d, _ in hist[c]))
    start = max(hist[c][0][0] for c in FX)
    dates = [d for d in dates if d >= start]
    out = {"USD": [0.0] * len(dates)}
    for c, (_, s) in FX.items():
        ds = [d for d, _ in hist[c]]
        out[c] = [s * math.log(hist[c][bisect_right(ds, d) - 1][1]) for d in dates]
    return dates, out


def basket(logv):
    """Indice de chaque devise contre la moyenne des 8 (log)."""
    n = len(logv["USD"])
    m = [sum(logv[c][i] for c in CCY) / len(CCY) for i in range(n)]
    return {c: [logv[c][i] - m[i] for i in range(n)] for c in CCY}


def beta(y, x):
    mx, my = mean(x), mean(y)
    vx = sum((a - mx) ** 2 for a in x)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / vx if vx else 0.0


# ------------------------------------------------------------------ piliers communs (live + validation)
def raw_value(idx, i, win=260):
    """Écart à la moyenne 5 ans, signe inversé : devise bon marché = positif."""
    if i < win:
        return {}
    return {c: -(idx[c][i] - mean(idx[c][i - win:i])) for c in CCY}


def cot_stats(rows, upto):
    """Positionnement net en % de l'open interest, sur 3 ans, avec les rapports datés au plus tard `upto`."""
    k = bisect_right([r[0] for r in rows], upto)
    w = rows[max(0, k - 156):k]
    if len(w) < 52:
        return None
    net = [(r[1] - r[2]) / r[3] * 100 for r in w]
    pct = sum(x <= net[-1] for x in net) / len(net) * 100
    crowd = -(pct - 85) / 15 if pct > 85 else (15 - pct) / 15 if pct < 15 else 0
    return {"date": w[-1][0], "net": net[-1], "d1": net[-1] - net[-2], "d4": net[-1] - net[-5], "pct": pct,
            "crowd": crowd, "contracts": w[-1][1] - w[-1][2], "hist": [round(x, 1) for x in net]}


def raw_cot(series, upto):
    """Flux sur 4 semaines, corrigé d'une pénalité quand le positionnement est extrême sur 3 ans."""
    info = {c: s for c in CCY if c in series and (s := cot_stats(series[c], upto))}
    z = xs_z({c: s["d4"] for c, s in info.items()})
    return {c: clip(v + info[c]["crowd"], -2.5, 2.5) for c, v in z.items()}, info


def yield_at(y10, day, lag=45):
    """Dernier 10 ans mensuel connu à `day`, avec un délai de publication."""
    cut = (day - timedelta(days=lag)).isoformat()
    out = {}
    for c, pts in y10.items():
        k = bisect_right([p[0] for p in pts], cut)
        if k and (day - date.fromisoformat(pts[k - 1][0])).days < 150:
            out[c] = (pts[k - 1][1], pts[k - 4][1] if k >= 4 else None, pts[k - 1][0])
    return out


def raw_gap(yl, idx, i, back):
    """Variation 3 mois du 10 ans moins mouvement 3 mois du change : la devise a-t-elle suivi les taux ?"""
    dy = xs_z({c: v[0] - v[1] for c, v in yl.items() if v[1] is not None})
    if not dy or i < back:
        return {}
    dfx = xs_z({c: idx[c][i] - idx[c][i - back] for c in CCY})
    return {c: dy[c] - dfx[c] for c in dy}


def raw_season(dates, idx, i, month):
    """Rendement moyen du mois calendaire sur les années précédentes, rétréci vers zéro."""
    acc = {c: {} for c in CCY}
    for j in range(1, i + 1):
        y, m = dates[j][:4], int(dates[j][5:7])
        if m == month and y != dates[i][:4]:
            for c in CCY:
                acc[c][y] = acc[c].get(y, 0) + idx[c][j] - idx[c][j - 1]
    n = len(acc["USD"])
    if n < 5:
        return {}, n
    out = {}
    for c in CCY:
        v = list(acc[c].values())
        out[c] = mean(v) / (pstdev(v) / math.sqrt(n) + 0.005)
    return out, n


# ------------------------------------------------------------------ surprises
def surprise_scores(ind, today, half_life=30, horizon=120):
    acc, detail = {}, []
    for s in ind:
        d = [(r[0], r[3] - r[2], r) for r in s["rows"] if r[2] is not None]
        if len(d) < 4:
            continue
        rms = math.sqrt(mean(x * x for _, x, _ in d))
        if rms < 1e-9:
            rms = 1.0
        for day, x, r in d:
            age = (today - date.fromisoformat(day)).days
            if 0 <= age <= horizon:
                z = clip(x / rms, -2.5, 2.5) * s["sign"]
                w = 0.5 ** (age / half_life)
                acc.setdefault(s["ccy"], []).append((z, w))
                detail.append({"ccy": s["ccy"], "label": s["label"], "date": day, "prev": r[1], "cons": r[2],
                               "act": r[3], "z": round(z, 2)})
    # division par (somme des poids + 1) : une devise avec une seule vieille publication reste proche de zéro
    raw = {c: sum(z * w for z, w in v) / (sum(w for _, w in v) + 1) for c, v in acc.items()}
    detail.sort(key=lambda e: e["date"], reverse=True)
    return raw, detail


# ------------------------------------------------------------------ horizons
# À quelle échéance chaque pilier agit : quelques jours à 2 semaines, 2 semaines à 3 mois, 3 mois et plus.
HORIZON = {"CT": ("surprises", "retail", "risque"), "MT": ("ecart_taux", "cot", "saison"),
           "LT": ("monetaire", "inflation", "croissance", "valeur")}
IDX_HORIZON = {"CT": ("i_croiss", "i_infl", "i_vix"), "MT": ("i_2ans", "i_reel", "i_credit", "i_cot", "i_saison"),
               "LT": ("l_infl", "l_crois", "l_fed")}
IDX_LT = {"l_infl": "Inflation américaine", "l_crois": "Croissance américaine", "l_fed": "Fed"}


def horizons(vals, weights, groups, scale):
    """Score de −10 à +10 par échéance, avec les forces en présence classées. None si aucune donnée."""
    out = {}
    for h, ks in groups.items():
        have = [(k, float(weights.get(k, 0)), vals[k]) for k in ks if k in vals and weights.get(k, 0) > 0]
        tot = sum(w for _, w, _ in have)
        if not tot:
            out[h] = None
            continue
        parts = sorted(([k, w * v / tot] for k, w, v in have), key=lambda x: -abs(x[1]))
        out[h] = {"score": round(10 * math.tanh(sum(v for _, v in parts) / scale), 1), "parts": parts}
    return out


def idx_long(data):
    """Lecture longue des indices US : règles simples sur l'inflation, la croissance et la Fed. Hors score."""
    o, r = data.get("oecd") or {}, (data.get("rates") or {}).get("USD")
    v, raw = {}, {}
    c, g = (o.get("cpi") or {}).get("USD"), (o.get("gdp") or {}).get("USD")
    if c:
        v["l_infl"], raw["l_infl"] = clip((2.5 - c["v"]) / 1.5, -2, 2), f"{c['v']:.1f} % pour une cible de 2 %"
    if g:
        v["l_crois"], raw["l_crois"] = clip((g["v"] - 1.5) / 1.5, -2, 2), f"PIB {g['v']:+.1f} % sur un an"
    if r and r["prev"] is not None:
        d = r["rate"] - r["prev"]
        v["l_fed"], raw["l_fed"] = clip(-4 * d, -2, 2), f"{r['rate']:.2f} %, dernier geste {d * 100:+.0f} pb"
    return v, raw


# ------------------------------------------------------------------ indices actions US
# Un indice se compare à son propre passé, pas à d'autres devises : z-scores temporels, piliers et poids à part.
IDX_PILLARS = {
    "i_2ans": ("S", "Taux US 2 ans", 30),
    "i_reel": ("S", "Taux réel 10 ans", 20),
    "i_credit": ("S", "Crédit high yield", 20),
    "i_croiss": ("T", "Surprises de croissance", 20),
    "i_infl": ("T", "Surprises d'inflation", 15),
    "i_cot": ("T", "Positionnement COT", 20),
    "i_vix": ("T", "Volatilité (VIX)", 15),
    "i_saison": ("T", "Saisonnalité", 5),
}


def ts_change(pts, k=63):
    """Variation sur k observations, rapportée à son ampleur habituelle. -> (z, variation)"""
    v = [x for _, x in pts]
    if len(v) < k + 30:
        return None
    sd = pstdev([b - a for a, b in zip(v, v[1:])]) * math.sqrt(k)
    return (clip((v[-1] - v[-1 - k]) / sd, -2.5, 2.5) if sd else 0.0), v[-1] - v[-1 - k]


def idx_season(hist, month):
    """Mois calendaire en cours face à la moyenne de tous les mois, sur les années précédentes."""
    acc = {}
    for (_, p0), (d, p1) in zip(hist, hist[1:]):
        acc[d[:7]] = acc.get(d[:7], 0) + math.log(p1 / p0)
    cur = hist[-1][0][:4]
    allm = [v for k, v in acc.items() if k[:4] != cur]
    m = [v for k, v in acc.items() if k[:4] != cur and int(k[5:]) == month]
    if len(m) < 5:
        return None
    return clip((mean(m) - mean(allm)) / (pstdev(m) / math.sqrt(len(m)) + 0.01), -2.5, 2.5), mean(m), len(m)


def build_indices(data, today):
    q, us = data["prices"]["q"], (data.get("fred") or {}).get("us") or {}
    z, raw = {}, {}
    for k, name in (("i_2ans", "US 2 ans"), ("i_reel", "US 10 ans réel")):
        r = ts_change(us[name]) if name in us else None
        if r:
            z[k], raw[k] = -r[0], f"{us[name][-1][1]:.2f} % ({r[1] * 100:+.0f} pb sur 3 mois)"
    hy = us.get("Spread high yield")
    r = ts_change(hy) if hy else None
    if r:
        v = [x for _, x in hy]
        lvl = clip((v[-1] - mean(v)) / (pstdev(v) or 1), -2.5, 2.5)
        z["i_credit"], raw["i_credit"] = -(lvl + r[0]) / 2, f"{v[-1]:.2f} pt ({r[1] * 100:+.0f} pb sur 3 mois)"
    ind = [s for s in (data.get("surprises") or {}).get("ind", []) if s["ccy"] == "USD"]
    for k, sg, sel in (("i_croiss", 1, [s for s in ind if "inflation" not in s["id"]]),
                       ("i_infl", -1, [s for s in ind if "inflation" in s["id"]])):
        r, _ = surprise_scores(sel, today)
        if "USD" in r:
            z[k], raw[k] = sg * r["USD"], f"indice {r['USD']:+.2f}"
    if "VIX" in q:
        v = [x for _, x in q["VIX"]["hist"]]
        z["i_vix"] = clip(-(q["VIX"]["last"] - mean(v)) / (pstdev(v) or 1), -2.5, 2.5)
        raw["i_vix"] = f"VIX {q['VIX']['last']:.1f} (moyenne 1 an {mean(v):.1f})"
    out = []
    lt, ltraw = idx_long(data)
    for name in INDICES:
        if name not in q:
            continue
        zi, ri = dict(z), dict(raw)
        cot = cot_stats((data.get("cot") or {}).get(name, []), today.isoformat())
        if cot:
            h = cot["hist"]
            sd = pstdev([h[i] - h[i - 4] for i in range(4, len(h))]) or 1
            zi["i_cot"] = clip(cot["d4"] / sd + cot["crowd"], -2.5, 2.5)
            ri["i_cot"] = f"net {cot['net']:+.0f} % OI · {cot['d4']:+.0f} pt sur 4 sem. · pct {cot['pct']:.0f}"
        wk = ((data.get("weekly") or {}).get("q") or {}).get(name)
        r = idx_season(wk, today.month) if wk else None
        if r:
            zi["i_saison"], ri["i_saison"] = r[0], f"{r[1] * 100:+.1f} % en moyenne sur {r[2]} ans"
        if not zi:
            continue
        blk = {}
        for b in "ST":
            ks = [k for k in zi if IDX_PILLARS[k][0] == b]
            blk[b] = sum(IDX_PILLARS[k][2] * zi[k] for k in ks) / sum(IDX_PILLARS[k][2] for k in ks) if ks else None
        tot = sum(IDX_PILLARS[k][2] for k in zi)
        comb = sum(IDX_PILLARS[k][2] * v for k, v in zi.items()) / tot
        # un indice n'a qu'une jambe : l'échelle est resserrée par rapport à l'écart entre deux devises
        score = 10 * math.tanh(comb / 1.2)
        S, T = blk["S"], blk["T"]
        px = q[name]["last"]
        s = [math.log(p) for _, p in q[name]["hist"]]
        rr = [b - a for a, b in zip(s[-21:], s[-20:])]
        var = var5(s, score)
        out.append({"pair": name, "idx": True, "px": px, "chg": q[name]["chg"], "score": round(score, 1), "S": S, "T": T,
                    "agree": S is not None and T is not None and S * T > 0 and min(abs(S), abs(T)) >= 0.15,
                    "label": label(score), "vol": pstdev(rr) * math.sqrt(252) * 100, "carry": None, "retail": None,
                    "cover": tot / sum(p[2] for p in IDX_PILLARS.values()), "trend": 1 if s[-1] > mean(s[-50:]) else -1,
                    "var": var * 100 if var else None, "stop": px * (1 - var if score >= 0 else 1 + var) if var else None,
                    "spark": [p for _, p in q[name]["hist"][-90:]], "sparkDates": [d for d, _ in q[name]["hist"][-90:]],
                    "contrib": {k: v * IDX_PILLARS[k][2] / tot for k, v in zi.items()}, "raw": {**ri, **ltraw}, "cot": cot,
                    "hor": horizons({**zi, **lt}, {**{k: p[2] for k, p in IDX_PILLARS.items()}, **{k: 1 for k in lt}},
                                    IDX_HORIZON, 1.2)})
    return out


def var5(s, score):
    """VaR historique 95 % à 5 jours, du côté perdant de la position : distance de stop indicative."""
    r5 = sorted((s[k] - s[k - 5]) * (1 if score >= 0 else -1) for k in range(5, len(s)))
    return max(1 - math.exp(r5[int(0.05 * len(r5))]), 0.001) if r5 else None


def label(score):
    side = "Long" if score > 0 else "Short"
    return "Neutre" if abs(score) < 2.5 else side if abs(score) < 5 else side + " fort"


# ------------------------------------------------------------------ assemblage
def combine(z, weights):
    """Score par devise. Les piliers absents sont exclus et les poids renormalisés."""
    out = {}
    for c in CCY:
        parts = {}
        for block in "ST":
            num_ = den = tot = 0.0
            for k, (b, _, _) in PILLARS.items():
                w = float(weights.get(k, 0))
                if b != block:
                    continue
                tot += w
                if w > 0 and c in z.get(k, {}):
                    num_ += w * z[k][c]
                    den += w
            parts[block] = (num_ / den if den else None, den, tot)
        s, t = parts["S"], parts["T"]
        den = s[1] + t[1]
        comb = ((s[0] or 0) * s[1] + (t[0] or 0) * t[1]) / den if den else 0.0
        out[c] = {"S": s[0], "T": t[0], "C": comb, "cover": den / (s[2] + t[2]) if s[2] + t[2] else 0}
    return out


def build(data, weights, today=None):
    """data : contenu du cache par source (une source absente = pilier absent)."""
    today = today or date.today()
    z, raw, notes = {}, {}, {}
    prices = data.get("prices")
    if not prices:
        return None
    q = prices["q"]
    dd, dlog = aligned({c: q[c]["hist"] for c in FX})
    didx = basket(dlog)
    n = len(dd) - 1

    rates = data.get("rates") or {}
    if rates:
        # niveau du taux (portage) et direction du dernier mouvement si récent
        lvl = xs_z({c: r["rate"] for c, r in rates.items()})
        mv = {}
        for c, r in rates.items():
            fresh = r["last"] and (today - date.fromisoformat(r["last"])).days <= 120
            mv[c] = (r["rate"] - r["prev"]) if fresh and r["prev"] is not None else 0.0
        dz = xs_z(mv)
        z["monetaire"] = {c: clip(0.6 * lvl[c] + 0.4 * dz.get(c, 0), -2.5, 2.5) for c in lvl}
        raw["monetaire"] = {c: f"{r['rate']:.2f} % ({(r['rate'] - (r['rate'] if r['prev'] is None else r['prev'])) * 100:+.0f} pb)"
                            for c, r in rates.items()}

    oecd = data.get("oecd") or {}
    cpi, une, gdp = (oecd.get(k) or {} for k in ("cpi", "unemp", "gdp"))
    if cpi:
        z["inflation"] = xs_z({c: x["v"] - TARGET[c] for c, x in cpi.items()})
        raw["inflation"] = {c: f"{x['v']:.1f} % ({x['v'] - TARGET[c]:+.1f} vs cible)" for c, x in cpi.items()}
    if gdp or une:
        zg = xs_z({c: x["v"] for c, x in gdp.items()})
        zu = xs_z({c: -(x["v"] - x["first"]) for c, x in une.items()})
        z["croissance"] = {}
        for c in CCY:
            v = [a[c] for a in (zg, zu) if c in a]
            if v:
                z["croissance"][c] = mean(v)
        raw["croissance"] = {c: " · ".join(([f"PIB {gdp[c]['v']:+.1f} %"] if c in gdp else []) +
                                           ([f"chômage {une[c]['v']:.1f} %"] if c in une else [])) for c in z["croissance"]}

    wk = data.get("weekly")
    if wk:
        wd, wlog = aligned(wk["q"])
        widx = basket(wlog)
        i = len(wd) - 1
        v = raw_value(widx, i)
        if v:
            z["valeur"] = xs_z(v)
            raw["valeur"] = {c: f"{-x * 100:+.1f} % vs moyenne 5 ans" for c, x in v.items()}
        s, yrs = raw_season(wd, widx, i, today.month)
        if s:
            z["saison"] = xs_z(s)
            raw["saison"] = {c: f"score {x:+.1f} sur {yrs} ans" for c, x in s.items()}

    fred = data.get("fred") or {}
    if fred.get("y10"):
        yl = yield_at(fred["y10"], today, 0)
        g = raw_gap(yl, didx, n, min(63, n))
        if g:
            z["ecart_taux"] = xs_z(g)
            raw["ecart_taux"] = {c: f"10 ans {yl[c][0] - yl[c][1]:+.2f} pt · change "
                                    f"{(didx[c][n] - didx[c][n - min(63, n)]) * 100:+.1f} % (3 mois)" for c in g}

    cot_info = {}
    if data.get("cot"):
        z["cot"], cot_info = raw_cot(data["cot"], today.isoformat())
        raw["cot"] = {c: f"net {x['net']:+.0f} % OI · {x['d4']:+.0f} pt sur 4 sem. · pct {x['pct']:.0f}"
                      for c, x in cot_info.items()}

    sent = data.get("sentiment") or {}
    if sent:
        acc = {}
        for p, s in sent.items():
            net = (s["long"] - s["short"]) / 100
            w = math.sqrt(s["pos"])
            acc.setdefault(p[:3], []).append((net, w))
            acc.setdefault(p[3:], []).append((-net, w))
        r = {c: sum(a * w for a, w in v) / sum(w for _, w in v) for c, v in acc.items()}
        z["retail"] = xs_z({c: -x for c, x in r.items()})
        raw["retail"] = {c: f"retail net {x * 100:+.0f} %" for c, x in r.items()}

    detail = []
    if data.get("surprises"):
        r, detail = surprise_scores(data["surprises"]["ind"], today)
        z["surprises"] = xs_z(r)
        raw["surprises"] = {c: f"indice {x:+.2f}" for c, x in r.items()}

    regime = None
    if "VIX" in q and "S&P 500" in q:
        vix = [p for _, p in q["VIX"]["hist"]]
        spx = q["S&P 500"]["hist"]
        zv = (q["VIX"]["last"] - mean(vix)) / (pstdev(vix) or 1)
        ds = [d for d, _ in spx]
        sp = [math.log(spx[max(0, bisect_right(ds, d) - 1)][1]) for d in dd]
        ma = mean(sp[-100:])
        trend = clip((sp[-1] - ma) / 0.05, -2, 2)
        off = 0.5 * zv - 0.5 * trend
        parts = [f"VIX {q['VIX']['last']:.1f}", f"S&P {(math.exp(sp[-1] - ma) - 1) * 100:+.1f} % vs moy. 100 j"]
        hy = (fred.get("us") or {}).get("Spread high yield")
        if hy and len(hy) > 60:
            v = [x for _, x in hy]
            off = (2 * off + (v[-1] - mean(v)) / (pstdev(v) or 1)) / 3
            parts.append(f"high yield {v[-1]:.2f} pt")
        off = clip(off, -2, 2)
        # sensibilité hebdomadaire (pas de 5 jours) de chaque devise aux actions
        xs = [sp[k] - sp[k - 5] for k in range(5, len(sp), 5)]
        b = {c: beta([didx[c][k] - didx[c][k - 5] for k in range(5, len(sp), 5)], xs) for c in CCY}
        zb = xs_z(b)
        # intensité : un régime neutre donne un pilier proche de zéro
        z["risque"] = {c: clip(-zb[c] * off, -2.5, 2.5) for c in zb}
        raw["risque"] = {c: f"bêta actions {x:+.2f}" for c, x in b.items()}
        regime = {"score": off, "label": "Risk-off" if off > .5 else "Risk-on" if off < -.5 else "Neutre", "parts": parts}

    z = {k: v for k, v in z.items() if v}
    cur = combine(z, weights)
    val = usd_values(q)

    vols, rows = {}, []
    for p in PAIRS:
        a, b = p[:3], p[3:]
        s = [dlog[a][i] - dlog[b][i] for i in range(len(dd))]
        r = [s[i] - s[i - 1] for i in range(max(1, len(s) - 20), len(s))]
        vols[p] = pstdev(r) * math.sqrt(252) * 100
    mv = median(vols.values()) or 1
    for p in PAIRS:
        a, b = p[:3], p[3:]
        A, B = cur[a], cur[b]
        S = A["S"] - B["S"] if A["S"] is not None and B["S"] is not None else None
        T = A["T"] - B["T"] if A["T"] is not None and B["T"] is not None else None
        edge = A["C"] - B["C"]
        adj = edge * clip(mv / vols[p] if vols[p] else 1, 0.7, 1.4)
        score = 10 * math.tanh(adj / 2)
        agree = S is not None and T is not None and S * T > 0 and min(abs(S), abs(T)) >= 0.25
        s = [dlog[a][i] - dlog[b][i] for i in range(len(dd))]
        px = val[a] / val[b]
        ca = 1 if a == "USD" else (1 + q[a]["chg"] / 100) ** FX[a][1]
        cb = 1 if b == "USD" else (1 + q[b]["chg"] / 100) ** FX[b][1]
        chg = (ca / cb - 1) * 100
        ma50 = mean(s[-50:])
        var = var5(s, score)
        rows.append({
            "pair": p, "px": px, "chg": chg, "score": round(score, 1), "S": S, "T": T, "edge": edge, "agree": agree,
            "label": label(score), "vol": vols[p], "cover": min(A["cover"], B["cover"]),
            "carry": rates[a]["rate"] - rates[b]["rate"] if a in rates and b in rates else None,
            "trend": 1 if s[-1] > ma50 else -1, "var": var * 100 if var else None,
            "stop": px * (1 - var if score >= 0 else 1 + var) if var else None,
            "retail": sent.get(p), "spark": [round(math.exp(x), 5) for x in s[-90:]], "sparkDates": dd[-90:],
            "contrib": {k: (z[k][a] - z[k][b]) for k in z if a in z[k] and b in z[k]},
            "hor": horizons({k: z[k][a] - z[k][b] for k in z if a in z[k] and b in z[k]}, weights, HORIZON, 2),
        })
    rows.sort(key=lambda r: -abs(r["score"]))
    return {"pairs": rows, "indices": build_indices(data, today), "ccy": cur, "z": z, "raw": raw, "cot": cot_info, "surprises": detail[:150], "regime": regime,
            "rates": rates, "macro": {"cpi": cpi, "unemp": une, "gdp": gdp}, "us": {
                k: v[-250:] for k, v in (fred.get("us") or {}).items()},
            "y10": {c: v[-1] for c, v in (fred.get("y10") or {}).items()},
            "mkt": {k: {"last": q[k]["last"], "chg": q[k]["chg"]} for k in ("S&P 500", "Dow Jones", "VIX", "DXY", "OR", "WTI") if k in q}}
