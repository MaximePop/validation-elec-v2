"""Le script unique : tout vérifier sur un corpus, et rendre UN seul rapport lisible.

    python service/tout_verifier.py --coll arbrissel --limit 0
    python service/tout_verifier.py --coll christofle --limit 60
    python service/tout_verifier.py --tous

Il joue les six outils, relit leurs rapports, et **rattache chaque résultat à son numéro dans
`PROBLEMES_A_DETECTER.md`**. C'est ce rattachement qui permet au rapport de montrer les 104
cases : celles qui sont bonnes, celles qui sont en défaut, et — le plus important — **celles que
personne n'a regardées**.

    crawl_complet.py          les détecteurs sur le HTML servi, unité par unité
    recette_corpus.py         source, citation, métadonnées, configuration, API
    depots_migration_check    le dépôt et sa branche migration
    controle_affichage.py     l'écran aux quatre largeurs, et l'impression
    valider_sources.py        CSS, XSL, schémas, et ce que sert la base

RÈGLE. Un contrôle qui n'a pas tourné n'est pas un contrôle réussi. Le rapport sépare toujours
« mesuré et bon » de « jamais mesuré », et dit pourquoi pour chacun.

Sortie : `logs/tout_<corpus>.md` — le seul fichier à lire — plus `tout_<corpus>.json`,
`tout_<corpus>.txt` (la sortie brute de chaque outil) et les rapports de chaque outil.
"""
import argparse
import datetime
import glob
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from couverture import numeros_de, tous_couverts, SANS_CONTROLE, COUVRE      # noqa: E402
import gravite as G                                                          # noqa: E402
try:
    from remedes import fiche_numero, fiche as fiche_controle, REMEDES
except Exception:
    REMEDES = {}

    def fiche_numero(_):
        return {}

    def fiche_controle(_):
        return {}


def remplir(t):
    """Remplace les gabarits d'une fiche par les valeurs de ce corpus."""
    if not t:
        return t
    for cle, val in GABARITS.items():
        t = t.replace("{%s}" % cle, str(val))
    return t


def conseil(num, vus):
    """La fiche du problème ; à défaut celle du contrôle qui l'a levé."""
    f = fiche_numero(num)
    if f.get("probleme"):
        return f
    for ident in vus:
        if any(ident == c or ident.startswith(c) for c in REMEDES):
            return fiche_controle(ident)
    return {}

from config import (LOGS, DEPOTS, SETTINGS, API, APP, ES, RECHERCHE, PROBLEMES,   # noqa: E402
                    CORPUS, depot_de)
PY = sys.executable
HORS = {"bfm", "ENCPOS", "CLEM", "theater"}

# les seize sections de PROBLEMES_A_DETECTER.md
SECTIONS = [
    ("Ce que le lecteur voit", range(1, 8)),
    ("Les liens et les notes", range(8, 16)),
    ("Le balisage qui fuit", range(16, 22)),
    ("La structure et le sommaire", range(22, 28)),
    ("Les métadonnées", range(28, 33)),
    ("La source", range(33, 38)),
    ("L'affichage et l'impression", range(38, 42)),
    ("L'API", range(42, 45)),
    ("Le dépôt GitHub", [45, 51, 52]),
    ("Les images et les fac-similés", range(46, 51)),
    ("La recherche", range(53, 58)),
    ("La parité avec l'ancien site", range(58, 62)),
    ("La base et le déploiement", range(62, 66)),
    ("Petites choses", range(66, 72)),
    ("Ce que le front impose", range(72, 78)),
    ("Index, liens et titres", [78, 79, 80, 81]),
    ("La configuration et le mapping", range(82, 105)),
]

# Les problèmes que les détecteurs du crawl savent regarder (crawl_complet + detecteurs).
NUMS_CRAWL = (3, 8, 9, 10, 11, 13, 15, 16, 17, 18, 19, 20, 21, 27, 32, 42,
              46, 47, 50, 66, 71, 72, 78, 79, 80, 81)

# Les fiches de remedes.py sont ecrites avec des gabarits ({coll}, {paquet}...). Non
# remplis, le rapport donne « https://github.com/chartes/{repo} » a lire : inutilisable.
GABARITS = {}

ETAT = {}      # numéro -> {"statut": bon|defaut|nv, "constats": [...], "vus": [ident]}
JOURNAL = []
TXT = {"f": None}


def dire(l=""):
    print(l)
    if TXT["f"]:
        TXT["f"].write(l + chr(10))
        TXT["f"].flush()


def brut(l):
    if TXT["f"]:
        TXT["f"].write(l + chr(10))


