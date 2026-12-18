"""Crawl complet d'un corpus servi en local : toutes les unités, tous les détecteurs.

    python service/crawl_complet.py --coll christofle
    python service/crawl_complet.py --coll arbrissel --limit 0        # 0 = toutes les unités
    python service/crawl_complet.py --coll arbrissel --limit 0 --tous-liens-externes
    python service/crawl_complet.py --tous --limit 60

Reprend l'architecture du crawl de juillet (`audit-site/`) — parcours de toutes les unités,
détecteurs sur le HTML servi, filtrage du bruit, sortie lisible — en le pointant sur localhost
et en y versant tout ce que la campagne de septembre a fait apparaître.

TROIS RÈGLES DE LECTURE, héritées de l'ancien crawl et payées cher depuis.

1. Une famille qui se déclenche sur presque toutes les unités est **systématique** : elle est
   dite UNE fois, avec son compte, jamais unité par unité. Sans cette règle, 12 511 « identifiants
   en double » noient dix vrais défauts. Seuil : `--seuil-bruit` (60 % par défaut).
2. Les unités d'INDEX sont toujours sondées, quel que soit l'échantillon : elles portent des
   centaines de liens et se trouvent en fin de navigation, donc jamais dans les N premières.
3. Un lien vers une unité se vérifie sur sa CIBLE (`refId`), pas seulement sur sa ressource :
   un renvoi vers une ressource valide et une cible inventée ouvre une page vide.

Sortie : `logs/crawl_<corpus>.md` (lisible), `logs/crawl_<corpus>.json` (exploitable).
Les numéros renvoient à `PROBLEMES_A_DETECTER.md` ; le quoi-faire vient de `remedes.py`.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detecteurs as D                                    # noqa: E402
try:
    from remedes import fiche
except Exception:                                         # le crawl reste utilisable sans
    def fiche(_):
        return {"probleme": "", "voir": "", "regler": ""}

from config import LOGS, API, APPS                       # noqa: E402
HORS = {"bfm", "ENCPOS", "CLEM", "theater"}               # pas des éditions ÉLEC
INDEX = re.compile(r"index|table|glossaire|concordance", re.I)


def http(url, timeout=90, methode="GET"):
    req = urllib.request.Request(url, method=methode, headers={"Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.getcode(), r.read(), r.headers.get("Content-Type", ""), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, b"", "", time.time() - t0
    except Exception as e:
        return 0, str(e).encode(), type(e).__name__, time.time() - t0


def jget(url, timeout=120):
    c, b, _, _ = http(url, timeout)
    if c != 200:
        raise RuntimeError("HTTP %s sur %s" % (c, url))
    return json.loads(b.decode("utf-8"))


# ============================================================ le parcours

def unites_de(res, limite, edites=()):
    """Les unités d'une ressource. Les unités d'index sont TOUJOURS retenues (règle 2).
    Avec `edites` (editByCiteType), sans celles que dots-vue affiche dans la page d'un ancêtre :
    lues seules, leurs notes et leurs renvois sont hors du fragment (faux orphelins)."""
    try:
        nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
    except Exception as e:
        return [], str(e)
    mbs = [m for m in (nav.get("member") or []) if m.get("identifier")]
    if edites:
        from dts import affichees_seules
        tous = affichees_seules(mbs, set(edites))
    else:
        tous = [m.get("identifier") for m in mbs]
    if limite == 0 or len(tous) <= limite:
        return tous, ""
    garde = tous[:limite]
    for u in tous:
        if INDEX.search(u) and u not in garde:
            garde.append(u)
    return garde, ""


def sonder(res, ref):
    url = "%s/document?resource=%s&mediaType=html" % (API, urllib.parse.quote(res))
    if ref:
        url += "&ref=" + urllib.parse.quote(ref)
    code, corps, _, duree = http(url, timeout=180)
    ref = ref or "(racine)"          # le document entier : une étiquette lisible dans les rapports
    if code != 200 or not corps:
        return {"ref": ref, "code": code, "constats": [
            D.constat(42, "Unité qui ne répond pas", "HTTP %s sur %s" % (code, ref))],
            "liens": None, "facs": None, "duree": duree, "url": url}
    h = corps.decode("utf-8", "replace")
    return {"ref": ref, "code": code, "constats": D.analyser(h),
            "liens": D.liens_sortants(h), "facs": D.facsimiles(h),
            "duree": duree, "url": url, "taille": len(h)}


# ============================================================ les liens

def verifier_liens(pages, connus, app, plafond_ext, tous_externes=False):
    """80 — cibles d'unité ; 79 — liens externes ; 15 — fichiers joints ; 11 — href vides."""
    out = []
    cibles = collections.Counter()
    for p in pages:
        if p["liens"]:
            cibles.update(p["liens"]["unites"])
    inconnues = sorted(c for c in cibles if c not in connus)
    if inconnues:
        out.append(D.constat(80, "Lien vers un refId inexistant",
                             "%d cible(s) absente(s) de la navigation, sur %d citées : %s"
                             % (len(inconnues), len(cibles), ", ".join(inconnues[:8]))))

    vides = sum(p["liens"]["href_vides"] for p in pages if p["liens"])
    if vides:
        out.append(D.constat(11, "Lien vers l'accueil",
                             "%d href vide(s) : le routeur les renvoie à la racine." % vides))

    legacy = collections.Counter()
    for p in pages:
        if p["liens"]:
            legacy.update(urllib.parse.urlparse(u).netloc for u in p["liens"]["legacy"])
    if legacy:
        out.append(D.constat(13, "Lien vers l'ancien site ÉLEC",
                             "%d lien(s) : %s" % (sum(legacy.values()),
                                                  ", ".join("%s x%d" % kv for kv in
                                                            legacy.most_common(4)))))

    joints = sorted({j for p in pages if p["liens"] for j in p["liens"]["joints"]})
    memes = [j for j in joints if j.startswith("/") and not j.startswith("//")]
    if memes:
        out.append(D.constat(15, "Fichier joint qui ne s'ouvre pas",
                             "%d fichier(s) de même origine, avalés par le routeur : %s"
                             % (len(memes), ", ".join(memes[:5]))))

    # 79 — par défaut, un échantillon par hôte suffit à voir un serveur mort. Le mode
    # exhaustif sonde chaque URL HTTP distincte ; il peut être long sur les gros corpus.
    ext = collections.defaultdict(list)
    for p in pages:
        if p["liens"]:
            for u in p["liens"]["externes"]:
                ext[urllib.parse.urlparse(u).netloc].append(u)
    if tous_externes:
        a_tester = sorted({u for urls in ext.values() for u in urls})
        etiquette = "lien(s) externe(s) distinct(s)"
    else:
        a_tester = [urls[0] for _, urls in list(ext.items())[:plafond_ext]]
        etiquette = "hôte(s)"
    morts, testes = [], 0
    for u in a_tester:
        testes += 1
        c, _, _, _ = http(u, timeout=20, methode="HEAD")
        if c >= 400 or c == 0:
            c2, _, _, _ = http(u, timeout=25)      # certains serveurs refusent HEAD
            if c2 >= 400 or c2 == 0:
                morts.append("%s → %s" % (u, c2 or c))
    if morts:
        out.append(D.constat(79, "Lien externe mort",
                             "%d %s sur %d testé(s) ne répondent pas : %s"
                             % (len(morts), etiquette, testes, " ; ".join(morts[:5]))))
    return out


