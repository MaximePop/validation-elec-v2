"""Moisson des images et fichiers joints de l'ancien site ÉLEC, et contrôle que la moisson est complète.

À lancer APRÈS moissonner_elec.py, qui moissonne les pages. Celui-ci :
  1. relève les fichiers à rapatrier, de deux sources :
       - les pages moissonnées : <img src>, srcset, <a href> vers un fichier (image, PDF, archive…) ;
       - les TEI du dépôt : @facs, graphic/@url, media/@url, @target, @url. Une adresse absolue
         de l'ancien site est prise telle quelle ; un chemin relatif (« images/x.jpg ») est résolu
         contre l'adresse du site du corpus, puis rapproché par nom de fichier des images des pages.
  2. avec --telecharger, les rapatrie dans <étalon>/<corpus>/fichiers/<chemin d'origine>.
     Reprenable : un fichier déjà sur le disque n'est pas redemandé. Une page HTML servie à la place
     d'un fichier (l'ancien site répond 200 avec « Erreur interne ») est comptée comme un échec.
  3. contrôle la COMPLÉTUDE de la moisson :
       - pages : moissonnées, mortes (fausses 200), en erreur, restées en file, plafond atteint ;
       - pages de l'ancien site citées par le TEI (idno, ref, ptr…) absentes de la moisson ;
       - fichiers attendus par le TEI : présents sur le disque, en échec, jamais trouvés.

    python service/moissonner_fichiers.py --coll christofle                  # relevé et contrôle seuls
    python service/moissonner_fichiers.py --coll christofle --telecharger
    python service/moissonner_fichiers.py --telecharger                      # tous les corpus

Les corpus sans TEI d'origine (rétroconversion) ont besoin de la moisson complète comme SOURCE ;
les autres, pour leurs images et comme étalon de comparaison. Lecture seule sur l'ancien site :
une requête à la fois, avec une pause.

Rapport : rapports/moisson_<date>.md (+ .json). Code de sortie 1 si une page citée par le TEI
manque, si un fichier attendu n'a pas été rapatrié (avec --telecharger) ou si la moisson des pages
a atteint son plafond.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from config import ETALON, DEPOTS, CORPUS, RACINE, depot_de, etalon_de   # noqa: E402
from moissonner_elec import SITES, MORTE, UA                                # noqa: E402

FICHIER = re.compile(r"\.(jpe?g|png|gif|tiff?|svg|webp|pdf|zip|gz|mp[34]|avi|mov|docx?|xlsx?|odt|xml)$", re.I)
ANCIEN = re.compile(r"^https?://[^/]*\.enc\.sorbonne\.fr/", re.I)
TEI_ATTRS = ("facs", "url", "target", "ref", "corresp", "source")
PAUSE = 0.25


class Sources(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("img", "source", "input", "embed") and a.get("src"):
            self.urls.append(a["src"])
        for s in (a.get("srcset") or "").split(","):
            if s.strip():
                self.urls.append(s.strip().split()[0])
        if tag in ("a", "area", "link") and a.get("href") and FICHIER.search(a["href"].split("?")[0]):
            self.urls.append(a["href"])
        if tag == "object" and a.get("data"):
            self.urls.append(a["data"])


def nom_de(url):
    return os.path.basename(urllib.parse.urlsplit(url).path)


def depuis_pages(dossier):
    """{url absolue du fichier: page où il est cité}, et l'index de la moisson des pages."""
    fiche = os.path.join(dossier, "index.json")
    if not os.path.isfile(fiche):
        return {}, {}
    index = json.load(open(fiche, encoding="utf-8"))
    trouves = {}
    for url, v in index.items():
        f = v.get("fichier")
        if not f or not f.startswith("pages/") or v.get("morte"):
            continue
        try:
            texte = open(os.path.join(dossier, f), encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        p = Sources()
        try:
            p.feed(texte)
        except Exception:
            pass
        for u in p.urls:
            if u.startswith(("data:", "javascript:")):
                continue
            absolue = urllib.parse.urldefrag(urllib.parse.urljoin(url, u))[0]
            trouves.setdefault(absolue, url)
    return trouves, index


def depuis_tei(coll, base):
    """Ce que le TEI attend : (fichiers {clé: valeur du TEI}, pages de l'ancien site citées)."""
    fichiers, pages = {}, {}
    for f in sorted(glob.glob(os.path.join(DEPOTS, depot_de(coll), "data", "**", "*.xml"), recursive=True)):
        if ".bak" in f:
            continue
        try:
            texte = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for attr in TEI_ATTRS:
            for v in re.findall(r'\b%s="([^"]+)"' % attr, texte):
                for u in v.split():
                    if u.startswith("#") or u.startswith(("urn:", "mailto:")):
                        continue
                    chemin = urllib.parse.urlsplit(u).path
                    if ANCIEN.match(u):
                        (fichiers if FICHIER.search(chemin) else pages).setdefault(u, os.path.basename(f))
                    elif attr in ("facs", "url") and not re.match(r"^[a-z]+:", u) and FICHIER.search(chemin):
                        fichiers.setdefault(urllib.parse.urljoin(base, u), os.path.basename(f))
    for v in re.findall(r"<idno[^>]*>\s*(https?://[^<\s]+)", "\n".join(
            open(f, encoding="utf-8", errors="replace").read()
            for f in glob.glob(os.path.join(DEPOTS, depot_de(coll), "data", "*.xml")))):
        if ANCIEN.match(v):
            pages.setdefault(v, "idno")
    return fichiers, pages


def local(dossier, url):
    s = urllib.parse.urlsplit(url)
    chemin = (s.netloc + s.path).replace("..", "_")
    return os.path.join(dossier, "fichiers", *[p for p in chemin.split("/") if p])


# hôtes qui n'ont pas répondu : leurs autres fichiers ne sont plus demandés (sinon 20 s perdues par
# fichier, des heures sur un corpus quand l'ancien site est hors d'atteinte)
INJOIGNABLES = set()


def telecharger(url, cible):
    if os.path.isfile(cible) and os.path.getsize(cible) > 0:
        return "deja"
    hote = urllib.parse.urlsplit(url).netloc
    if hote in INJOIGNABLES:
        return "hôte injoignable"
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            corps, ctype = r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return "http %d" % e.code
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, ConnectionError, OSError)):
            INJOIGNABLES.add(hote)
            return "hôte injoignable"
        return "erreur URLError"
    except Exception as e:
        return "erreur %s" % type(e).__name__
    finally:
        time.sleep(PAUSE)
    if "html" in ctype.lower() or MORTE.search(corps[:4000].decode("utf-8", "replace")):
        return "page HTML à la place du fichier"
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    with open(cible, "wb") as f:
        f.write(corps)
    return "ok"


