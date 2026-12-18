"""Banc avant / après : prouver qu'un changement de XSL ou de CSS n'a rien cassé.

C'est la mesure qui a servi à chaque allègement des surcharges (« chaque retrait a été vérifié en
comparant le HTML servi par DoTS avant et après »). Deux temps :

    python service/avant_apres.py --coll christofle --etiquette avant      # 1. avant le changement
    (modifier la XSL ou la CSS, redéployer)
    python service/avant_apres.py --coll christofle --etiquette apres      # 2. après
    python service/avant_apres.py --comparer avant apres                   # 3. le verdict

Chaque passage relève, pour les mêmes unités (réparties sur toute la ressource, --unites par
ressource, parmi celles que dots-vue sait ouvrir par leur adresse, plus la page de garde : le
document entier sans ref) :
  - le HTML servi par l'API DoTS (mediaType=html), tel quel ;
  - avec --app, la page dans dots-vue : une capture d'écran et des mesures (police, taille,
    interligne, couleur du texte et des titres, largeur du texte, images cassées, débordement
    horizontal, longueur du texte affiché). --sans-ecran pour ne mesurer que le HTML.

La comparaison donne, unité par unité : HTML identique à l'octet, identique au blanc près, ou
différent (avec le premier écart) ; et les DÉGRADATIONS de l'écran : image cassée apparue,
débordement apparu, texte perdu (plus de 2 % de caractères en moins), changement de police ou de
taille. Un retrait « sans effet » doit sortir en HTML identique.

Sorties : rapports/avant_apres/<etiquette>/ (HTML, captures, mesures.json) et
rapports/avant_apres_<avant>_<apres>.md. Code de sortie 1 si une dégradation est relevée.
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
BANC = os.path.join(RACINE, "rapports", "avant_apres")


def options():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--etiquette", default="", help="nom du passage : avant, apres, ou tout autre repère")
    ap.add_argument("--comparer", nargs=2, metavar=("AVANT", "APRES"), help="comparer deux passages déjà faits")
    ap.add_argument("--api", default="", help="API DTS (défaut : VCE_API, sinon http://localhost:8080/api/dts)")
    ap.add_argument("--app", default="", help="dots-vue (défaut : VCE_APP, sinon http://localhost:5173)")
    ap.add_argument("--unites", type=int, default=5, help="unités par ressource (défaut 5 ; 0 = toutes)")
    ap.add_argument("--sans-ecran", action="store_true", help="HTML seulement, sans navigateur")
    ap.add_argument("--attente", type=int, default=30, help="secondes d'attente du texte de l'unité (défaut 30) : "
                    "une grosse ressource peut mettre 20 s à s'afficher")
    return ap.parse_args()


A = options() if __name__ == "__main__" else None
if A and A.api:
    os.environ["VCE_API"] = A.api
if A and A.app:
    os.environ["VCE_APP"] = A.app
sys.path.insert(0, ICI)
from config import API, APP, CORPUS, conf_de                                     # noqa: E402
from dts import ressources, membres, html_unite, echantillon, collections_servies  # noqa: E402
from liens import modele                                                         # noqa: E402

JS_MESURE = """
() => {
  // le bloc de contenu le plus long : chez certains corpus, le premier #article de la page est vide
  const blocs = [...document.querySelectorAll('#text-view, #article, article, .document, main')];
  const c = blocs.sort((x, y) => (y.innerText || '').length - (x.innerText || '').length)[0] || document.body;
  const cs = getComputedStyle(c);
  const h = c.querySelector('h1, h2, h3');
  return {
    police: cs.fontFamily.slice(0, 80), taille: cs.fontSize, interligne: cs.lineHeight, couleur: cs.color,
    largeur_texte: Math.round(c.getBoundingClientRect().width),
    titre: h ? {tag: h.tagName, police: getComputedStyle(h).fontFamily.slice(0, 60),
                taille: getComputedStyle(h).fontSize, couleur: getComputedStyle(h).color} : null,
    images_cassees: [...document.images].filter(i => i.complete && i.naturalWidth === 0).length,
    debordement: document.documentElement.scrollWidth > window.innerWidth + 2,
    texte: (c.innerText || '').length
  };
}
"""


def nom_fichier(coll, res, ref):
    brut = "%s__%s__%s" % (coll, res, ref or "_garde")
    propre = re.sub(r"[^A-Za-z0-9._-]+", "_", brut)
    return propre[:120] + ("_" + hashlib.md5(brut.encode()).hexdigest()[:6] if len(propre) > 120 else "")


def passage():
    dossier = os.path.join(BANC, A.etiquette)
    os.makedirs(dossier, exist_ok=True)
    servies = set(collections_servies())
    if not servies:
        print("L'API ne répond pas : %s" % API)
        return 2
    cibles = []
    for coll in [c for c in (A.coll.split(",") if A.coll else CORPUS) if c]:
        if coll not in servies:
            print("%-22s non servi par %s" % (coll, API))
            continue
        conf = conf_de(coll)
        for res in ressources(coll):
            mbs = membres(res)
            # seulement les unités que dots-vue sait ouvrir par leur adresse (cf. liens.py) : une
            # descendante d'une unité éditée en entier s'ouvre sur une page vide
            caches = modele(mbs, conf)["caches"]
            ouvrables = [m["identifier"] for m in mbs if m["identifier"] not in caches]
            cibles += [(coll, res, None)] + [(coll, res, u) for u in echantillon(ouvrables, A.unites)]
    mesures = {"etiquette": A.etiquette, "api": API, "app": None if A.sans_ecran else APP,
               "date": datetime.datetime.now().isoformat(timespec="seconds"), "unites": {}}
    for coll, res, ref in cibles:
        h = html_unite(res, ref)
        cle = nom_fichier(coll, res, ref)
        if h is not None:
            with open(os.path.join(dossier, cle + ".html"), "w", encoding="utf-8", newline="") as f:
                f.write(h)
        mesures["unites"][cle] = {"corpus": coll, "ressource": res, "ref": ref, "html": h is not None}
    if not A.sans_ecran:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            nav = p.chromium.launch()
            page = nav.new_page(viewport={"width": 1280, "height": 1000})
            for coll, res, ref in cibles:
                cle = nom_fichier(coll, res, ref)
                url = "%s/%s/document/%s" % (APP, coll, res) + ("?refId=%s" % ref if ref else "")
                try:
                    page.goto(url, wait_until="networkidle", timeout=180000)
                    try:   # le texte de l'unité arrive après le chargement réseau sur les grosses ressources
                        page.wait_for_function("() => { const t = document.querySelector('#text-view, #article, article');"
                                               " return t && t.innerText.trim().length > 0 }", timeout=A.attente * 1000)
                    except Exception:
                        pass
                    page.wait_for_timeout(1000)
                    page.screenshot(path=os.path.join(dossier, cle + ".png"), full_page=False)
                    mesures["unites"][cle]["ecran"] = page.evaluate(JS_MESURE)
                except Exception as e:
                    mesures["unites"][cle]["ecran"] = {"erreur": str(e)[:150]}
                print("%-22s %-40s capturée" % (coll, (ref or "(page de garde)")[:40]), flush=True)
            nav.close()
    with open(os.path.join(dossier, "mesures.json"), "w", encoding="utf-8") as f:
        json.dump(mesures, f, ensure_ascii=False, indent=1)
    print("Passage « %s » : %d unités dans %s" % (A.etiquette, len(cibles), dossier))
    return 0


def lire(et):
    d = os.path.join(BANC, et)
    f = os.path.join(d, "mesures.json")
    if not os.path.isfile(f):
        raise SystemExit("pas de passage « %s » (%s)" % (et, f))
    return d, json.load(open(f, encoding="utf-8"))


def comparer(av, ap):
    da, ma = lire(av)
    db, mb = lire(ap)
    lignes, degradations, compte = [], [], {"identique": 0, "blancs": 0, "different": 0, "absent": 0}
    for cle in sorted(set(ma["unites"]) | set(mb["unites"])):
        ua, ub = ma["unites"].get(cle), mb["unites"].get(cle)
        if not ua or not ub or not ua.get("html") or not ub.get("html"):
            compte["absent"] += 1
            degradations.append("%s : unité absente d'un des deux passages" % cle)
            continue
        ha = open(os.path.join(da, cle + ".html"), encoding="utf-8", newline="").read()
        hb = open(os.path.join(db, cle + ".html"), encoding="utf-8", newline="").read()
        if ha == hb:
            etat = "identique"
        elif re.sub(r"\s+", " ", ha) == re.sub(r"\s+", " ", hb):
            etat = "blancs"
        else:
            etat = "different"
            d = next((l for l in difflib.unified_diff(ha.split(">"), hb.split(">"), lineterm="", n=0)
                      if l.startswith(("-", "+")) and not l.startswith(("---", "+++"))), "")
            lignes.append("- `%s` : HTML différent, 1er écart `%s`" % (cle, d[:160].replace("`", "'")))
        compte[etat] += 1
        ea, eb = ua.get("ecran") or {}, ub.get("ecran") or {}
        if ea and eb and "erreur" not in ea and "erreur" not in eb:
            if eb["images_cassees"] > ea["images_cassees"]:
                degradations.append("%s : images cassées %d → %d" % (cle, ea["images_cassees"], eb["images_cassees"]))
            if eb["debordement"] and not ea["debordement"]:
                degradations.append("%s : débordement horizontal apparu" % cle)
            if ea["texte"] and eb["texte"] < ea["texte"] * 0.98:
                degradations.append("%s : texte affiché %d → %d caractères" % (cle, ea["texte"], eb["texte"]))
            for k in ("police", "taille", "interligne", "couleur"):
                if ea[k] != eb[k]:
                    lignes.append("- `%s` : %s %s → %s" % (cle, k, ea[k], eb[k]))
            if (ea.get("titre") or {}) != (eb.get("titre") or {}):
                lignes.append("- `%s` : titre %s → %s" % (cle, ea.get("titre"), eb.get("titre")))
        elif eb.get("erreur") and not ea.get("erreur"):
            degradations.append("%s : la page ne s'ouvre plus dans dots-vue (%s)" % (cle, eb["erreur"][:80]))
    md = os.path.join(RACINE, "rapports", "avant_apres_%s_%s.md" % (av, ap))
    L = ["# Banc avant / après — « %s » → « %s »" % (av, ap), "",
         "Passages du %s et du %s · API `%s`" % (ma["date"], mb["date"], mb["api"]), "",
         "| HTML identique | identique au blanc près | différent | unité absente | dégradations à l'écran |",
         "|---|---|---|---|---|",
         "| %d | %d | %d | %d | %d |" % (compte["identique"], compte["blancs"], compte["different"], compte["absent"], len(degradations)),
         "", "**Verdict : %s**" % ("✗ dégradation" if degradations else
                                  ("✅ aucun changement du HTML servi" if not compte["different"] else
                                   "⚠️ HTML changé sans dégradation mesurée : regarder les captures")), ""]
    if degradations:
        L += ["## Dégradations", ""] + ["- " + d for d in degradations] + [""]
    if lignes:
        L += ["## Changements", ""] + lignes[:300] + [""]
    L += ["Captures : `%s` et `%s`." % (da, db)]
    with open(md, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("HTML : %d identiques, %d au blanc près, %d différents, %d absents ; %d dégradation(s)" % (
        compte["identique"], compte["blancs"], compte["different"], compte["absent"], len(degradations)))
    print("Rapport : %s" % md)
    return 1 if degradations else 0


def main():
    if A.comparer:
        return comparer(*A.comparer)
    if not A.etiquette:
        print("indiquer --etiquette <nom> (un passage) ou --comparer <avant> <apres>")
        return 2
    return passage()


if __name__ == "__main__":
    sys.exit(main())
