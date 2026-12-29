"""Mises à jour automatiques depuis le dépôt GitHub.

Le numéro de version et la liste des fichiers sont dans release.json. Une nouvelle version est téléchargée en entier,
essayée dans un dossier à part, puis seulement installée ; l'ancienne est gardée et remise si la nouvelle ne démarre pas.
Seuls les fichiers de code sont remplacés : config.json, edge.db et sauvegardes ne sont jamais touchés.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~/Library/Application Support/MacroEdgeFinder")
URL = os.environ.get("MEF_UPDATE_URL", "https://codeload.github.com/raphaelmodels/macro-edge-finder/tar.gz/refs/heads/main")
NAME = re.compile(r"^(static/)?[a-z_]+\.(py|html|css|js|json)$")
PRIVATE = {"config.json", "maj.json"}
OLD, STATE = os.path.join(HERE, "version_precedente"), os.path.join(HERE, "maj.json")


def enabled():
    """Seulement pour l'app installée, jamais pour une copie de travail."""
    return "MEF_UPDATE_URL" in os.environ or os.path.realpath(HERE) == os.path.realpath(HOME)


def release(folder=HERE):
    with open(os.path.join(folder, "release.json"), encoding="utf-8") as f:
        return json.load(f)


def _state(new=None):
    if new is not None:
        with open(STATE, "w") as f:
            json.dump(new, f)
        return new
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def names(rel):
    """Fichiers d'une version, noms vérifiés : rien hors du dossier de l'app, aucun fichier privé."""
    out = [*rel["files"], "release.json"]
    if not all(isinstance(n, str) and NAME.match(n) and n not in PRIVATE for n in out) or "app.py" not in out:
        raise ValueError("liste de fichiers refusée")
    return out


def fetch(timeout=8):
    """Télécharge la dernière version. -> (release, {nom: contenu}) ou None s'il n'y a rien de plus récent."""
    import sources  # mêmes certificats que le reste de l'app
    with urllib.request.urlopen(URL, timeout=timeout, context=sources._CTX if URL.startswith("https") else None) as r:
        raw = r.read(20_000_001)
    if len(raw) > 20_000_000:
        raise ValueError("archive trop lourde")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as t:
        for m in t:
            n = m.name.split("/", 1)[-1]
            if m.isfile() and m.size < 5_000_000 and NAME.match(n):
                files[n] = t.extractfile(m).read()
    if "release.json" not in files:
        return None
    rel = json.loads(files["release.json"])
    if not isinstance(rel.get("version"), int) or rel["version"] <= release()["version"] or rel["version"] in _state().get("refusees", []):
        return None
    return rel, {n: files[n] for n in names(rel)}


def _write(folder, files):
    for n, b in files.items():
        p = os.path.join(folder, n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "wb") as f:
            f.write(b)
        os.replace(p + ".tmp", p)


def refuse(version):
    s = _state()
    _state({"refusees": sorted({*s.get("refusees", []), version})})


def install(rel, files):
    """Essaie la nouvelle version à part, puis remplace l'ancienne. -> True si installée."""
    with tempfile.TemporaryDirectory() as tmp:
        _write(tmp, files)
        env = {**os.environ, "MEF_DATA": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        p = subprocess.run([sys.executable, os.path.join(tmp, "app.py"), "--check"], env=env, cwd=tmp, timeout=60,
                           capture_output=True, text=True)
        if p.returncode or "check-ok" not in p.stdout:
            print("Mise à jour refusée, elle ne démarre pas :", p.stderr[-1500:])
            refuse(rel["version"])
            return False
    shutil.rmtree(OLD, ignore_errors=True)
    for n in names(release()):
        os.makedirs(os.path.dirname(os.path.join(OLD, n)), exist_ok=True)
        shutil.copy(os.path.join(HERE, n), os.path.join(OLD, n))
    # à partir d'ici, un arrêt brutal ou un plantage remet l'ancienne version au prochain lancement
    _state({**_state(), "essai": rel["version"], "lancements": 0})
    try:
        _write(HERE, files)
    except OSError:
        rollback()
        raise
    return True


def rollback():
    v = _state().get("essai")
    _write(HERE, {n: open(os.path.join(OLD, n), "rb").read() for n in names(release(OLD))})
    _state({k: x for k, x in _state().items() if k == "refusees"})
    if v:
        refuse(v)


def starting():
    """Appelé au démarrage. -> True si l'ancienne version vient d'être remise (il faut relancer)."""
    s = _state()
    if "essai" not in s:
        return False
    if s.get("lancements", 0) >= 1:
        print("La dernière mise à jour n'a pas démarré : retour à la version précédente.")
        rollback()
        return True
    _state({**s, "lancements": 1})
    return False


def confirmed():
    """La nouvelle version a servi la page : on la garde."""
    s = _state()
    if "essai" in s:
        _state({k: x for k, x in s.items() if k == "refusees"})


def restart(*extra):
    keep = [a for a in sys.argv[1:] if a not in ("--reload",)]
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, os.path.join(HERE, "app.py"), *keep, *extra])
