"""Controle, pour chaque corpus, que son travail est bien POUSSE et sous la forme attendue.

    python service/depots_migration_check.py                    # tous les corpus
    python service/depots_migration_check.py --corpus christofle,saint-denis
    python service/depots_migration_check.py --cache /tmp/depots-check

Trois questions, une par corpus :

  1. le depot `chartes/<depot>` existe-t-il, et porte-t-il une branche `migration` ?
  2. cette branche a-t-elle la forme du paquet d'import (§1.1) —
     data/ + metadata/{collection.tsv, dots_metadata_mapping.xml} + transform/ + schema/ + README.md,
     avec la XSL et ses fichiers compagnons reellement presents ?
  3. `chartes/dots-vue-elec-settings`, branche `migration`, porte-t-il la conf du corpus
     et la CSS que cette conf designe ?

Plus un controle d'ensemble : ce qui existe en local et qui n'est PAS pousse.

On ne clone que les arbres (`--filter=blob:none --no-checkout --depth 1`) : aucun contenu de
fichier n'est telecharge, seulement la liste des chemins. Aucune ecriture dans les depots, jamais.

⚠ Les chemins Windows longs font echouer `git clone` (« Filename too long ») : le cache doit vivre
dans un chemin COURT (par défaut CACHE_DEPOTS ou --cache).

Sorties : logs/depots_migration.json et .md. Code de sortie 1 s'il reste un ecart.
"""
import argparse
import json
import os
import re
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import (LOGS, SETTINGS as SETTINGS_LOCAL, TRANSFORM as TRANSFORM_LOCAL,   # noqa: E402
                    ORG, DEPOT, CORPUS, CACHE_DEPOTS, branche_de, GITHUB)


# grille de la Validation 3 : schema/ et README.md sont facultatifs
ATTENDUS = ["data/", "metadata/", "transform/"]
METADATA_ATTENDUS = ["collection.tsv", "dots_metadata_mapping.xml"]

R = []


def note(corpus, ident, titre, statut, message, detail=None):
    R.append({"corpus": corpus, "id": ident, "titre": titre, "statut": statut,
              "message": message, "detail": detail or []})
    marque = {"OK": "[ OK  ]", "ECART": "[ECART]", "INFO": "[info ]", "N/V": "[ n/v ]"}[statut]
    print("%s %-22s %-6s %-34s %s" % (marque, corpus, ident, titre[:34], message))


def git(args, cwd=None, timeout=180):
    try:
        p = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except Exception as e:
        return 1, "", str(e)


def branches(depot):
    code, out, err = git(["ls-remote", "--heads", ORG % GITHUB.get(depot, depot)])
    if code != 0:
        return None
    return sorted(re.sub(r".*refs/heads/", "", l) for l in out.splitlines() if l.strip())


def arbre(depot, branche, cache):
    """Liste des chemins de la branche, sans telecharger le moindre contenu de fichier."""
    dest = os.path.join(cache, depot)
    if not os.path.isdir(os.path.join(dest, ".git")):
        code, _, err = git(["clone", "--quiet", "--filter=blob:none", "--no-checkout", "--depth", "1",
                            "--branch", branche, ORG % GITHUB.get(depot, depot), dest])
        if code != 0:
            return None, err.strip()[:200]
        ref = "HEAD"
    else:
        # cache déjà là : le remettre à l'état de GitHub, sinon la grille porte sur un arbre périmé
        code, _, err = git(["fetch", "--quiet", "--filter=blob:none", "--depth", "1", "origin", branche], cwd=dest)
        if code != 0:
            return None, err.strip()[:200]
        ref = "FETCH_HEAD"
    code, out, err = git(["ls-tree", "-r", "--name-only", ref], cwd=dest)
    if code != 0:
        return None, err.strip()[:200]
    return out.splitlines(), ""


