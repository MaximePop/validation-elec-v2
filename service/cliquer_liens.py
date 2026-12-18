"""Suivre CHAQUE lien du corpus tel que dots-vue l'affiche, et vérifier qu'il n'aboutit pas à une erreur.

    python service/cliquer_liens.py --coll christofle
    python service/cliquer_liens.py --coll montferrand,cartulaires --app http://localhost:5175
    python service/cliquer_liens.py --coll bellelay --limit 20       # 20 unités par ressource, pour essayer
    python service/cliquer_liens.py --coll cartulaires --repartir    # oublier la passe interrompue

liens.py lit le HTML servi par DoTS et juge les liens sur leur forme ; ce script fait ce que fait un
lecteur : il ouvre les pages dans dots-vue, relève TOUS les liens affichés (texte, notes de bas de
page, apparat, index, page d'accueil et « À propos » du corpus), puis suit chacun.

1. PAGES OUVERTES : l'accueil du corpus, ses customRoutes, la page de chaque ressource, et chaque unité
   que dots-vue sait ouvrir (règle editByCiteType/editByLevel, reprise de liens.py). Les liens sont
   relevés APRÈS le rendu, donc après les réécritures de dots-vue, dans #article (sinon <main>), sans la
   coquille <aside id="aside"> de hteiml. Ne sont pas suivis : javascript:, mailto:, tel:.

2. LES CIBLES SONT SUIVIES (internes : une par forme ; externes : toutes)
     ancre        #x dans la même page : la cible id="x" ou name="x" doit exister dans la page affichée.
     interne      une page de dots-vue : ouverte dans un onglet. ✗ si la navigation échoue, si l'on est
                  renvoyé hors de /document/ (accueil), si le refId demandé n'est pas celui affiché,
                  si la page de document reste vide, si l'API répond 4xx/5xx pendant le chargement, ou
                  si l'ancre #x de l'URL n'existe pas dans la page. ⚠️ si seule la console a des erreurs.
                  Les URL qui ne diffèrent que par #x sont ouvertes une fois et toutes les ancres
                  vérifiées dans cette page.
     fichier      lien vers un fichier (pdf, image, xml, zip…) servi par dots-vue ou DoTS : une requête
                  HTTP ; ✗ si erreur, ou si l'on reçoit du HTML (fichier « avalé » par le routeur).
     externe      une requête HTTP GET (redirections suivies). ✗ : 404, 410, 5xx (sauf 503), nom de domaine ou
                  certificat en erreur, délai dépassé. ⚠️ : 401, 403, 429, 503 (serveurs qui refusent les
                  robots : à cliquer à la main). Résultats gardés d'un corpus à l'autre pendant 7 jours.

Reprise : la collecte et les résultats sont gardés dans rapports/_travail/clics/<corpus>.json ; une
passe interrompue reprend là où elle s'était arrêtée (--repartir pour tout refaire).

Rapport : rapports/clics_<date>.md (+ .json) : par corpus, pages ouvertes, liens relevés, cibles
suivies, puis chaque cible en défaut avec sa raison, son nombre d'occurrences (dont dans les notes),
le texte du lien et les pages où il se trouve. Code de sortie 1 si une cible est en ✗.
"""
import argparse
import collections
import datetime
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)


def options():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--api", default="", help="API DTS (défaut : VCE_API)")
    ap.add_argument("--app", default="", help="application dots-vue (défaut : VCE_APP)")
    ap.add_argument("--limit", type=int, default=0, help="unités ouvertes par ressource ; 0 = toutes (défaut)")
    ap.add_argument("--externes", type=int, default=8, help="requêtes externes en parallèle (défaut 8)")
    ap.add_argument("--max-par-hote", type=int, default=25, dest="max_par_hote",
                    help="liens externes interrogés au plus par hôte, répartis sur la liste (défaut 25 ; 0 = tous)")
    ap.add_argument("--par-hote", type=int, default=2, dest="par_hote",
                    help="requêtes simultanées au plus vers un même hôte (défaut 2)")
    ap.add_argument("--refus-hote", type=int, default=5, dest="refus_hote",
                    help="refus de suite (403, 429, 503, injoignable…) avant de ne plus interroger un hôte (défaut 5)")
    ap.add_argument("--delai-externes", type=int, default=3600, dest="delai_externes",
                    help="secondes au plus pour l'ensemble des liens externes (défaut 3600 ; 0 = sans limite)")
    ap.add_argument("--attente", type=int, default=1200, help="ms d'attente après le rendu d'une page")
    ap.add_argument("--repartir", action="store_true", help="ignorer la passe interrompue")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    return ap.parse_args()


