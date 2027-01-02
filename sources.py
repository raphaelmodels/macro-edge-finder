"""Récupération des données. Bibliothèque standard uniquement.

Chaque fonction fetch_* renvoie un objet JSON-sérialisable ou lève SourceError.
Les fonctions parse_* sont pures (texte -> données) : ce sont elles que les tests couvrent.
"""
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

CCY = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"]
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) MacroEdgeFinder/1.0 (usage personnel)"


class SourceError(Exception):
    pass


def _ssl_context():
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats().get("x509_ca", 0) == 0:
        # Python de python.org sur Mac : certificats système non chargés par défaut.
        try:
            import certifi
            ctx.load_verify_locations(certifi.where())
        except ImportError:
            for p in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
                if os.path.exists(p):
                    ctx.load_verify_locations(p)
                    break
    return ctx


_CTX = _ssl_context()


def get(url, timeout=30):
    """GET simple. L'URL n'apparaît jamais dans l'erreur (elle peut contenir la clé FRED)."""
    host = urllib.parse.urlsplit(url).netloc
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise SourceError(f"{host} a répondu {e.code}") from None
    except Exception as e:  # réseau, délai, certificat
        reason = getattr(e, "reason", e)
        raise SourceError(f"{host} injoignable ({type(reason).__name__})") from None


def get_json(url, timeout=30):
    txt = get(url, timeout)
    try:
        return json.loads(txt)
    except ValueError:
        raise SourceError(f"{urllib.parse.urlsplit(url).netloc} : réponse illisible") from None


def num(s):
    """'3.7%' -> 3.7 ; '-6K' -> -6000 ; '' ou '—' -> None"""
    if s is None:
        return None
    m = re.search(r"([-−]?)\s*[$€£¥]?\s*([-−]?\d[\d,]*\.?\d*|[-−]?\.\d+)\s*([KMBT]?)", str(s))
    if not m:
        return None
    v = float(m.group(2).replace(",", "").replace("−", "-"))
    if m.group(1):
        v = -abs(v)
    return v * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(3)]


# ------------------------------------------------------------------ Yahoo : prix
FX = {"EUR": ("EURUSD=X", 1), "GBP": ("GBPUSD=X", 1), "AUD": ("AUDUSD=X", 1), "NZD": ("NZDUSD=X", 1),
      "JPY": ("USDJPY=X", -1), "CHF": ("USDCHF=X", -1), "CAD": ("USDCAD=X", -1)}
MKT = {"DXY": "DX-Y.NYB", "OR": "GC=F", "WTI": "CL=F", "S&P 500": "^GSPC", "Dow Jones": "^DJI", "VIX": "^VIX"}
INDICES = ["S&P 500", "Dow Jones"]


