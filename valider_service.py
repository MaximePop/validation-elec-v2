"""Validation des corpus ÉLEC migrés vers DoTS / dots-vue — niveau 3 : le corpus servi.

Le niveau 1 (valider.py) lit les fichiers ; celui-ci ouvre le corpus comme un lecteur, à travers
l'API DoTS et l'application dots-vue, et le confronte aux 104 problèmes du catalogue
service/PROBLEMES_A_DETECTER.md (page blanche, note orpheline, balise qui fuit, sommaire faux,
métadonnées, affichage aux quatre largeurs, impression, recherche, parité avec l'ancien site…).

Il demande DoTS et dots-vue lancés, avec le corpus chargé. La recherche (dots-cli-es +
Elasticsearch) et la moisson de l'ancien site (etalon-elec/) sont facultatives : sans elles, les
cases correspondantes sortent « non vérifié », jamais « bon ».

    python valider_service.py --coll christofle --api http://localhost:8080/api/dts --app http://localhost:5173
    python valider_service.py --coll christofle --limit 5          # 5 unités par ressource, pour essayer
    python valider_service.py --limit 0                            # tous les corpus, toutes les unités
    python valider_service.py --coll montferrand --moissonner      # moissonne d'abord l'ancien site

Les dépôts des corpus, dots-vue-elec-settings et hteiml sont clonés depuis GitHub (corpus.json)
s'ils manquent, et mis à jour à chaque passage (--hors-ligne pour s'en passer). Les XSL sont prises dans les dépôts (transform/), disposées comme sur le serveur ;
--transform désigne à la place le dossier webapp/static/transform d'un DoTS, pour contrôler ce qu'il
sert réellement.

Rapport : rapports/service_<date>.md — un tableau ✅/✗/⚠️/— par corpus et par bloc, puis pour
chaque corpus le rapport détaillé rapports/service/tout_<corpus>.md (constat, où regarder, que faire).
Code de sortie : 1 si un problème est en défaut.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.join(ICI, "service")

# les blocs du catalogue (service/PROBLEMES_A_DETECTER.md), dans l'ordre du rapport
BLOCS = [
    ("Lecteur", "Ce que le lecteur voit", range(1, 8)),
    ("Liens", "Les liens et les notes", list(range(8, 16)) + [79, 80, 81]),
    ("Balisage", "Le balisage qui fuit dans le texte", range(16, 22)),
    ("Sommaire", "La structure et le sommaire", list(range(22, 28)) + [78]),
    ("Métadonnées", "Les métadonnées servies", range(28, 33)),
    ("Source", "La source, avant ingestion", list(range(33, 38)) + [82]),
    ("Affichage", "L'affichage et l'impression", range(38, 42)),
    ("API", "L'API", range(42, 45)),
    ("Dépôt", "Le dépôt GitHub et la base", [45, 51, 52]),
    ("Images", "Les images et les fac-similés", range(46, 51)),
    ("Recherche", "La recherche", range(53, 58)),
    ("Parité", "La parité avec l'ancien site", range(58, 62)),
    ("Déploiement", "La base et le déploiement", range(62, 66)),
    ("Divers", "Petites choses", range(66, 72)),
    ("Front", "Ce que le front impose", range(72, 78)),
    ("Configuration", "La configuration et le mapping", range(83, 105)),
]
ECART, OK, AVERT, NV = "✗", "✅", "⚠️", "—"


def git(*args, cwd=None):
    p = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def cloner(url, branche, cible, maj):
    if os.path.isdir(os.path.join(cible, ".git")):
        if maj:
            git("fetch", "-q", "origin", cwd=cible)
            git("checkout", "-q", branche, cwd=cible)
            git("merge", "-q", "--ff-only", "origin/" + branche, cwd=cible)
        return True
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    print("  clone %s (%s)" % (url, branche))
    rc, _, err = git("clone", "-q", "--branch", branche, url, cible)
    if rc:
        print("    ÉCHEC : %s" % err.strip()[-200:])
    return rc == 0


def miroir_transform(conf, corpus, depots, cible):
    """Les XSL telles que DoTS les sert : transform/<collection>/ (le transform/ du dépôt) et
    renderers/hteiml à côté, que les feuilles importent par ../../renderers/hteiml/."""
    shutil.rmtree(cible, ignore_errors=True)
    os.makedirs(cible)
    for c in corpus:
        src = os.path.join(depots, c["depot"], "transform")
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(cible, c["id"]))
    hteiml = os.path.join(depots, "renderers", "hteiml")
    if os.path.isdir(hteiml):
        shutil.copytree(hteiml, os.path.join(os.path.dirname(cible), "renderers", "hteiml"),
                        ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)


def lire_etat(logs, coll):
    try:
        d = json.load(open(os.path.join(logs, "tout_%s.json" % coll), encoding="utf-8"))
    except Exception:
        return None
    etat = {int(k): v["statut"] for k, v in (d.get("etat") or {}).items()}
    for n in d.get("jamais_regardes") or []:
        etat.setdefault(int(n), "nv")
    return etat


def marque(etat, nums):
    s = [etat.get(n, "nv") for n in nums]
    if "defaut" in s:
        return ECART
    if all(x == "bon" for x in s):
        return OK
    if any(x == "bon" for x in s):
        return AVERT
    return NV


def rapport(sortie, entete, resultats, logs):
    L = ["# Validation des corpus — niveau 3 (le corpus servi)", "", entete, "",
         "Légende : %s tout est mesuré et bon · %s au moins un défaut · %s rien de cassé, mais "
         "des cases non vérifiées · %s rien n'a pu être mesuré" % (OK, ECART, AVERT, NV), "",
         "| corpus | " + " | ".join(b[0] for b in BLOCS) + " | défauts | bons | non vérifiés |",
         "|---|" + "---|" * (len(BLOCS) + 3)]
    for coll, etat in resultats:
        if etat is None:
            L.append("| %s | " % coll + " | ".join(NV for _ in BLOCS) + " | — | — | pas de rapport |")
            continue
        cpt = {s: sum(1 for v in etat.values() if v == s) for s in ("defaut", "bon", "nv")}
        L.append("| [%s](service/tout_%s.md) | " % (coll, coll)
                 + " | ".join(marque(etat, b[2]) for b in BLOCS)
                 + " | %d | %d | %d |" % (cpt["defaut"], cpt["bon"], cpt["nv"]))
    L += ["", "## Les blocs", "", "| bloc | ce qu'il contrôle | n° du catalogue |", "|---|---|---|"]
    for court, long_, nums in BLOCS:
        L.append("| %s | %s | %s |" % (court, long_, ", ".join(str(n) for n in nums)))
    L += ["", "Chaque corpus a son rapport détaillé dans `rapports/service/tout_<corpus>.md` : les "
          "défauts avec leur constat, où regarder et que faire, puis les cases non vérifiées avec "
          "leur motif. Un contrôle qui n'a pas tourné n'est jamais compté comme réussi."]
    with open(sortie, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="", help="corpus séparés par des virgules (défaut : tous ceux de corpus.json)")
    ap.add_argument("--api", default="http://localhost:8080/api/dts", help="API DTS de DoTS")
    ap.add_argument("--app", default="http://localhost:5173", help="application dots-vue")
    ap.add_argument("--recherche", default="http://localhost:5003", help="API de recherche dots-cli-es (facultative)")
    ap.add_argument("--es", default="http://localhost:9200", help="Elasticsearch (facultatif)")
    ap.add_argument("--limit", type=int, default=40, help="unités par ressource ; 0 = toutes (défaut : 40)")
    ap.add_argument("--depots", default=os.path.join(ICI, "depots"), help="dossier des clones (défaut : ./depots)")
    ap.add_argument("--settings", default="", help="clone de dots-vue-elec-settings (défaut : <depots>/dots-vue-elec-settings)")
    ap.add_argument("--hteiml", default="", help="clone de hteiml (défaut : <depots>/renderers/hteiml, cloné s'il manque)")
    ap.add_argument("--transform", default="", help="webapp/static/transform d'un DoTS (défaut : miroir des dépôts)")
    ap.add_argument("--etalon", default=os.environ.get("VCE_ETALON") or os.path.join(ICI, "etalon-elec"), help="moisson de l'ancien site (défaut : ./etalon-elec)")
    ap.add_argument("--moissonner", action="store_true", help="moissonner d'abord l'ancien site ÉLEC des corpus choisis")
    ap.add_argument("--hors-ligne", action="store_true", dest="hors_ligne",
                    help="ne pas mettre les clones à jour (par défaut, chaque passage les met à jour depuis GitHub)")
    a = ap.parse_args()
    a.maj = not a.hors_ligne

    conf = json.load(open(os.path.join(ICI, "corpus.json"), encoding="utf-8"))
    voulus = [v for v in a.coll.split(",") if v]
    corpus = [c for c in conf["corpus"] if not voulus or c["id"] in voulus or c["depot"] in voulus]
    inconnus = [v for v in voulus if not any(v in (c["id"], c["depot"]) for c in conf["corpus"])]
    if inconnus:
        sys.exit("corpus inconnu(s) : %s" % ", ".join(inconnus))
    if not os.path.isfile(os.path.join(ICI, "outils", "Saxon-HE-10.9.jar")):
        sys.exit("Outils absents : lancer d'abord  python valider.py --installer")

    org = conf["organisation"].rstrip("/")
    print("Dépôts dans %s" % a.depots)
    for c in corpus:
        cloner("%s/%s.git" % (org, c["depot"]), c["branche"], os.path.join(a.depots, c["depot"]), a.maj)
    settings = a.settings or os.path.join(a.depots, conf["settings"]["depot"])
    if not a.settings:
        cloner("%s/%s.git" % (org, conf["settings"]["depot"]), conf["settings"]["branche"], settings, a.maj)
    if not a.hteiml:
        cloner("%s/%s.git" % (org, conf["hteiml"]["depot"]), conf["hteiml"]["branche"],
               os.path.join(a.depots, "renderers", "hteiml"), a.maj)

    travail = os.path.join(ICI, "rapports", "_travail", "service")
    transform = a.transform
    if not transform:
        transform = os.path.join(travail, "transform")
        miroir_transform(conf, corpus, a.depots, transform)
    logs = os.path.join(ICI, "rapports", "service")
    os.makedirs(logs, exist_ok=True)

    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8",
               VCE_API=a.api, VCE_APP=a.app, VCE_RECHERCHE=a.recherche, VCE_ES=a.es,
               VCE_DEPOTS=a.depots, VCE_SETTINGS=settings, VCE_TRANSFORM=transform,
               VCE_ETALON=a.etalon, VCE_LOGS=logs)

    if a.moissonner:
        sys.path.insert(0, SERVICE)
        noms = sorted({conf_c.get("etalon", conf_c["id"]) for conf_c in corpus})
        print("\nMoissonnage de l'ancien site : %s" % ", ".join(noms))
        subprocess.run([sys.executable, os.path.join(SERVICE, "moissonner_elec.py"), "--corpus", ",".join(noms)],
                       env=env)

    resultats = []
    for c in corpus:
        print("\n" + "#" * 96 + "\n# %s\n" % c["id"] + "#" * 96, flush=True)
        bilan = os.path.join(logs, "tout_%s.json" % c["id"])
        avant = os.stat(bilan).st_mtime_ns if os.path.isfile(bilan) else None
        proc = subprocess.run([sys.executable, os.path.join(SERVICE, "tout_verifier.py"),
                        "--coll", c["id"], "--limit", str(a.limit)], env=env)
        frais = os.path.isfile(bilan) and os.stat(bilan).st_mtime_ns != avant
        if not frais or proc.returncode not in (0, 1, 3):
            print("Aucun bilan exploitable pour %s (code %s)" % (c["id"], proc.returncode))
            resultats.append((c["id"], None))
        else:
            resultats.append((c["id"], lire_etat(logs, c["id"])))

    quand = datetime.datetime.now()
    sortie = os.path.join(ICI, "rapports", "service_%s.md" % quand.strftime("%Y%m%d-%H%M"))
    rapport(sortie, "Passage du %s · API `%s` · application `%s` · %s · XSL : `%s`"
            % (quand.strftime("%d/%m/%Y %H:%M"), a.api, a.app,
               "toutes les unités" if a.limit == 0 else "%d unités par ressource" % a.limit,
               a.transform or "miroir des dépôts"), resultats, logs)
    print("\nRapport : %s" % sortie)
    # verdict par gravité (service/gravite.py) : bloquant → 1, à corriger → 3, sinon 0
    sys.path.insert(0, SERVICE)
    import gravite as G
    gravites = [G.gravite_probleme(n) for _, e in resultats if e for n, s in e.items() if s == "defaut"]
    if any(e is None for _, e in resultats):
        gravites.append(G.BLOQUANT)  # pas de rapport : rien n'a été mesuré, jamais un succès
    sys.exit(G.code_sortie(gravites))


if __name__ == "__main__":
    main()
