#!/usr/bin/env python3
"""Macro Edge Finder : application locale. Lancer avec  python3 app.py  (aucune installation nécessaire)."""
import json
import math
import os
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if sys.version_info < (3, 9):
    sys.exit("Python 3.9 ou plus récent est nécessaire : https://www.python.org/downloads/")

import ai
import desk
import feeds
import model
import press
import reports
import sources
import terminal
import updater
import validation

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("MEF_DATA", HERE)
PORT = int(os.environ.get("MEF_PORT", "8765"))
RELEASE = updater.release()
VERSION = RELEASE["version"]
SCHEMA = 3  # à augmenter quand le format des données mises en cache change
STATIC = {"/": "index.html", "/index.html": "index.html", "/style.css": "style.css", "/core.js": "core.js",
          "/market.js": "market.js", "/desk.js": "desk.js", "/bpcve.js": "bpcve.js", "/memo.js": "memo.js", "/term.js": "term.js", "/why.js": "why.js", "/ai.js": "ai.js", "/guide.js": "guide.js", "/report.js": "report.js"}
IDLE_EXIT = 15 * 60  # l'app se ferme seule 15 min après la fermeture de la fenêtre

# source : (fonction, fraîcheur en secondes, libellé)
def any_rates():
    """Myfxbook d'abord ; s'il refuse, les taux relevés sur les sites des banques centrales et déposés avec le weekly."""
    try:
        return sources.fetch_rates()
    except sources.SourceError:
        t = (STORE.data.get("weekly_ai") or {}).get("taux")
        if t:
            return t
        raise


SOURCES = {
    "weekly_ai": (lambda: reports.fetch(), 30 * 60, "Weekly et taux directeurs relevés par Claude"),
    "prices": (lambda: sources.fetch_prices(), 60, "Prix (Yahoo Finance)"),
    "weekly": (lambda: sources.fetch_weekly(), 12 * 3600, "Historique 10 ans (Yahoo Finance)"),
    "sentiment": (lambda: sources.fetch_sentiment(), 15 * 60, "Sentiment retail (Myfxbook)"),
    "calendar": (lambda: sources.fetch_calendar(), 10 * 60, "Chiffres réels et semaines suivantes (Myfxbook)"),
    "ff": (lambda: sources.fetch_ff(), 65 * 60, "Calendrier éco (Forex Factory)"),
    "rates": (lambda: any_rates(), 3 * 3600, "Taux directeurs (Myfxbook, sinon banques centrales)"),
    "ctl": (lambda: sources.fetch_ctl(CONFIG.get("fred_api_key", "")), 6 * 3600, "Actions, taux, pétrole, VIX (FRED), pour contrôle"),
    "ecb": (lambda: sources.fetch_ecb(), 6 * 3600, "Cours officiels des devises (BCE), pour contrôle"),
    "cot": (lambda: sources.fetch_cot(), 6 * 3600, "COT (CFTC)"),
    "oecd": (lambda: sources.fetch_oecd(), 12 * 3600, "Inflation, chômage, PIB (OCDE)"),
    "fred": (lambda: sources.fetch_fred(CONFIG.get("fred_api_key", "")), 6 * 3600, "Rendements, crédit (FRED)"),
    "surprises": (lambda: sources.fetch_surprises(), 12 * 3600, "Réel vs consensus (Myfxbook)"),
    "univ": (lambda: feeds.fetch_univ(), 10 * 60, "Indices, matières premières, taux (Yahoo Finance)"),
    "intra": (lambda: feeds.fetch_intra(), 2 * 60, "Devises sur 24 h (Yahoo Finance)"),
    "hourly": (lambda: feeds.fetch_hourly(), 30 * 60, "Devises heure par heure (Yahoo Finance)"),
    "fedfut": (lambda: feeds.fetch_fedfut(), 15 * 60, "Futures Fed funds (Yahoo Finance)"),
    "news": (lambda: feeds.fetch_news(STORE.data.get("news")), 10 * 60, "Presse (WSJ, ING Think, Investing.com, MarketWatch, FXStreet, OilPrice, investingLive, banques centrales)"),
    "long": (lambda: feeds.fetch_long(STORE.data.get("long")), 12 * 3600, "Saisonnalité 10 ans (Yahoo Finance)"),
}
TERMINAL = ("univ", "intra", "hourly", "fedfut", "news", "long", "weekly_ai", "ecb", "ctl")  # n'entrent pas dans le score : pas de recalcul du modèle


