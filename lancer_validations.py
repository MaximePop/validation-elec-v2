"""Lancer les huit validations d'un ou plusieurs corpus ÉLEC.

Le lanceur ne remplace pas les outils : il les exécute puis écrit, pour chaque validation et
chaque corpus, ``rapports/Validation N/<corpus>/resultat.md`` et ``resultat.json``. Une case n'est
jamais verte parce qu'un outil n'a pas pu être lancé : elle est alors ``—`` (ou ``⚠️`` si une partie
seulement de la validation a été mesurée).

Exemples ::

    python lancer_validations.py --coll christofle --api http://localhost:8080/api/dts --app http://localhost:5173 --basex C:/basex/bin
    python lancer_validations.py --api http://localhost:8080/api/dts --app http://localhost:5173 --basex C:/basex/bin --moissonner --telecharger-fichiers --strict
    python lancer_validations.py --coll christofle --plan

Par défaut, tous les corpus de corpus.json sont sélectionnés et les contrôles qui demandent DoTS
ou dots-vue sont joués seulement si les deux services répondent. ``--moissonner`` actualise aussi
l'étalon de l'ancien site ; c'est volontairement explicite car cette opération peut être longue.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


ROOT = Path(__file__).resolve().parent
RAPPORTS = ROOT / "rapports"
# en passe parallèle, chaque poste travaille dans sa copie des scripts (ses sorties brutes restent chez lui)
# mais écrit ses résultats et sa progression chez le lanceur principal, sous la date de passe commune
VALIDATIONS = Path(os.environ.get("VCE_RESULTATS") or RAPPORTS)
STATUTS = {"ok": "✅", "a_corriger": "🟠", "ko": "✗", "partiel": "◐", "non_joue": "—", "sans_objet": "s.o.",
           "interrompue": "⏹"}
# codes de sortie des outils (service/gravite.py) : 0 ok, 3 à corriger (réserves), autre = ko (bloquant)
CODES = {0: "ok", 3: "a_corriger"}
NOMS = {
    "1": "Fichiers", "2": "Modifications TEI", "3": "Images", "4": "Liens",
    "5": "Affichage", "6": "Texte servi", "7": "Moisson et parité", "8": "Corpus servi",
}
DOSSIERS_VALIDATIONS = {
    "1": "Validation 1", "2": "Validation 2", "3": "Validation 3", "4": "Validation 4",
    "5": "Validation 5", "6": "Validation 6", "7": "Validation 7", "8": "Validation 8",
}


def repond(url):
    """Tester un service sans en déduire qu'il est sain pour un corpus."""
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return 200 <= r.status < 500
    except Exception:
        return False


def git_revision(path):
    path = Path(path)
    if not (path / ".git").is_dir():
        return {"path": str(path), "revision": None, "etat": "absent ou pas un dépôt Git"}
    def git(*args):
        p = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return p.stdout.strip()
    return {"path": str(path), "revision": git("rev-parse", "HEAD"),
            "branche": git("branch", "--show-current"), "modifications": git("status", "--short")}


def ecrire_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def lien(depart, cible):
    """Lien Markdown relatif, lisible aussi une fois le dossier de rapports déplacé."""
    return os.path.relpath(cible, depart).replace("\\", "/")


def nom_fichier(nom):
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in nom).strip("-")


RAPPORTS_GERES = {"_travail"} | set(DOSSIERS_VALIDATIONS.values())
PROGRESSION = Path(os.environ.get("VCE_PROGRESSION") or RAPPORTS / "_travail" / "progression.json")
JOURNAL = RAPPORTS / "_travail" / "en_cours.log"


def lire_json_ou_rien(chemin):
    try:
        return json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def nom_sur(nom):
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in nom)


