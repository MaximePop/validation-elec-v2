"""Installation clé en main et chargement des corpus pour validation-elec-v2.

Permet à n'importe quel poste (Windows, Linux, macOS), juste après `git clone`,
de récupérer les données (dépôts corpus GitHub + settings + hteiml), de déployer
optionnellement la pile complète DoTS (BaseX 12.4) + dots-vue, de générer `.env`,
et d'ingérer des corpus dans BaseX sans Git Bash ni WSL.

Exemples :
    # 1. Installation rapide des dépôts sources (sans serveurs) + génération .env
    python bootstrap.py installer --coll christofle,editsdepacification

    # 2. Installation complète avec dépendances Python/Playwright + serveurs DoTS/dots-vue
    python bootstrap.py installer --coll actifs --exclure mai68,bede,therouanne,architectes --deps --avec-serveurs

    # 3. Simuler sans rien télécharger (vérifier les URLs et chemins)
    python bootstrap.py installer --coll actifs --avec-serveurs --dry-run

    # 4. Ingérer un ou plusieurs corpus dans BaseX + déployer leurs XSL et images
    python bootstrap.py charger --coll christofle,editsdepacification
"""
import argparse
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "service"))
import config as cfg  # noqa: E402

STACK_DEFAULTS = {
    "dots_repo": "https://github.com/dots-suite/dots.git",
    "dots_branch": "feat/fragment-object-metadata",
    "dots_fallback_branch": "dev",
    "dots_vue_repo": "https://github.com/dots-suite/dots-vue.git",
    "dots_vue_branch": "feat/search-granularity-v2",
    "dots_vue_fallback_branch": "dev",
    "basex_zip": "https://files.basex.org/releases/12.4/BaseX124.zip",
}

RENDERER_CONFIG_XML = """<?xml version="1.0" encoding="UTF-8"?>
<dots:renderers
  xmlns:dots="https://github.com/dots-suite/dots">
  <dots:renderer name="hteiml" mediaType="html" path="xsl/tei2html.xsl" default="true"/>
  <dots:renderer name="hteiml" mediaType="txt"  path="xsl/tei2txt.xsl"  default="true"/>
</dots:renderers>
"""


def run(cmd, cwd=None, dry_run=False, check=False):
    shown = " ".join(str(x) for x in cmd)
    if dry_run:
        print(f"  [dry-run] ({cwd or ROOT}) $ {shown}", flush=True)
        return 0
    print(f"  >> {shown}", flush=True)
    p = subprocess.run([str(x) for x in cmd], cwd=str(cwd) if cwd else None)
    if check and p.returncode != 0:
        raise RuntimeError(f"Commande en échec (code {p.returncode}) : {shown}")
    return p.returncode


def clone_or_pull(url, branch, target, depth=1, maj=False, fallback_branch=None, dry_run=False):
    target = Path(target)
    if (target / ".git").is_dir():
        if maj:
            run(["git", "-C", target, "pull", "--ff-only"], dry_run=dry_run)
        else:
            print(f"  [ok] déjà présent : {target}", flush=True)
        return True
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["git", "clone", "--branch", branch]
    if depth and depth > 0:
        cmd += ["--depth", str(depth)]
    cmd += [url, target]
    rc = run(cmd, dry_run=dry_run)
    if rc != 0 and fallback_branch and not dry_run:
        print(f"  [info] branche '{branch}' indisponible, repli sur '{fallback_branch}'", flush=True)
        cmd_fb = ["git", "clone", "--branch", fallback_branch]
        if depth and depth > 0:
            cmd_fb += ["--depth", str(depth)]
        cmd_fb += [url, target]
        rc = run(cmd_fb, dry_run=dry_run)
    return rc == 0