A = options() if __name__ == "__main__" else None
if A and A.api:
    os.environ["VCE_API"] = A.api
if A and A.app:
    os.environ["VCE_APP"] = A.app
sys.path.insert(0, ICI)
from config import API, APP, CORPUS, TRAVAIL, conf_de, sans_robot     # noqa: E402
from dts import ressources, membres, echantillon            # noqa: E402
from liens import modele                                    # noqa: E402

CLICS = os.path.join(TRAVAIL, "clics")
CACHE_EXTERNES = os.path.join(CLICS, "_externes.json")
VALIDITE_EXTERNES = 7 * 86400
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 validation-corpus-elec")
RE_FICHIER = re.compile(r"\.(pdf|jpe?g|png|gif|tiff?|svg|webp|xml|zip|docx?|odt|xlsx?|csv|txt|mp3|mp4|json)$", re.I)
NE_PAS_SUIVRE = ("javascript:", "mailto:", "tel:", "data:")

RELEVE_JS = r"""
() => {
  const root = document.querySelector('#article') || document.querySelector('main') || document.body;
  const out = [];
  for (const a of root.querySelectorAll('a[href]')) {
    if (a.closest('.aside-noteref-parent') || a.closest('aside#aside')) continue;
    const raw = a.getAttribute('href');
    const note = !!a.closest('aside, .note, .notes, .footnote, .footnotes, [class*="note"], .app, [class*="apparat"]');
    out.push({href: raw, abs: a.href, texte: (a.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 80),
              note: note, ancre_ok: raw.startsWith('#') ? !!(document.getElementById(decodeURIComponent(raw.slice(1)))
                 || document.querySelector('[name="' + CSS.escape(decodeURIComponent(raw.slice(1))) + '"]')) : null});
  }
  return out;
}
"""

ETAT_PAGE_JS = r"""
ancres => {
  const art = document.querySelector('#article') || document.querySelector('main') || document.body;
  const byId = id => document.getElementById(id) || document.querySelector('[name="' + CSS.escape(id) + '"]');
  const err = [...document.querySelectorAll('[class*="error"],[class*="not-found"],[class*="notfound"]')]
      .filter(e => e.offsetParent !== null && e.textContent.trim()).map(e => e.textContent.trim().slice(0, 120));
  const article = document.querySelector('#article');
  return {path: location.pathname, refId: new URLSearchParams(location.search).get('refId'),
          texte: (art.innerText || '').trim().length,
          article: article ? (article.innerText || '').trim().length : -1,
          ancres: Object.fromEntries(ancres.map(x => [x, !!byId(x)])), erreurs_affichees: err.slice(0, 3)};
}
"""


def ecrire_json(chemin, donnees):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False)
    os.replace(tmp, chemin)


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


# --- requêtes HTTP (externes et fichiers) -------------------------------------------------------

def http(url, timeout=30):
    """(code, type de contenu, erreur) ; GET, redirections suivies, deux essais."""
    derniere = None
    for essai in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                r.read(2048)
                return r.status, r.headers.get("Content-Type", ""), None
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", "") if e.headers else "", None
        except ssl.SSLError as e:
            derniere = "certificat/SSL : %s" % e
        except urllib.error.URLError as e:
            derniere = "injoignable : %s" % e.reason
        except Exception as e:     # délai, connexion coupée
            derniere = "%s : %s" % (type(e).__name__, e)
        time.sleep(2)
    return None, "", derniere


def juger_externe(url):
    code, _, err = http(url)
    if code is None:
        return {"etat": "ko", "raison": err}
    if code < 400:
        return {"etat": "ok", "code": code}
    if code in (401, 403, 405, 429, 503, 999):
        return {"etat": "partiel", "code": code, "raison": "HTTP %d : le serveur refuse le robot, à cliquer à la main" % code}
    return {"etat": "ko", "code": code, "raison": "HTTP %d" % code}


REFUS = (401, 403, 405, 429, 503, 999)