def poser(num, statut, ident, message, raison="", sure=False):
    """Enregistre l'état d'un problème. Un défaut l'emporte sur un bon ; un bon sur un non vu.

    `raison` ne sert qu'aux non vérifiés. `sure=True` quand l'outil a réellement tourné et
    a dit lui-même pourquoi il n'a rien mesuré : ce motif-là remplace le motif provisoire
    posé avant le lancement, qui sinon mentirait."""
    e = ETAT.setdefault(num, {"statut": "nv", "constats": [], "vus": [], "raison": "",
                              "raison_sure": False})
    if raison and (sure or not e["raison"]) and not (e.get("raison_sure") and not sure):
        e["raison"] = raison
        e["raison_sure"] = sure or e.get("raison_sure", False)
    if ident not in e["vus"]:
        e["vus"].append(ident)
    rang = {"nv": 0, "bon": 1, "defaut": 2}
    if rang[statut] > rang[e["statut"]]:
        e["statut"] = statut
    if statut == "defaut" and message:
        e["constats"].append("%s — %s" % (ident, message))


def marquer_nv(prefixes, raison):
    """L'outil n'a pas rendu de rapport : tout ce qu'il sait regarder passe en non vérifié."""
    for cle, nums in COUVRE.items():
        if any(cle.startswith(p) for p in prefixes):
            for num in nums:
                poser(num, "nv", cle, "", raison)


# compteur de verify_corpus.py (contrôle R10) -> problème(s) de PROBLEMES_A_DETECTER.md
R10_COMPTEURS = {"notes_sans_cible": [8], "retours_sans_cible": [9], "ancres_mortes": [10],
                 "img_erreur": [7], "liens_racine_ou_inconnus": [11, 12], "redirige": [12],
                 "erreurs_console": [4], "apparat_sans_texte": [8], "navigation": [12]}


def verser(entrees, cle_ident, cle_statut="statut", cle_msg="message"):
    """Verse les lignes d'un rapport JSON dans l'état des problèmes."""
    n = 0
    for x in entrees:
        if not isinstance(x, dict) or cle_statut not in x:
            continue
        ident = str(x.get(cle_ident) or "")
        nums = numeros_de(ident)
        # P33 lit la forme des XSL du paquet. S'il n'y en a aucune, il n'a rien examine :
        # son ecart parle du paquet incomplet (n°52), pas des defauts qu'il cherchait.
        if ident == "P33" and str(x.get(cle_msg, "")).startswith("0 feuille"):
            for n in numeros_de("P33"):
                poser(n, "nv", "P33", "",
                      "le paquet ne contient aucune XSL : la forme des feuilles "
                      "n'a pas pu être lue", sure=True)
            nums = [52]
        if not nums:
            continue
        # INFO n'est pas un « bon » : c'est une remarque (« non évaluable », « convention »,
        # « cible morte à expliquer ») qui ne prouve pas que le problème est absent. Non vérifié.
        st = {"OK": "bon", "ECART": "defaut", "INFO": "nv", "N/V": "nv"}.get(x[cle_statut])
        if not st:
            continue
        # R10 porte huit compteurs : un écart sur l'un ne met en défaut que SON problème,
        # pas les sept que couvre R10 (« erreurs_console=2 » ne casse ni les notes ni les images)
        fautifs = None
        if ident == "R10" and st == "defaut":
            fautifs = set()
            for d in x.get("detail") or []:
                compteur = str(d).split("=")[0]
                fautifs.update(R10_COMPTEURS.get(compteur, nums))
            fautifs = fautifs or set(nums)     # écart sans compteur nommé (navigation en erreur)
        for num in nums:
            st_num = st if fautifs is None or num in fautifs else "bon"
            # un N/V rendu par l'outil porte son propre motif : il vaut mieux que le nôtre
            poser(num, st_num, ident, x.get(cle_msg, ""),
                  raison="%s : %s" % (ident, x.get(cle_msg, "")) if st_num == "nv" else "",
                  sure=(st_num == "nv"))
        n += 1
    return n


