"""Mots collés dans le rendu : faute de la source ou faute de la XSL ? Relevé et tri, corpus par corpus.

    python service/mots_soudes.py --coll testaments-poilus
    python service/mots_soudes.py --api http://localhost:8081/api/dts --coll christofle --unites 200
    python service/mots_soudes.py --unites 0                       # toutes les unités (long)

REPÉRAGE. Dans le texte rendu (HTML servi par DoTS, adresses retirées), un mot soudé est trois
minuscules suivies d'une majuscule puis de trois minuscules (« rueSaint »), ou une ponctuation
sans espace entre deux mots (« feves,sur », « mots.Puis »).

TRI. Pour chaque mot, on lit le TEI de la même unité de deux façons : balises remplacées par une
espace (texte « espacé »), et balises retirées sans rien (texte « collé »).
  source              le mot est déjà soudé dans un seul nœud de texte du TEI : la XSL n'y est
                      pour rien, et la corriger serait inventer ;
  source_sans_blanc   le mot enjambe une frontière d'éléments (`dumtaxat,</seg><seg>`) et la
                      source n'y met aucune espace : le rendu est FIDÈLE (l'ÉLEC collait de même) ;
  xsl                 la source avait une espace à cet endroit (hors des balises) et elle a été
                      perdue au rendu : c'est réparable dans la XSL ;
  xsl_ou_ajout        le mot n'est dans aucune lecture du TEI : texte ajouté par la XSL.
Toutes les occurrences sont relues, pas la première : une même page peut porter `dumtaxat,</seg>
<seg>` (rendu espacé) et `dumtaxat,</seg><seg>` (rendu collé).

Rapport : rapports/mots_soudes_<date>.md (+ .json). Code de sortie 1 s'il reste des soudures
imputables à la transformation (xsl, xsl_ou_ajout).
"""
import argparse
import collections
import datetime
import html as html_lib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)


