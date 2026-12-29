"""Test historique des piliers reconstituables, sans regarder le futur.

Méthodologie reprise des principes publics de fx-macro-edge-finder v2.1, réécrite ici sur données réelles :
IC de rang non chevauchant, poids Ridge walk-forward avec embargo, placebo par décalage circulaire,
simulation en R avec stop VaR, filtre de confluence et audit anti look-ahead.

Seuls valeur, écart taux/change, COT et saisonnalité ont un historique exploitable. Les autres piliers (surprises,
retail, taux directeurs, inflation, croissance, risque) ne sont PAS testés ici. Rendements spot, portage non inclus.
"""
import math
import random
from datetime import date, timedelta
from statistics import mean, stdev

from model import CCY, PAIRS, aligned, basket, clip, raw_cot, raw_gap, raw_season, raw_value, xs_z, yield_at

H = 4           # horizon : 4 semaines
EMBARGO = 1     # périodes ignorées entre l'apprentissage et la décision
MIN_TRAIN = 24  # périodes minimales avant d'estimer des poids
COST = 0.0002   # aller-retour
BASE = ("valeur", "saison", "ecart_taux", "cot")
NAMES = {"valeur": "Valeur", "saison": "Saisonnalité", "ecart_taux": "Écart taux / change", "cot": "Positionnement COT",
         "egal": "Combiné, poids égaux", "ridge": "Combiné, Ridge walk-forward",
         "tendance": "Tendance 13 sem. (témoin, hors score)"}


