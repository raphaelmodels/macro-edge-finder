"""Données du terminal : univers d'actifs, séries intrajournalières, futures Fed funds, fils d'actualité, bougies."""
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from sources import CCY, SourceError, _many, get, get_json

# clé : (symbole Yahoo, nom, classe, décimales, série COT)
UNIV = {
    "SPX": ("^GSPC", "S&P 500", "Indices", 0, "S&P 500"), "NDX": ("^NDX", "Nasdaq 100", "Indices", 0, "NDX"),
    "DJI": ("^DJI", "Dow Jones", "Indices", 0, "Dow Jones"), "RUT": ("^RUT", "Russell 2000", "Indices", 0, "RUT"),
    "SX5E": ("^STOXX50E", "Euro Stoxx 50", "Indices", 0, None), "DAX": ("^GDAXI", "DAX", "Indices", 0, None),
    "CAC": ("^FCHI", "CAC 40", "Indices", 0, None), "FTSE": ("^FTSE", "FTSE 100", "Indices", 0, None),
    "NKY": ("^N225", "Nikkei 225", "Indices", 0, None), "HSI": ("^HSI", "Hang Seng", "Indices", 0, None),
    "VIX": ("^VIX", "VIX", "Volatilité", 2, None), "MOVE": ("^MOVE", "MOVE (obligations)", "Volatilité", 1, None),
    "US3M": ("^IRX", "Taux US 3 mois", "Taux", 2, None), "US5Y": ("^FVX", "Taux US 5 ans", "Taux", 2, None),
    "US10Y": ("^TNX", "Taux US 10 ans", "Taux", 2, None), "US30Y": ("^TYX", "Taux US 30 ans", "Taux", 2, None),
    "DXY": ("DX-Y.NYB", "Dollar index", "Dollar", 2, "USD"),
    "XAU": ("GC=F", "Or", "Métaux", 1, "XAU"), "XAG": ("SI=F", "Argent", "Métaux", 2, "XAG"),
    "HG": ("HG=F", "Cuivre", "Métaux", 3, "HG"), "PL": ("PL=F", "Platine", "Métaux", 1, "PL"),
    "WTI": ("CL=F", "Pétrole WTI", "Énergie", 2, "WTI"), "BRENT": ("BZ=F", "Brent", "Énergie", 2, None),
    "NG": ("NG=F", "Gaz naturel", "Énergie", 3, "NG"),
    "ZC": ("ZC=F", "Maïs", "Agricoles", 1, "ZC"), "ZW": ("ZW=F", "Blé", "Agricoles", 1, "ZW"), "ZS": ("ZS=F", "Soja", "Agricoles", 1, "ZS"),
    "KC": ("KC=F", "Café", "Agricoles", 1, "KC"), "SB": ("SB=F", "Sucre", "Agricoles", 2, "SB"), "CC": ("CC=F", "Cacao", "Agricoles", 0, "CC"),
    "BTC": ("BTC-USD", "Bitcoin", "Crypto", 0, "BTC"), "ETH": ("ETH-USD", "Ether", "Crypto", 0, None),
}
MAJ = {"EUR": ("EURUSD=X", 1), "GBP": ("GBPUSD=X", 1), "AUD": ("AUDUSD=X", 1), "NZD": ("NZDUSD=X", 1),
       "JPY": ("USDJPY=X", -1), "CHF": ("USDCHF=X", -1), "CAD": ("USDCAD=X", -1)}
Y = "https://query1.finance.yahoo.com/v8/finance/chart/"


def _raw(sym, rng, interval):
    js = get_json(f"{Y}{urllib.parse.quote(sym)}?range={rng}&interval={interval}")
    try:
        r = js["chart"]["result"][0]
        return r["meta"], r.get("timestamp") or [], r["indicators"]["quote"][0]
    except (KeyError, TypeError, IndexError):
        raise SourceError("Yahoo : format inattendu") from None


