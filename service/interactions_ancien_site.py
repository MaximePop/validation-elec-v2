"""Ce que l'ancien site ÉLEC permettait de FAIRE : inventaire des interactions, pour vérifier qu'aucune
n'a été perdue dans dots-vue. Lit la moisson (service/moissonner_elec.py), pas le site en ligne.

    python service/interactions_ancien_site.py --coll bellelay
    python service/interactions_ancien_site.py                      # tous les corpus moissonnés

Pour chaque corpus, sur TOUTES les pages vivantes de la moisson :
  - formulaires (méthode, action, champs) : recherche, filtres ;
  - menus <select> et leur gestionnaire : choix d'un mois, d'un tome, d'un feuillet ;
  - gestionnaires on* (onclick, onchange, onmouseover…) et le NOM de la fonction appelée ;
  - cartes-images (<map>, nombre de <area>), iframes, <object>, audio, vidéo, <details> ;
  - scripts : externes (avec les fonctions qu'ils définissent, lus dans assets/ de la moisson)
    et en ligne ;
  - familles de pages (motif d'URL, nombres remplacés par N) : l'arborescence du site, à
    retrouver dans le sommaire de dots-vue.

Le rapport est une LISTE À COCHER : chaque interaction, avec son nombre de pages et une page
d'exemple, est à retrouver dans dots-vue (ou à déclarer abandonnée). Le script ne juge pas : une
interaction n'a pas d'équivalent mesurable automatiquement de l'autre côté.

Rapport : rapports/interactions_<date>.md (+ .json).
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import urllib.parse

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from config import ETALON, CORPUS, RACINE, etalon_de     # noqa: E402

HANDLER = re.compile(r'on(click|change|mouseover|mouseout|mousemove|submit|load|keyup|keydown)\s*=\s*"\s*([A-Za-z_$][\w$.]*)', re.I)


def famille(url, base_path):
    p = urllib.parse.urlsplit(url).path
    rel = p[len(base_path):] if p.startswith(base_path) else p
    return re.sub(r"\d+", "N", rel) or "/"


def corpus(coll):
    nom = etalon_de(coll)
    dossier = os.path.join(ETALON, nom)
    fiche = os.path.join(dossier, "index.json")
    if not os.path.isfile(fiche):
        return None
    index = json.load(open(fiche, encoding="utf-8"))
    racine = min((u for u in index), key=len) if index else ""
    base_path = urllib.parse.urlsplit(racine).path
    traits = collections.defaultdict(lambda: {"pages": 0, "exemple": "", "detail": collections.Counter()})
    familles, fam_ex, scripts = collections.Counter(), {}, {}
    vues = 0
    for url, v in index.items():
        f = v.get("fichier") or ""
        if not f.startswith("pages/") or v.get("morte"):
            continue
        try:
            h = open(os.path.join(dossier, f), encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        vues += 1
        fam = famille(url, base_path)
        familles[fam] += 1
        fam_ex.setdefault(fam, url)
        vus_ici = set()

        def note(nom, detail=None):
            t = traits[nom]
            if nom not in vus_ici:
                t["pages"] += 1
                vus_ici.add(nom)
            t["exemple"] = t["exemple"] or url
            if detail:
                t["detail"][detail] += 1

        for m in re.finditer(r"<form\b([^>]*)>(.*?)</form>", h, re.S | re.I):
            act = re.search(r'action\s*=\s*"([^"]*)"', m.group(1))
            met = re.search(r'method\s*=\s*"([^"]*)"', m.group(1))
            champs = re.findall(r'<(?:input|select|textarea)\b[^>]*name\s*=\s*"([^"]+)"', m.group(2), re.I)
            note("formulaire", "%s %s [%s]" % ((met.group(1).lower() if met else "get"),
                                               act.group(1) if act else "", ",".join(sorted(set(champs))[:8])))
        for m in re.finditer(r"<select\b([^>]*)>", h, re.I):
            oc = re.search(r'on(?:change|click)\s*=\s*"([^"]*)"', m.group(1))
            note("menu déroulant", oc.group(1)[:60] if oc else "sans gestionnaire")
        for m in HANDLER.finditer(h):
            note("gestionnaire", "on%s=%s" % (m.group(1).lower(), m.group(2)))
        if re.search(r"<map\b", h, re.I):
            note("carte-image", "%d zones" % len(re.findall(r"<area\b", h, re.I)))
        for tag in ("iframe", "object", "embed", "audio", "video", "canvas", "details"):
            if re.search(r"<%s\b" % tag, h, re.I):
                note(tag)
        for src in re.findall(r'<script[^>]+src\s*=\s*"([^"]+)"', h, re.I):
            su = urllib.parse.urljoin(url, src)
            note("script externe", su)
            scripts.setdefault(su, None)
        if re.search(r"<script[^>]*>\s*[^<\s]", h, re.I):
            note("script en ligne")
    # fonctions des scripts externes, lues dans la moisson (assets/)
    for su in list(scripts):
        a = index.get(su) or {}
        chemin = os.path.join(dossier, a.get("fichier", "")) if a.get("fichier") else ""
        if chemin and os.path.isfile(chemin):
            js = open(chemin, encoding="utf-8", errors="replace").read()
            scripts[su] = sorted(set(re.findall(r"function\s+([A-Za-z_$][\w$]*)", js)))[:40]
    return {"site": racine, "pages_lues": vues,
            "traits": {k: {"pages": v["pages"], "exemple": v["exemple"], "detail": dict(v["detail"].most_common(12))}
                       for k, v in sorted(traits.items(), key=lambda kv: -kv[1]["pages"])},
            "familles": [{"motif": f, "pages": n, "exemple": fam_ex[f]} for f, n in familles.most_common()],
            "scripts": scripts}


def ecrire(res, sortie):
    os.makedirs(sortie, exist_ok=True)
    base = os.path.join(sortie, "interactions_%s" % datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    L = ["# Interactions de l'ancien site ÉLEC — %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "",
         "Moisson : `%s`. Chaque ligne est à retrouver dans dots-vue, ou à déclarer abandonnée." % ETALON, ""]
    for coll, r in res.items():
        if r is None:
            L += ["## %s" % coll, "", "Pas de moisson : lancer `python service/moissonner_elec.py --corpus %s`." % etalon_de(coll), ""]
            continue
        L += ["## %s" % coll, "", "%s · %d pages lues" % (r["site"], r["pages_lues"]), "",
              "| à vérifier | interaction | pages | détail (les plus fréquents) | exemple |", "|---|---|---|---|---|"]
        for k, t in r["traits"].items():
            det = " ; ".join("%s ×%d" % (d, n) for d, n in list(t["detail"].items())[:5]).replace("|", "\\|")
            L.append("| ☐ | %s | %d | %s | %s |" % (k, t["pages"], det or "—", t["exemple"]))
        fonctions = {su: f for su, f in r["scripts"].items() if f}
        if fonctions:
            L += ["", "Fonctions des scripts du site :", ""]
            for su, f in fonctions.items():
                L.append("- `%s` : %s" % (su, ", ".join(f)))
        L += ["", "Familles de pages (arborescence à retrouver dans le sommaire) :", "",
              "| motif | pages | exemple |", "|---|---|---|"]
        for fam in r["familles"][:40]:
            L.append("| `%s` | %d | %s |" % (fam["motif"], fam["pages"], fam["exemple"]))
        L.append("")
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return base + ".md"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()
    res = {}
    for coll in [c for c in (a.coll.split(",") if a.coll else CORPUS) if c]:
        r = corpus(coll)
        res[coll] = r
        if r is None:
            print("%-22s pas de moisson dans %s" % (coll, ETALON))
        else:
            print("%-22s %4d pages | %s" % (coll, r["pages_lues"], ", ".join(
                "%s %d" % (k, t["pages"]) for k, t in r["traits"].items())))
    print("Rapport : %s" % ecrire(res, a.sortie))
    return 0


if __name__ == "__main__":
    sys.exit(main())
