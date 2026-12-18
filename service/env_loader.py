"""Chargeur .env minimaliste sans dépendance externe (stdlib uniquement).

Charge <racine>/.env sans écraser les variables d'environnement déjà définies dans le shell.
"""
import os
from pathlib import Path

_LOADED = False


def load_dotenv(root=None):
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    base = Path(root) if root else Path(__file__).resolve().parent.parent
    env_file = base / ".env"
    if not env_file.is_file():
        return
    home = str(Path.home())
    for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        v = v.replace("${HOME}", home).replace("$HOME", home)
        if v.startswith("~/") or v.startswith("~\\"):
            v = os.path.join(home, v[2:])
        if k and k not in os.environ:
            os.environ[k] = v