def xsl_locale(corpus):
    """La XSL servie et ses fichiers compagnons lus par document()."""
    d = os.path.join(TRANSFORM_LOCAL, corpus)
    if not os.path.isdir(d):
        return [], set()
    xsls = [f for f in os.listdir(d) if f.endswith(".xsl")]
    compagnons = set()
    for x in xsls:
        try:
            s = open(os.path.join(d, x), encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        compagnons |= {os.path.basename(c) for c in
                       re.findall(r"document\(\s*['\"]([^'\"]+)['\"]", s)}
    return xsls, compagnons


def controler(corpus, cache, arbre_settings):
    depot = DEPOT.get(corpus, corpus)
    b = branches(depot)
    if b is None:
        note(corpus, "D1", "depot chartes/%s" % depot, "ECART",
             "le depot n'existe pas : rien de ce corpus n'est sauvegarde hors de cette machine")
        return
    br = branche_de(depot)
    if br not in b:
        note(corpus, "D1", "depot chartes/%s" % depot, "ECART",
             "le depot existe mais n'a PAS de branche « %s » (branches : %s)" % (br, ", ".join(b)))
        return
    note(corpus, "D1", "depot chartes/%s" % depot, "OK", "branche %s presente (%s)" % (br, ", ".join(b)))

    chemins, err = arbre(depot, br, cache)
    if chemins is None:
        note(corpus, "D2", "forme de la branche migration", "N/V", "lecture impossible : %s" % err)
        return
    racine = {c.split("/")[0] + ("/" if "/" in c else "") for c in chemins}
    manquants = [a for a in ATTENDUS if a not in racine]
    vides = [a for a in ATTENDUS if a.endswith("/") and a in racine
             and not [c for c in chemins if c.startswith(a) and not c.endswith(".gitkeep")]]
    note(corpus, "D2", "forme du paquet d'import", "ECART" if manquants else "OK",
         "manquants : %s%s" % (", ".join(manquants) or "aucun",
                               " ; presents mais vides : %s" % ", ".join(vides) if vides else ""),
         manquants + vides)

    meta = [c.split("/", 1)[1] for c in chemins if c.startswith("metadata/")]
    abs_meta = [m for m in METADATA_ATTENDUS if m not in meta]
    note(corpus, "D3", "metadata/", "ECART" if abs_meta else "OK",
         "%d fichier(s) : %s%s" % (len(meta), ", ".join(sorted(meta)) or "-",
                                   " ; MANQUE %s" % ", ".join(abs_meta) if abs_meta else ""),
         abs_meta)
    if "collection.tsv" in meta and "collections.tsv" in meta:
        note(corpus, "D4", "collection.tsv / collections.tsv", "INFO",
             "les DEUX noms sont presents : le @source du mapping doit nommer celui qui est "
             "reellement ingere (§4.2)")

    xsls, compagnons = xsl_locale(corpus)
    pousses = {os.path.basename(c) for c in chemins if c.startswith("transform/")}
    xsl_abs = [x for x in xsls if x not in pousses]
    comp_abs = [c for c in compagnons if c not in pousses]
    if not xsls:
        note(corpus, "D5", "transform/", "INFO", "aucune XSL servie localement pour ce corpus")
    else:
        note(corpus, "D5", "transform/", "ECART" if (xsl_abs or comp_abs) else "OK",
             "%d XSL servie(s), %d absente(s) du depot ; %d side-car(s) appele(s), %d absent(s)"
             % (len(xsls), len(xsl_abs), len(compagnons), len(comp_abs)), xsl_abs + comp_abs)

    # --- dots-vue-elec-settings -----------------------------------------
    conf = "%s.conf.json" % corpus
    if arbre_settings is None:
        note(corpus, "D6", "conf dans elec-settings", "N/V", "arbre du depot de settings illisible")
        return
    if conf not in arbre_settings:
        note(corpus, "D6", "conf dans elec-settings", "ECART",
             "%s absent de la branche migration" % conf)
    else:
        note(corpus, "D6", "conf dans elec-settings", "OK", conf)
    p = os.path.join(SETTINGS_LOCAL, conf)
    css = None
    if os.path.isfile(p):
        try:
            css = json.load(open(p, encoding="utf-8")).get("collectionCustomCss")
        except Exception:
            css = None
    if not css:
        note(corpus, "D7", "CSS dans elec-settings", "INFO",
             "la conf ne declare aucune collectionCustomCss")
    else:
        # le dossier porte le nom de la CSS, pas celui du corpus : plusieurs corpus partagent « elec »
        attendu = "%s/assets/css/%s.customCss.css" % (css, css)
        note(corpus, "D7", "CSS dans elec-settings",
             "OK" if attendu in arbre_settings else "ECART",
             "%s%s" % (attendu, "" if attendu in arbre_settings else "  ABSENT du depot"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="")
    ap.add_argument("--cache", default=CACHE_DEPOTS,
                    help="chemin COURT : git echoue sur un chemin long sous Windows")
    a = ap.parse_args()
    choisis = [c for c in a.corpus.split(",") if c] or CORPUS
    os.makedirs(a.cache, exist_ok=True)

    print("=" * 108)
    print("DEPOTS — le travail de chaque corpus est-il pousse, et sous la forme attendue ? (§1.1, §5.3)")
    print("=" * 108)

    bs = branches("dots-vue-elec-settings")
    arbre_settings = None
    if bs and branche_de("dots-vue-elec-settings") in bs:
        chemins, err = arbre("dots-vue-elec-settings", branche_de("dots-vue-elec-settings"), a.cache)
        arbre_settings = set(chemins) if chemins else None
    print("dots-vue-elec-settings : branches %s ; %s chemins sur migration\n"
          % (", ".join(bs or ["--"]), len(arbre_settings) if arbre_settings else "0"))

    for c in choisis:
        controler(c, a.cache, arbre_settings)

    # --- ce qui n'est pas pousse, en local ------------------------------
    print()
    for nom, chemin in (("elec-settings", SETTINGS_LOCAL),):
        if not os.path.isdir(os.path.join(chemin, ".git")):
            continue
        code, out, _ = git(["status", "--porcelain"], cwd=chemin)
        lignes = [l for l in out.splitlines() if l.strip()]
        vrais = [l for l in lignes if ".bak" not in l]
        code, br, _ = git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=chemin)
        note("(global)", "D8", "%s : travail non pousse" % nom,
             "ECART" if vrais else "OK",
             "branche %s ; %d fichier(s) non commites hors sauvegardes .bak (%d .bak ignores)"
             % (br.strip(), len(vrais), len(lignes) - len(vrais)), vrais[:25])

    ecarts = [r for r in R if r["statut"] == "ECART"]
    print("\n" + "=" * 108)
    print("BILAN : %d controle(s), %d ecart(s), %d info, %d non verifie(s)"
          % (len(R), len(ecarts), len([r for r in R if r["statut"] == "INFO"]),
             len([r for r in R if r["statut"] == "N/V"])))
    par_corpus = {}
    for e in ecarts:
        par_corpus.setdefault(e["corpus"], []).append(e["id"])
    for c, ids in sorted(par_corpus.items()):
        print("  %-22s %s" % (c, ", ".join(ids)))

    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, "depots_migration.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
    with open(os.path.join(LOGS, "depots_migration.md"), "w", encoding="utf-8") as f:
        f.write("# Dépôts — état de la publication\n\n")
        f.write("| statut | corpus | id | contrôle | résultat |\n|---|---|---|---|---|\n")
        for r in R:
            f.write("| %s | %s | %s | %s | %s |\n" % (r["statut"], r["corpus"], r["id"],
                                                      r["titre"], r["message"].replace("|", "/")))
    print("Ecrit : logs/depots_migration.json et .md")
    sys.exit(1 if ecarts else 0)


if __name__ == "__main__":
    main()