def verser_interactions(actes):
    """Ce que seule une action révèle : ouvrir une unité, replier un menu, télécharger.
    Sans acte mesuré, on rend N/V — on ne déduit pas qu'un bouton marche."""
    SEUIL = 4.0          # secondes : au-delà, l'interaction est lente

    def poser_groupe(ident, faits, faute, message, rien):
        for num in numeros_de(ident):
            if not faits:
                poser(num, "nv", ident, "", rien)
            else:
                poser(num, "defaut" if faute else "bon", ident, message)

    clics = [a for a in actes if "clic_ouvre" in a]
    poser_groupe("A-clic", clics,
                 any((not a["clic_ouvre"]) or a.get("clic_vide") for a in clics),
                 "%d clic(s) sur un lien d'unité, %d qui n'ouvrent rien ou rendent une page vide"
                 % (len(clics), sum(1 for a in clics
                                    if (not a["clic_ouvre"]) or a.get("clic_vide"))),
                 "aucun lien d'unité cliquable trouvé dans les pages sondées")

    lents = [a for a in actes if "clic_secondes" in a or "bascule_secondes" in a]
    pires = [max(a.get("clic_secondes", 0), a.get("bascule_secondes", 0)) for a in lents]
    poser_groupe("A-lent", lents, any(x > SEUIL for x in pires),
                 "interaction la plus lente : %.1f s (seuil %.0f s), sur %d mesure(s)"
                 % (max(pires or [0]), SEUIL, len(lents)),
                 "aucune interaction n'a pu être chronométrée")

    replis = [a for a in actes if "bascule_change" in a]
    poser_groupe("A-repli", replis, any(not a["bascule_change"] for a in replis),
                 "%d bascule(s) actionnées, %d qui ne changent pas d'état"
                 % (len(replis), sum(1 for a in replis if not a["bascule_change"])),
                 "rien de repliable n'était visible dans les pages sondées")

    telech = [a for a in actes if "telech_code" in a]
    poser_groupe("A-telech", telech,
                 any(a["telech_code"] != 200 or a.get("telech_octets", 0) < 32 for a in telech),
                 "%d téléchargement(s) suivis, %d qui ne rendent pas de fichier"
                 % (len(telech), sum(1 for a in telech
                                     if a["telech_code"] != 200
                                     or a.get("telech_octets", 0) < 32)),
                 "aucun lien de téléchargement dans les pages sondées")


def lancer(titre, cmd, attendu, timeout=7200):
    t0 = time.time()
    dire("")
    dire("  %s" % titre)
    avant = os.path.getmtime(attendu) if attendu and os.path.isfile(attendu) else 0
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except Exception as e:
        dire("    ÉCHEC : %s" % type(e).__name__)
        JOURNAL.append((titre, "échec", type(e).__name__, 0))
        return None
    brut("-" * 96)
    brut("$ " + " ".join(cmd))
    for flux in (p.stdout, p.stderr):
        if (flux or "").strip():
            brut(flux.rstrip())
    frais = attendu and os.path.isfile(attendu) and os.path.getmtime(attendu) > avant
    d = time.time() - t0
    lignes = [l for l in (p.stdout or "").splitlines() if l.strip()]
    bilan = next((l for l in reversed(lignes) if "BILAN" in l or "problème" in l), "")
    if bilan:
        dire("    " + bilan.strip()[:120])
    err = [l for l in (p.stderr or "").splitlines() if l.strip()]
    if err:
        dire("    ⚠ %d ligne(s) d'erreur, dont : %s" % (len(err), err[-1].strip()[:90]))
    dire("    %s en %.0f s" % ("joué" if frais else "SANS RAPPORT", d))
    JOURNAL.append((titre, "joué" if frais else "sans rapport", bilan.strip()[:90], round(d)))
    return attendu if frais else None


# ce que controle_xml.py relève (règle → identifiant de contrôle de couverture.py)
RUBRIQUE_XML = [
    ("pointeur sans cible", "XML-pointeur"),
    ("xml:id en double", "XML-doublon"),
    ("mojibake", "XML-mojibake"),
    ("entité échappée", "XML-entite"),
    ("balise écrite en clair", "XML-balise"),
    ("élément hors TEI", "XML-structure"),
    ("racine TEI", "XML-structure"),
    ("bien-formé", "XML-structure"),
    ("encodage", "XML-structure"),
]


def verser_xml(d, coll):
    """Verse le rapport de controle_xml.py. Un « bon » n'est donné que si le contrôle a tourné
    et n'a rien relevé ; la bonne formation seule ne prouve pas la validité (n°35) : elle ne
    donne jamais de « bon », seulement un défaut."""
    c = d.get(coll) if isinstance(d, dict) else None
    if not c or c.get("absent"):
        marquer_nv(["XML"], "le contrôle des XML n'a pas rendu de rapport")
        return
    trouves = {}
    for fich, lst in (c.get("par_fichier") or {}).items():
        for regle, gravite, ln, extrait in lst:
            if gravite != "erreur":
                continue
            for motif, cle in RUBRIQUE_XML:
                if regle.startswith(motif):
                    trouves.setdefault(cle, []).append((fich, ln, extrait))
                    break
    for cle in ("XML-pointeur", "XML-doublon", "XML-mojibake", "XML-entite", "XML-balise", "XML-structure"):
        for num in numeros_de(cle):
            if cle in trouves:
                fich, ln, ex = trouves[cle][0]
                poser(num, "defaut", cle, "%d cas dans les XML ; premier : %s ligne %d : %s"
                      % (len(trouves[cle]), fich, ln, str(ex)[:90]))
            elif cle != "XML-structure":
                poser(num, "bon", cle, "")