def verifier_images(pages, app, plafond):
    """7, 47, 48, 50 — images servies, manifestes IIIF, vignettes."""
    out = []
    srcs, manifestes = set(), set()
    composants = vignettes = 0
    for p in pages:
        if not p["facs"]:
            continue
        srcs |= {s for s in p["facs"]["images"] if not s.startswith("data:")}
        manifestes |= set(p["facs"]["manifestes"])
        composants += p["facs"]["composants"]
        vignettes += len(p["facs"]["vignettes"])

    if manifestes and not composants:
        out.append(D.constat(46, "Manifeste annoncé mais pas rendu",
                             "%d manifeste(s) déclaré(s), aucun composant de fac-similé "
                             "dans les pages." % len(manifestes)))
    morts = []
    for m in sorted(manifestes)[:plafond]:
        c, b, ct, _ = http(m, timeout=25)
        if c != 200 or "json" not in (ct or "").lower():
            morts.append("%s → %s" % (m[:70], c))
    if morts:
        out.append(D.constat(47, "Manifeste injoignable",
                             "%d manifeste(s) sur %d ne rendent pas du JSON IIIF : %s"
                             % (len(morts), min(len(manifestes), plafond),
                                " ; ".join(morts[:3]))))
    if not app:
        return out
    relatives = sorted(s for s in srcs if s.startswith("/"))
    absentes = []
    for s in relatives[:plafond]:
        c, b, ct, _ = http(app + s, timeout=20)
        # 404 déguisé : l'application rend son index.html en 200
        if c != 200 or b[:15].lstrip().lower().startswith(b"<!doctype") or len(b) < 200:
            absentes.append("%s → %s, %d o" % (s, c, len(b)))
    if absentes:
        out.append(D.constat(50, "Image locale manquante",
                             "%d source(s) sur %d ne rendent pas une image : %s"
                             % (len(absentes), min(len(relatives), plafond),
                                " ; ".join(absentes[:4]))))
    durs = collections.Counter(urllib.parse.urlparse(s).netloc
                               for s in srcs if s.startswith(("http://", "https://")))
    if durs:
        out.append(D.constat(50, "Hôte en dur dans une image",
                             "%d image(s) à URL absolue : %s"
                             % (sum(durs.values()),
                                ", ".join("%s x%d" % kv for kv in durs.most_common(3)))))
    return out