def interroger_externes(urls, cache_ext, maintenant):
    """Interroger les liens externes sans bloquer la passe.

    - au plus --par-hote requêtes en même temps vers un même hôte (pas de rafale sur Gallica, Wikidata…) ;
    - un hôte qui a refusé le robot --refus-hote fois de suite n'est plus interrogé : ses autres liens sont
      « à cliquer à la main » (⚠️), sans attendre des milliers de refus ;
    - avancement affiché et cache écrit toutes les 250 réponses : une passe coupée garde ce qui est fait ;
    - au-delà de --delai-externes secondes, les liens pas encore interrogés restent non joués."""
    import threading
    from concurrent.futures import as_completed, TimeoutError as DelaiFutures
    par_hote = collections.defaultdict(list)
    for u in urls:
        if sans_robot(u):
            # Gallica & co : jamais interrogés (on se ferait bloquer) ; à cliquer à la main
            cache_ext[u] = {"etat": "partiel", "quand": maintenant,
                            "raison": "serveur qui bloque les robots : non interrogé, à cliquer à la main"}
            continue
        par_hote[urllib.parse.urlsplit(u).hostname or "?"].append(u)
    for h, v in par_hote.items():
        garde = echantillon(v, A.max_par_hote)
        for u in set(v) - set(garde):
            cache_ext[u] = {"etat": "par_forme", "quand": 0,
                            "raison": "hors échantillon : %d lien(s) de %s interrogé(s) sur %d" % (len(garde), h, len(v))}
        par_hote[h] = garde
    par_hote = {h: v for h, v in par_hote.items() if v}
    if not par_hote:
        ecrire_json(CACHE_EXTERNES, cache_ext)
        return
    print("  %d lien(s) externe(s) interrogé(s) après échantillonnage (%d par hôte au plus, %d hôte(s))"
          % (sum(len(v) for v in par_hote.values()), A.max_par_hote, len(par_hote)), flush=True)
    verrous = {h: threading.Semaphore(A.par_hote) for h in par_hote}
    refus = collections.Counter()
    abandon = set()
    lock = threading.Lock()

    def un(u):
        h = urllib.parse.urlsplit(u).hostname or "?"
        with verrous[h]:
            with lock:
                if h in abandon:
                    return u, {"etat": "partiel", "raison": "hôte %s : refuse le robot (%d refus de suite), "
                                                            "lien non interrogé, à cliquer à la main" % (h, refus[h])}
            r = juger_externe(u)
            with lock:
                if r.get("code") in REFUS or (r["etat"] == "ko" and r.get("code") is None):
                    refus[h] += 1
                    if refus[h] >= A.refus_hote:
                        abandon.add(h)
                else:
                    refus[h] = 0
            return u, r

    # entrelacer les hôtes : les premiers liens de chaque hôte d'abord
    ordre = [u for rang in range(max(len(v) for v in par_hote.values()))
             for v in par_hote.values() if rang < len(v) for u in [v[rang]]]
    p = ThreadPoolExecutor(max_workers=A.externes)
    futurs = [p.submit(un, u) for u in ordre]
    faits = 0
    try:
        for f in as_completed(futurs, timeout=A.delai_externes or None):
            u, r = f.result()
            cache_ext[u] = dict(r, quand=maintenant)
            faits += 1
            if faits % 250 == 0:
                print("  externes %d/%d (%d hôte(s) abandonné(s))" % (faits, len(ordre), len(abandon)), flush=True)
                ecrire_json(CACHE_EXTERNES, cache_ext)
    except DelaiFutures:
        print("  délai des liens externes atteint : %d/%d interrogés, le reste est non joué" % (faits, len(ordre)),
              flush=True)
    finally:
        p.shutdown(wait=False, cancel_futures=True)
        ecrire_json(CACHE_EXTERNES, cache_ext)
    if abandon:
        print("  hôtes non interrogés après refus répétés : %s" % ", ".join(sorted(abandon)), flush=True)


def juger_fichier(url):
    code, ctype, err = http(url, timeout=60)
    if code is None:
        return {"etat": "ko", "raison": err}
    if code >= 400:
        return {"etat": "ko", "code": code, "raison": "HTTP %d" % code}
    if "text/html" in ctype and not url.lower().endswith((".html", ".htm")):
        return {"etat": "ko", "code": code, "raison": "HTML reçu à la place du fichier (avalé par le routeur ?)"}
    return {"etat": "ok", "code": code}