def daily(sym, rng="2y", interval="1d"):
    """{'h': [[date, clôture]], 'last', 't'} ; la dernière clôture est remplacée par le prix en cours."""
    m, ts, q = _raw(sym, rng, interval)
    off = m.get("gmtoffset") or 0
    d = {datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d"): c for t, c in zip(ts, q.get("close") or []) if c}
    if len(d) < 30:
        raise SourceError("Yahoo : historique trop court")
    h = [[k, float(f"{v:.7g}")] for k, v in sorted(d.items())]
    last = m.get("regularMarketPrice") or h[-1][1]
    h[-1][1] = last
    return {"h": h, "last": last, "t": m.get("regularMarketTime")}


def fetch_univ():
    syms = {**{k: v[0] for k, v in UNIV.items()}, **{c: s for c, (s, _) in MAJ.items()}}
    out, errs = _many(lambda k: daily(syms[k]), syms)
    if any(c not in out for c in MAJ):
        raise SourceError("devises manquantes")
    return {"q": out, "warn": errs}


def fetch_long():
    """10 ans hebdo : saisonnalité."""
    syms = {**{k: v[0] for k, v in UNIV.items() if v[2] not in ("Taux",)}, **{c: s for c, (s, _) in MAJ.items()}}
    out, errs = _many(lambda k: daily(syms[k], "10y", "1wk")["h"], syms)
    return {"q": out, "warn": errs}


def ticks(sym, rng, interval):
    _, ts, q = _raw(sym, rng, interval)
    return [[t, float(f"{c:.7g}")] for t, c in zip(ts, q.get("close") or []) if c]


def _fx(rng, interval):
    out, errs = _many(lambda c: ticks(MAJ[c][0], rng, interval), MAJ)
    if len(out) < len(MAJ) or not all(out.values()):
        raise SourceError(errs[0] if errs else "séries FX incomplètes")
    return {"q": out, "warn": []}


def fetch_intra():
    return _fx("5d", "15m")


def fetch_hourly():
    return _fx("3mo", "1h")


# ------------------------------------------------------------------ futures Fed funds (CME, cotations Yahoo)
_MC = "FGHJKMNQUVXZ"


def fetch_fedfut(now=None):
    now = now or datetime.now(timezone.utc)
    ks = [f"{now.year + (now.month - 1 + i) // 12}-{(now.month - 1 + i) % 12 + 1:02d}" for i in range(14)]
    out, errs = _many(lambda k: _raw(f"ZQ{_MC[int(k[5:]) - 1]}{k[2:4]}.CBT", "5d", "1d")[0].get("regularMarketPrice"), ks)
    px = {k: v for k, v in out.items() if isinstance(v, (int, float)) and 80 < v < 101}
    if len(px) < 3:
        raise SourceError("futures Fed funds indisponibles")
    return {"px": px, "warn": []}


# ------------------------------------------------------------------ fils d'actualité (RSS) : titre et lien seulement
RSS = [("investingLive", "https://investinglive.com/feed/news", None),
       ("Fed", "https://www.federalreserve.gov/feeds/press_monetary.xml", "USD"),
       ("BCE", "https://www.ecb.europa.eu/rss/press.xml", "EUR"),
       ("Banque d'Angleterre", "https://www.bankofengland.co.uk/rss/news", "GBP"),
       ("Banque du Japon", "https://www.boj.or.jp/en/rss/whatsnew.xml", "JPY")]
TAGS = {"USD": r"\bfed\b|fomc|\bus\b|u\.s\.|dollar|\busd|treasur|trump|wall street|nonfarm|\bism\b",
        "EUR": r"\becb\b|euro|\beur|german|france|french|ital|spain|spanish|lagarde", "GBP": r"\bboe\b|\buk\b|british|sterling|\bgbp|bank of england|gilt",
        "JPY": r"\bboj\b|japan|\byen\b|jpy|ueda|tokyo", "CHF": r"\bsnb\b|swiss|\bchf|franc\b", "CAD": r"\bboc\b|canad|\bcad\b|loonie",
        "AUD": r"\brba\b|austral|\baud", "NZD": r"\brbnz\b|zealand|\bnzd|kiwi", "XAU": r"\bgold\b|bullion", "WTI": r"\boil\b|crude|opec|brent|\bwti\b",
        "SPX": r"s&p|stocks|equit|nasdaq|dow jones|futures", "BTC": r"bitcoin|crypto"}


def _loc(e):
    return e.tag.rsplit("}", 1)[-1]


def parse_rss(txt, src, tag=None):
    if "<!ENTITY" in txt or "<!DOCTYPE" in txt[:2000]:
        raise SourceError(f"{src} : fil refusé")
    try:
        root = ET.fromstring(txt.strip().encode())
    except ET.ParseError:
        raise SourceError(f"{src} : fil illisible") from None
    out = []
    for it in root.iter():
        if _loc(it) != "item":
            continue
        v = {_loc(x): (x.text or "").strip() for x in it}
        link, title = v.get("link", ""), re.sub(r"\s+", " ", v.get("title", ""))
        d = v.get("pubDate") or v.get("date") or ""
        if not title or not link.startswith("https://"):
            continue
        try:
            t = parsedate_to_datetime(d) if "," in d[:5] else datetime.fromisoformat(d.replace("Z", "+00:00"))
            t = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
        except (ValueError, TypeError):
            continue
        low = title.lower()
        tags = [k for k, p in TAGS.items() if re.search(p, low)]
        if tag and tag not in tags:
            tags.insert(0, tag)
        out.append({"t": t, "src": src, "title": title[:240], "link": link, "tags": tags[:4]})
    return out


def fetch_news():
    out, errs = _many(lambda i: parse_rss(get(RSS[i][1], 20), RSS[i][0], RSS[i][2]), range(len(RSS)))
    rows, seen = [], set()
    for r in sorted((r for v in out.values() for r in v[:60]), key=lambda r: -r["t"]):
        if r["title"].lower() not in seen:
            seen.add(r["title"].lower())
            rows.append(r)
    if not rows:
        raise SourceError("aucun fil lisible")
    return {"items": rows[:150], "warn": [e.split(" : ", 1)[-1] for e in errs]}


# ------------------------------------------------------------------ bougies, à la demande
TF = {"15m": ("5d", "15m"), "1h": ("1mo", "1h"), "1d": ("1y", "1d"), "1w": ("5y", "1wk")}


def symbol(key):
    if key in UNIV:
        return UNIV[key][0]
    if len(key) == 6 and key[:3] in CCY and key[3:] in CCY and key[:3] != key[3:]:
        return key + "=X"
    return None


def candles(key, tf):
    m, ts, q = _raw(symbol(key), *TF[tf])
    cols = [q.get(k) or [] for k in ("open", "high", "low", "close")]
    rows = [[t, *(float(f"{x:.7g}") for x in r)] for t, *r in zip(ts, *cols) if None not in r]
    if len(rows) < 5:
        raise SourceError("Yahoo : pas de bougies pour cet actif")
    return {"key": key, "tf": tf, "rows": rows[-400:], "last": m.get("regularMarketPrice")}
