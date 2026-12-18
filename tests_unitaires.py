"""Tests unitaires de DoTS joués sur chaque corpus : la base BaseX du corpus est-elle saine ?

DoTS a sa propre suite de tests XQUnit (dépôt dots-suite/dots, dossier tests/), écrite pour sa
CI sur un corpus de test. Les tests prennent le nom de la base en paramètre (dbName) : ce script
les joue sur la base de CHAQUE corpus ÉLEC chargé dans BaseX.

    python tests_unitaires.py --basex C:/basex/bin --coll interpares2
    python tests_unitaires.py --basex C:/basex/bin --api http://localhost:8081/api/dts
    python tests_unitaires.py --basex C:/basex/bin --dots C:/dots       # DoTS déjà cloné ailleurs

Il demande BaseX 12 (le dossier bin/, avec la configuration et le dépôt de modules de DoTS) et,
pour les tests de l'API, DoTS lancé. Sans --dots, la branche dev de dots-suite/dots est clonée
dans outils/dots (puis mise à jour à chaque passage).

LES TESTS JOUÉS (dossier tests/project_create/ de DoTS) :
  db_create_test                  la base existe ; nombre de documents et de collections conforme
                                  au dossier du projet (data/, metadata/) ; métadonnées et mapping
                                  présents dans la base
  project_registers_create_test   registres de ressources et de fragments valides contre leur RNG ;
                                  projet unique ; identifiants de ressource et de fragment uniques ;
                                  nombre d'enfants (totalChildren) exact
  dots_switcher_update_test       le corpus est inscrit une fois dans le switcher, qui est valide ;
                                  identifiants uniques
  TEI_add_id_test                 les identifiants ajoutés aux TEI à l'ingestion sont présents
  responses_api_test              un échantillon de ressources (Collection) et de fragments
                                  (Navigation) répond 200 en application/ld+json
Ces tests ne font que LIRE : leurs fonctions de préparation et de nettoyage, qui créaient ou
supprimaient une base, sont commentées dans DoTS. Le script le vérifie avant de lancer (aucun
%updating actif dans les fichiers de tests) et refuse de jouer une suite qui écrirait. Les tests
add_document_test et del_document_test ne sont pas joués : ils vérifient un ajout ou une
suppression de document qu'on vient de faire.

Rapport : rapports/tests_unitaires_<date>.md (+ le XML JUnit de chaque corpus dans
rapports/tests_unitaires/). Code de sortie 1 si un test échoue.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
CONF = json.load(open(os.path.join(ICI, "corpus.json"), encoding="utf-8"))
DOTS_GIT = "https://github.com/dots-suite/dots.git"
SUITE = "tests/project_create"


def dots_local(chemin, hors_ligne):
    if chemin:
        return chemin
    cible = os.path.join(ICI, "outils", "dots")
    if not os.path.isdir(os.path.join(cible, ".git")):
        subprocess.run(["git", "clone", "--branch", "dev", DOTS_GIT, cible], check=True)
    elif not hors_ligne:
        subprocess.run(["git", "-C", cible, "pull", "--ff-only", "-q"])
    return cible


def ecritures_actives(dossier):
    """Les déclarations %updating NON commentées dans les tests : il ne doit y en avoir aucune
    hors du module de préparation (dots_test_setup.xq, qui n'est appelé que par elles)."""
    trouvees = []
    for nom in sorted(os.listdir(dossier)):
        if not nom.endswith(".xq") or nom == "dots_test_setup.xq":
            continue
        texte = open(os.path.join(dossier, nom), encoding="utf-8").read()
        sans_commentaires = re.sub(r"\(:.*?:\)", "", texte, flags=re.S)
        if re.search(r"%updating", sans_commentaires):
            trouvees.append(nom)
    return trouvees


def jouer(coll, a, dots, sortie):
    basex = os.path.join(a.basex, "basex.bat" if os.name == "nt" else "basex")
    xml = os.path.join(sortie, "%s.xml" % coll)
    depot = os.path.join(a.depots, next((c["depot"] for c in CONF["corpus"] if c["id"] == coll), coll))
    cmd = [basex, "-b", "dbName=%s" % coll, "-b", "projectDirPath=%s" % depot.replace("\\", "/"),
           "-b", "options=map{}", "-b", "baseUri=%s/collection" % a.api.rstrip("/"),
           "-o", xml, "-t", SUITE + "/"]
    avant = os.stat(xml).st_mtime_ns if os.path.isfile(xml) else None
    p = subprocess.run(cmd, cwd=dots, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       shell=(os.name == "nt"))
    if not os.path.isfile(xml) or os.path.getsize(xml) == 0 or os.stat(xml).st_mtime_ns == avant:
        return {"erreur": (p.stderr or p.stdout or "aucune sortie").strip()[-400:]}
    try:
        racine = ET.parse(xml).getroot()
    except ET.ParseError as exc:
        return {"erreur": "JUnit illisible : %s" % exc}
    cas = []
    for s in racine.iter("testsuite"):
        fichier = os.path.basename(s.get("name", ""))
        for t in s.iter("testcase"):
            echec = t.find("failure")
            erreur = t.find("error")
            etat = "échec" if echec is not None else ("erreur" if erreur is not None else "ok")
            detail = ""
            for e in (echec, erreur):
                if e is not None:
                    detail = (e.get("message") or "") + " " + " ".join(x.text or "" for x in e.iter() if x is not e)
            cas.append({"suite": fichier, "test": t.get("name"), "etat": etat, "detail": re.sub(r"\s+", " ", detail).strip()[:300]})
    if not cas:
        return {"erreur": "Aucun test XQUnit dans le rapport JUnit"}
    # Artefact Windows : checkNumberColls compte les sous-dossiers de data/ comme les chemins qui
    # finissent par « / » ; sous Windows, file:descendants() les termine par « \ » et le test trouve
    # 0 dossier. Si data/ a bien des sous-dossiers, ce n'est pas un défaut des données.
    if os.name == "nt":
        sous = [d for d in os.listdir(os.path.join(depot, "data")) if os.path.isdir(os.path.join(depot, "data", d))]             if os.path.isdir(os.path.join(depot, "data")) else []
        for c in cas:
            if c["test"] == "checkNumberColls" and c["etat"] != "ok" and "directory = 0" in c["detail"] and sous:
                c["etat"] = "artefact"
                c["detail"] += " — artefact Windows : data/ a %d sous-dossier(s), que le test ne voit pas sous Windows" % len(sous)
    return {"cas": cas, "duree": racine.get("time", "")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--basex", required=True, help="dossier bin/ de BaseX 12 (celui qui sert DoTS)")
    ap.add_argument("--dots", default="", help="clone de DoTS (défaut : outils/dots, cloné depuis dots-suite/dots@dev)")
    ap.add_argument("--api", default="http://localhost:8080/api/dts", help="API DTS, pour les tests de réponse")
    ap.add_argument("--depots", default=os.path.join(ICI, "depots"), help="clones des corpus (défaut : ./depots)")
    ap.add_argument("--hors-ligne", action="store_true", dest="hors_ligne", help="ne pas mettre à jour le clone de DoTS")
    a = ap.parse_args()

    dots = dots_local(a.dots, a.hors_ligne)
    actives = ecritures_actives(os.path.join(dots, SUITE))
    if actives:
        print("REFUS : des tests écriraient dans la base (%%updating actif) : %s" % ", ".join(actives))
        print("Ces tests créent ou suppriment une base : ne pas les jouer sur les bases des corpus.")
        return 2
    sortie = os.path.join(ICI, "rapports", "tests_unitaires")
    os.makedirs(sortie, exist_ok=True)
    commit = subprocess.run(["git", "-C", dots, "log", "-1", "--format=%h %ad", "--date=short"],
                            capture_output=True, text=True).stdout.strip()
    res = {}
    for coll in [c for c in (a.coll.split(",") if a.coll else [c["id"] for c in CONF["corpus"]]) if c]:
        r = jouer(coll, a, dots, sortie)
        res[coll] = r
        if "erreur" in r:
            print("%-22s —  %s" % (coll, r["erreur"][:150]))
            continue
        n_ok = sum(1 for c in r["cas"] if c["etat"] in ("ok", "artefact"))
        print("%-22s %s %d / %d tests réussis" % (coll, "✅" if n_ok == len(r["cas"]) else "✗", n_ok, len(r["cas"])), flush=True)

    tests = []
    for r in res.values():
        for c in r.get("cas", []):
            if (c["suite"], c["test"]) not in tests:
                tests.append((c["suite"], c["test"]))
    horo = datetime.datetime.now()
    md = os.path.join(ICI, "rapports", "tests_unitaires_%s.md" % horo.strftime("%Y%m%d-%H%M"))
    L = ["# Tests unitaires de DoTS sur les corpus — %s" % horo.strftime("%d/%m/%Y %H:%M"), "",
         "DoTS `%s` (%s) · API `%s` · suite `%s`" % (dots, commit, a.api, SUITE), "",
         "| corpus | verdict | réussis | " + " | ".join("`%s`" % t for _, t in tests) + " |",
         "|---|---|---|" + "---|" * len(tests)]
    for coll, r in res.items():
        if "erreur" in r:
            L.append("| %s | — | non joué |" % coll + " |" * len(tests))
            continue
        etat = {(c["suite"], c["test"]): c["etat"] for c in r["cas"]}
        n_ok = sum(1 for c in r["cas"] if c["etat"] in ("ok", "artefact"))
        L.append("| %s | %s | %d / %d | %s |" % (coll, "✅" if n_ok == len(r["cas"]) else "✗", n_ok, len(r["cas"]),
                 " | ".join({"ok": "✅", "échec": "✗", "erreur": "✗", "artefact": "⚠️"}.get(etat.get(t), "—") for t in tests)))
    L += ["", "⚠️ = artefact du test sous Windows, pas un défaut des données (voir le détail) ; — = corpus non joué "
          "(base absente ou BaseX en erreur) ou test absent du passage.", ""]
    for coll, r in res.items():
        mauvais = [c for c in r.get("cas", []) if c["etat"] != "ok"]
        if "erreur" in r or mauvais:
            L += ["## %s" % coll, ""]
            if "erreur" in r:
                L.append("- non joué : `%s`" % r["erreur"].replace("`", "'"))
            for c in mauvais:
                L.append("- **%s** (%s) : %s" % (c["test"], c["suite"], c["detail"] or c["etat"]))
            L.append("")
    with open(md, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("Rapport : %s" % md)
    if not res or any("erreur" in r for r in res.values()):
        return 1
    return 1 if any(c["etat"] in ("échec", "erreur") for r in res.values() for c in r.get("cas", [])) else 0


if __name__ == "__main__":
    sys.exit(main())