def parse_yahoo(js):
    try:
        r = js["chart"]["result"][0]
        meta, ts, close = r["meta"], r["timestamp"], r["indicators"]["quote"][0]["close"]
    except (KeyError, TypeError, IndexError):
        raise SourceError("Yahoo : format inattendu") from None
    days = {}
    for t, c in zip(ts, close):
        if c is not None:
            days[datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")] = c
    last = meta.get("regularMarketPrice") or (list(days.values())[-1] if days else None)
    if last is None:
        raise SourceError("Yahoo : aucun prix")
    chg = meta.get("regularMarketChangePercent")
    if chg is None:
        v = list(days.values())
        chg = (last / v[-2] - 1) * 100 if len(v) > 1 else 0.0
    return {"last": last, "chg": chg, "time": meta.get("regularMarketTime"), "hist": sorted(days.items())}


def _yahoo(sym, rng, interval):
    q = urllib.parse.quote(sym)
    return parse_yahoo(get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{q}?range={rng}&interval={interval}"))


def _many(fn, keys, workers=4):
    out, errs = {}, []
    with ThreadPoolExecutor(workers) as ex:
        futs = {k: ex.submit(fn, k) for k in keys}
        for k, f in futs.items():
            try:
                out[k] = f.result()
            except SourceError as e:
                errs.append(f"{k} : {e}")
    if not out:
        raise SourceError(errs[0] if errs else "aucune donnée")
    return out, errs


def fetch_prices():
    syms = {**{c: s for c, (s, _) in FX.items()}, **MKT}
    out, errs = _many(lambda k: _yahoo(syms[k], "1y", "1d"), syms)
    missing = [c for c in FX if c not in out]
    if missing:
        raise SourceError("prix manquants : " + ", ".join(missing))
    return {"q": out, "warn": errs}


def fetch_weekly():
    """10 ans d'hebdo : valeur, saisonnalité, risque et validation."""
    syms = {**{c: s for c, (s, _) in FX.items()}, **{k: MKT[k] for k in INDICES}}
    out, errs = _many(lambda k: _yahoo(syms[k], "10y", "1wk"), syms)
    if any(c not in out for c in FX):
        raise SourceError("historique hebdo incomplet")
    return {"q": {k: v["hist"] for k, v in out.items()}, "warn": errs}


# ------------------------------------------------------------------ CFTC : COT
COT_CODES = {"098662": "USD", "099741": "EUR", "096742": "GBP", "097741": "JPY",
             "092741": "CHF", "090741": "CAD", "232741": "AUD", "112741": "NZD",
             "13874+": "S&P 500", "12460+": "Dow Jones", "209742": "NDX", "239742": "RUT", "043602": "UST10",
             "088691": "XAU", "084691": "XAG", "085692": "HG", "076651": "PL", "067651": "WTI", "023651": "NG",
             "002602": "ZC", "001602": "ZW", "005602": "ZS", "083731": "KC", "080732": "SB", "073732": "CC", "133741": "BTC"}


def parse_cot(rows):
    out = {}
    for r in rows:
        c = COT_CODES.get(r.get("cftc_contract_market_code"))
        try:
            oi, lo, sh = (float(r[k]) for k in
                          ("open_interest_all", "noncomm_positions_long_all", "noncomm_positions_short_all"))
        except (KeyError, ValueError):
            continue
        if c and oi:
            cl, cs = (num(r.get(k)) for k in ("comm_positions_long_all", "comm_positions_short_all"))
            out.setdefault(c, []).append([r["report_date_as_yyyy_mm_dd"][:10], lo, sh, oi, cl, cs])
    for c in out:
        out[c].sort()
    if sum(c in CCY for c in out) < 5:
        raise SourceError("CFTC : contrats manquants")
    return out


def fetch_cot():
    since = (datetime.now(timezone.utc) - timedelta(days=3700)).strftime("%Y-%m-%d")
    q = urllib.parse.urlencode({
        "$select": "cftc_contract_market_code,report_date_as_yyyy_mm_dd,open_interest_all,"
                   "noncomm_positions_long_all,noncomm_positions_short_all,comm_positions_long_all,comm_positions_short_all",
        "$where": "cftc_contract_market_code in(" + ",".join(f"'{c}'" for c in COT_CODES) +
                  f") AND report_date_as_yyyy_mm_dd > '{since}'",
        "$order": "report_date_as_yyyy_mm_dd", "$limit": 20000})
    return parse_cot(get_json("https://publicreporting.cftc.gov/resource/6dca-aqww.json?" + q, 60))


# ------------------------------------------------------------------ OCDE : inflation, chômage, PIB
AREA = {"USA": "USD", "EA": "EUR", "EA20": "EUR", "EA21": "EUR", "GBR": "GBP", "JPN": "JPY",
        "CHE": "CHF", "CAN": "CAD", "AUS": "AUD", "NZL": "NZD"}
_O = "https://sdmx.oecd.org/public/rest/data/"
_T = "?lastNObservations=4&dimensionAtObservation=AllDimensions&format=jsondata&detail=dataonly"
_A = "USA+EA+GBR+JPN+CHE+CAN+AUS+NZL"
OECD = {
    "cpi": [_O + f"OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/{_A}.M+Q.N.CPI.PA._T.N.GY" + _T,
            _O + f"OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0/{_A}.M+Q..CPI.PA._T.N.GY" + _T],
    "unemp": [_O + f"OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M,1.0/{_A}.UNE_LF_M.PT_LF_SUB._Z.Y._T.Y_GE15._Z.M+Q" + _T],
    "gdp": [_O + f"OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,/Q..{_A}.S1..B1GQ......GY." + _T],
}


def parse_oecd(js):
    """-> {CCY: {(freq, méthode): [(fin de période, libellé, valeur), ...]}} à plat"""
    out = {}
    try:
        d = js["data"]
        dims = d["structure"]["dimensions"]["observation"]
        obs = d["dataSets"][0]["observations"]
    except (KeyError, IndexError, TypeError):
        raise SourceError("OCDE : format inattendu") from None
    ix = {x["id"]: i for i, x in enumerate(dims)}

    def val(k, name):
        return dims[ix[name]]["values"][int(k[ix[name]])] if name in ix else {"id": ""}
    for key, v in obs.items():
        k = key.split(":")
        c = AREA.get(val(k, "REF_AREA")["id"])
        if c is None or v[0] is None:
            continue
        t = val(k, "TIME_PERIOD")
        serie = (val(k, "FREQ")["id"], val(k, "METHODOLOGY")["id"])
        out.setdefault(c, {}).setdefault(serie, []).append((t["end"][:10], t["id"], float(v[0])))
    return out


def pick_freshest(parsed_list, today, max_age):
    """Pour chaque devise, garde la série la plus récente (mensuelle et méthode nationale en priorité)."""
    out = {}
    for parsed in parsed_list:
        for c, series in parsed.items():
            for (freq, meth), pts in series.items():
                pts = sorted(set(pts))
                end, label, v = pts[-1]
                rank = (end, freq == "M", meth != "HICP")
                age = (today - datetime.strptime(end, "%Y-%m-%d").date()).days
                if age <= max_age and (c not in out or rank > out[c]["_r"]):
                    out[c] = {"_r": rank, "v": v, "prev": pts[-2][2] if len(pts) > 1 else None,
                              "first": pts[0][2], "period": label, "freq": freq}
    for c in out:
        out[c].pop("_r")
    return out


def fetch_oecd():
    today = datetime.now(timezone.utc).date()
    out, errs = {}, []
    for name, urls in OECD.items():
        parsed = []
        for u in urls:
            try:
                parsed.append(parse_oecd(get_json(u, 60)))
            except SourceError as e:
                errs.append(f"{name} : {e}")
            time.sleep(0.5)
        out[name] = pick_freshest(parsed, today, 200)
    if not any(out.values()):
        raise SourceError(errs[0] if errs else "OCDE : aucune donnée")
    return {**out, "warn": errs}


# ------------------------------------------------------------------ FRED : rendements, crédit (clé API)
FRED_10Y = {"USD": "IRLTLT01USM156N", "EUR": "IRLTLT01DEM156N", "GBP": "IRLTLT01GBM156N",
            "JPY": "IRLTLT01JPM156N", "CHF": "IRLTLT01CHM156N", "CAD": "IRLTLT01CAM156N",
            "AUD": "IRLTLT01AUM156N", "NZD": "IRLTLT01NZM156N"}
FRED_US = {"US 2 ans": "DGS2", "US 10 ans": "DGS10", "US 10 ans réel": "DFII10",
           "Point mort inflation 10 ans": "T10YIE", "Spread high yield": "BAMLH0A0HYM2"}


def parse_fred(js):
    try:
        pts = [[o["date"], float(o["value"])] for o in js["observations"] if o["value"] not in (".", "")]
    except (KeyError, TypeError, ValueError):
        raise SourceError("FRED : format inattendu") from None
    if not pts:
        raise SourceError("FRED : série vide")
    return sorted(pts)


def fetch_fred(key):
    if not key:
        raise SourceError("clé FRED absente de config.json")

    def one(sid, limit):
        q = urllib.parse.urlencode({"series_id": sid, "api_key": key, "file_type": "json",
                                    "sort_order": "desc", "limit": limit})
        return parse_fred(get_json("https://api.stlouisfed.org/fred/series/observations?" + q))
    y10, e1 = _many(lambda c: one(FRED_10Y[c], 130), FRED_10Y, 3)
    us, e2 = {}, []
    try:
        us, e2 = _many(lambda k: one(FRED_US[k], 270), FRED_US, 3)
    except SourceError as e:
        e2 = [str(e)]
    return {"y10": y10, "us": us, "warn": e1 + e2}


# séries officielles ou de référence, pour contrôler les prix de Yahoo : clé de l'app -> (série FRED, écart toléré)
FRED_CTL = {"SPX": ("SP500", 0.5), "NDX": ("NASDAQ100", 0.5), "DJI": ("DJIA", 0.5), "VIX": ("VIXCLS", 4), "WTI": ("DCOILWTICO", 6),
            "US10Y": ("DGS10", 12), "US5Y": ("DGS5", 12), "US30Y": ("DGS30", 12)}  # en %, et en points de base pour les taux


def fetch_ctl(key):
    """Dernières valeurs publiées par la Fed de Saint-Louis (S&P, Cboe, EIA, Trésor américain)."""
    if not key:
        raise SourceError("clé FRED absente de config.json")

    def one(k):
        q = urllib.parse.urlencode({"series_id": FRED_CTL[k][0], "api_key": key, "file_type": "json", "sort_order": "desc", "limit": 8})
        return parse_fred(get_json("https://api.stlouisfed.org/fred/series/observations?" + q))[-3:]
    out, errs = _many(one, FRED_CTL, 3)
    return {"q": out, "warn": errs}


# ------------------------------------------------------------------ Myfxbook : sentiment, taux, calendrier, surprises
MFX = "https://www.myfxbook.com"
_strip = re.compile(r"<[^>]+>")


def _txt(h):
    import html
    return re.sub(r"\s+", " ", html.unescape(_strip.sub(" ", h))).strip()


def parse_sentiment(h):
    td = r"\s*<td[^>]*>\s*"
    pat = re.compile(r"<td[^>]*rowspan=[\"']?2[\"']?[^>]*>\s*([A-Z]{6})\s*</td>" + td + r"Short\s*</td>" + td +
                     r"([\d.]+)\s*%\s*</td>" + td + r"([\d.,]+)\s*lots\s*</td>" + td + r"([\d,]+)\s*</td>" +
                     r"\s*</tr>\s*<tr[^>]*>" + td + r"Long\s*</td>" + td + r"([\d.]+)\s*%\s*</td>" + td +
                     r"([\d.,]+)\s*lots\s*</td>" + td + r"([\d,]+)\s*</td>")
    out = {}
    for m in pat.finditer(h):
        p = m.group(1)
        if p[:3] in CCY and p[3:] in CCY:
            out[p] = {"short": float(m.group(2)), "long": float(m.group(5)),
                      "lots": num(m.group(3)) + num(m.group(6)), "pos": int(num(m.group(4)) + num(m.group(7)))}
    if len(out) < 5:
        raise SourceError("Myfxbook sentiment : format inattendu")
    return out


COUNTRY = {"United States": "USD", "Euro Area": "EUR", "United Kingdom": "GBP", "Japan": "JPY",
           "Switzerland": "CHF", "Canada": "CAD", "Australia": "AUD", "New Zealand": "NZD"}


def parse_rates(h):
    out = {}
    for m in re.finditer(r"<tr[^>]*data-country=\"([^\"]+)\"[^>]*>(.*?)</tr>", h, re.S):
        c = COUNTRY.get(m.group(1).strip())
        if not c:
            continue
        cells = [_txt(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", m.group(2), re.S)]
        full = re.findall(r"data-custom-date=\"(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)", m.group(2))
        dates = [d for d, _ in full]
        link = re.search(r"forex-economic-calendar/[a-z-]+/([a-z0-9-]+)", m.group(2))
        if len(cells) < 7 or num(cells[3]) is None:
            continue
        out[c] = {"bank": cells[1], "rate": num(cells[3]), "prev": num(cells[4]), "last": dates[0] if dates else None,
                  "next": dates[1] if len(dates) > 1 else None,
                  "next_t": "T".join(full[1]) if len(full) > 1 else None, "slug": link.group(1) if link else None}
    if len(out) < 6:
        raise SourceError("Myfxbook taux : format inattendu")
    return out


class _Table(HTMLParser):
    """Extrait les lignes d'un tableau (par id) ou les lignes portant une classe donnée."""

    def __init__(self, table_id=None, row_class=None):
        super().__init__(convert_charrefs=True)
        self.tid, self.rc = table_id, row_class
        self.depth, self.rows, self.row, self.cell, self.skip = 0, [], None, None, 0
        self.attrs = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
        if self.tid and tag == "table":
            if self.depth or a.get("id") == self.tid:
                self.depth += 1
        if tag == "tr" and (self.depth if self.tid else self.rc in (a.get("class") or "").split()):
            self.row, self.attrs = [], {}
        elif self.row is not None:
            if tag == "td" or tag == "th":
                self.cell = []
            for k in ("data-calendardatetd", "title", "href"):
                if a.get(k) and k not in self.attrs:
                    self.attrs[k] = a[k]

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if self.tid and tag == "table" and self.depth:
            self.depth -= 1
        if self.row is None:
            return
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr":
            self.rows.append((self.attrs, self.row))
            self.row = None

    def handle_data(self, data):
        if self.cell is not None and not self.skip:
            self.cell.append(data)


def parse_calendar(h):
    p = _Table(row_class="economicCalendarRow")
    p.feed(h)
    out = []
    for a, c in p.rows:
        when = a.get("data-calendardatetd", "")[:19]
        if len(c) < 9 or c[3] not in CCY or not when or c[4].startswith("Myfxbook "):
            continue
        link = re.search(r"forex-economic-calendar/([a-z0-9-]+/[a-z0-9-]+)", a.get("href", ""))
        out.append({"t": when.replace(" ", "T") + "Z", "ccy": c[3], "path": link.group(1) if link else "", "country": a.get("title", ""), "event": c[4],
                    "impact": c[5] if c[5] in ("High", "Medium", "Low") else "", "prev": c[6], "cons": c[7], "act": c[8]})
    if not out:
        raise SourceError("Myfxbook calendrier : format inattendu")
    return out


def parse_ff(rows):
    out = []
    for r in rows:
        if r.get("country") in CCY + ["CNY"]:
            t = datetime.fromisoformat(r["date"]).astimezone(timezone.utc)
            out.append({"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "ccy": r["country"], "country": "", "event": r["title"],
                        "impact": r["impact"] if r["impact"] in ("High", "Medium", "Low", "Holiday") else "",
                        "prev": r.get("previous", ""), "cons": r.get("forecast", ""), "act": ""})
    return out


def fetch_calendar():
    return {"src": "Myfxbook", "events": parse_calendar(get(MFX + "/forex-economic-calendar", 60)), "warn": []}


def fetch_ff():
    """Export hebdomadaire officiel de Forex Factory : mis à jour une fois par heure, ne pas demander plus souvent."""
    rows = get_json("https://nfs.faireconomy.media/ff_calendar_thisweek.json")
    ev = parse_ff(rows) if isinstance(rows, list) else []
    if not ev:
        raise SourceError("Forex Factory : format inattendu")
    return {"events": ev, "warn": []}


def fetch_sentiment():
    return parse_sentiment(get(MFX + "/community/outlook", 60))


def parse_ecb(x):
    """Cours de référence de la BCE : {"d": date, "q": {devise: unités pour un euro}}."""
    d = re.search(r"<Cube time=['\"](\d{4}-\d\d-\d\d)", x)
    q = {c: float(v) for c, v in re.findall(r"currency=['\"]([A-Z]{3})['\"] rate=['\"]([\d.]+)", x) if c in CCY}
    if not d or len(q) < 7:
        raise SourceError("BCE : format inattendu")
    return {"d": d.group(1), "q": q}


def fetch_ecb():
    return parse_ecb(get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", 20))


def fetch_rates():
    return parse_rates(get(MFX + "/forex-economic-calendar/interest-rates", 60))


# indicateur : (devise, page, libellé, sens) ; sens -1 = un chiffre plus haut est négatif pour la devise
_P = {"USD": "united-states", "EUR": "euro-area", "GBP": "united-kingdom", "JPY": "japan",
      "CHF": "switzerland", "CAD": "canada", "AUD": "australia", "NZD": "new-zealand"}
_I = {
    "USD": ["inflation-rate-yoy", "core-inflation-rate-yoy", "unemployment-rate", "non-farm-payrolls",
            "ism-services-pmi", "ism-manufacturing-pmi", "retail-sales-mom"],
    "EUR": ["inflation-rate-yoy", "core-inflation-rate-yoy", "unemployment-rate", "gdp-growth-rate-qoq", "retail-sales-mom"],
    "GBP": ["inflation-rate-yoy", "core-inflation-rate-yoy", "unemployment-rate", "gdp-mom", "retail-sales-mom"],
    "JPY": ["inflation-rate-yoy", "core-inflation-rate-yoy", "unemployment-rate", "tankan-large-manufacturers-index",
            "retail-sales-yoy"],
    "CHF": ["inflation-rate-yoy", "unemployment-rate", "procure-ch-manufacturing-pmi", "gdp-growth-rate-qoq",
            "retail-sales-yoy"],
    "CAD": ["inflation-rate-yoy", "core-inflation-rate-yoy", "unemployment-rate", "employment-change", "ivey-pmi-s-a",
            "retail-sales-mom"],
    "AUD": ["inflation-rate-yoy", "unemployment-rate", "employment-change", "gdp-growth-rate-qoq", "household-spending-mom"],
    "NZD": ["inflation-rate-yoy", "unemployment-rate", "business-nz-pmi", "gdp-growth-rate-qoq", "retail-sales-qoq"],
}
LABEL = {"inflation-rate-yoy": "Inflation (a/a)", "core-inflation-rate-yoy": "Inflation sous-jacente (a/a)",
         "unemployment-rate": "Taux de chômage", "non-farm-payrolls": "Créations d'emplois (NFP)",
         "ism-services-pmi": "ISM services", "ism-manufacturing-pmi": "ISM manufacturier",
         "retail-sales-mom": "Ventes au détail (m/m)", "retail-sales-yoy": "Ventes au détail (a/a)",
         "retail-sales-qoq": "Ventes au détail (t/t)", "gdp-growth-rate-qoq": "PIB (t/t)", "gdp-mom": "PIB (m/m)",
         "tankan-large-manufacturers-index": "Tankan grandes entreprises", "procure-ch-manufacturing-pmi": "PMI manufacturier",
         "employment-change": "Variation de l'emploi", "ivey-pmi-s-a": "Ivey PMI",
         "household-spending-mom": "Dépenses des ménages (m/m)", "business-nz-pmi": "BusinessNZ PMI"}


def parse_history(h):
    """Tableau 'eventHistoryTable' : [date, précédent, consensus, réel] du plus récent au plus ancien."""
    p = _Table(table_id="eventHistoryTable")
    p.feed(h)
    out = []
    for _, c in p.rows:
        i = next((i for i, x in enumerate(c) if re.fullmatch(r"[A-Z][a-z]{2} \d\d, \d{4}", x)), None)
        if i is None or len(c) < i + 5:
            continue
        act = num(c[i + 4])
        if act is not None:
            out.append([datetime.strptime(c[i], "%b %d, %Y").strftime("%Y-%m-%d"), num(c[i + 2]), num(c[i + 3]), act])
    return out


def parse_releases(h):
    """Même tableau, textes d'origine et prochaine publication comprise : [date, heure, précédent, consensus, réel]."""
    p = _Table(table_id="eventHistoryTable")
    p.feed(h)
    out = []
    for _, c in p.rows:
        for i, x in enumerate(c):
            m = re.search(r"([A-Z][a-z]{2} \d\d, \d{4})$", x)
            if m and len(c) >= i + 5:
                h_ = c[i + 1] if re.fullmatch(r"\d\d:\d\d", c[i + 1]) else ""
                out.append([datetime.strptime(m.group(1), "%b %d, %Y").strftime("%Y-%m-%d"), h_, *c[i + 2:i + 5]])
                break
    return out[:5]


def fetch_surprises(pause=1.0):
    """~43 pages, une par seconde, deux fois par jour au plus."""
    out, bad, streak = [], [], 0
    for c, slugs in _I.items():
        for s in slugs:
            try:
                page = get(f"{MFX}/forex-economic-calendar/{_P[c]}/{s}", 40)
                rows = parse_history(page)
                streak = 0
                if rows:
                    out.append({"ccy": c, "id": s, "label": LABEL[s], "sign": -1 if s == "unemployment-rate" else 1,
                                "rows": rows, "rel": parse_releases(page)})
                else:
                    bad.append(f"{c} {LABEL[s]}")
            except SourceError as e:
                bad.append(f"{c} {LABEL[s]}")
                streak += 1
                if streak >= 4:  # le site refuse : on n'insiste pas
                    raise SourceError(str(e)) from None
            time.sleep(pause)
    if not out:
        raise SourceError("aucune page d'indicateur lisible")
    return {"ind": out, "warn": (["sans données : " + ", ".join(bad)] if bad else [])}