def normal(u):
    return urllib.parse.unquote(u).replace("https://", "http://")


def corpus(coll, telecharger_aussi):
    nom = etalon_de(coll)
    base = SITES.get(nom)
    dossier = os.path.join(ETALON, nom)
    r = {"site": base, "etalon": dossier}
    if not base:
        r["absent"] = "pas d'adresse ÉLEC connue pour ce corpus (SITES de moissonner_elec.py)"
        return r
    des_pages, index = depuis_pages(dossier)
    attendus, citees = depuis_tei(coll, base)
    bilan = {}
    for b in (json.load(open(os.path.join(ETALON, "bilan.json"), encoding="utf-8"))
              if os.path.isfile(os.path.join(ETALON, "bilan.json")) else []):
        if b.get("corpus") == nom:
            bilan = b
    pages = [v for v in index.values() if (v.get("fichier") or "").startswith("pages/")]
    r["pages"] = {"moissonnees": len(pages), "mortes": sum(1 for v in pages if v.get("morte")),
                  "erreurs": sum(1 for v in index.values() if v.get("erreur") is not None or (v.get("code") or 200) >= 400),
                  "file_restante": bilan.get("file_restante"), "plafond_atteint": bilan.get("plafond_atteint")}
    connues = {normal(u) for u in index}
    connues |= {normal(u.rstrip("/")) for u in index}
    manquantes = sorted(u for u in citees if normal(u) not in connues and normal(u.rstrip("/")) not in connues
                        and normal(u).startswith(normal(base)))
    r["pages_citees_par_le_tei"] = len(citees)
    r["pages_citees_absentes"] = manquantes

    # fichiers à rapatrier : ceux des pages + ceux du TEI ; un attendu du TEI est « trouvé » si une
    # page cite le même nom de fichier (le chemin relatif du TEI ne suit pas toujours celui du site)
    par_nom = collections.defaultdict(list)
    for u in des_pages:
        par_nom[nom_de(u)].append(u)
    a_rapatrier = dict((u, "page " + p) for u, p in des_pages.items())
    attendus_resolus = {}
    for u, f in attendus.items():
        candidats = [u] + [x for x in par_nom.get(nom_de(u), []) if x != u]
        attendus_resolus[u] = candidats
        for c in candidats:
            a_rapatrier.setdefault(c, "TEI " + f)
    etats = {}
    if telecharger_aussi:
        for i, u in enumerate(sorted(a_rapatrier), 1):
            etats[u] = telecharger(u, local(dossier, u))
            if i % 100 == 0:
                print("    %s : %d / %d fichiers" % (coll, i, len(a_rapatrier)))
    else:
        for u in a_rapatrier:
            etats[u] = "deja" if os.path.isfile(local(dossier, u)) else "non demandé"
    r["hotes_injoignables"] = sorted(INJOIGNABLES)
    presents = {u for u, e in etats.items() if e in ("ok", "deja")}
    r["fichiers"] = {"cites_par_les_pages": len(des_pages), "attendus_par_le_tei": len(attendus),
                     "a_rapatrier": len(a_rapatrier), "sur_le_disque": len(presents),
                     "echecs": {u: e for u, e in etats.items() if e not in ("ok", "deja", "non demandé")}}
    r["attendus_hors_pages"] = sorted(u for u in attendus if not par_nom.get(nom_de(u)))
    r["attendus_sans_fichier"] = sorted(u for u, cands in attendus_resolus.items()
                                        if not any(c in presents for c in cands))
    return r