# ============================================================ le bruit

def trier(pages, seuil):
    """Regroupe par famille. Une famille qui frappe presque toutes les unités est
    systématique : elle est dite une fois (règle 1)."""
    par = collections.defaultdict(list)
    for p in pages:
        for c in p["constats"]:
            par[(c["num"], c["titre"])].append((p["ref"], c["detail"]))
    n = max(1, len(pages))
    vrais, systematiques = [], []
    for (num, titre), cas in sorted(par.items()):
        touchees = len({r for r, _ in cas})
        part = touchees / n
        entree = {"num": num, "titre": titre, "unites": touchees, "sur": n,
                  "part": round(part * 100), "exemples": cas[:5]}
        (systematiques if part >= seuil else vrais).append(entree)
    vrais.sort(key=lambda x: -x["unites"])
    systematiques.sort(key=lambda x: -x["unites"])
    return vrais, systematiques


# ============================================================ le rapport

def ecrire(coll, pages, vrais, systematiques, globaux, secondes, tag):
    os.makedirs(LOGS, exist_ok=True)
    md = os.path.join(LOGS, "crawl_%s.md" % tag)
    lents = sorted((p for p in pages if p.get("duree", 0) > 5),
                   key=lambda p: -p["duree"])[:5]
    with open(md, "w", encoding="utf-8") as f:
        f.write("# Crawl — %s\n\n" % coll)
        f.write("*%s · %d unités sondées en %d s*\n\n"
                % (datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), len(pages), secondes))

        tout = globaux + [{"num": v["num"], "titre": v["titre"],
                           "detail": "%d unité(s) sur %d : %s"
                           % (v["unites"], v["sur"],
                              ", ".join(r for r, _ in v["exemples"][:4]))}
                          for v in vrais]
        if not tout:
            f.write("## Aucun problème\n\nAucun détecteur ne s'est déclenché "
                    "hors des familles systématiques ci-dessous.\n\n")
        else:
            f.write("## %d problème%s\n\n" % (len(tout), "s" if len(tout) > 1 else ""))
            for i, c in enumerate(tout, 1):
                fi = fiche_num(c["num"])
                f.write("### %d. %s\n\n" % (i, c["titre"]))
                if fi.get("probleme"):
                    f.write("%s\n\n" % fi["probleme"])
                f.write("- **Constat :** %s\n" % c["detail"].replace("|", "/"))
                if fi.get("regler"):
                    f.write("- **Faire :** %s\n" % fi["regler"])
                f.write("- <sub>problème n° %d — voir `PROBLEMES_A_DETECTER.md`</sub>\n\n"
                        % c["num"])

        if systematiques:
            f.write("## Familles systématiques — dites une fois\n\n")
            f.write("Elles frappent la quasi-totalité des unités : c'est un trait du "
                    "rendu, pas un défaut de telle ou telle page.\n\n")
            f.write("| n° | famille | unités touchées |\n|---|---|---|\n")
            for s in systematiques:
                f.write("| %d | %s | %d sur %d (%d %%) |\n"
                        % (s["num"], s["titre"], s["unites"], s["sur"], s["part"]))
            f.write("\n")

        if lents:
            f.write("## Unités lentes\n\n| unité | secondes |\n|---|---|\n")
            for p in lents:
                f.write("| %s | %.1f |\n" % (p["ref"], p["duree"]))
            f.write("\n")

        f.write("---\n\n*Détail exploitable : `crawl_%s.json`.*\n" % tag)

    with open(os.path.join(LOGS, "crawl_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump({"corpus": coll, "date": datetime.datetime.now().isoformat(),
                   "unites": len(pages), "secondes": secondes,
                   "problemes": globaux + vrais, "systematiques": systematiques,
                   "pages": [{k: v for k, v in p.items() if k != "facs"} for p in pages]},
                  f, ensure_ascii=False, indent=1)
    return md