def download_basex(stack_dir, dry_run=False):
    basex_dir = Path(stack_dir) / "basex"
    if (basex_dir / "BaseX.jar").is_file() or (basex_dir / "bin" / "basexhttp").is_file():
        print(f"  [ok] BaseX déjà présent : {basex_dir}", flush=True)
        return basex_dir
    zip_path = Path(stack_dir) / "BaseX124.zip"
    if dry_run:
        print(f"  [dry-run] Téléchargement {STACK_DEFAULTS['basex_zip']} → {basex_dir}", flush=True)
        print(f"  [dry-run] Copie outils/Saxon-HE-10.9.jar → {basex_dir / 'lib' / 'custom'}", flush=True)
        return basex_dir
    Path(stack_dir).mkdir(parents=True, exist_ok=True)
    print(f"  >> Téléchargement {STACK_DEFAULTS['basex_zip']} ...", flush=True)
    urllib.request.urlretrieve(STACK_DEFAULTS["basex_zip"], zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(stack_dir)
    zip_path.unlink(missing_ok=True)
    saxon_src = ROOT / "outils" / "Saxon-HE-10.9.jar"
    custom_lib = basex_dir / "lib" / "custom"
    custom_lib.mkdir(parents=True, exist_ok=True)
    if saxon_src.is_file():
        shutil.copy2(saxon_src, custom_lib / saxon_src.name)
    return basex_dir


def write_env_file(depots_dir, stack_dir, avec_serveurs, forcer=False, dry_run=False):
    env_path = ROOT / ".env"
    if env_path.is_file() and not forcer:
        print(f"  [ok] .env déjà présent (utiliser --forcer-env pour le régénérer) : {env_path}", flush=True)
        return
    dep = Path(depots_dir).resolve().as_posix()
    settings = (Path(depots_dir) / cfg.CONF["settings"]["depot"]).resolve().as_posix()
    lines = [
        "# Généré automatiquement par bootstrap.py",
        "VCE_API=http://localhost:8081/api/dts",
        "VCE_APP=http://localhost:5175",
        "VCE_RECHERCHE=http://localhost:5003",
        "VCE_ES=http://localhost:9200",
        f"VCE_DEPOTS={dep}",
        f"VCE_SETTINGS={settings}",
    ]
    if avec_serveurs:
        st = Path(stack_dir).resolve()
        lines += [
            f"VCE_RACINE={st.as_posix()}",
            f"VCE_DOTS={(st / 'dots').as_posix()}",
            f"VCE_DOTS_VUE={(st / 'dots-vue').as_posix()}",
            f"VCE_PUBLIC={(st / 'dots-vue' / 'public').as_posix()}",
            f"VCE_TRANSFORM={(st / 'dots' / 'webapp' / 'static' / 'transform').as_posix()}",
            f"VCE_BASEX={(st / 'basex' / 'bin').as_posix()}",
        ]
    content = "\n".join(lines) + "\n"
    if dry_run:
        print(f"  [dry-run] Écriture de {env_path} :\n" + "\n".join("    " + l for l in lines), flush=True)
        return
    env_path.write_text(content, encoding="utf-8", newline="\n")
    print(f"  [ok] .env généré : {env_path}", flush=True)


def cmd_installer(a):
    excl = {x.strip() for x in a.exclure.split(",") if x.strip()}
    cids = [c for c in cfg.selectionner_corpus(a.coll) if c not in excl]
    depots_dir = Path(a.depots)
    stack_dir = Path(a.stack)
    org = cfg.CONF["organisation"].rstrip("/")

    print(f"=== Installation validation-elec-v2 ({len(cids)} corpus) ===", flush=True)

    if a.deps:
        print("\n[1/4] Dépendances Python & navigateurs Playwright", flush=True)
        run([sys.executable, "-m", "pip", "install", "-r", ROOT / "requirements.txt"], dry_run=a.dry_run)
        run([sys.executable, "-m", "playwright", "install", "chromium", "firefox", "webkit"], dry_run=a.dry_run)

    print(f"\n[2/4] Clonage des dépôts corpus + settings + hteiml dans {depots_dir}", flush=True)
    ok_all = True
    for cid in cids:
        meta = cfg.CORPUS_META[cid]
        gh = meta.get("github", meta["depot"])
        url = f"{org}/{gh}.git"
        ok = clone_or_pull(url, meta["branche"], depots_dir / meta["depot"], depth=a.depth, maj=a.maj, dry_run=a.dry_run)
        ok_all = ok_all and ok

    st_conf = cfg.CONF["settings"]
    clone_or_pull(f"{org}/{st_conf['depot']}.git", st_conf["branche"], depots_dir / st_conf["depot"],
                  depth=a.depth, maj=a.maj, dry_run=a.dry_run)
    ht_conf = cfg.CONF["hteiml"]
    hteiml_dep = depots_dir / "renderers" / "hteiml"
    clone_or_pull(f"{org}/{ht_conf['depot']}.git", ht_conf["branche"], hteiml_dep,
                  depth=a.depth, maj=a.maj, dry_run=a.dry_run)

    if a.avec_serveurs:
        print(f"\n[3/4] Installation de la pile serveurs (DoTS + BaseX 12.4 + dots-vue) dans {stack_dir}", flush=True)
        dots_dir = stack_dir / "dots"
        dots_vue_dir = stack_dir / "dots-vue"
        clone_or_pull(STACK_DEFAULTS["dots_repo"], STACK_DEFAULTS["dots_branch"], dots_dir,
                      depth=a.depth, maj=a.maj, fallback_branch=STACK_DEFAULTS["dots_fallback_branch"], dry_run=a.dry_run)
        clone_or_pull(STACK_DEFAULTS["dots_vue_repo"], STACK_DEFAULTS["dots_vue_branch"], dots_vue_dir,
                      depth=a.depth, maj=a.maj, fallback_branch=STACK_DEFAULTS["dots_vue_fallback_branch"], dry_run=a.dry_run)
        download_basex(stack_dir, dry_run=a.dry_run)

        # Installer hteiml + renderer_config.xml dans dots
        dots_hteiml = dots_dir / "webapp" / "static" / "renderers" / "hteiml"
        clone_or_pull(f"{org}/{ht_conf['depot']}.git", ht_conf["branche"], dots_hteiml,
                      depth=a.depth, maj=a.maj, dry_run=a.dry_run)
        rc_path = dots_dir / "webapp" / "static" / "renderers" / "renderer_config.xml"
        if a.dry_run:
            print(f"  [dry-run] Écriture {rc_path}", flush=True)
        else:
            rc_path.parent.mkdir(parents=True, exist_ok=True)
            rc_path.write_text(RENDERER_CONFIG_XML, encoding="utf-8", newline="\n")

        # Configurer dots-vue/.env.development.local + installer les dépendances JS
        dv_env = dots_vue_dir / ".env.development.local"
        dv_env_txt = (
            "VITE_APP_DTS_ENDPOINT_URL=http://localhost:8081/api/dts\n"
            "VITE_APP_ROOT_DTS_COLLECTION_ID=elec\n"
            "VITE_APP_ELASTICSEARCH_URL=http://localhost:5003/api/1.0\n"
        )
        if a.dry_run:
            print(f"  [dry-run] Écriture {dv_env}", flush=True)
        else:
            dv_env.write_text(dv_env_txt, encoding="utf-8", newline="\n")
        pkg_mgr = shutil.which("yarn") or shutil.which("npm")
        if pkg_mgr:
            run([pkg_mgr, "install"], cwd=dots_vue_dir, dry_run=a.dry_run)
        else:
            print("  [info] yarn/npm introuvable : installer Node.js puis lancer `yarn install` dans stack/dots-vue", flush=True)

    print("\n[4/4] Configuration locale .env", flush=True)
    write_env_file(depots_dir, stack_dir, a.avec_serveurs, forcer=a.forcer_env, dry_run=a.dry_run)
    print("\nInstallation terminée. Étapes suivantes :", flush=True)
    print("  1. python recette.py check-env", flush=True)
    if a.avec_serveurs:
        print("  2. python recette.py charger --coll christofle   # ingérer un corpus dans BaseX", flush=True)
        print("  3. python recette.py api   (terminal 1)  &  python recette.py vue   (terminal 2)", flush=True)
    print("  4. python recette.py configs-tei --coll actifs", flush=True)
    return 0 if ok_all else 1


def cmd_charger(a):
    """Ingère un ou plusieurs corpus dans BaseX (équivalent portable de dots/scripts/project_create.sh)."""
    dots_dir = Path(a.dots or cfg.DOTS)
    basex_bin = Path(a.basex or cfg.BASEX_BIN)
    if not dots_dir.is_dir() or not basex_bin.is_dir():
        print("VCE_DOTS ou VCE_BASEX non configuré/introuvable. Lancer d'abord `python recette.py installer --avec-serveurs`.")
        return 2
    basex_exe = basex_bin / ("basex.bat" if os.name == "nt" else "basex")
    if not basex_exe.is_file() and not a.dry_run:
        print(f"Exécutable BaseX introuvable : {basex_exe}")
        return 2

    excl = {x.strip() for x in a.exclure.split(",") if x.strip()}
    cids = [c for c in cfg.selectionner_corpus(a.coll) if c not in excl]

    # 1. Initialiser la base racine 'dots' si absente
    run([basex_exe, "-b", "rootId=elec", "-b", "rootTitle=Éditions en ligne de l'École des chartes",
         "-b", "rootDescription=", "-b", "linkXSL=", "-b", "defaultEngine=",
         "scripts/dots_db_init.xq"], cwd=dots_dir, dry_run=a.dry_run)

    for cid in cids:
        meta = cfg.CORPUS_META[cid]
        if meta.get("statut") == "integre":
            print(f"  [skip] {cid} est intégré dans {meta.get('parent_base')}", flush=True)
            continue
        repo = Path(cfg.chemin_depot(cid, a.depots)).resolve()
        if not repo.is_dir() and not a.dry_run:
            print(f"  [absent] dépôt manquant pour {cid} : {repo}", flush=True)
            continue
        db_name = cid
        print(f"\n=== Chargement {cid} (base={db_name}, source={repo}) ===", flush=True)
        if a.nettoyer:
            run([basex_exe, "-b", f"dbName={db_name}", "-b", "option=true", "scripts/dots_registers_delete.xq"],
                cwd=dots_dir, dry_run=a.dry_run)
        run([basex_exe, "-b", f"dbName={db_name}", "-b", f"projectDirPath={repo.as_posix()}",
             "scripts/project_db_init.xq"], cwd=dots_dir, dry_run=a.dry_run)
        run([basex_exe, "-b", f"dbName={db_name}", "-b", f"topCollectionId={cid}",
             "scripts/project_registers_create.xq"], cwd=dots_dir, dry_run=a.dry_run)
        run([basex_exe, "-b", f"dbName={db_name}", "scripts/TEI_add_id.xq"], cwd=dots_dir, dry_run=a.dry_run)
        run([basex_exe, "-b", f"dbName={db_name}", "-b", "cacheOption=false()",
             "scripts/dots_switcher_update.xq"], cwd=dots_dir, dry_run=a.dry_run)

        # Déployer les XSL de transform/ dans dots/webapp/static/transform/<db_name>/
        src_tr = repo / "transform"
        dst_tr = dots_dir / "webapp" / "static" / "transform" / db_name
        if src_tr.is_dir():
            if a.dry_run:
                print(f"  [dry-run] Copie {src_tr} → {dst_tr}", flush=True)
            else:
                dst_tr.mkdir(parents=True, exist_ok=True)
                for item in src_tr.iterdir():
                    if item.is_file():
                        shutil.copy2(item, dst_tr / item.name)
                print(f"  [ok] XSL déployées dans {dst_tr}", flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_in = sub.add_parser("installer", help="Clone les corpus + settings + hteiml (+ serveurs optionnels) et génère .env")
    p_in.add_argument("--coll", default="actifs", help="Corpus à cloner ('publies', 'actifs', 'tous', ou liste)")
    p_in.add_argument("--exclure", default="mai68,bede,therouanne,architectes",
                      help="Corpus à exclure du clonage (défaut : mai68,bede,therouanne,architectes)")
    p_in.add_argument("--depots", default=str(ROOT / "depots"))
    p_in.add_argument("--stack", default=str(ROOT / "stack"))
    p_in.add_argument("--depth", type=int, default=1, help="Profondeur git clone (0 = historique complet)")
    p_in.add_argument("--maj", action="store_true", help="git pull si déjà cloné")
    p_in.add_argument("--deps", action="store_true", help="Installe aussi pip requirements + navigateurs Playwright")
    p_in.add_argument("--avec-serveurs", action="store_true", help="Clone aussi DoTS + dots-vue + BaseX 12.4")
    p_in.add_argument("--forcer-env", action="store_true", help="Écrase .env s'il existe déjà")
    p_in.add_argument("--dry-run", action="store_true", help="Affiche les actions sans rien modifier ni télécharger")

    p_ch = sub.add_parser("charger", help="Ingère les corpus clonés dans BaseX et déploie leurs XSL")
    p_ch.add_argument("--coll", required=True, help="Corpus à charger ('publies', 'actifs', ou liste)")
    p_ch.add_argument("--exclure", default="mai68,bede,therouanne,architectes")
    p_ch.add_argument("--depots", default=cfg.DEPOTS)
    p_ch.add_argument("--dots", default=cfg.DOTS)
    p_ch.add_argument("--basex", default=cfg.BASEX_BIN)
    p_ch.add_argument("--nettoyer", action="store_true", help="Purge les anciens registres BaseX avant réingestion")
    p_ch.add_argument("--dry-run", action="store_true", help="Affiche les commandes BaseX sans les exécuter")

    a = ap.parse_args()
    if a.cmd == "installer":
        return cmd_installer(a)
    if a.cmd == "charger":
        return cmd_charger(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