# --- dots-vue -----------------------------------------------------------------------------------

class Lecteur:
    """Un seul Chromium : un onglet pour relever les liens, un autre pour suivre les cibles."""

    def __init__(self, p):
        self.navigateur = p.chromium.launch(headless=True)
        self.releve = self.navigateur.new_page(viewport={"width": 1400, "height": 1600})
        self.cible = self.navigateur.new_page(viewport={"width": 1400, "height": 1600})
        self.console, self.reponses = [], []
        # « Warning: … » = avertissement de développement de React (plugins de dots-vue), pas une erreur
        self.cible.on("console", lambda m: self.console.append(" ".join(m.text.split())[:200])
                      if m.type == "error" and not m.text.startswith("Warning:") else None)
        self.cible.on("response", self._reponse)
        self.demarre = False
        self.ouvertes = 0

    def _reponse(self, r):
        try:
            if r.status >= 400 and "favicon" not in r.url:
                self.reponses.append("%d %s" % (r.status, r.url[:160]))
        except Exception:
            pass

    def ouvrir_releve(self, chemin, ref=None):
        """Ouvre une page dans l'onglet de relevé (routeur Vue si l'application tourne déjà)."""
        # l'application garde en mémoire tout ce qu'elle a affiché : sur les cartulaires, un seul
        # onglet est monté à 10 Go et la machine a manqué de mémoire. Onglet neuf toutes les 100 pages.
        self.ouvertes += 1
        if self.ouvertes % 100 == 0:
            self.releve.close()
            self.releve = self.navigateur.new_page(viewport={"width": 1400, "height": 1600})
            self.demarre = False
        page = self.releve
        if self.demarre:
            pousse = page.evaluate(
                "p => { const a = document.querySelector('#app')?.__vue_app__;"
                " if (!a) return false; a.config.globalProperties.$router.push(p); return true }", chemin)
            if not pousse:
                page.goto(APP + chemin, wait_until="networkidle", timeout=180000)
            page.wait_for_load_state("networkidle", timeout=180000)
        else:
            page.goto(APP + chemin, wait_until="networkidle", timeout=180000)
            self.demarre = True
        if ref:
            page.wait_for_function("r => new URLSearchParams(location.search).get('refId') === r",
                                   arg=ref, timeout=60000)
        page.wait_for_timeout(A.attente)
        return page.evaluate(RELEVE_JS)

    def suivre(self, url, ancres):
        """Ouvre une cible interne dans un onglet neuf (comme un lecteur qui clique) et la juge."""
        self.console.clear()
        self.reponses.clear()
        voulu = urllib.parse.urlsplit(url)
        ref_voulu = urllib.parse.parse_qs(voulu.query).get("refId", [None])[0]
        try:
            self.cible.goto(url, wait_until="networkidle", timeout=120000)
            if ref_voulu:
                try:
                    self.cible.wait_for_function("r => new URLSearchParams(location.search).get('refId') === r",
                                                 arg=ref_voulu, timeout=20000)
                except Exception:
                    pass
            self.cible.wait_for_timeout(A.attente)
            e = self.cible.evaluate(ETAT_PAGE_JS, ancres)
        except Exception as exc:
            return {"page": {"etat": "ko", "raison": "la page ne s'ouvre pas : %s" % str(exc)[:150]},
                    "ancres": {}}
        raisons = []
        if "/document/" in voulu.path and "/document/" not in e["path"]:
            raisons.append("renvoyé hors du document (%s)" % e["path"])
        elif ref_voulu and e["refId"] != ref_voulu:
            raisons.append("refId affiché %s au lieu de %s" % (e["refId"], ref_voulu))
        elif ref_voulu and e["article"] <= 0:
            # unité absente ou que dots-vue ne sait pas ouvrir : la coquille du site s'affiche, sans #article
            raisons.append("unité non affichée (%s)" % ("pas de #article" if e["article"] < 0 else "#article vide"))
        elif "/document/" in voulu.path and e["texte"] == 0:
            raisons.append("page vide")
        if self.reponses:
            raisons.append("requête(s) en erreur : " + " ; ".join(self.reponses[:3]))
        if e["erreurs_affichees"]:
            raisons.append("message d'erreur affiché : " + " | ".join(e["erreurs_affichees"]))
        if raisons:
            page = {"etat": "ko", "raison": " ; ".join(raisons)}
        elif self.console:
            page = {"etat": "partiel", "raison": "erreurs console : " + " | ".join(self.console[:2])}
        else:
            page = {"etat": "ok"}
        return {"page": page, "ancres": e["ancres"]}

    def fermer(self):
        self.navigateur.close()