def ranks(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    ma, mb = mean(ra), mean(rb)
    sa = math.sqrt(sum((x - ma) ** 2 for x in ra))
    sb = math.sqrt(sum((x - mb) ** 2 for x in rb))
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / (sa * sb) if sa and sb else 0.0


def ics(sig, fwd):
    out = []
    for s, f in zip(sig, fwd):
        cs = [c for c in CCY if c in s]
        if len(cs) >= 5:
            out.append(spearman([s[c] for c in cs], [f[c] for c in cs]))
    return out


def signals(dates, idx, cot, y10, i):
    """Piliers à la date i, uniquement avec ce qui était publié à la clôture de cette semaine-là."""
    day = date.fromisoformat(dates[i]) + timedelta(days=4)  # bougie datée du lundi -> vendredi
    return {
        "valeur": xs_z(raw_value(idx, i)),
        "saison": xs_z(raw_season(dates, idx, i, (day + timedelta(days=14)).month)[0]),
        # COT du mardi publié le vendredi soir : on prend celui de la semaine d'avant
        "cot": raw_cot(cot, (day - timedelta(days=6)).isoformat())[0] if cot else {},
        "ecart_taux": xs_z(raw_gap(yield_at(y10, day, 50), idx, i, 13)) if y10 else {},
        "tendance": xs_z({c: idx[c][i] - idx[c][i - 13] for c in CCY}),
    }


def solve(a, b):
    """Système linéaire par pivot de Gauss (4 inconnues)."""
    n = len(b)
    m = [r[:] + [b[i]] for i, r in enumerate(a)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def ridge_weights(sig, fwd, t):
    """Poids positifs estimés sur les périodes < t - EMBARGO, ramenés vers des poids égaux."""
    k = len(BASE)
    last = t - EMBARGO
    if last < MIN_TRAIN:
        return [1 / k] * k
    xtx = [[0.0] * k for _ in range(k)]
    xty, ys, n = [0.0] * k, [], 0
    for s in range(last):
        sd = stdev(fwd[s].values()) or 1
        for c in CCY:
            x = [sig[b][s].get(c, 0.0) for b in BASE]
            y = fwd[s][c] / sd
            ys.append(y)
            n += 1
            for i in range(k):
                xty[i] += x[i] * y
                for j in range(k):
                    xtx[i][j] += x[i] * x[j]
    lam, prior = 0.5 * n, 0.05
    for i in range(k):
        xtx[i][i] += lam
        xty[i] += lam * prior
    b = [max(0.0, x) for x in solve(xtx, xty)]
    if sum(b) <= 0:
        return [1 / k] * k
    b = [min(x / sum(b), 0.45) for x in b]
    return [x / sum(b) for x in b]


def simulate(sig, strat, tact, fwd_paths, confluence):
    """Chaque période : paires dont l'écart de score dépasse 1 ; stop = VaR 95 % à 4 semaines ; résultat en R."""
    trades, per = [], []
    for s, st, ta, (lv, past) in zip(sig, strat, tact, fwd_paths):
        tot = 0.0
        for p in PAIRS:
            a, b = p[:3], p[3:]
            if a not in s or b not in s or abs(s[a] - s[b]) < 1:
                continue
            side = 1 if s[a] > s[b] else -1
            if confluence:
                if not all(c in d for c in (a, b) for d in (st, ta)):
                    continue
                if (st[a] - st[b]) * side <= 0 or (ta[a] - ta[b]) * side <= 0:
                    continue
            h = [past[a][j] - past[b][j] for j in range(len(past[a]))]
            r4 = sorted((h[j] - h[j - H]) * side for j in range(H, len(h)))
            stop = max(-r4[int(0.05 * len(r4))], 0.005)
            e = lv[a][0] - lv[b][0]
            res = 0.0
            for j in range(1, H + 1):
                res = (lv[a][j] - lv[b][j] - e) * side
                if res <= -stop:  # sortie à la clôture hebdo : la perte peut dépasser 1 R
                    break
            r = (res - COST) / stop
            trades.append(r)
            tot += r
        per.append(tot)
    if len(trades) < 20:
        return None
    win, los = sum(x for x in trades if x > 0), -sum(x for x in trades if x < 0)
    eq = peak = dd = 0.0
    curve = []
    for x in per:
        eq += x
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
        curve.append(round(eq, 2))
    sd = stdev(per)
    return {"n": len(trades), "win": sum(x > 0 for x in trades) / len(trades), "exp": mean(trades),
            "pf": win / los if los else None, "sharpe": mean(per) / sd * math.sqrt(52 / H) if sd else 0,
            "t": mean(per) / (sd / math.sqrt(len(per))) if sd else 0, "dd": dd, "curve": curve}


def audit(weekly, cot, y10):
    """Choc violent sur toutes les données postérieures à une date : aucun signal antérieur ne doit bouger."""
    dates, logv = aligned(weekly)
    i = 260 + (len(dates) - 260) // 2
    cut = (date.fromisoformat(dates[i]) + timedelta(days=4)).isoformat()
    sh = {c: v[:i + 1] + [x + (0.3 if k % 2 else -0.3) * (c != "USD") for x in v[i + 1:]]
          for k, (c, v) in enumerate(logv.items())}
    cot2 = {c: [r if r[0] <= cut else [r[0], r[2], r[1], r[3]] for r in v] for c, v in (cot or {}).items()}
    y2 = {c: [p if p[0] <= cut else [p[0], p[1] + 2.5 * k] for p in v] for k, (c, v) in enumerate((y10 or {}).items())}
    a, b = signals(dates, basket(logv), cot, y10, i), signals(dates, basket(sh), cot2, y2, i)
    return max([abs(a[k][c] - b[k].get(c, 9)) for k in a for c in a[k]] or [0.0])


def run(weekly, cot, y10, draws=300, seed=7):
    dates, logv = aligned(weekly)
    idx = basket(logv)
    sig = {k: [] for k in NAMES}
    strat, tact, fwd, paths, used, wts = [], [], [], [], [], []
    # fenêtres non chevauchantes ; la bougie de la semaine en cours est exclue
    for i in range(260, len(dates) - 1 - H, H):
        z = signals(dates, idx, cot, y10, i)
        for k in z:
            sig[k].append(z[k])
        t = len(used)
        # à l'instant t, fwd ne contient que les périodes 0..t-1
        w = ridge_weights(sig, fwd, t)
        wts.append(w)
        eg, ri, ta = {}, {}, {}
        for c in CCY:
            have = [(j, z[b][c]) for j, b in enumerate(BASE) if c in z[b]]
            if len(have) >= 2:
                eg[c] = mean(v for _, v in have)
                ri[c] = sum(w[j] * v for j, v in have) / (sum(w[j] for j, _ in have) or 1)
            v = [z[b][c] for b in ("ecart_taux", "cot", "saison") if c in z[b]]
            if v:
                ta[c] = mean(v)
        sig["egal"].append(eg)
        sig["ridge"].append(ri)
        strat.append(z["valeur"])
        tact.append(ta)
        fwd.append({c: idx[c][i + H] - idx[c][i] for c in CCY})
        paths.append(({c: logv[c][i:i + H + 1] for c in CCY}, {c: logv[c][i - 156:i + 1] for c in CCY}))
        used.append(dates[i])
    rng, res, n = random.Random(seed), [], len(fwd)
    for k, name in NAMES.items():
        ic = ics(sig[k], fwd)
        if len(ic) < 20:
            continue
        m, sd = mean(ic), stdev(ic)
        plac = [mean(ics(sig[k][s:] + sig[k][:s], fwd) or [0]) for s in (rng.randrange(3, n - 3) for _ in range(draws))]
        res.append({"id": k, "name": name, "n": len(ic), "ic": m, "t": m / (sd / math.sqrt(len(ic))) if sd else 0,
                    "hit": sum(x > 0 for x in ic) / len(ic), "p": (1 + sum(p >= m for p in plac)) / (draws + 1)})
    sims = [{"name": nm, **r} for nm, cf in (("Toutes les paires", False), ("Avec confluence", True))
            if (r := simulate(sig["ridge"], strat, tact, paths, cf))]
    return {"rows": res, "sims": sims, "dates": used, "h": H, "audit": audit(weekly, cot, y10),
            "weights": {NAMES[b]: round(wts[-1][j], 3) for j, b in enumerate(BASE)} if wts else {}}


def forward(snaps, horizon):
    """IC des scores réellement affichés par l'app, mesuré `horizon` jours plus tard, sans chevauchement."""
    days = sorted(snaps)
    out, nxt = [], ""
    for d in days:
        if d < nxt:
            continue
        lim = (date.fromisoformat(d) + timedelta(days=horizon)).isoformat()
        end = next((e for e in days if e >= lim), None)
        if not end or (date.fromisoformat(end) - date.fromisoformat(lim)).days > 7:
            continue
        a, b = snaps[d], snaps[end]
        f = {c: b["v"][c] - a["v"][c] for c in CCY}
        out.append(spearman([a["s"][c] for c in CCY], [f[c] for c in CCY]))
        nxt = end
    return {"h": horizon, "n": len(out), "ic": mean(out) if out else None}