def lire(chemin):
    try:
        return json.load(open(chemin, encoding="utf-8"))
    except Exception:
        return None


def paquet_de(coll):
    """Le paquet d'import du corpus, ou None. Un paquet est un dossier qui a un data/
    contenant au moins un .xml — sinon on prendrait un dossier de bases BaseX pour un paquet.

    Les paquets ne sont pas tous au meme endroit : certains sont dans Dots_vue_propre,
    d'autres dans les clones git, d'autres encore dans Downloads/<corpus>/dots-import.
    Chercher a un seul endroit, c'est rapporter « non verifie » sur trente controles."""
    candidats = [os.path.join(DEPOTS, depot_de(coll))]
    for p in candidats:
        # data/ est la forme attendue ; src/ est celle de plusieurs depots (cartulaires).
        # On accepte les deux et on laisse recette_corpus juger l'arborescence : c'est son
        # P01, et c'est le probleme n°52. Ce qu'on refuse ici, c'est un dossier sans aucun
        # TEI — un dossier de bases BaseX, par exemple, qui n'est pas un paquet.
        for d in ("data", "src"):
            if glob.glob(os.path.join(p, d, "*.xml")):
                return p
    return None


def ressources_de(coll):
    # ressources des sous-collections comprises (le CJC range les siennes par auteur)
    from dts import ressources
    try:
        return [r for r in ressources(coll) if r]
    except Exception:
        return []


def services_recherche():
    """Elasticsearch et l'API branchee dev repondent-ils tous les deux ?"""
    debout = 0
    for u in (ES, RECHERCHE + "/collection"):
        try:
            urllib.request.urlopen(u, timeout=5).read()
            debout += 1
        except Exception:
            pass
    return debout == 2


def api_debout():
    try:
        urllib.request.urlopen(API + "/collection", timeout=8).read()
        return True
    except Exception:
        return False


# ============================================================ le rapport

def titre_probleme(num, index):
    return index.get(num, "problème n° %d" % num)


def charger_index():
    """Les libellés des 104, lus dans PROBLEMES_A_DETECTER.md."""
    out = {}
    f = PROBLEMES
    if os.path.isfile(f):
        for l in io.open(f, encoding="utf-8"):
            m = re.match(r"\| (\d+) \| ([^|]+) \|", l)
            if m:
                out[int(m.group(1))] = m.group(2).strip()
    return out