def fiche_num(num):
    """La fiche de remède, retrouvée par le numéro de problème."""
    try:
        from remedes import fiche_numero
        return fiche_numero(num)
    except Exception:
        return {}


# ============================================================ main

def app_debout():
    for a in APPS:
        c, _, _, _ = http(a, timeout=6)
        if c == 200:
            return a
    return None


def crawler(coll, limite, workers, seuil, plafond_ext, tous_externes=False, tag=None):
    tag = tag or coll
    t0 = time.time()
    print("=" * 96)
    print("CRAWL — %s" % coll)
    try:
        d = jget("%s/collection?id=%s" % (API, urllib.parse.quote(coll)))
    except Exception as e:
        print("  l'API ne répond pas pour ce corpus : %s" % e)
        return 1
    # ressources des sous-collections comprises (le CJC range les siennes par auteur)
    from dts import ressources as ressources_de
    from config import conf_de
    edites = (conf_de(coll).get("tableOfContentsSettings") or {}).get("editByCiteType") or []
    ressources = [r for r in ressources_de(coll) if r]
    if not ressources:
        print("  aucune ressource")
        return 1

    travail, connus = [], set()
    for r in ressources:
        u, err = unites_de(r, limite, edites)
        if err:
            print("  navigation en erreur sur %s : %s" % (r, err))
        # les cibles de lien se jugent contre TOUTE la navigation, pas contre l'échantillon sondé
        connus |= set(unites_de(r, 0)[0] if limite else u)
        # La page racine porte parfois ses propres liens, distincts des fragments.
        travail += [(r, None)] + [(r, x) for x in u]
    idx = sum(1 for _, x in travail if x and INDEX.search(x))
    print("  %d ressource(s), %d unité(s) à sonder%s"
          % (len(ressources), len(travail),
             " (dont %d d'index, toujours retenues)" % idx if idx else ""))

    app = app_debout()
    pages = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, p in enumerate(ex.map(lambda t: sonder(*t), travail), 1):
            pages.append(p)
            if i % 25 == 0 or i == len(travail):
                print("    %d/%d" % (i, len(travail)), end="\r")
    print()

    globaux = verifier_liens(pages, connus, app, plafond_ext, tous_externes)
    globaux += verifier_images(pages, app, plafond_ext)
    vrais, systematiques = trier(pages, seuil)
    secondes = int(time.time() - t0)
    md = ecrire(coll, pages, vrais, systematiques, globaux, secondes, tag)

    print("  %d problème(s), %d famille(s) systématique(s), %d s"
          % (len(globaux) + len(vrais), len(systematiques), secondes))
    for c in globaux:
        print("    n°%-3d %s — %s" % (c["num"], c["titre"], c["detail"][:70]))
    for v in vrais[:8]:
        print("    n°%-3d %s — %d unité(s) sur %d" % (v["num"], v["titre"], v["unites"], v["sur"]))
    print("  → %s" % md)
    return len(globaux) + len(vrais)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="")
    ap.add_argument("--tous", action="store_true")
    ap.add_argument("--limit", type=int, default=60, help="unités par ressource ; 0 = toutes")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seuil-bruit", type=float, default=0.60, dest="seuil",
                    help="au-delà de cette part d'unités touchées, la famille est systématique")
    ap.add_argument("--plafond-liens", type=int, default=25, dest="plafond",
                    help="liens externes, manifestes et images testés par corpus")
    ap.add_argument("--tous-liens-externes", action="store_true",
                    help="sonde chaque URL HTTP externe distincte (ignore --plafond-liens ; peut être long)")
    a = ap.parse_args()

    if a.tous:
        d = jget("%s/collection" % API)
        colls = [m.get("@id") or m.get("identifier") for m in (d.get("member") or [])]
        colls = [c for c in colls if c and c not in HORS]
    elif a.coll:
        colls = [a.coll]
    else:
        ap.error("--coll ou --tous")

    total = 0
    for c in colls:
        total += crawler(c, a.limit, a.workers, a.seuil, a.plafond,
                         a.tous_liens_externes) or 0
    if len(colls) > 1:
        print("\n%d corpus, %d problème(s) au total" % (len(colls), total))
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
