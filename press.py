"""Presse financière : quel actif un titre décrit, dans quel sens, et quelle raison il cite.

On ne lit que les fils RSS publics (titre et résumé). La raison est reconnue par mots-clés puis dite en français ;
rien n'est inventé : sans mot-clé de cause, le titre reste un simple titre."""
import re

# actif décrit par le titre ; l'ordre compte seulement pour les motifs, pas pour le résultat
ASSETS = {
    "CAD": r"canadian dollar|\bcad\b|loonie|\bboc\b|bank of canada", "AUD": r"australian dollar|\baud\b|aussie|\brba\b|australia",
    "NZD": r"new zealand dollar|\bnzd\b|kiwi|\brbnz\b|new zealand", "JPY": r"\byen\b|\bjpy\b|\bboj\b|bank of japan|japan",
    "CHF": r"swiss franc|\bchf\b|\bsnb\b|swiss", "GBP": r"british pound|pound sterling|sterling|\bgbp\b|\bboe\b|bank of england|\buk\b|\bgilts?\b",
    "EUR": r"\beuro\b|\beur\b|\becb\b|euro ?zone|german|french|lagarde",
    "USD": r"us dollar|u\.s\. dollar|\bdollar\b|greenback|\busd\b|\bdxy\b|\bfed\b|fomc|federal reserve|treasur|nonfarm|\bu\.?s\.? (?:cpi|inflation|jobs|economy|gdp|tariff)",
    "XAU": r"\bgold\b|bullion|\bxau\b", "XAG": r"\bsilver\b|\bxag\b", "HG": r"\bcopper\b", "NG": r"natural gas|\bnatgas\b|\blng\b",
    "WTI": r"\boil\b|crude|\bwti\b|\bbrent\b|\bopec|hormuz|tankers?\b", "US10Y": r"treasur|\bbond yields?|\byields?\b",
    "SPX": r"\bs&p\b|\bstocks?\b|equit|nasdaq|dow jones|wall street|\bstock futures", "BTC": r"bitcoin|crypto|\bbtc\b", "VIX": r"\bvix\b|volatility index"}
_AS = {k: re.compile(p) for k, p in ASSETS.items()}
_OTHER = re.compile(r"\b(canadian|australian|new zealand|hong kong|singapore|taiwan) dollar")

_UP = r"ris(?:e|es|ing|en)|rose|gain(?:s|ed)?|rall(?:y|ies|ied)|climb(?:s|ed)?|jump(?:s|ed)?|surg(?:e|es|ed)|advanc(?:e|es|ed)|strengthen(?:s|ed)?|rebound(?:s|ed)?|recover(?:s|ed)?|higher|soar(?:s|ed)?|bounc(?:e|es|ed)|(?:trims?|pares?|erases?|recoups?) losses|firms?|finds? support|best|up|highs?"
_DN = r"fall(?:s|ing|en)?|fell|drop(?:s|ped)?|slip(?:s|ped)?|slid(?:e|es)?|declin(?:e|es|ed)|weaken(?:s|ed)?|retreat(?:s|ed)?|sink(?:s)?|sank|tumbl(?:e|es|ed)|plung(?:e|es|ed)|lower|div(?:e|es|ed)|los(?:e|es|t|ses)|sell-?off|slump(?:s|ed)?|eas(?:e|es|ed)|dip(?:s|ped)?|trims? gains|pares? gains|under pressure|depreciat\w*|struggl(?:e|es|ing)|fails? to|worst|down|lows?"
_DIR = re.compile(rf"\b(?:(?P<u>{_UP})|(?P<d>{_DN}))\b")
# ce qui suit ces mots joue contre le mouvement décrit
_AGAINST = re.compile(r"\b(?:despite|but|although|though|even as|even though|while|however|in spite of|limits?|caps?|capped)\b.*")
# titres sur une devise que l'app ne suit pas
_ELSE = re.compile(r"\b(?:rupee|peso|lira|rand|yuan|renminbi|ringgit|rupiah|baht|won|krone|krona|zloty|forint|real)\b")
_PAIR = re.compile(r"\b[a-z]{3}/[a-z]{3}\b")
_LINK = re.compile(r"\b(?:as|after|amid|amidst|on|due to|because|following|with|by|ahead of|from|over|thanks to)\b")

_BANKS = {"une Fed": r"\bfed\b|fomc|federal reserve", "une BCE": r"\becb\b", "une BoJ": r"\bboj\b|bank of japan", "une BoE": r"\bboe\b|bank of england",
          "une RBA": r"\brba\b", "une RBNZ": r"\brbnz\b", "une BoC": r"\bboc\b|bank of canada", "une BNS": r"\bsnb\b"}