# --- un corpus ----------------------------------------------------------------------------------

def pages_du_corpus(coll):
    """(chemin dots-vue, refId attendu, libellé) de toutes les pages à ouvrir."""
    conf = conf_de(coll)
    pages = [("/%s" % coll, None, "accueil")]
    for r in conf.get("customRoutes", []) or []:
        if r.get("path"):
            pages.append(("/%s/%s" % (coll, r["path"].strip("/")), None, "page %s" % r["path"]))
    for res in ressources(coll):
        mbs = membres(res)
        m = modele(mbs, conf)
        ouvrables = [x["identifier"] for x in mbs if x["identifier"] not in m["caches"]]
        q = urllib.parse.quote(res)
        pages.append(("/%s/document/%s" % (coll, q), None, res))
        for ref in echantillon(ouvrables, A.limit):
            pages.append(("/%s/document/%s?refId=%s" % (coll, q, urllib.parse.quote(ref)), ref,
                          "%s?refId=%s" % (res, ref)))
    return pages


def genre(lien, origine_app, origine_api):
    href = lien["href"].strip()
    if not href or href.lower().startswith(NE_PAS_SUIVRE):
        return None
    if href.startswith("#"):
        return "ancre"
    u = urllib.parse.urlsplit(lien["abs"])
    if u.scheme not in ("http", "https"):
        return None
    origine = "%s://%s" % (u.scheme, u.netloc)
    if origine in (origine_app, origine_api):
        return "fichier" if RE_FICHIER.search(u.path) or origine == origine_api else "interne"
    return "externe"


def forme(lien):
    """La forme d'un lien interne : un seul lien de chaque forme est ouvert dans dots-vue."""
    href = lien["href"].strip()
    u = urllib.parse.urlsplit(lien["abs"])
    suffixe = " #ancre" if u.fragment else ""
    if href.startswith("?"):
        return "?refId= relatif" + suffixe
    if "refId=" in u.query:
        return "/document/…?refId=" + suffixe
    if "/document/" in u.path:
        return "/document/<ressource>" + suffixe
    return u.path + suffixe          # accueil, à propos, recherche… : peu nombreux, chacun ouvert