def save_config():
    p = os.path.join(DATA, "config.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(CONFIG, f, indent=2, ensure_ascii=False)
    os.chmod(p + ".tmp", 0o600)  # contient des clés : lisible par toi seul
    os.replace(p + ".tmp", p)


def load_config():
    try:
        with open(os.path.join(DATA, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CONFIG = load_config()


def weights():
    w = CONFIG.get("weights") or {}
    return {k: float(w.get(k, d)) for k, d in model.DEFAULT_WEIGHTS.items()}


class Store:
    """Cache persistant : l'app redémarre avec les dernières données connues."""

    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("create table if not exists cache(k text primary key, t real, v text)")
        self.db.execute("create table if not exists snap(d text primary key, v text)")
        self.data, self.t = {}, {}
        for k, t, v in self.db.execute("select k,t,v from cache"):
            self.data[k], self.t[k] = json.loads(v), t
        self.err, self.busy, self.retry, self.fails, self.force = {}, set(), {}, {}, set()
        self.db.execute("create table if not exists meta(k text primary key, v text)")
        old = self.db.execute("select v from meta where k='schema'").fetchone()
        if self.data and (not old or old[0] != str(SCHEMA)):  # format des sources modifié : tout relire
            self.force = {"cot"} if old and old[0] == "2" else set(self.data)
        self.db.execute("insert or replace into meta values('schema',?)", (str(SCHEMA),))
        was = self.db.execute("select v from meta where k='app'").fetchone()
        if not was or was[0] != str(VERSION):  # nouvelle version : relire tout de suite ce que les nouvelles pages utilisent
            self.force |= {k for k in self.data if k in TERMINAL}
        self.db.execute("insert or replace into meta values('app',?)", (str(VERSION),))
        self.db.commit()

    def put(self, k, v):
        with self.lock:
            self.data[k], self.t[k] = v, time.time()
            self.err.pop(k, None)
            self.fails[k] = 0
            self.db.execute("insert or replace into cache values(?,?,?)", (k, self.t[k], json.dumps(v)))
            self.db.commit()

    def fail(self, k, msg):
        with self.lock:
            self.err[k] = msg
            self.fails[k] = self.fails.get(k, 0) + 1
            self.retry[k] = time.time() + max(600 if k == "ff" else 0, min(3600, 60 * 2 ** (self.fails[k] - 1)))

    def snaps(self):
        with self.lock:
            return {d: json.loads(v) for d, v in self.db.execute("select d,v from snap")}

    def snapshot(self, v):
        with self.lock:
            self.db.execute("insert or replace into snap values(?,?)", (date.today().isoformat(), json.dumps(v)))
            self.db.commit()


STORE = None
NOTES = None
STATE = {"board": None, "ver": 0, "val": None, "val_err": None, "seen": time.monotonic()}
WAKE = threading.Event()
BUILD = threading.Lock()
AILOCK = threading.Lock()


def rebuild():
    with BUILD:
        with STORE.lock:
            data = dict(STORE.data)
        try:
            b = model.build(data, weights())
        except Exception:
            traceback.print_exc()
            STATE["calc_err"] = "calcul impossible avec les données reçues (détail dans le Terminal)"
            return
        STATE["calc_err"] = None
        try:
            STATE["ann"], STATE["cal"] = desk.build(data)
            STATE["ver"] += 1
        except Exception:
            traceback.print_exc()
        if b:
            STATE["board"], STATE["ver"] = b, STATE["ver"] + 1
            # instantané quotidien pour le suivi forward : jours ouvrés, avec assez de piliers
            if date.today().weekday() < 5 and min(x["cover"] for x in b["ccy"].values()) >= 0.6:
                v = model.usd_values(data["prices"]["q"])
                lv = {c: math.log(x) for c, x in v.items()}
                STORE.snapshot({"s": {c: b["ccy"][c]["C"] for c in model.CCY}, "v": lv})


TERM, TLOCK, CANDLES = {}, threading.Lock(), {}


def term():
    """Pages de marché : calculées à la demande, une seule fois par changement de données."""
    ver = f"{STATE.get('tver', 0)}.{STATE['ver']}.{date.today()}"
    with TLOCK:
        if TERM.get("ver") != ver:
            with STORE.lock:
                data = dict(STORE.data)
            TERM["body"] = json.dumps({"ver": ver, "ctl": terminal.control(data), "ton": press.tone((data.get("news") or {}).get("items") or [], time.time()), "rep": {k: (data.get("weekly_ai") or {}).get(k) for k in ("index", "last")}, **terminal.build(data, STATE["board"])}, allow_nan=False).encode()
            TERM["ver"] = ver
        return TERM["body"]


def candles(key, tf):
    k, now = (key, tf), time.time()
    if k not in CANDLES or now - CANDLES[k][0] > 60:
        if len(CANDLES) > 60:
            CANDLES.clear()
        CANDLES[k] = (now, feeds.candles(key, tf))
    return CANDLES[k][1]


def revalidate():
    try:
        with STORE.lock:
            d = dict(STORE.data)
        if d.get("weekly") and d.get("cot"):
            wk = {c: d["weekly"]["q"][c] for c in sources.FX}
            STATE["val"] = validation.run(wk, d["cot"], (d.get("fred") or {}).get("y10"))
            STATE["val_err"] = None
    except Exception:
        traceback.print_exc()
        STATE["val_err"] = "test historique impossible (détail dans le Terminal)"


def refresh(k):
    try:
        STORE.put(k, SOURCES[k][0]())
        if k in TERMINAL:
            STATE["tver"] = STATE.get("tver", 0) + 1
            if k == "weekly_ai" and "rates" not in STORE.data:
                with STORE.lock:
                    STORE.force.add("rates")
                WAKE.set()
            return
        rebuild()
        if k in ("weekly", "cot", "fred"):
            revalidate()
    except sources.SourceError as e:
        STORE.fail(k, str(e))
    except Exception as e:
        traceback.print_exc()
        STORE.fail(k, f"erreur inattendue ({type(e).__name__})")
    finally:
        with STORE.lock:
            STORE.busy.discard(k)


def look_for_update():
    """Pendant que l'app tourne : signale une nouvelle version, l'installation attend un clic."""
    STATE["upd_t"] = time.time()
    try:
        STATE["upd"] = updater.fetch(20)
        STATE["upd_err"] = None
    except Exception as e:
        STATE["upd_err"] = f"GitHub ne répond pas ({type(e).__name__})"
    STATE["upd_busy"] = False


def scheduler():
    while True:
        now = time.time()
        if updater.enabled() and not STATE.get("upd_busy") and now - STATE.get("upd_t", 0) > 1800:
            STATE["upd_busy"] = True
            threading.Thread(target=look_for_update, daemon=True).start()
        idle = time.monotonic() - STATE["seen"]
        if idle > IDLE_EXIT and "--serve" not in sys.argv:
            os._exit(0)
        if idle < 180:  # fenêtre fermée : on n'interroge plus les sites
            for k, (_, ttl, _) in SOURCES.items():
                with STORE.lock:
                    due = k not in STORE.busy and (k in STORE.force or (
                        now - STORE.t.get(k, 0) > ttl and now > STORE.retry.get(k, 0)))
                    if due:
                        STORE.force.discard(k)
                        STORE.busy.add(k)
                if due:
                    threading.Thread(target=refresh, args=(k,), daemon=True).start()
        WAKE.wait(5)
        WAKE.clear()


def status():
    now, out = time.time(), []
    with STORE.lock:
        for k, (_, ttl, lab) in SOURCES.items():
            t, v = STORE.t.get(k), STORE.data.get(k)
            warn = v.get("warn", []) if isinstance(v, dict) and isinstance(v.get("warn"), list) else []
            out.append({"id": k, "label": lab, "t": t, "ttl": ttl, "err": STORE.err.get(k), "busy": k in STORE.busy,
                        "warn": warn, "state": "attente" if t is None and not STORE.err.get(k) else
                        "absent" if t is None else "ancien" if now - t > ttl * 3 + 120 else "ok"})
    return out


def payload():
    snaps = STORE.snaps()
    u = STATE.get("upd")
    return {"app": {"version": VERSION, "auto": updater.enabled(), "busy": bool(STATE.get("upd_busy")), "err": STATE.get("upd_err"),
                    "t": STATE.get("upd_t"), "new": {"version": u[0]["version"], "notes": u[0].get("notes", [])} if u else None},
            "ai": ai.status(CONFIG), "ver": STATE["ver"], "tver": STATE.get("tver", 0), "now": time.time(), "board": STATE["board"], "status": status(),
            "calendar": STATE.get("cal"), "ann": STATE.get("ann") or [], "weights": weights(), "defaults": model.DEFAULT_WEIGHTS,
            "pillars": {k: {"block": b, "name": n} for k, (b, n, _) in model.PILLARS.items()},
            "ipillars": {k: n for k, (_, n, _) in model.IDX_PILLARS.items()} | model.IDX_LT,
            "val": STATE["val"], "val_err": STATE["val_err"], "calc_err": STATE.get("calc_err"),
            "forward": {"days": len(snaps), "since": min(snaps) if snaps else None,
                        "h": [validation.forward(snaps, h) for h in (7, 28)]}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def ok_host(self):
        # refuse les requêtes venues d'un autre site (la clé et les réglages restent locaux)
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        return host in ("127.0.0.1", "localhost") and (not origin or origin.split("//")[-1].split(":")[0] in ("127.0.0.1", "localhost"))

    def do_GET(self):
        if not self.ok_host():
            return self.send(403, {"error": "refusé"})
        if self.path == "/api/state":
            if time.monotonic() - STATE["seen"] > 170:
                WAKE.set()
            STATE["seen"] = time.monotonic()
            self.send(200, payload())
            if not STATE.get("confirmed"):
                STATE["confirmed"] = True
                updater.confirmed()
            return
        if self.path == "/api/term":
            try:
                return self.send(200, term())
            except Exception:
                traceback.print_exc()
                return self.send(500, {"error": "calcul du terminal impossible (détail dans app.log)"})
        if self.path.startswith("/api/chart?"):
            q = dict(urllib.parse.parse_qsl(self.path.split("?", 1)[1]))
            if not feeds.symbol(q.get("s", "")) or q.get("tf") not in feeds.TF:
                return self.send(400, {"error": "actif inconnu"})
            try:
                return self.send(200, candles(q["s"], q["tf"]))
            except sources.SourceError as e:
                return self.send(502, {"error": str(e)})
        if self.path.startswith("/api/report?"):
            w = dict(urllib.parse.parse_qsl(self.path.split("?", 1)[1])).get("w", "")
            try:
                r = (STORE.data.get("weekly_ai") or {}).get("last")
                return self.send(200, r if r and r.get("semaine") == w else reports.one(w))
            except (sources.SourceError, ValueError) as e:
                return self.send(502, {"error": str(e)})
        if self.path == "/api/notes":
            return self.send(200, NOTES.all())
        if self.path == "/api/ping":
            return self.send(200, {"app": "macro-edge-finder", "version": VERSION})
        if self.path in STATIC:
            name = STATIC[self.path]
            kind = {"html": "text/html", "css": "text/css", "js": "text/javascript"}[name.rsplit(".", 1)[1]]
            with open(os.path.join(HERE, "static", name), "rb") as f:
                return self.send(200, f.read(), kind + "; charset=utf-8")
        self.send(404, {"error": "introuvable"})

    def do_POST(self):
        if not self.ok_host() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send(403, {"error": "refusé"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > (20_000_000 if self.path == "/api/restore" else 500_000):
                self.close_connection = True
                return self.send(413, {"error": "fiche trop longue"})
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send(400, {"error": "requête illisible"})
        if self.path in ("/api/note", "/api/note/delete", "/api/restore"):
            try:
                if self.path == "/api/restore":
                    return self.send(200, {"n": NOTES.load(body)})
                if self.path == "/api/note":
                    NOTES.put(body.get("kind"), body.get("id"), body.get("v"))
                else:
                    NOTES.delete(body.get("kind"), body.get("id"))
                return self.send(200, {"ok": True})
            except (ValueError, AttributeError):
                return self.send(400, {"error": "fiche invalide"})
        if self.path == "/api/weights":
            try:
                w = {k: min(100.0, max(0.0, float(body[k]))) for k in model.DEFAULT_WEIGHTS}
            except (KeyError, TypeError, ValueError):
                return self.send(400, {"error": "poids invalides"})
            CONFIG["weights"] = w
            save_config()
            rebuild()
            return self.send(200, payload())
        if self.path == "/api/ai/set":
            m, key = body.get("mode"), body.get("key")
            if m not in ("api", "claude", "") or (key is not None and not (isinstance(key, str) and 20 <= len(key.strip()) <= 300)):
                return self.send(400, {"error": "clé au mauvais format"})
            if key:
                CONFIG["anthropic_api_key"] = key.strip()
            if body.get("forget"):
                CONFIG.pop("anthropic_api_key", None)
            if body.get("model") in ai.MODELS:
                CONFIG["ai_model"] = body["model"]
            CONFIG["ai_mode"] = m
            save_config()
            return self.send(200, ai.status(CONFIG))
        if self.path in ("/api/ai", "/api/ai/prompt"):
            ctx, q = body.get("ctx"), str(body.get("q") or "")
            try:
                if not isinstance(ctx, dict):
                    raise ai.AIError("contexte manquant")
                if self.path.endswith("prompt"):
                    return self.send(200, {"text": ai.SYSTEM + "\n\n" + ai.prompt(body.get("task"), ctx, q)})
                if "paste" in body:
                    return self.send(200, ai.parse(str(body["paste"])))
                if not AILOCK.acquire(blocking=False):
                    raise ai.AIError("une recherche est déjà en cours, attends qu'elle finisse")
                try:
                    return self.send(200, ai.ask(CONFIG, body.get("task"), ctx, q))
                finally:
                    AILOCK.release()
            except ai.AIError as e:
                return self.send(400, {"error": str(e)})
        if self.path == "/api/refresh":
            # relance immédiate, sauf pour ce qui a moins d'une minute (et les 43 pages d'indicateurs : 1 h)
            with STORE.lock:
                STORE.force |= {k for k in SOURCES
                                if time.time() - STORE.t.get(k, 0) > (3600 if k in ("surprises", "ff") else 60)
                                and not (k == "ff" and time.time() < STORE.retry.get(k, 0))}
            STATE["upd_t"] = 0
            WAKE.set()
            return self.send(200, {"ok": True})
        if self.path == "/api/update":
            u = STATE.get("upd")
            if not u:
                return self.send(400, {"error": "aucune mise à jour en attente"})
            try:
                ok = updater.install(*u)
            except Exception:
                traceback.print_exc()
                ok = False
            if not ok:
                STATE["upd"] = None
                return self.send(500, {"error": "la mise à jour a échoué, ta version actuelle est intacte"})
            self.send(200, {"ok": True})

            def again():
                STORE.lock.acquire()  # laisse finir une écriture en cours
                updater.restart("--reload")
            threading.Timer(0.4, again).start()
            return
        if self.path == "/api/quit":
            self.send(200, {"ok": True})
            threading.Timer(0.3, lambda: os._exit(0)).start()
            return
        self.send(404, {"error": "introuvable"})


def open_window():
    url = f"http://127.0.0.1:{PORT}/"
    chrome = "/Applications/Google Chrome.app"
    if sys.platform == "darwin" and os.path.exists(chrome):
        import subprocess
        # fenêtre dédiée, sans barre d'adresse
        if subprocess.run(["open", "-na", "Google Chrome", "--args", f"--app={url}"]).returncode == 0:
            return
    webbrowser.open(url)


def running():
    """Version de l'app déjà ouverte sur ce port, 0 si aucune."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=3) as r:
            j = json.loads(r.read())
        return j.get("version", 1) if j.get("app") == "macro-edge-finder" else 0
    except (OSError, ValueError):
        return 0


def stop_running():
    import urllib.request
    if running():
        try:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/api/quit", b"{}",
                                                          {"Content-Type": "application/json"}), timeout=3).read()
        except OSError:
            pass
        time.sleep(1)


def install_mac():
    """Crée « Macro Edge Finder.app » sur le Bureau, avec une copie des fichiers dans Application Support."""
    import shutil
    if sys.platform != "darwin":
        sys.exit("--installer ne fonctionne que sur Mac.")
    dest = os.path.expanduser("~/Library/Application Support/MacroEdgeFinder")
    os.makedirs(os.path.join(dest, "static"), exist_ok=True)
    stop_running()  # une ancienne version encore ouverte garderait la place
    for f in updater.names(RELEASE):
        shutil.copy(os.path.join(HERE, f), os.path.join(dest, f))
    if not os.path.exists(os.path.join(dest, "config.json")) and os.path.exists(os.path.join(HERE, "config.json")):
        shutil.copy(os.path.join(HERE, "config.json"), dest)
    app = os.path.expanduser("~/Desktop/Macro Edge Finder.app")
    os.makedirs(os.path.join(app, "Contents/MacOS"), exist_ok=True)
    with open(os.path.join(app, "Contents/Info.plist"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>'
                "<key>CFBundleName</key><string>Macro Edge Finder</string>"
                "<key>CFBundleIdentifier</key><string>local.macro-edge-finder</string>"
                "<key>CFBundleExecutable</key><string>run</string>"
                "<key>CFBundlePackageType</key><string>APPL</string><key>LSUIElement</key><true/></dict></plist>")
    run = os.path.join(app, "Contents/MacOS/run")
    with open(run, "w") as f:
        f.write(f'#!/bin/bash\ncd "{dest}"\nexec "{sys.executable}" app.py >> app.log 2>&1\n')
    os.chmod(run, 0o755)
    print("C'est fait : double-clique sur « Macro Edge Finder » sur ton Bureau.")


def detach():
    """L'icône du Bureau ne fait que lancer le serveur puis se termine : sinon macOS la croit bloquée au clic suivant."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "__CFBundleIdentifier"}
    with open(os.path.join(DATA, "app.log"), "ab") as log:
        subprocess.Popen([sys.executable, os.path.join(HERE, "app.py"), *sys.argv[1:], "--detached"], cwd=HERE, env=env,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def newer():
    """L'app reste ouverte un moment après la fenêtre : un clic sur l'icône doit quand même installer une nouvelle version."""
    if not updater.enabled():
        return False
    try:
        return bool(updater.fetch(4))
    except Exception:
        return False


def only_one():
    """Verrou de démarrage : deux clics rapprochés ne doivent pas lancer (ni mettre à jour) l'app deux fois."""
    try:
        import fcntl
    except ImportError:
        return True
    f = open(os.path.join(DATA, "demarrage.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main():
    global STORE, NOTES
    if "--installer" in sys.argv:
        return install_mac()
    if "--check" in sys.argv:  # essai d'une mise à jour avant de l'installer
        STORE = Store(":memory:")
        NOTES = desk.Notes(STORE)
        json.dumps([payload(), NOTES.all()], allow_nan=False)
        term()
        if not all(os.path.exists(os.path.join(HERE, "static", x)) for x in STATIC.values()):
            sys.exit("fichier de page manquant")
        return print("check-ok")
    if updater.enabled() and "--serve" not in sys.argv and "--detached" not in sys.argv:
        return detach()
    v = running()
    if v == VERSION and not newer():
        print("L'app tourne déjà : j'ouvre la fenêtre.")
        return open_window()
    lock = only_one()
    if not lock:
        for _ in range(90):  # un autre lancement est en cours : il ouvrira la fenêtre
            time.sleep(1)
            if running():
                break
        return
    if updater.enabled() and updater.starting():
        updater.restart()
    if v:
        stop_running()
    if updater.enabled() and "--reload" not in sys.argv:
        try:
            u = updater.fetch(6)
            if u and updater.install(*u):
                print(f"Version {u[0]['version']} installée.")
                updater.restart()
        except Exception as e:  # hors ligne ou GitHub indisponible : on démarre avec la version actuelle
            print(f"Pas de mise à jour ({type(e).__name__}).")
        STATE["upd_t"] = time.time()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Le port {PORT} est occupé. Relance avec : MEF_PORT=8766 python3 app.py")
    srv.daemon_threads = True
    if lock is not True:
        lock.close()  # le port est pris : les lancements suivants verront l'app
    STORE = Store(os.path.join(DATA, "edge.db"))
    NOTES = desk.Notes(STORE)
    try:
        NOTES.backup(os.path.join(DATA, "sauvegardes"))
    except OSError:
        traceback.print_exc()
    threading.Thread(target=lambda: (rebuild(), revalidate(), scheduler()), daemon=True).start()
    if "--serve" not in sys.argv and "--reload" not in sys.argv:
        threading.Timer(0.6, open_window).start()
    print(f"Macro Edge Finder : http://127.0.0.1:{PORT}/   (Ctrl+C pour quitter)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