def options():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--api", default="", help="API DTS (défaut : VCE_API, sinon http://localhost:8080/api/dts)")
    ap.add_argument("--unites", type=int, default=60, help="unités lues par ressource ; 0 = toutes (défaut 60)")
    ap.add_argument("--paralleles", type=int, default=3)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    return ap.parse_args()


A = options() if __name__ == "__main__" else None
if A and A.api:
    os.environ["VCE_API"] = A.api
sys.path.insert(0, ICI)
from config import API, CORPUS                                                  # noqa: E402
from dts import lire, ressources, membres, affichees_seules, echantillon, collections_servies, q   # noqa: E402
from config import conf_de                                                       # noqa: E402

RE_TAG = re.compile(r"<[^>]+>")
RE_ESP = re.compile(r"\s+")
RE_COQUILLE = re.compile(r'<aside id="aside">.*?</aside>', re.S)
MIN = "a-zàâçéèêëîïôûùüÿœ"
MAJ = "A-ZÀÂÇÉÈÊËÎÏÔÛÙÜŸŒ"
RE_URL = re.compile(r"\b(?:https?://|www\.)\S+|\S+\.(?:pdf|html?|php|cfm|jpe?g|png|gif|xml|org|com|net|fr|eu)\b")
RE_SOUDURE = re.compile(r"[%s]{3}[%s][%s]{3}" % (MIN, MAJ, MIN))
RE_SOUDURE_PONCT = re.compile(r"[%s]{3}[,;][%s]{3}|[%s]{4}\.[%s]{4}" % (MIN, MIN, MIN, MIN))
CAUSES = ("source", "source_sans_blanc", "xsl", "xsl_ou_ajout")


def texte(x, sep):
    return RE_ESP.sub(" ", html_lib.unescape(RE_TAG.sub(sep, x)).replace("\xa0", " "))


def balisage_entre(xml, mot):
    """Les balises à l'endroit de la soudure dans le TEI, et si TOUTES les occurrences y ont un
    blanc réel (hors des balises : l'espace de `<seg function="verb">` n'en est pas une)."""
    for coupe in range(3, len(mot) - 2):
        g, d = re.escape(mot[:coupe]), re.escape(mot[coupe:])
        entres = [m.group(1) for m in re.finditer(g + r"(\s*(?:<[^>]+>\s*){1,6})" + d, xml)]
        if entres:
            return (re.findall(r"</?([A-Za-z:]+)", entres[0]),
                    all(re.search(r"\s", RE_TAG.sub("", e)) for e in entres))
    return (None, None)


def unite(res, ref):
    base = "%s/document?resource=%s&ref=%s&mediaType=" % (API, q(res), q(ref))
    # 2 min par requête (10 par défaut) : une unité se lit en 1 à 2 s, un DoTS engorgé ne doit pas
    # retenir le corpus des heures
    xml, htm = lire(base + "xml", 120), lire(base + "html", 120)
    if xml is None or htm is None:
        return {"ref": ref, "echec": True, "soudures": []}
    rendu = RE_URL.sub(" ", texte(RE_COQUILLE.sub("", htm), " "))
    espace, colle = texte(xml, " "), texte(xml, "")
    trouves = []
    for rx in (RE_SOUDURE, RE_SOUDURE_PONCT):
        for m in rx.finditer(rendu):
            mot = m.group(0)
            balises = None
            if mot in espace:
                cause = "source"
            else:
                balises, blanc = balisage_entre(xml, mot)
                cause = ("xsl" if blanc else "source_sans_blanc") if mot in colle else "xsl_ou_ajout"
            trouves.append({"mot": mot, "cause": cause, "balisage": balises,
                            "contexte": rendu[max(0, m.start() - 30):m.end() + 30].strip()})
    return {"ref": ref, "soudures": trouves}


def corpus(coll):
    compte, exemples, lues, echecs = collections.Counter(), [], 0, 0
    # sans les unités que dots-vue n'affiche que dans la page d'un ancêtre (editByCiteType) :
    # lues seules, elles sortent du balisage brut que personne ne voit (index de Christofle)
    edites = set((conf_de(coll).get("tableOfContentsSettings") or {}).get("editByCiteType") or [])
    for res in ressources(coll):
        refs = echantillon(affichees_seules(membres(res), edites), A.unites)
        with ThreadPoolExecutor(max_workers=A.paralleles) as p:
            for r in p.map(lambda x: unite(res, x), refs):
                lues += 1
                echecs += 1 if r.get("echec") else 0
                for s in r["soudures"]:
                    compte[s["cause"]] += 1
                    if s["cause"] in ("xsl", "xsl_ou_ajout") and len(exemples) < 60:
                        exemples.append(dict(s, ressource=res, ref=r["ref"]))
    return {"unites_lues": lues, "echecs": echecs, "compte": dict(compte), "a_corriger": exemples}


def ecrire(res):
    os.makedirs(A.sortie, exist_ok=True)
    base = os.path.join(A.sortie, "mots_soudes_%s" % datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    L = ["# Mots soudés dans le rendu — %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "",
         "API `%s` · %s unités par ressource" % (API, A.unites or "toutes"), "",
         "| corpus | verdict | unités lues | source | source sans blanc (fidèle) | XSL | ajouté par la XSL |",
         "|---|---|---|---|---|---|---|"]
    for coll, r in res.items():
        if r is None:
            L.append("| %s | — | non servi | | | | |" % coll)
            continue
        c = r["compte"]
        v = "✗" if c.get("xsl") or c.get("xsl_ou_ajout") else "✅"
        L.append("| %s | %s | %d%s | %d | %d | %d | %d |" % (
            coll, v, r["unites_lues"], " (%d en échec)" % r["echecs"] if r["echecs"] else "",
            c.get("source", 0), c.get("source_sans_blanc", 0), c.get("xsl", 0), c.get("xsl_ou_ajout", 0)))
    L += ["", "Seules les colonnes XSL appellent une correction : les deux premières reproduisent la source.", ""]
    for coll, r in res.items():
        if r and r["a_corriger"]:
            L += ["## %s" % coll, ""]
            for s in r["a_corriger"]:
                L.append("- `%s` %s — « %s » (`%s?refId=%s`, balises : %s)" % (
                    s["mot"], s["cause"], s["contexte"], s["ressource"], s["ref"], ", ".join(s["balisage"] or []) or "—"))
            L.append("")
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return base + ".md"


def main():
    servies = set(collections_servies())
    if not servies:
        print("L'API ne répond pas : %s" % API)
        return 2
    res = {}
    for coll in [c for c in (A.coll.split(",") if A.coll else CORPUS) if c]:
        if coll not in servies:
            res[coll] = None
            print("%-22s non servi par %s" % (coll, API))
            continue
        r = corpus(coll)
        res[coll] = r
        c = r["compte"]
        print("%-22s %4d unités | source %d, sans blanc %d | XSL %d, ajout %d" % (
            coll, r["unites_lues"], c.get("source", 0), c.get("source_sans_blanc", 0),
            c.get("xsl", 0), c.get("xsl_ou_ajout", 0)), flush=True)
    print("Rapport : %s" % ecrire(res))
    return 1 if any(r and (r["compte"].get("xsl") or r["compte"].get("xsl_ou_ajout")) for r in res.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