def rapport(coll, tag, secondes):
    index = charger_index()
    defauts = sorted(n for n, e in ETAT.items() if e["statut"] == "defaut")
    bons = sorted(n for n, e in ETAT.items() if e["statut"] == "bon")
    nv = sorted(n for n, e in ETAT.items() if e["statut"] == "nv")
    jamais = sorted(set(index) - set(ETAT))
    grav = {n: G.gravite_probleme(n) for n in defauts}
    par_grav = {g: [n for n in defauts if grav[n] == g] for g in (G.BLOQUANT, G.A_CORRIGER, G.INFO)}
    verdict = G.pire(grav.values())

    md = os.path.join(LOGS, "tout_%s.md" % tag)
    with io.open(md, "w", encoding="utf-8") as f:
        f.write("# %s — vérification complète\n\n" % coll)
        f.write("*%s · %d min*\n\n"
                % (datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
                   max(1, round(secondes / 60))))
        f.write("> **%s**  \n> %d problèmes en défaut (%d bloquants · %d à corriger · %d pour info) · "
                "%d vérifiés et bons · %d non vérifiés · %d jamais regardés sur %d\n\n"
                % ({G.BLOQUANT: "NON PRÊT — des défauts bloquants",
                    G.A_CORRIGER: "PRÊT AVEC RÉSERVES — rien de bloquant, des défauts à corriger"}
                   .get(verdict, "Aucun défaut bloquant ni à corriger"),
                   len(defauts), len(par_grav[G.BLOQUANT]), len(par_grav[G.A_CORRIGER]),
                   len(par_grav[G.INFO]), len(bons), len(nv), len(jamais), len(index)))

        for g, titre in ((G.BLOQUANT, "Bloquant"), (G.A_CORRIGER, "À corriger"), (G.INFO, "Pour info")):
            if not par_grav[g]:
                continue
            f.write("## %s — %d problème%s\n\n"
                    % (titre, len(par_grav[g]), "s" if len(par_grav[g]) > 1 else ""))
            for num in par_grav[g]:
                fi = conseil(num, ETAT[num]["vus"])
                f.write("### n° %d — %s\n\n" % (num, titre_probleme(num, index)))
                if fi.get("probleme"):
                    f.write("%s\n\n" % remplir(fi["probleme"]))
                for c in ETAT[num]["constats"][:4]:
                    f.write("- **Constat :** %s\n" % c.replace("|", "/")[:400])
                if fi.get("voir"):
                    f.write("- **Regarder :** %s\n" % remplir(fi["voir"]))
                if fi.get("regler"):
                    f.write("- **Faire :** %s\n" % remplir(fi["regler"]))
                f.write("\n")

        if nv or jamais:
            f.write("## Non vérifié — %d problème%s\n\n"
                    % (len(nv) + len(jamais), "s" if len(nv) + len(jamais) > 1 else ""))
            f.write("Ce ne sont pas des succès. Pour chacun, pourquoi rien n'a été mesuré.\n\n")
            f.write("| n° | problème | pourquoi |\n|---|---|---|\n")
            for num in sorted(set(nv) | set(jamais)):
                if num in ETAT:
                    motif = (ETAT[num].get("raison")
                             or "le contrôle %s n'a pas pu s'exécuter"
                                % (", ".join(ETAT[num]["vus"][:2]) or "concerné"))
                else:
                    motif = SANS_CONTROLE.get(num, "aucun contrôle ne le couvre encore")
                f.write("| %d | %s | %s |\n"
                        % (num, titre_probleme(num, index), motif))
            f.write("\n")

        f.write("## Les %d cases, section par section\n\n" % len(index))
        marque = {"defaut": "**défaut**", "bon": "bon", "nv": "non vérifié"}
        for nom, plage in SECTIONS:
            nums = [n for n in plage if n in index]
            if not nums:
                continue
            f.write("### %s\n\n| n° | problème | état |\n|---|---|---|\n" % nom)
            for n in nums:
                e = ETAT.get(n)
                etat = marque[e["statut"]] if e else "non vérifié"
                f.write("| %d | %s | %s |\n" % (n, index[n], etat))
            f.write("\n")

        f.write("## Ce qui a été joué\n\n| outil | état | durée | bilan |\n|---|---|---|---|\n")
        for t, e, m, d in JOURNAL:
            f.write("| %s | %s | %s s | %s |\n" % (t, e, d, (m or "").replace("|", "/")))
        f.write("\n---\n\n*Sortie brute : `tout_%s.txt` · données : `tout_%s.json` · "
                "définition des problèmes : `PROBLEMES_A_DETECTER.md`.*\n" % (tag, tag))

    with io.open(os.path.join(LOGS, "tout_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump({"corpus": coll, "date": datetime.datetime.now().isoformat(),
                   "secondes": secondes, "journal": JOURNAL, "verdict": verdict,
                   "gravites": {str(k): v for k, v in sorted(grav.items())},
                   "etat": {str(k): v for k, v in sorted(ETAT.items())},
                   "jamais_regardes": jamais}, f, ensure_ascii=False, indent=1)

    dire("")
    dire("=" * 96)
    dire("%s — %d défaut(s), %d bon(s), %d non vérifié(s), %d jamais regardé(s) sur %d"
         % (coll.upper(), len(defauts), len(bons), len(nv), len(jamais), len(index)))
    dire("=" * 96)
    for g in (G.BLOQUANT, G.A_CORRIGER, G.INFO):
        for num in par_grav[g]:
            dire("  %-10s n°%-4d %-46s %s" % (G.LIBELLE[g], num, titre_probleme(num, index)[:46],
                                              (ETAT[num]["constats"][0] if ETAT[num]["constats"] else "")[:60]))
    dire("")
    dire("Rapport : %s" % md)
    return verdict


# ============================================================ main