def traiter(coll, lecteur, cache_ext):
    etat_chemin = os.path.join(CLICS, coll + ".json")
    etat = {} if A.repartir else lire_json(etat_chemin, {})
    etat.setdefault("pages", {})          # chemin -> liste de liens relevés (ou {"erreur": …})
    etat.setdefault("cibles", {})         # url sans ancre -> {"page": …, "ancres": {…}}
    pages = pages_du_corpus(coll)
    print("== %s : %d page(s) à ouvrir (%d déjà relevées)" %
          (coll, len(pages), sum(1 for p in pages if p[0] in etat["pages"])), flush=True)
    origine_app = "%s://%s" % urllib.parse.urlsplit(APP)[:2]
    origine_api = "%s://%s" % urllib.parse.urlsplit(API)[:2]

    # 1. relevé des liens, page par page
    for i, (chemin, ref, libelle) in enumerate(pages, 1):
        if chemin in etat["pages"]:
            continue
        try:
            etat["pages"][chemin] = lecteur.ouvrir_releve(chemin, ref)
        except Exception as exc:
            etat["pages"][chemin] = {"erreur": str(exc)[:200]}
            lecteur.demarre = False
        if i % 25 == 0 or i == len(pages):
            ecrire_json(etat_chemin, etat)
            print("  relevé %d/%d pages · %d liens" % (i, len(pages), sum(
                len(v) for v in etat["pages"].values() if isinstance(v, list))), flush=True)
    ecrire_json(etat_chemin, etat)

    # 2. occurrences groupées par cible
    occ = collections.defaultdict(lambda: {"genre": None, "n": 0, "notes": 0, "textes": [], "pages": []})
    ancres_par_url = collections.defaultdict(set)
    for chemin, liens in etat["pages"].items():
        if not isinstance(liens, list):
            continue
        for l in liens:
            g = genre(l, origine_app, origine_api)
            if not g:
                continue
            cle = (chemin + l["href"]) if g == "ancre" else l["abs"]
            o = occ[cle]
            o["genre"], o["n"], o["notes"] = g, o["n"] + 1, o["notes"] + int(bool(l.get("note")))
            if g == "ancre":
                o.setdefault("ancre_ok", True)
                o["ancre_ok"] = o["ancre_ok"] and bool(l.get("ancre_ok"))
            if len(o["textes"]) < 3 and l["texte"] and l["texte"] not in o["textes"]:
                o["textes"].append(l["texte"])
            if len(o["pages"]) < 5 and chemin not in o["pages"]:
                o["pages"].append(chemin)
            if g == "interne":
                o.setdefault("forme", forme(l))
    print("  %d cibles distinctes : %s" % (len(occ), dict(collections.Counter(o["genre"] for o in occ.values()))),
          flush=True)

    # 3. une cible interne ouverte par FORME de lien ; les autres ne sont pas ouvertes
    #    (l'existence de chaque refId est vérifiée sans navigateur par liens.py)
    temoins = {}
    for cle, o in occ.items():
        if o["genre"] == "interne":
            temoins.setdefault(o["forme"], cle)
    for cle in temoins.values():
        base, _, ancre = cle.partition("#")
        ancres_par_url[base].add(urllib.parse.unquote(ancre)) if ancre else ancres_par_url[base]
    print("  %d forme(s) de lien interne : %s" % (len(temoins), ", ".join(sorted(temoins))), flush=True)
    a_ouvrir = [u for u in ancres_par_url if u not in etat["cibles"]]
    for i, base in enumerate(a_ouvrir, 1):
        etat["cibles"][base] = lecteur.suivre(base, sorted(ancres_par_url[base]))
        if i % 25 == 0 or i == len(a_ouvrir):
            ecrire_json(etat_chemin, etat)
            print("  suivi %d/%d pages internes" % (i, len(a_ouvrir)), flush=True)

    # 4. externes et fichiers, en parallèle (aucune charge sur BaseX pour les externes)
    maintenant = time.time()
    externes = [u for u, o in occ.items() if o["genre"] == "externe"
                and maintenant - cache_ext.get(u, {}).get("quand", 0) > VALIDITE_EXTERNES]
    fichiers = [u for u, o in occ.items() if o["genre"] == "fichier" and u not in etat["cibles"]]
    if externes:
        print("  %d lien(s) externe(s) à interroger" % len(externes), flush=True)
        interroger_externes(externes, cache_ext, maintenant)
    if fichiers:
        print("  %d fichier(s) à demander" % len(fichiers), flush=True)
        with ThreadPoolExecutor(max_workers=2) as p:
            for u, r in zip(fichiers, p.map(juger_fichier, fichiers)):
                etat["cibles"][u] = r
        ecrire_json(etat_chemin, etat)

    # 5. verdict par cible
    resultats = []
    for cle, o in occ.items():
        if o["genre"] == "ancre":
            r = {"etat": "ok"} if o["ancre_ok"] else {"etat": "ko", "raison": "ancre sans cible dans la page"}
        elif o["genre"] == "externe":
            r = {k: v for k, v in cache_ext.get(cle, {}).items() if k != "quand"}
        elif o["genre"] == "fichier":
            r = etat["cibles"].get(cle, {})
        elif temoins.get(o["forme"]) != cle:
            r = {"etat": "par_forme", "raison": "forme « %s » vérifiée sur %s" % (o["forme"], temoins[o["forme"]])}
        else:
            base, _, ancre = cle.partition("#")
            c = etat["cibles"].get(base, {})
            r = dict(c.get("page", {}))
            if r.get("etat") != "ko" and ancre and not c.get("ancres", {}).get(urllib.parse.unquote(ancre), False):
                r = {"etat": "ko", "raison": "la page s'ouvre mais l'ancre #%s n'y est pas" % ancre}
        resultats.append(dict(o, cible=cle, etat=r.get("etat", "non_joue"), raison=r.get("raison"), code=r.get("code")))
    erreurs_releve = {c: v["erreur"] for c, v in etat["pages"].items() if isinstance(v, dict)}
    return {"pages": len(pages), "pages_en_erreur": erreurs_releve,
            "liens": sum(o["n"] for o in occ.values()), "liens_dans_notes": sum(o["notes"] for o in occ.values()),
            "resultats": resultats}