def executer_surveille(args, env, journal, delai, silence):
    """Lancer un outil, sa sortie dans `journal`, en surveillant qu'il avance.

    Rend (code, None) s'il finit, (None, raison) s'il est arrêté. Arrêté si le délai total est
    dépassé, ou si `silence` secondes passent sans une ligne de sortie (outil bloqué : c'est ce qui
    faisait « tourner dans le vide » une passe pendant des heures). Toutes les minutes, la date de
    progression.json est rafraîchie : suivi.py voit que le lanceur est vivant."""
    import time
    debut = time.monotonic()
    with open(journal, "w", encoding="utf-8", errors="replace") as f:
        p = subprocess.Popen(args, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=env)
        taille, derniere_sortie, dernier_battement = -1, time.monotonic(), 0.0
        while True:
            try:
                return p.wait(timeout=10), None
            except subprocess.TimeoutExpired:
                pass
            maintenant = time.monotonic()
            try:
                t = os.path.getsize(journal)
            except OSError:
                t = taille
            if t != taille:
                taille, derniere_sortie = t, maintenant
            raison = None
            if delai and maintenant - debut > delai:
                raison = "délai dépassé (%s s)" % delai
            elif silence and maintenant - derniere_sortie > silence:
                raison = "bloqué : aucune sortie depuis %d min" % (silence // 60)
            if raison:
                # La V8 lance plusieurs processus qui héritent du journal.
                if os.name == "nt" and p.poll() is None:
                    subprocess.run(["taskkill.exe", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
                if p.poll() is None:
                    p.kill()
                p.wait()
                return None, raison
            if maintenant - dernier_battement > 60:
                dernier_battement = maintenant
                progression(battement=True)


def progression(**maj):
    """État de la passe en cours, lu par suivi.py : commande en cours et commandes terminées."""
    try:
        etat = json.loads(PROGRESSION.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        etat = {}
    fin = maj.pop("fin", None)
    if maj.pop("battement", None):
        pass  # seule la date « maj » change : le lanceur est vivant
    elif fin:
        etat.setdefault("terminees", []).append(fin)
        etat["en_cours"] = None
    if maj.get("reinitialiser"):
        etat = {k: v for k, v in maj.items() if k != "reinitialiser"}
        etat.update({"terminees": [], "en_cours": None})
    elif "termine" in maj:
        etat.update(termine=maj["termine"], en_cours=None)
    elif maj:
        etat["en_cours"] = maj
    etat["maj"] = dt.datetime.now().isoformat(timespec="seconds")
    ecrire_json(PROGRESSION, etat)


def etat_rapports():
    """État des sorties brutes, sans les caches ni l'index créé par le lanceur."""
    etat = {}
    for chemin in RAPPORTS.rglob("*"):
        try:
            relatif = chemin.relative_to(RAPPORTS)
            # images_<corpus>.jsonl (journal de reprise) et images_<corpus>/ (captures) restent en place :
            # les récolter les effaçait, et la V3 repartait de zéro à chaque passe
            reprise = relatif.parts[0].endswith(".jsonl") or (len(relatif.parts) > 1
                                                               and relatif.parts[0].startswith("images_"))
            if (chemin.is_file() and relatif.parts and relatif.parts[0] not in RAPPORTS_GERES and not reprise):
                stat = chemin.stat()
                etat[str(relatif).replace("\\", "/")] = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            pass
    return etat


def recolter_rapports(avant):
    """Verser les rapports intermédiaires dans le JSON final, puis vider leur emplacement brut."""
    apres = etat_rapports()
    produits = sorted(nom for nom, empreinte in apres.items() if avant.get(nom) != empreinte)
    rapports = []
    for nom in produits:
        source = RAPPORTS / nom
        try:
            entree = {"source": nom, "taille": source.stat().st_size}
            if source.suffix.lower() in {".md", ".json", ".txt", ".xml"}:
                entree["contenu"] = source.read_text(encoding="utf-8", errors="replace")
            else:
                entree["contenu"] = None
                rapports.append(entree)
                continue  # conserver captures et autres pièces binaires
            rapports.append(entree)
            source.unlink()
        except OSError as exc:
            rapports.append({"source": nom, "erreur": str(exc)})
    for dossier in sorted((p for p in RAPPORTS.rglob("*") if p.is_dir()),
                          key=lambda p: len(p.parts), reverse=True):
        try:
            relatif = dossier.relative_to(RAPPORTS)
            if relatif.parts and relatif.parts[0] not in RAPPORTS_GERES and not any(dossier.iterdir()):
                dossier.rmdir()
        except OSError:
            pass
    return rapports


class Passe:
    def __init__(self, args, corpus):
        self.args = args
        self.corpus = corpus
        self.date = os.environ.get("VCE_PASSE") or dt.datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        self.dossier = RAPPORTS
        self.resultats = {c["id"]: {n: {"etat": "non_joue", "commandes": []}
                                    for n in NOMS} for c in corpus}
        self.terminees_reprises = []
        if getattr(args, "reprendre", False):
            prog = lire_json_ou_rien(PROGRESSION) or {}
            self.date = prog.get("passe") or self.date
            self.terminees_reprises = prog.get("terminees", [])

    def dossier_validation(self, validation, coll):
        return VALIDATIONS / DOSSIERS_VALIDATIONS[validation] / coll

    def commande(self, coll, validation, nom, args, condition=True, raison="", sans_objet=""):
        """Jouer une commande et garder toute sa preuve, même si elle échoue."""
        entree = {"nom": nom, "commande": [str(x) for x in args]}
        etat = self.resultats[coll][validation]
        etat["commandes"].append(entree)
        if sans_objet:
            # contrôle qui n'a pas de sens pour ce corpus (corpus.json) : ni validé ni en défaut
            entree.update({"etat": "sans_objet", "raison": sans_objet})
            return
        if not condition:
            entree.update({"etat": "non_joue", "raison": raison})
            return
        if self.args.plan:
            entree.update({"etat": "non_joue", "raison": "plan : commande non exécutée"})
            return
        reprise = self.deja_jouee(coll, validation, nom)
        if reprise:
            entree.clear()
            entree.update(reprise)
            print("  reprise : %s V%s %s déjà jouée (%s)" % (coll, validation, nom, entree["etat"]), flush=True)
            return
        print(f"{coll} V{validation} — {nom} en cours", flush=True)
        avant_rapports = etat_rapports()
        progression(coll=coll, validation=validation, nom=nom, debut=dt.datetime.now().isoformat(timespec="seconds"),
                    commande=subprocess.list2cmdline([str(x) for x in args]))
        # la sortie de l'outil est écrite au fil de l'eau dans _travail/en_cours.log, que suivi.py affiche
        journal = JOURNAL
        journal.parent.mkdir(parents=True, exist_ok=True)
        try:
            # les outils de service/ lisent l'API et l'application dans VCE_API / VCE_APP (service/config.py) :
            # sans elles, ils interrogent les ports par défaut (8080, 5173), pas l'installation choisie
            env = dict(os.environ, VCE_API=self.args.api, VCE_APP=self.args.app, VCE_DEPOTS=self.args.depots,
                       VCE_SETTINGS=self.args.settings or os.path.join(self.args.depots, "dots-vue-elec-settings"),
                       PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            if validation == "1":
                # Récupérer les huit contrôles avant d'écrire le bilan du lanceur.
                env["VCE_SORTIE_V1"] = str(RAPPORTS / "details_v1")
            if self.args.transform:
                env["VCE_TRANSFORM"] = self.args.transform
            code, raison = executer_surveille(args, env, journal, self.args.timeout, self.args.silence * 60)
            if raison:
                entree.update({"etat": "ko", "raison": raison})
            else:
                entree.update({"etat": CODES.get(code, "ko"), "code": code})
        except OSError as e:
            entree.update({"etat": "ko", "raison": "outil non démarré : %s" % e})
        texte = "$ " + subprocess.list2cmdline([str(x) for x in args]) + "\n\n" + \
            journal.read_text(encoding="utf-8", errors="replace")
        print(f"  {STATUTS[entree['etat']]} {entree.get('raison') or 'code ' + str(entree.get('code'))}", flush=True)
        entree["sortie"] = texte
        entree["rapports_outils"] = recolter_rapports(avant_rapports)
        progression(fin={"coll": coll, "validation": validation, "nom": nom, "etat": entree["etat"],
                         "code": entree.get("code"), "raison": entree.get("raison"),
                         "heure": dt.datetime.now().isoformat(timespec="seconds")})
        # gardée sur disque : une passe interrompue la retrouve avec --reprendre au lieu de la rejouer
        ecrire_json(self.fichier_commande(coll, validation, nom), entree)

    def fichier_commande(self, coll, validation, nom):
        return RAPPORTS / "_travail" / "commandes" / self.date / ("%s__V%s__%s.json" % (coll, validation, nom_sur(nom)))

    def deja_jouee(self, coll, validation, nom):
        """Avec --reprendre : la commande déjà finie dans la passe reprise, sinon None."""
        if not self.args.reprendre:
            return None
        gardee = lire_json_ou_rien(self.fichier_commande(coll, validation, nom))
        if gardee and gardee.get("etat") not in (None, "non_joue"):
            return dict(gardee, reprise=True)
        for t in self.terminees_reprises:
            if (t.get("coll"), t.get("validation"), t.get("nom")) == (coll, validation, nom):
                return {"nom": nom, "commande": [], "etat": t.get("etat"), "code": t.get("code"),
                        "raison": t.get("raison"), "reprise": True,
                        "sortie": "(jouée le %s avant l'interruption de la passe ; sortie non conservée)"
                                  % t.get("heure", "?")}
        return None

    def conclure(self):
        for etats in self.resultats.values():
            for resultat in etats.values():
                essais = [x for x in resultat["commandes"] if x["etat"] != "sans_objet"]
                joues = [x for x in essais if x["etat"] != "non_joue"]
                if resultat["commandes"] and not essais:
                    resultat["etat"] = "sans_objet"
                elif any(x["etat"] == "ko" for x in joues):
                    resultat["etat"] = "ko"
                elif not joues:
                    resultat["etat"] = "non_joue"
                elif any(x["etat"] == "non_joue" for x in essais):
                    resultat["etat"] = "partiel"
                elif any(x["etat"] == "a_corriger" for x in joues):
                    resultat["etat"] = "a_corriger"
                else:
                    resultat["etat"] = "ok"


def ecrire_resultats(passe, versions, services, selection):
    """Un dossier par validation, puis exactement un MD et un JSON par corpus."""
    for numero in NOMS:
        (VALIDATIONS / DOSSIERS_VALIDATIONS[numero]).mkdir(parents=True, exist_ok=True)

    for coll, etats in passe.resultats.items():
        if coll not in versions["corpus"]:
            continue
        for numero in selection:
            resultat = etats[numero]
            dossier = passe.dossier_validation(numero, coll)
            dossier.mkdir(parents=True, exist_ok=True)
            donnees = {"validation": {"numero": int(numero), "nom": NOMS[numero]}, "corpus": coll,
                       "passe": passe.date, "etat": resultat["etat"], "services": services,
                       "versions": {"corpus": versions["corpus"][coll], "hteiml": versions["hteiml"],
                                    "dots-vue-settings": versions["dots-vue-settings"],
                                    "dots": versions["dots"], "dots-vue": versions["dots-vue"]},
                       "commandes": resultat["commandes"]}
            ecrire_json(dossier / "resultat.json", donnees)

            lignes = ["# Validation %s — %s" % (numero, NOMS[numero]), "", "Corpus : **%s**" % coll,
                      "", "Passe : **%s**" % passe.date, "", "État : **%s**" % STATUTS[resultat["etat"]],
                      "", "| Commande | État | Résumé |", "|---|---|---|"]
            for cmd in resultat["commandes"]:
                resume = cmd.get("raison") or ("code de sortie %s" % cmd.get("code", "—"))
                lignes.append("| `%s` | %s | %s |" %
                              (subprocess.list2cmdline(cmd["commande"]) or cmd["nom"], STATUTS[cmd["etat"]], resume))
            if not resultat["commandes"]:
                lignes.append("| — | — | validation non sélectionnée |")
            lignes += ["", "Versions du corpus : `%s` (%s)." %
                       (versions["corpus"][coll].get("revision") or "absente",
                        versions["corpus"][coll].get("branche") or "branche inconnue"),
                       "Services : API %s ; dots-vue %s." %
                       ("disponible" if services["api"]["repond"] else "indisponible",
                        "disponible" if services["app"]["repond"] else "indisponible"), ""]
            for cmd in resultat["commandes"]:
                textes = [r for r in cmd.get("rapports_outils", []) if r.get("contenu") and r["source"].endswith(".md")]
                if textes:
                    lignes += ["## Détails — %s" % cmd["nom"], ""]
                    for rapport in textes:
                        lignes += ["### %s" % rapport["source"], "", rapport["contenu"].rstrip(), ""]
            (dossier / "resultat.md").write_text("\n".join(lignes), encoding="utf-8")


# ordre de départ en passe parallèle : les corpus les plus longs d'abord, pour ne pas finir sur eux seuls
LONGS = ["cartulaires", "monumentshistoriques", "montferrand", "saint-denis", "chroniqueslatines",
         "actesroyauxdupoitou", "bellelay", "delescluze", "testaments-poilus", "cjc", "architectes"]
CODE_POSTE = ["*.py", "*.json", "requirements.txt"]
DOSSIERS_POSTE = ["service", "builder"]
PARTAGES = ["outils", "etalon-elec", "depots"]   # lus (ou remplis corpus par corpus) en commun : jonctions


def maj_clones(a, conf, corpus):
    """Une seule mise à jour des clones avant la passe : les postes travaillent ensuite hors ligne
    (trois git pull simultanés sur dots-vue-elec-settings se bloqueraient sur index.lock)."""
    org = conf["organisation"].rstrip("/")
    cibles = [(Path(a.depots) / c["depot"], c.get("github", c["depot"]), c["branche"]) for c in corpus]
    cibles.append((Path(a.settings) if a.settings else Path(a.depots) / conf["settings"]["depot"],
                   conf["settings"]["depot"], conf["settings"]["branche"]))
    cibles.append((Path(a.hteiml) if a.hteiml else Path(a.depots) / "renderers" / "hteiml",
                   conf["hteiml"]["depot"], conf["hteiml"]["branche"]))
    for chemin, depot, branche in cibles:
        if (chemin / ".git").is_dir():
            p = subprocess.run(["git", "-C", str(chemin), "pull", "--ff-only", "-q"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
        else:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            p = subprocess.run(["git", "clone", "-q", "--branch", branche, "%s/%s.git" % (org, depot), str(chemin)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("  clone %-28s %s" % (chemin.name, "à jour" if p.returncode == 0 else
                                      "ÉCHEC : " + (p.stderr or p.stdout).strip()[:150]), flush=True)


def preparer_poste(numero):
    """Copie des scripts (sorties brutes séparées) ; outils et étalon partagés par jonction."""
    import glob
    import shutil
    poste = RAPPORTS / "_travail" / "postes" / ("p%d" % numero)
    poste.mkdir(parents=True, exist_ok=True)
    for nom in PARTAGES:
        lien_ = poste / nom
        if os.path.isjunction(lien_) or lien_.is_symlink():
            os.rmdir(lien_)          # retire la jonction seule, jamais le dossier visé
        if not lien_.exists() and (ROOT / nom).exists():
            subprocess.run(["cmd", "/c", "mklink", "/J", str(lien_), str(ROOT / nom)], capture_output=True)
    for motif in CODE_POSTE:
        for f in glob.glob(str(ROOT / motif)):
            shutil.copy2(f, poste)
    for d in DOSSIERS_POSTE:
        shutil.copytree(ROOT / d, poste / d, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    return poste


def paralleliser(a, conf, corpus):
    """Passe parallèle : N postes, chacun lance ce même script sur un corpus à la fois."""
    import threading
    passe = dt.datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    rang = {c: i for i, c in enumerate(LONGS)}
    file_ = sorted((c["id"] for c in corpus), key=lambda c: rang.get(c, len(LONGS)))
    n = min(a.paralleles, len(file_))
    print("Passe parallèle %s : %d corpus sur %d postes" % (passe, len(file_), n), flush=True)
    if not a.hors_ligne:
        print("Mise à jour des clones :", flush=True)
        maj_clones(a, conf, corpus)
    postes = [preparer_poste(i + 1) for i in range(n)]
    fichiers = [str(RAPPORTS / "_travail" / ("progression_p%d.json" % (i + 1))) for i in range(n)]
    for f in fichiers:
        try:
            os.remove(f)
        except OSError:
            pass
    etat = {"passe": passe, "pid": os.getpid(), "corpus": file_, "paralleles": n, "postes": fichiers,
            "faits": [], "termine": False}
    verrou = threading.Lock()

    def noter():
        etat["maj"] = dt.datetime.now().isoformat(timespec="seconds")
        ecrire_json(PROGRESSION, etat)
    noter()

    # options transmises aux postes : celles de la ligne de commande, sans --coll ni --paralleles
    transmis, sauter = [], False
    for x in sys.argv[1:]:
        if sauter:
            sauter = False
            continue
        if x in ("--coll", "--paralleles"):
            sauter = True
            continue
        if x.startswith(("--coll=", "--paralleles=")):
            continue
        transmis.append(x)
    if "--hors-ligne" not in transmis:
        transmis.append("--hors-ligne")
    if "--depots" not in transmis:
        transmis += ["--depots", a.depots]
    codes = []

    def travailler(i):
        poste, journal = postes[i], RAPPORTS / "_travail" / "postes" / ("p%d.log" % (i + 1))
        env = dict(os.environ, VCE_RESULTATS=str(VALIDATIONS), VCE_PROGRESSION=fichiers[i], VCE_PASSE=passe,
                   VCE_POSTE="p%d" % (i + 1), VCE_ETALON=str(ROOT / "etalon-elec"), PYTHONIOENCODING="utf-8")
        while True:
            with verrou:
                if not file_restante:
                    return
                coll = file_restante.pop(0)
            with open(journal, "a", encoding="utf-8") as f:
                f.write("\n=== %s %s\n" % (dt.datetime.now().isoformat(timespec="seconds"), coll))
                f.flush()
                p = subprocess.run([sys.executable, str(poste / "lancer_validations.py"), "--coll", coll] + transmis,
                                   cwd=poste, stdout=f, stderr=subprocess.STDOUT, env=env)
            with verrou:
                codes.append(p.returncode)
                etat["faits"].append({"coll": coll, "poste": "p%d" % (i + 1), "code": p.returncode,
                                      "heure": dt.datetime.now().isoformat(timespec="seconds")})
                noter()

    file_restante = list(file_)
    fils = [threading.Thread(target=travailler, args=(i,)) for i in range(n)]
    for t in fils:
        t.start()
    for t in fils:
        t.join()
    etat["termine"] = True
    noter()
    print("Passe %s terminée" % passe, flush=True)
    return 1 if any(codes) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--api", default="http://localhost:8080/api/dts", help="API DTS")
    ap.add_argument("--app", default="http://localhost:5173", help="application dots-vue")
    ap.add_argument("--basex", default="", help="dossier bin/ de BaseX 12 ; active les tests unitaires de V8")
    ap.add_argument("--dots", default="", help="clone de DoTS pour les tests unitaires")
    ap.add_argument("--dots-vue", default="", help="clone de dots-vue, relevé dans le manifeste")
    ap.add_argument("--depots", default=str(ROOT / "depots"), help="clones des corpus")
    ap.add_argument("--settings", default="", help="clone de dots-vue-elec-settings (défaut : <depots>/dots-vue-elec-settings)")
    ap.add_argument("--hteiml", default="", help="clone de hteiml (défaut : <depots>/renderers/hteiml)")
    ap.add_argument("--transform", default="", help="webapp/static/transform du DoTS contrôlé (défaut : miroir des dépôts)")
    ap.add_argument("--hors-ligne", action="store_true", dest="hors_ligne",
                    help="ne mettre à jour aucun clone (corpus, réglages, hteiml, DoTS) depuis GitHub")
    ap.add_argument("--public", default="", help="dossier public/ de dots-vue, pour les images locales")
    ap.add_argument("--limit", type=int, default=30,
                    help="unités par ressource, réparties sur toute la ressource (défaut 30) ; 0 = exhaustif (des heures "
                         "sur les cartulaires : 14 392 pages)")
    ap.add_argument("--limit-v8", type=int, default=40, dest="limit_v8",
                    help="unités par ressource pour la synthèse V8 (défaut 40) : ses contrôles unité par unité "
                         "sont déjà joués en entier par les V3 à V6 ; 0 = exhaustif")
    ap.add_argument("--moissonner", action="store_true", help="actualiser les pages et fichiers de l'ancien site (long)")
    ap.add_argument("--telecharger-fichiers", action="store_true", help="avec --moissonner, rapatrier les fichiers")
    ap.add_argument("--only", default="", help="validations à jouer, séparées par des virgules (ex. 1,4,8)")
    ap.add_argument("--timeout", type=int, default=3600, help="délai par commande, en secondes")
    ap.add_argument("--limit-images", type=int, default=20, dest="limit_images",
                    help="V3 : unités par ressource, réparties sur toute la ressource (défaut 20) ; 0 = toutes (des heures)")
    ap.add_argument("--silence", type=int, default=30,
                    help="minutes sans aucune sortie avant d'arrêter un outil bloqué (défaut 30 ; 0 = jamais)")
    ap.add_argument("--reprendre", action="store_true",
                    help="reprendre la passe de rapports/_travail/progression.json : les commandes déjà finies "
                         "ne sont pas rejouées (même --coll et --only que la passe interrompue)")
    ap.add_argument("--plan", action="store_true", help="écrire la passe et ses commandes sans les exécuter")
    ap.add_argument("--strict", action="store_true", help="code 1 si une case n'est pas ✅")
    ap.add_argument("--paralleles", type=int, default=1,
                    help="corpus traités en même temps (défaut 1 ; 3 au plus conseillé : BaseX sature au-delà)")
    a = ap.parse_args()
    if min(a.limit, a.limit_images, a.limit_v8, a.timeout, a.silence) < 0:
        ap.error("les limites et délais doivent être positifs ou nuls")
    selection = set(filter(None, a.only.split(","))) or set(NOMS)
    inconnues = selection - set(NOMS)
    if inconnues:
        ap.error("validation(s) inconnue(s) : %s" % ", ".join(sorted(inconnues)))
    if a.telecharger_fichiers and not a.moissonner:
        ap.error("--telecharger-fichiers demande --moissonner")

    conf = json.loads((ROOT / "corpus.json").read_text(encoding="utf-8"))
    demandes = set(filter(None, a.coll.split(",")))
    corpus = [c for c in conf["corpus"] if not demandes or c["id"] in demandes or c["depot"] in demandes]
    if not corpus or demandes - {x for c in corpus for x in (c["id"], c["depot"])}:
        ap.error("corpus inconnu ou vide : %s" % a.coll)

    if a.moissonner and a.paralleles > 1 and not a.plan:
        print("Moisson en série pour préserver le bilan.json commun.")
        a.paralleles = 1
    if a.paralleles > 1 and len(corpus) > 1 and not a.plan:
        return paralleliser(a, conf, corpus)

    api_ok, app_ok = (False, False) if a.plan else (repond(a.api), repond(a.app))
    services_ok = api_ok and app_ok
    services = {"api": {"url": a.api, "repond": api_ok}, "app": {"url": a.app, "repond": app_ok}}
    passe = Passe(a, corpus)
    if not a.plan:
        # en reprise, on garde les commandes finies (terminees) : seuls le pid et les services changent
        progression(reinitialiser=True, passe=passe.date, pid=os.getpid(), corpus=[c["id"] for c in corpus],
                    validations=sorted(selection), services=services, termine=False,
                    poste=os.environ.get("VCE_POSTE"), journal=str(JOURNAL))
        if a.reprendre and passe.terminees_reprises:
            etat = lire_json_ou_rien(PROGRESSION) or {}
            etat["terminees"] = passe.terminees_reprises
            etat["reprise"] = True
            ecrire_json(PROGRESSION, etat)
    py = sys.executable

    def versions_de(liste):
        return {"corpus": {c["id"]: git_revision(Path(a.depots) / c["depot"]) for c in liste},
                "hteiml": git_revision(Path(a.hteiml) if a.hteiml else Path(a.depots) / "renderers" / "hteiml"),
                "dots-vue-settings": git_revision(Path(a.settings) if a.settings else
                                                  Path(a.depots) / conf["settings"]["depot"]),
                "dots": git_revision(Path(a.dots) if a.dots else ROOT / "outils" / "dots"),
                "dots-vue": git_revision(a.dots_vue) if a.dots_vue else
                {"path": None, "revision": None, "etat": "clone non indiqué (--dots-vue)"}}

    for c in corpus:
        coll = c["id"]
        def jouer(n, nom, commande, condition=True, raison="", sans_objet=""):
            if n in selection:
                passe.commande(coll, n, nom, commande, condition, raison, sans_objet)
        options_clones = ((["--settings", a.settings] if a.settings else [])
                          + (["--hteiml", a.hteiml] if a.hteiml else []))
        jouer("1", "fichiers", [py, "valider.py", "--coll", coll, "--depots", a.depots] + options_clones)
        jouer("2", "modifications", [py, "modifs.py", "--coll", coll, "--depots", a.depots],
              sans_objet=c.get("modifs", ""))
        # la fidélité (rétroconversion comme parité) est jouée une seule fois, en V7 : même commande
        image = [py, "valider_images.py", "--coll", coll, "--depots", a.depots, "--api", a.api, "--app", a.app,
                 "--limit", str(a.limit_images)] + (["--public", a.public] if a.public else [])
        jouer("3", "images", image, services_ok, "DoTS et dots-vue doivent répondre")
        if "3" in selection and not a.public:
            passe.commande(coll, "3", "images-locales", [], False,
                           "dossier public/ de dots-vue non indiqué (--public)")
        if "3" in selection:
            passe.commande(coll, "3", "Nakala-production", [], False,
                           "DOI de production et métadonnées à contrôler humainement")
        jouer("4", "liens", [py, "service/liens.py", "--coll", coll, "--api", a.api, "--unites", str(a.limit)],
              api_ok, "DoTS doit répondre")
        jouer("4", "clics", [py, "service/cliquer_liens.py", "--coll", coll, "--api", a.api, "--app", a.app,
                             "--limit", str(a.limit)], services_ok, "DoTS et dots-vue doivent répondre")
        jouer("5", "affichage", [py, "service/controle_affichage.py", "--coll", coll, "--limit", str(a.limit)],
              services_ok, "DoTS et dots-vue doivent répondre")
        jouer("5", "mots-soudes", [py, "service/mots_soudes.py", "--coll", coll, "--api", a.api,
                                      "--unites", str(a.limit)], api_ok, "DoTS doit répondre")
        jouer("6", "couverture", [py, "service/couverture_texte.py", "--coll", coll, "--api", a.api],
              api_ok, "DoTS doit répondre")
        jouer("7", "moisson-pages", [py, "service/moissonner_elec.py", "--corpus", c.get("etalon", coll)], a.moissonner,
              "à lancer avec --moissonner pour actualiser l'étalon")
        fichiers = [py, "service/moissonner_fichiers.py", "--coll", coll]
        if a.telecharger_fichiers:
            fichiers.append("--telecharger")
        jouer("7", "moisson-fichiers", fichiers, a.moissonner,
              "à lancer avec --moissonner pour actualiser l'étalon")
        if "7" in selection and not a.telecharger_fichiers:
            passe.commande(coll, "7", "fichiers-joints", [], False,
                           "rapatriement non demandé (--telecharger-fichiers)")
        jouer("7", "parité", [py, "fidelite.py", "--coll", coll, "--depots", a.depots])
        jouer("7", "interactions", [py, "service/interactions_ancien_site.py", "--coll", coll])
        jouer("8", "corpus-servi", [py, "valider_service.py", "--coll", coll, "--api", a.api, "--app", a.app,
                                     "--limit", str(a.limit_v8), "--depots", a.depots] + options_clones
                                    + (["--transform", a.transform] if a.transform else [])
                                    + (["--hors-ligne"] if a.hors_ligne else []), services_ok,
              "DoTS et dots-vue doivent répondre")
        jouer("8", "xml", [py, "service/controle_xml.py", "--coll", coll, "--depots", a.depots])
        unitaire = [py, "tests_unitaires.py", "--coll", coll, "--basex", a.basex, "--depots", a.depots, "--api", a.api]
        if a.dots:
            unitaire += ["--dots", a.dots]
        if a.hors_ligne:
            unitaire.append("--hors-ligne")
        jouer("8", "tests-unitaires", unitaire, bool(a.basex), "BaseX 12 non indiqué (--basex)")
        if "8" in selection:
            passe.commande(coll, "8", "accessibilité-et-téléchargement-TEI", [], False,
                           "pas encore mesurés par un outil")
        # résultats écrits dès qu'un corpus est fini : une passe interrompue garde les corpus faits
        passe.conclure()
        if a.plan:
            # --plan n'écrit JAMAIS dans Validation N/ : il remplaçait les vrais résultats par des « non joué »
            for n in sorted(selection):
                for x in passe.resultats[coll][n]["commandes"]:
                    print("  V%s %-22s %s" % (n, x["nom"], subprocess.list2cmdline(x.get("commande") or [])
                                              or "(%s)" % (x.get("raison") or x["etat"])))
            continue
        ecrire_resultats(passe, versions_de([c]), services, selection)

    if not a.plan:
        progression(termine=True)
    if a.plan:
        print("Plan seulement : rien n'a été joué ni écrit.")
        return 0
    print("Rapports : %s" % ", ".join("rapports/%s" % DOSSIERS_VALIDATIONS[n]
                                       for n in sorted(selection)))
    etats = [e[n]["etat"] for e in passe.resultats.values() for n in selection]
    return 1 if a.strict and any(x not in ("ok", "sans_objet") for x in etats) else 0


if __name__ == "__main__":
    sys.exit(main())