def verifier(coll, limite, tag=None):
    tag = tag or coll
    t0 = time.time()
    os.makedirs(LOGS, exist_ok=True)
    TXT["f"] = io.open(os.path.join(LOGS, "tout_%s.txt" % tag), "w", encoding="utf-8")
    paquet = paquet_de(coll)
    debout = api_debout()
    res = ressources_de(coll) if debout else []
    GABARITS.clear()
    GABARITS.update({
        "coll": coll, "repo": depot_de(coll),
        "paquet": paquet or "(aucun paquet trouvé)",
        "api": API, "app": APP,
        "res": res[0] if res else "<ressource>",
        "ref": "<unité>",
        "conf": os.path.join(SETTINGS, "%s.conf.json" % coll),
        "css": os.path.join(SETTINGS, coll),
    })

    dire("=" * 96)
    dire("TOUT VÉRIFIER — %s          %s"
         % (coll, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    dire("paquet      : %s" % (paquet or "AUCUN — les contrôles de source seront non vérifiés"))
    dire("API         : %s — %s" % (API, "elle répond" if debout else "ÉTEINTE"))
    dire("échantillon : %s" % ("toutes les unités" if limite == 0 else "%d par ressource" % limite))
    dire("=" * 96)

    # --- 1. le crawl : les détecteurs sur le HTML servi ------------------
    if debout:
        f = lancer("crawl des unités (détecteurs sur le HTML servi)",
                   [PY, os.path.join(HERE, "crawl_complet.py"), "--coll", coll,
                    "--limit", str(limite)],
                   os.path.join(LOGS, "crawl_%s.json" % coll))
        d = lire(f) if f else None
        if d:
            for p in d.get("problemes", []):
                num = p.get("num")
                if num:
                    poser(num, "defaut", "crawl",
                          p.get("detail") or "%d unité(s) sur %d" % (p.get("unites", 0),
                                                                     p.get("sur", 0)))
            for s in d.get("systematiques", []):
                poser(s["num"], "defaut", "crawl",
                      "systématique — %d unité(s) sur %d (%d %%), dit une seule fois"
                      % (s["unites"], s["sur"], s["part"]))
            # tout détecteur qui n'a rien trouvé vaut « regardé et bon »
            trouves = {p.get("num") for p in d.get("problemes", [])} | \
                      {s["num"] for s in d.get("systematiques", [])}
            for num in NUMS_CRAWL:
                if num not in trouves:
                    poser(num, "bon", "crawl", "")
        if not d:
            for num in NUMS_CRAWL:
                poser(num, "nv", "crawl", "", "le crawl n'a pas rendu de rapport")
    else:
        dire("  crawl sauté : l'API ne répond pas")
        for num in NUMS_CRAWL:
            poser(num, "nv", "crawl", "", "l'API (%s) ne répondait pas" % API)

    # --- 2. la recette du corpus ----------------------------------------
    # Les motifs doivent être exacts : les P dépendent du paquet, les R de l'application,
    # et R16–R20 des services de recherche. Une phrase unique mentirait sur les deux tiers.
    marquer_nv(["P"], "phase source non jouée : aucun paquet d'import trouvé pour %s" % coll
               if not paquet else "ce contrôle n'a pas été émis par la phase source")
    marquer_nv(["R"], "ce contrôle n'a pas été émis par la phase rendu "
                      "(voir %s)" % os.path.join(LOGS, "recette_%s.md" % tag))
    if not services_recherche():
        for ident in ("R16", "R17", "R18", "R19", "R20"):
            for num in numeros_de(ident):
                ETAT[num]["raison"] = ("Elasticsearch (9200) et/ou l'API de recherche (5003) "
                                       "ne répondent pas : la recette s'arrête à R16")
    cmd = [PY, os.path.join(HERE, "recette_corpus.py"), "--coll", coll,
           "--limit", str(limite), "--tag", tag]
    if paquet:
        cmd += ["--paquet", paquet]
    if res:
        cmd += ["--resources", ",".join(res)]
    f = lancer("recette du corpus (source, citation, métadonnées, API)", cmd,
               os.path.join(LOGS, "recette_%s.json" % tag))
    if f:
        verser(lire(f) or [], "id")
    else:
        marquer_nv(["P", "R"], "la recette du corpus n'a pas rendu de rapport"
                   + ("" if paquet else " (aucun paquet _publish-%s trouvé)" % coll))

    # --- 2 ter. les XML du dépôt : bien-formation, pointeurs, mojibake --
    f = lancer("contrôle des XML du dépôt (service/controle_xml.py)",
               [PY, os.path.join(HERE, "controle_xml.py"), "--coll", coll,
                "--sortie", os.path.join(LOGS, "xml_%s" % tag)],
               os.path.join(LOGS, "xml_%s.json" % tag))
    if f:
        verser_xml(lire(f) or {}, coll)
    else:
        marquer_nv(["XML"], "le contrôle des XML n'a pas rendu de rapport")

    # --- 2 bis. les contrôles qui manquaient ----------------------------
    marquer_nv(["M"],"les contrôles manquants n'ont pas rendu de rapport")
    cmd = [PY, os.path.join(HERE, "controles_manquants.py"), "--coll", coll,
           "--limit", str(limite), "--tag", tag]
    if paquet:
        cmd += ["--paquet", paquet]
    if res:
        cmd += ["--resources", ",".join(res)]
    f = lancer("contrôles manquants (navigation, fac-similés, dépôt/base, permaliens)", cmd,
               os.path.join(LOGS, "manquants_%s.json" % tag))
    if f:
        verser(lire(f) or [], "id")

    # --- 3. le dépôt ------------------------------------------------------
    marquer_nv(["D"], "ce contrôle n'a pas été émis par le contrôle des dépôts")
    f = lancer("dépôt et branche migration",
               [PY, os.path.join(HERE, "depots_migration_check.py"), "--corpus", coll],
               os.path.join(LOGS, "depots_migration.json"))
    if f:
        verser([x for x in (lire(f) or []) if x.get("corpus") in (coll, "(global)")], "id")
    else:
        marquer_nv(["D"], "le contrôle des dépôts n'a pas rendu de rapport")

    # --- 4. l'affichage et l'impression ----------------------------------
    if not (debout and res):
        marquer_nv(["A-"], "l'API ne répondait pas : aucune page n'a pu être ouverte")
    if debout and res:
        f = lancer("affichage aux quatre largeurs, et impression",
                   [PY, os.path.join(HERE, "controle_affichage.py"), "--coll", coll,
                    "--resources", ",".join(res), "--limit", str(min(limite or 8, 8) or 8),
                    "--tag", tag],
                   os.path.join(LOGS, "affichage_%s.json" % tag))
        d = lire(f) if f else None
        if not d:
            marquer_nv(["A-"], "le contrôle d'affichage n'a pas rendu de rapport")
        if d:
            mesurees = [x for x in d if not x.get("article_absent")]
            idents = ["A-deborde", "A-contras", "A-hauteur", "A-hors", "A-spans",
                      "A-impr", "A-vide", "A-js", "A-reseau", "A-http",
                      "A-charge", "A-blanche", "A-vignette", "A-fantome",
                      "A-sommaires", "A-navvar", "A-clic", "A-repli", "A-lent",
                      "A-telech"]
            if not mesurees:
                # #article n'est jamais apparu : rien n'a été mesuré, ce n'est pas un succès
                dire("    aucune unité mesurée (#article absent) — affichage non vérifié")
                for ident in idents:
                    for num in numeros_de(ident):
                        poser(num, "nv", ident, "")
            else:
                # ce que seul le navigateur voit
                for cle, ident, quoi in (
                        ("js", "A-js", "erreur(s) JavaScript"),
                        ("reseau", "A-reseau", "requête(s) réseau en échec"),
                        ("http_ko", "A-http", "réponse(s) HTTP >= 400")):
                    fautives = [x for x in mesurees if x.get(cle)]
                    ex = (fautives[0].get(cle) or [""])[0] if fautives else ""
                    for num in numeros_de(ident):
                        poser(num, "defaut" if fautives else "bon", ident,
                              "%d unité(s) sur %d : %d %s — ex. %s"
                              % (len(fautives), len(mesurees),
                                 sum(len(x.get(cle) or []) for x in fautives), quoi, ex[:120]))
                absentes = [x["ref"] for x in d if x.get("article_absent")]
                for num in numeros_de("A-charge"):
                    poser(num, "defaut" if absentes else "bon", "A-charge",
                          "%d unité(s) sur %d n'ont jamais affiché #article : %s"
                          % (len(absentes), len(d), ", ".join(absentes[:3])))
                blanches = [x["ref"] for x in mesurees if x.get("signes_page", 0) < 200]
                for num in numeros_de("A-blanche"):
                    poser(num, "defaut" if blanches else "bon", "A-blanche",
                          "%d unité(s) sur %d rendent moins de 200 signes : %s"
                          % (len(blanches), len(mesurees), ", ".join(blanches[:3])))
                for cle, ident in (("deborde_conteneur", "A-deborde"),
                                   ("contraste", "A-contras"),
                                   ("hauteur_zero", "A-hauteur"), ("hors_cadre", "A-hors"),
                                   ("spans_vides", "A-spans")):
                    t = 0
                    for x in mesurees:
                        v = (x.get("ecran", {}).get("1280", {}) or {}).get(cle)
                        t += len(v) if isinstance(v, list) else int(v or 0)
                    for num in numeros_de(ident):
                        poser(num, "defaut" if t else "bon", ident,
                              "%d sur %d unité(s) mesurée(s)" % (t, len(mesurees)))
                perdus = sum(x.get("perte_impression", 0) for x in mesurees)
                for num in numeros_de("A-impr"):
                    poser(num, "defaut" if perdus else "bon", "A-impr",
                          "%d signe(s) d'article perdus à l'impression" % perdus)
                # la seconde sonde : vignettes, panneaux fantomes, sommaires en double
                for cle, ident, quoi in (
                        ("vignettes_cassees", "A-vignette", "image(s) qui ne s'affichent pas"),
                        ("panneaux_fantomes", "A-fantome",
                         "bloc(s) invisible(s) qui occupent la place"),
                        ("sommaires", "A-sommaires", "sommaire(s) dans le contenu éditorial")):
                    n = 0
                    touchees = 0
                    for x in mesurees:
                        v = (x.get("plus") or {}).get(cle) or []
                        n += len(v)
                        touchees += 1 if v else 0
                    # deux sommaires, c'est a partir de deux : un seul est normal
                    faute = (touchees > 0) if ident != "A-sommaires" else                         any(len(((x.get("plus") or {}).get("sommaires") or [])) > 1
                            for x in mesurees)
                    for num in numeros_de(ident):
                        poser(num, "defaut" if faute else "bon", ident,
                              "%d %s sur %d unité(s)" % (n, quoi, len(mesurees)))

                # la navigation doit être la même d'une unité à l'autre
                # la signature vient de la passe d'interaction : le sommaire ouvert
                sigs = {tuple((x.get("interaction") or {}).get("nav_signature") or [])
                        for x in d if (x.get("interaction") or {}).get("nav_signature")}
                for num in numeros_de("A-navvar"):
                    if len(sigs) == 0:
                        poser(num, "nv", "A-navvar", "",
                              "aucun sommaire d'au moins cinq unités affiché en "
                              "permanence : il n'y a pas de navigation à comparer")
                    else:
                        poser(num, "defaut" if len(sigs) > 1 else "bon", "A-navvar",
                              "%d navigation(s) différentes sur %d unité(s)"
                              % (len(sigs), len(sigs) and len(
                                  [x for x in d
                                   if (x.get("interaction") or {}).get("nav_signature")])))

                # ce qui n'a pu être mesuré qu'en agissant
                actes = [x.get("interaction") or {} for x in d
                         if (x.get("interaction") or {}).get("mesure")]
                verser_interactions(actes)

                vides = [x["ref"] for x in mesurees if x.get("article_vide")]
                for num in numeros_de("A-vide"):
                    poser(num, "defaut" if vides else "bon", "A-vide",
                          "%d unité(s) au corps vide : %s"
                          % (len(vides), ", ".join(vides[:3])))

    # --- 5. la validation des sources -------------------------------------
    marquer_nv(["CSS", "XSL", "RNG", "BASES"],
               "ce contrôle n'a pas été émis par la validation des sources")
    for mode, etiquette in (("--css", "css"), ("--xsl", "xsl"), ("--rng", "rng")):
        c = [PY, os.path.join(HERE, "valider_sources.py"), mode, "--coll", coll]
        if mode == "--rng" and paquet:
            c += ["--paquet", paquet]
        f = lancer("valider les sources %s" % mode, c,
                   os.path.join(LOGS, "validation_%s.json" % etiquette))
        if f:
            verser(lire(f) or [], "mode")
        else:
            marquer_nv([etiquette.upper()],
                       "la validation %s n'a pas rendu de rapport" % etiquette.upper())
    if debout:
        f = lancer("valider ce que sert la base",
                   [PY, os.path.join(HERE, "valider_sources.py"), "--bases",
                    "--coll", coll, "--plafond", "3"],
                   os.path.join(LOGS, "validation_bases.json"))
        if f:
            verser(lire(f) or [], "mode")
        else:
            marquer_nv(["BASES"], "la validation des bases n'a pas rendu de rapport")
    else:
        marquer_nv(["BASES"], "l'API ne répondait pas")

    n = rapport(coll, tag, int(time.time() - t0))
    TXT["f"].close()
    TXT["f"] = None
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="")
    ap.add_argument("--tous", action="store_true")
    ap.add_argument("--limit", type=int, default=40, help="unités par ressource ; 0 = toutes")
    a = ap.parse_args()

    if a.tous:
        colls = list(CORPUS)
    elif a.coll:
        colls = [a.coll]
    else:
        ap.error("--coll ou --tous")

    verdicts = []
    for c in colls:
        ETAT.clear()
        JOURNAL.clear()
        verdicts.append(verifier(c, a.limit))
    if len(colls) > 1:
        print("\n%d corpus : %d bloquant(s), %d à corriger"
              % (len(colls), verdicts.count(G.BLOQUANT), verdicts.count(G.A_CORRIGER)))
    sys.exit(G.code_sortie(verdicts))


if __name__ == "__main__":
    main()