_HARD = re.compile(r"hawkish|hik(?:e|es|ing)\b|tighten|higher for longer")
_SOFT = re.compile(r"dovish|rate cuts?|cut bets|cuts? rates|easing (?:bets|cycle|hopes)")
_u = r"[^,;:.]{0,24}\b(?:ris|rall|gain|surg|climb|jump|strength|strong|firm|buying|extend|rebound|recover|bounc|soar|higher)"
_d = r"[^,;:.]{0,24}\b(?:fall|drop|slip|slid|declin|weak|retreat|tumbl|plung|lower|eas|dip|soft|slump)"
# (raison en français, motif, actifs pour lesquels ce serait tourner en rond)
THEMES = [
    ("les tensions au Moyen-Orient", r"\biran|hormuz|houthi|israel|middle east|\bgaza|saudi", ()),
    ("la guerre en Ukraine", r"ukrain|russia|kremlin", ()),
    ("les tensions géopolitiques", r"geopolit|\bwar\b|military|\battacks?\b|missile", ()),
    ("les droits de douane", r"tariff|trade war|trade tension", ()),
    ("le risque d'intervention sur la devise", r"intervention", ()),
    ("l'écart de politique entre banques centrales", r"policy divergence|rate differential|yield (?:gap|spread)", ()),
    ("la fuite vers les valeurs sûres", r"risk[- ]off|risk aversion|safe[- ]haven|flight to safety|risk-averse", ()),
    ("le retour de l'appétit pour le risque", r"risk[- ]on\b|risk appetite|upbeat mood|improving sentiment", ()),
    ("la hausse des taux américains", r"(?:treasur\w*|\byields?\b)" + _u, ("US10Y",)),
    ("la baisse des taux américains", r"(?:treasur\w*|\byields?\b)" + _d, ("US10Y",)),
    ("la hausse du dollar", r"(?:us dollar|\bdollar|\busd\b|greenback)" + _u + r"|\b(?:strong|stronger|firmer|firm) (?:us )?(?:dollar|usd|greenback)", ("USD",)),
    ("la baisse du dollar", r"(?:us dollar|\bdollar|\busd\b|greenback)" + _d + r"|\b(?:weak|weaker|softer|soft) (?:us )?(?:dollar|usd|greenback)", ("USD",)),
    ("la hausse du pétrole", r"(?:\boil\b|crude)" + _u, ("WTI",)),
    ("la baisse du pétrole", r"(?:\boil\b|crude)" + _d, ("WTI",)),
    ("la faiblesse du yen", r"\byen" + _d, ("JPY",)),
    ("l'inflation", r"\binflation|\bcpi\b|\bpce\b|\bppi\b", ()),
    ("les chiffres de l'emploi", r"payroll|\bnfp\b|jobless|unemployment|jobs (?:report|data)|labou?r market", ()),
    ("les chiffres de croissance", r"\bgdp\b|\bpmi\b|\bism\b|retail sales|economic growth|recession", ()),
    ("les décisions de l'OPEP", r"\bopec", ()),
    ("les stocks d'énergie", r"inventor|stockpile|rig count", ()),
    ("l'offre et la demande", r"\bsupply\b|\bdemand\b|shortage|\bglut\b|oversupply", ()),
    ("la situation en Chine", r"\bchina\b|chinese|beijing|\bpboc\b", ()),
    ("la météo", r"\bweather\b|\bcold\b|\bwinter\b|drought|\bfrost\b|hurricane", ()),
    ("les prises de bénéfices", r"profit[- ]taking|taking profits?", ()),
    ("l'intelligence artificielle", r"\bai\b|artificial intelligence|nvidia|chipmaker", ()),
    ("les résultats d'entreprises", r"\bearnings\b|profit warning", ()),
    ("les volumes creux de fin d'année", r"thin (?:trading|liquidity|volume)|holiday[- ]thinned|year-end flows", ()),
]
_TH = [(t, re.compile(p), x) for t, p, x in THEMES]


def tags(title):
    """Actifs cités, dans l'ordre du titre."""
    low = title.lower()
    usd = _OTHER.sub(lambda m: "x" * len(m.group()), low)
    hit = [(m.start(), k) for k, p in _AS.items() for m in [p.search(usd if k == "USD" else low)] if m]
    return [k for _, k in sorted(hit)]


def reasons(txt, subj=None):
    """Raisons citées, dites en français."""
    low = _PAIR.sub(" ", txt.lower())
    if subj != "USD":
        low = _OTHER.sub("", low)
    out = [t for t, p, x in _TH if subj not in x and p.search(low)]
    if "la hausse du dollar" in out and "la baisse du dollar" in out:
        out = [t for t in out if "du dollar" not in t]
    for part in re.split(r"[,;:]", low):
        h, s = _HARD.search(part), _SOFT.search(part)
        if bool(h) != bool(s):
            for b, p in _BANKS.items():
                if re.search(p, part):
                    out.insert(0, f"{b} attendue plus {'dure' if h else 'souple'}")
                    break
    if len(out) > 1 and "les tensions géopolitiques" in out and any("Moyen-Orient" in t or "Ukraine" in t for t in out):
        out.remove("les tensions géopolitiques")
    return list(dict.fromkeys(out))[:3]


def read(title, desc=""):
    """-> {"tags", "s": actif principal, "d": sens (+1, -1, 0), "why": raisons citées dans le sens du mouvement}."""
    tg = tags(title)
    low = title.lower()
    if not tg:
        return {"tags": [], "s": None, "d": 0, "why": []}
    s = tg[0]
    main = _AGAINST.sub("", low) or low
    pos = _AS[s].search(_OTHER.sub(lambda m: "x" * len(m.group()), low) if s == "USD" else low).start()
    o = _ELSE.search(low)
    if (o and o.start() < pos) or "according to fxstreet data" in low:
        return {"tags": tg[:4], "s": None, "d": 0, "why": []}
    m = _DIR.search(main, min(pos, len(main)))
    d = 0 if not m else 1 if m.group("u") else -1
    if s == "US10Y" and "yield" not in low:  # une obligation qui monte, c'est un taux qui baisse
        d = -d
    why = reasons(main, s)
    if not why and desc:  # le résumé, seulement après un mot qui introduit une cause
        for sent in re.split(r"(?<=[.!?])\s+", desc.lower())[:3]:
            sent = _AGAINST.sub("", sent)
            k = _LINK.search(sent)
            if k:
                why = reasons(sent[k.start():], s)
            if why:
                break
    return {"tags": tg[:4], "s": s, "d": d, "why": why}
