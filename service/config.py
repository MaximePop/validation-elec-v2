"""Configuration commune des outils de validation-elec-v2 (chargée depuis .env puis variables VCE_*).

Aucune dépendance à un chemin machine codé en dur : copier .env.example en .env et adapter.
"""
import json
import os
from pathlib import Path

from env_loader import load_dotenv

SERVICE = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(SERVICE)
load_dotenv(RACINE)

TRAVAIL = os.path.join(RACINE, "rapports", "_travail")


def _env(nom, defaut):
    v = os.environ.get(nom, "").strip()
    return v or defaut


# Serveurs qui bloquent les clients automatisés (Gallica : défi Cloudflare, 403).
HOTES_SANS_ROBOT = {"gallica.bnf.fr", "www.jstor.org", "books.google.fr", "books.google.com"} | \
    {h.strip() for h in os.environ.get("VCE_HOTES_SANS_ROBOT", "").split(",") if h.strip()}


def sans_robot(url):
    from urllib.parse import urlsplit
    h = (urlsplit(url).hostname or "").lower()
    return any(h == x or h.endswith("." + x) for x in HOTES_SANS_ROBOT)


API = _env("VCE_API", "http://localhost:8081/api/dts").rstrip("/")
APP = _env("VCE_APP", "http://localhost:5175").rstrip("/")
APPS = [APP] + ([APP.replace("localhost", "127.0.0.1")] if "localhost" in APP else
                [APP.replace("127.0.0.1", "localhost")] if "127.0.0.1" in APP else [])
RECHERCHE_RACINE = _env("VCE_RECHERCHE", "http://localhost:5003").rstrip("/")
SEARCH = RECHERCHE_RACINE + "/api/1.0"
RECHERCHE = RECHERCHE_RACINE + "/api/dts"
ES = _env("VCE_ES", "http://localhost:9200").rstrip("/")

RACINE_PROJET = _env("VCE_RACINE", "")
DEPOTS = _env("VCE_DEPOTS", os.path.join(RACINE, "depots"))
SETTINGS = _env("VCE_SETTINGS", os.path.join(DEPOTS, "dots-vue-elec-settings"))
DOTS = _env("VCE_DOTS", "")
DOTS_DATA = os.path.join(DOTS, "data") if DOTS else ""
DOTS_VUE = _env("VCE_DOTS_VUE", "")
PUBLIC_DIR = _env("VCE_PUBLIC", os.path.join(DOTS_VUE, "public") if DOTS_VUE else "")
BASEX_BIN = _env("VCE_BASEX", "")
TRANSFORM = _env("VCE_TRANSFORM", os.path.join(TRAVAIL, "service", "transform"))
ETALON = _env("VCE_ETALON", os.path.join(RACINE, "etalon-elec"))
LOGS = _env("VCE_LOGS", os.path.join(RACINE, "rapports", "service"))
CACHE_DEPOTS = os.path.join(TRAVAIL, "depots-check")

SAXON = os.path.join(RACINE, "outils", "Saxon-HE-10.9.jar")
SCHEMA_ECOLE = os.path.join(RACINE, "outils", "schema-ecole")
AXE_JS = os.path.join(RACINE, "outils", "axe.min.js")
PROBLEMES = os.path.join(SERVICE, "PROBLEMES_A_DETECTER.md")

with open(os.path.join(RACINE, "corpus.json"), encoding="utf-8") as _f:
    CONF = json.load(_f)

ORG = CONF["organisation"].rstrip("/") + "/%s.git"
CORPUS = [c["id"] for c in CONF["corpus"]]
CORPUS_META = {c["id"]: c for c in CONF["corpus"]}
CORPUS_PUBLIES = [c["id"] for c in CONF["corpus"] if c.get("statut") == "publie"]
CORPUS_ACTIFS = [c["id"] for c in CONF["corpus"] if c.get("statut") in ("publie", "en-cours")]
STATUT = {c["id"]: c.get("statut", "inconnu") for c in CONF["corpus"]}
NOM = {c["id"]: c.get("nom", c["id"]) for c in CONF["corpus"]}
DEPOT = {c["id"]: c["depot"] for c in CONF["corpus"]}
BRANCHE = {c["depot"]: c["branche"] for c in CONF["corpus"]}
GITHUB = {c["depot"]: c.get("github", c["depot"]) for c in CONF["corpus"]}
BRANCHE[CONF["settings"]["depot"]] = CONF["settings"]["branche"]
ETALON_NOM = {c["id"]: c.get("etalon", c["id"]) for c in CONF["corpus"]}
ANCIEN_ID = {c["id"]: c.get("ancien_id") for c in CONF["corpus"] if c.get("ancien_id")}
SETTINGS_NOM = {c["id"]: c.get("settings", c["id"]) for c in CONF["corpus"]}


def depot_de(coll):
    return DEPOT.get(coll, coll)


def chemin_depot(coll, depots_dir=None):
    """Résout le dossier local d'un dépôt corpus (DEPOTS/<depot>, DEPOTS/<github> ou VCE_RACINE/<depot>)."""
    base = depots_dir or DEPOTS
    d = depot_de(coll)
    gh = GITHUB.get(d, d)
    candidats = [
        os.path.join(base, d),
        os.path.join(base, coll),
        os.path.join(base, gh),
    ]
    if RACINE_PROJET:
        candidats += [
            os.path.join(RACINE_PROJET, d),
            os.path.join(RACINE_PROJET, coll),
        ]
    for p in candidats:
        if p and os.path.isdir(p):
            return p
    return os.path.join(base, d)


def etalon_de(coll):
    return ETALON_NOM.get(coll, coll)


def branche_de(depot):
    return BRANCHE.get(depot, "migration")


def conf_de(coll):
    p = os.path.join(SETTINGS, SETTINGS_NOM.get(coll, coll) + ".conf.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def selectionner_corpus(arg_coll="", statut_defaut=None):
    """Résout --coll (liste séparée par virgules, 'publies', 'actifs', 'tous', ou vide)."""
    if arg_coll and arg_coll.lower() == "tous":
        return list(CORPUS)
    if not arg_coll:
        if statut_defaut:
            return [c["id"] for c in CONF["corpus"] if c.get("statut") in statut_defaut]
        return list(CORPUS)
    if arg_coll.lower() == "publies":
        return list(CORPUS_PUBLIES)
    if arg_coll.lower() == "actifs":
        return list(CORPUS_ACTIFS)
    ids = [x.strip() for x in arg_coll.split(",") if x.strip()]
    # Accepte aussi les anciens identifiants par compatibilité
    rev_ancien = {v: k for k, v in ANCIEN_ID.items()}
    res = []
    for x in ids:
        res.append(rev_ancien.get(x, x))
    return list(dict.fromkeys(res))