def verdict(r, telecharger_aussi):
    if r.get("absent"):
        return "—"
    if not r["pages"]["moissonnees"]:
        return "✗"
    if r["pages"].get("plafond_atteint") or r["pages_citees_absentes"]:
        return "✗"
    if telecharger_aussi and r["attendus_sans_fichier"]:
        return "✗"
    if r["fichiers"]["echecs"] or r["attendus_sans_fichier"]:
        return "⚠️"
    return "✅"


def ecrire(res, sortie, telecharger_aussi):
    os.makedirs(sortie, exist_ok=True)
    base = os.path.join(sortie, "moisson_%s" % datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    L = ["# Moisson de l'ancien site ÉLEC — %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "",
         "Étalon : `%s` · fichiers %s" % (ETALON, "rapatriés" if telecharger_aussi else "seulement relevés (sans --telecharger)"), "",
         "| corpus | verdict | pages moissonnées | mortes | en erreur | restées en file | pages citées par le TEI | "
         "dont absentes de la moisson | fichiers cités par les pages | attendus par le TEI | "
         "dont cités par aucune page | sur le disque | échecs | attendus sans fichier |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for coll, r in res.items():
        if r.get("absent"):
            L.append("| %s | — | %s |" % (coll, r["absent"]) + " |" * 12)
            continue
        p, f = r["pages"], r["fichiers"]
        L.append("| %s | %s | %d | %d | %d | %s%s | %d | %d | %d | %d | %d | %d | %d | %d |" % (
            coll, verdict(r, telecharger_aussi), p["moissonnees"], p["mortes"], p["erreurs"],
            "?" if p["file_restante"] is None else p["file_restante"], " (plafond)" if p["plafond_atteint"] else "",
            r["pages_citees_par_le_tei"], len(r["pages_citees_absentes"]), f["cites_par_les_pages"],
            f["attendus_par_le_tei"], len(r["attendus_hors_pages"]), f["sur_le_disque"], len(f["echecs"]), len(r["attendus_sans_fichier"])))
    L += ["", "✗ = moisson des pages incomplète (plafond atteint, ou page citée par le TEI absente), ou fichier "
          "attendu non rapatrié ; ⚠️ = échecs de téléchargement ou fichiers pas encore demandés ; — = pas de site connu.",
          "*Mortes* : pages qui répondent 200 avec « Erreur interne » ; elles ne sont pas suivies.",
          "*Cités par aucune page* : fichiers du TEI qu'aucune page moissonnée ne montre ; ils sont demandés à "
          "l'adresse résolue depuis le TEI, sans garantie que l'ancien site les serve.", ""]
    for coll, r in res.items():
        if r.get("absent"):
            continue
        lignes = []
        for h in r.get("hotes_injoignables", []):
            lignes.append("- **Hôte injoignable** : %s n'a pas répondu ; ses fichiers n'ont pas été demandés, "
                          "relancer quand l'ancien site est accessible." % h)
        if r["pages"].get("plafond_atteint"):
            lignes.append("- **Plafond atteint** : relancer `moissonner_elec.py --corpus %s --max-pages <plus>`." % etalon_de(coll))
        for u in r["pages_citees_absentes"][:30]:
            lignes.append("- page citée par le TEI, absente de la moisson : %s" % u)
        for u, e in list(r["fichiers"]["echecs"].items())[:30]:
            lignes.append("- échec (%s) : %s" % (e, u))
        for u in r["attendus_sans_fichier"][:30]:
            lignes.append("- attendu par le TEI, sans fichier : %s" % u)
        if lignes:
            L += ["## %s" % coll, ""] + lignes + [""]
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as fo:
        fo.write("\n".join(L))
    with open(base + ".json", "w", encoding="utf-8") as fo:
        json.dump(res, fo, ensure_ascii=False, indent=1)
    return base + ".md"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--telecharger", action="store_true", help="rapatrier les fichiers (sinon : relevé seul)")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()
    res = {}
    for coll in [c for c in (a.coll.split(",") if a.coll else CORPUS) if c]:
        r = corpus(coll, a.telecharger)
        res[coll] = r
        if r.get("absent"):
            print("%-22s —  %s" % (coll, r["absent"]))
            continue
        print("%-22s %s pages %d (mortes %d) | citées par le TEI absentes %d | fichiers à rapatrier %d, "
              "sur le disque %d, échecs %d | attendus sans fichier %d" % (
                  coll, verdict(r, a.telecharger), r["pages"]["moissonnees"], r["pages"]["mortes"],
                  len(r["pages_citees_absentes"]), r["fichiers"]["a_rapatrier"], r["fichiers"]["sur_le_disque"],
                  len(r["fichiers"]["echecs"]), len(r["attendus_sans_fichier"])))
    print("Rapport : %s" % ecrire(res, a.sortie, a.telecharger))
    return 1 if any(verdict(r, a.telecharger) == "✗" for r in res.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