def ecrire_rapport(tout, horodatage):
    nom = os.path.join(A.sortie, "clics_%s" % horodatage)
    ecrire_json(nom + ".json", {"date": horodatage, "api": API, "app": APP, "limit": A.limit, "corpus": tout})
    l = ["# Liens suivis dans dots-vue — %s" % horodatage, "",
         "API `%s` · dots-vue `%s` · %s" % (API, APP, "toutes les unités" if not A.limit else "%d unités par ressource" % A.limit),
         "", "Liens internes : un lien de chaque forme est ouvert dans dots-vue ; les autres sont comptés « par forme » (leur refId est contrôlé par liens.py). Liens externes : chaque URL distincte est interrogée.",
         "", "| Corpus | Pages ouvertes | Pages en erreur | Liens (dont notes) | Cibles | ✅ | Internes par forme | ✗ | ⚠️ | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for coll, d in tout.items():
        c = collections.Counter(r["etat"] for r in d["resultats"])
        v = "✗" if c["ko"] or d["pages_en_erreur"] else ("⚠️" if c["partiel"] or c["non_joue"] else "✅")
        l.append("| %s | %d | %d | %d (%d) | %d | %d | %d | %d | %d | %s |" % (
            coll, d["pages"], len(d["pages_en_erreur"]), d["liens"], d["liens_dans_notes"],
            len(d["resultats"]), c["ok"], c["par_forme"], c["ko"], c["partiel"] + c["non_joue"], v))
    for coll, d in tout.items():
        mauvais = [r for r in d["resultats"] if r["etat"] not in ("ok", "par_forme")]
        if not mauvais and not d["pages_en_erreur"]:
            continue
        l += ["", "## %s" % coll, ""]
        for p, e in list(d["pages_en_erreur"].items())[:50]:
            l.append("- page non ouverte : `%s` — %s" % (p, e))
        for g in ("interne", "ancre", "fichier", "externe"):
            sel = sorted((r for r in mauvais if r["genre"] == g), key=lambda r: (r["etat"] != "ko", -r["n"]))
            if not sel:
                continue
            l += ["", "### %s (%d)" % (g, len(sel)), "", "| | Cible | Raison | Occ. (notes) | Texte du lien | Pages |",
                  "|---|---|---|---|---|---|"]
            for r in sel:
                l.append("| %s | `%s` | %s | %d (%d) | %s | %s |" % (
                    {"ko": "✗", "partiel": "⚠️"}.get(r["etat"], "—"), r["cible"][:140].replace("|", "%7C"),
                    " ".join((r.get("raison") or "").split()).replace("|", "/")[:300], r["n"], r["notes"],
                    " / ".join(t.replace("|", "/") for t in r["textes"]),
                    " ".join("[%d](%s)" % (i + 1, APP + p) for i, p in enumerate(r["pages"]))))
    with open(nom + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(l) + "\n")
    return nom + ".md"


def main():
    from playwright.sync_api import sync_playwright
    colls = [c for c in A.coll.split(",") if c] or CORPUS
    horodatage = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    cache_ext = lire_json(CACHE_EXTERNES, {})
    tout = {}
    with sync_playwright() as p:
        lecteur = Lecteur(p)
        try:
            for coll in colls:
                tout[coll] = traiter(coll, lecteur, cache_ext)
                c = collections.Counter(r["etat"] for r in tout[coll]["resultats"])
                print("  %s : %d ✅ · %d internes par forme · %d ✗ · %d ⚠️" % (coll, c["ok"], c["par_forme"], c["ko"], c["partiel"]), flush=True)
        finally:
            lecteur.fermer()
    print("Rapport : %s" % ecrire_rapport(tout, horodatage))
    # gravité (service/gravite.py) : lien externe mort = à corriger (n°79) ; lien interne, ancre, fichier
    # ou page en erreur = bloquant
    bloquant = any(r["etat"] == "ko" and r.get("genre") != "externe" for d in tout.values() for r in d["resultats"]) \
        or any(d["pages_en_erreur"] for d in tout.values())
    a_corriger = any(r["etat"] in ("ko", "partiel") for d in tout.values() for r in d["resultats"])
    return 1 if bloquant else (3 if a_corriger else 0)


if __name__ == "__main__":
    sys.exit(main())
