"""Lanceur unique et portable de validation-elec-v2 (Windows / macOS / Linux, sans pwsh).

Lit automatiquement .env à la racine du dépôt (voir .env.example).

Exemples :
    python recette.py auto-test
    python recette.py installer --coll actifs --deps --avec-serveurs
    python recette.py charger --coll christofle,editsdepacification
    python recette.py check-env
    python recette.py rapide --coll publies
    python recette.py v6 --coll christofle,cartulaires
    python recette.py v3 --coll interpares2,christofle --limit 5
    python recette.py portail
    python recette.py a11y --coll publies
    python recette.py navigateurs
    python recette.py forensics --coll tous
    python recette.py synchro --coll actifs
    python recette.py configs-tei --coll actifs
    python recette.py couvertures --coll actifs --live
    python recette.py tout-rapide --passe 20261218-v2
    python recette.py consolider --passe 20261218-v2
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "service"))
from env_loader import load_dotenv  # noqa: E402

load_dotenv(ROOT)
import config as cfg  # noqa: E402


def run_cmd(cmd, cwd=ROOT):
    print(">>", " ".join(str(x) for x in cmd), flush=True)
    p = subprocess.run([str(x) for x in cmd], cwd=str(cwd))
    return p.returncode


def check_url(url, timeout=5):
    try:
        with urlopen(url, timeout=timeout) as r:
            return r.status, None
    except Exception as e:
        return 0, str(e)[:120]


def cmd_check_env(_args):
    print("=== Vérification de l'environnement validation-elec-v2 ===")
    print(f"Python     : {sys.version.split()[0]} ({sys.executable})")
    print(f"Racine     : {ROOT}")
    print(f"VCE_API    : {cfg.API}")
    print(f"VCE_APP    : {cfg.APP}")
    print(f"VCE_DEPOTS : {cfg.DEPOTS} ({'OK' if Path(cfg.DEPOTS).is_dir() else 'ABSENT'})")
    print(f"VCE_SETTINGS: {cfg.SETTINGS} ({'OK' if Path(cfg.SETTINGS).is_dir() else 'ABSENT'})")
    print(f"VCE_DOTS   : {cfg.DOTS or '(non défini)'} ({'OK' if cfg.DOTS and Path(cfg.DOTS).is_dir() else 'ABSENT'})")
    print(f"VCE_TRANSFORM: {cfg.TRANSFORM} ({'OK' if Path(cfg.TRANSFORM).is_dir() else 'ABSENT'})")
    print(f"VCE_PUBLIC : {cfg.PUBLIC_DIR} ({'OK' if cfg.PUBLIC_DIR and Path(cfg.PUBLIC_DIR).is_dir() else 'ABSENT'})")
    print(f"VCE_ETALON : {cfg.ETALON} ({'OK' if Path(cfg.ETALON).is_dir() else 'ABSENT'})")
    print(f"axe.min.js : {cfg.AXE_JS} ({'OK' if Path(cfg.AXE_JS).is_file() else 'ABSENT'})")
    for tool in ("git", "java", "node"):
        print(f"{tool:10s} : {shutil.which(tool) or 'ABSENT'}")
    for mod in ("lxml", "tinycss2", "playwright"):
        try:
            __import__(mod)
            print(f"py:{mod:7s} : OK")
        except ImportError:
            print(f"py:{mod:7s} : ABSENT")
    pw_cache = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or (
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright") if os.name == "nt"
        else os.path.join(str(Path.home()), ".cache", "ms-playwright")
    )
    if pw_cache and Path(pw_cache).is_dir():
        entries = [p.name for p in Path(pw_cache).iterdir() if p.is_dir()]
        for bname in ("chromium", "firefox", "webkit"):
            ok_b = any(e.startswith(bname + "-") or e == bname for e in entries)
            print(f"pw:{bname:7s} : {'OK' if ok_b else 'ABSENT (playwright install ' + bname + ')'}")
    else:
        print(f"pw:browsers: ABSENT ({pw_cache} introuvable ; lancer `python -m playwright install chromium firefox webkit`)")
    st_api, e_api = check_url(cfg.API)
    st_app, e_app = check_url(cfg.APP)
    st_srch, e_srch = check_url(cfg.RECHERCHE_RACINE)
    print(f"API DoTS   : HTTP {st_api}" + (f" ({e_api})" if e_api else ""))
    print(f"dots-vue   : HTTP {st_app}" + (f" ({e_app})" if e_app else ""))
    print(f"Recherche  : HTTP {st_srch}" + (f" ({e_srch})" if e_srch else " (facultatif)"))
    if st_api == 200:
        try:
            colls = json.loads(urlopen(cfg.API + "/collection", timeout=10).read().decode("utf-8"))
            live_ids = {m["@id"] for m in colls.get("member", [])}
            conf_ids = set(cfg.CORPUS)
            inconnus = sorted(live_ids - conf_ids)
            non_servis = sorted((conf_ids - live_ids) - {"saint-denis"})
            print(f"Collections DTS : {len(live_ids)} servies | hors corpus.json : {inconnus or 'aucune'} | dans corpus.json mais non servies : {non_servis or 'aucune'}")
        except Exception as e:
            print("Lecture catalogue DTS impossible :", e)
    return 0 if (st_api == 200 and st_app == 200) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-env", help="Vérifie prérequis, services et concordance corpus.json ↔ DTS")
    sub.add_parser("auto-test", help="Auto-test hors ligne sur la fixture embarquée (exécutable dès le git clone)")

    p_inst = sub.add_parser("installer", help="Clone les corpus + settings + hteiml (+ serveurs DoTS/dots-vue) et génère .env")
    p_inst.add_argument("--coll", default="actifs", help="Corpus à cloner ('publies', 'actifs', 'tous', ou liste)")
    p_inst.add_argument("--exclure", default="mai68,bede,therouanne,architectes")
    p_inst.add_argument("--depth", type=int, default=1)
    p_inst.add_argument("--maj", action="store_true")
    p_inst.add_argument("--deps", action="store_true", help="Installe aussi pip requirements + navigateurs Playwright")
    p_inst.add_argument("--avec-serveurs", action="store_true", help="Clone aussi DoTS + dots-vue + BaseX 12.4")
    p_inst.add_argument("--forcer-env", action="store_true")
    p_inst.add_argument("--dry-run", action="store_true")

    p_chg = sub.add_parser("charger", help="Ingère un ou plusieurs corpus clonés dans BaseX et déploie leurs XSL")
    p_chg.add_argument("--coll", required=True)
    p_chg.add_argument("--exclure", default="mai68,bede,therouanne,architectes")
    p_chg.add_argument("--nettoyer", action="store_true")
    p_chg.add_argument("--dry-run", action="store_true")

    def add_common(p):
        p.add_argument("--coll", default="actifs", help="Liste de corpus, ou 'publies', 'actifs', 'tous'")
        p.add_argument("--passe", default=datetime.datetime.now().strftime("%Y%m%d-%H%M"), help="Identifiant de passe")

    p_rap = sub.add_parser("rapide", help="V5 amélioré multi-citeType + cohérence config + sources")
    add_common(p_rap)
    p_rap.add_argument("--phase", choices=["sources", "tests", "web", "bilan", "tout"], default="web")

    p_v3 = sub.add_parser("v3", help="V3 Images (jonctions, 200 text/html, customFonts, feuilles enfants)")
    add_common(p_v3)
    p_v3.add_argument("--limit", type=int, default=5)
    p_v3.add_argument("--repartir", action="store_true")

    p_v6 = sub.add_parser("v6", help="V6 Couverture texte XML + HTML rendu + n-grammes")
    add_common(p_v6)

    p_port = sub.add_parser("portail", help="V9 Portail, filtres, /search, À propos, TEI, elec.customJs")
    add_common(p_port)

    p_a11y = sub.add_parser("a11y", help="V10 Accessibilité WCAG/RGAA via axe-core")
    add_common(p_a11y)

    p_nav = sub.add_parser("navigateurs", help="V11 Smoke test multi-navigateurs (Chromium, Firefox, WebKit)")
    add_common(p_nav)

    p_for = sub.add_parser("forensics", help="Audit orthogonal approfondi (pertes XSL, liens anciens IDs, print, visuel, perfs)")
    add_common(p_for)

    p_syn = sub.add_parser("synchro", help="V12 Synchro locale Git ↔ BaseX ↔ XSL DoTS ↔ jonctions public/")
    add_common(p_syn)
    p_syn.add_argument("--exclure", default="")

    p_cfg = sub.add_parser("configs-tei", help="V13 Audit statique .conf.json (crédits), CSS (content:url), TEI (licences, BCP 47)")
    add_common(p_cfg)
    p_cfg.add_argument("--exclure", default="")

    p_cov = sub.add_parser("couvertures", help="V14 Contrôle API DoTS (/cover, /navigation, doublons HTML, perfs, Notice)")
    add_common(p_cov)
    p_cov.add_argument("--exclure", default="")
    p_cov.add_argument("--live", action="store_true")

    p_all = sub.add_parser("tout-rapide", help="Lance rapide(web) + V6 + V9 portail + V10 a11y + V11 navigateurs + consolidation")
    add_common(p_all)
    p_all.add_argument("--v3-limit", type=int, default=3, help="Limite d'unités V3 (0 = désactivé en passe rapide)")

    p_cons = sub.add_parser("consolider", help="Consolide une passe avec derogations.json externe")
    p_cons.add_argument("--passe", required=True)
    p_cons.add_argument("--depuis", default="0000")

    p_api = sub.add_parser("api", help="Démarre BaseX DoTS sur le port de VCE_API")
    p_vue = sub.add_parser("vue", help="Démarre Vite dots-vue sur le port de VCE_APP")

    args = ap.parse_args()
    py = sys.executable

    if args.cmd == "check-env":
        return cmd_check_env(args)

    if args.cmd == "auto-test":
        return run_cmd([py, ROOT / "auto_test.py"])

    if args.cmd == "installer":
        cmd = [py, ROOT / "bootstrap.py", "installer", "--coll", args.coll, "--depth", str(args.depth)]
        if args.exclure:
            cmd += ["--exclure", args.exclure]
        if args.maj:
            cmd.append("--maj")
        if args.deps:
            cmd.append("--deps")
        if args.avec_serveurs:
            cmd.append("--avec-serveurs")
        if args.forcer_env:
            cmd.append("--forcer-env")
        if args.dry_run:
            cmd.append("--dry-run")
        return run_cmd(cmd)

    if args.cmd == "charger":
        cmd = [py, ROOT / "bootstrap.py", "charger", "--coll", args.coll]
        if args.exclure:
            cmd += ["--exclure", args.exclure]
        if args.nettoyer:
            cmd.append("--nettoyer")
        if args.dry_run:
            cmd.append("--dry-run")
        return run_cmd(cmd)

    if args.cmd == "api":
        if not cfg.DOTS or not cfg.BASEX_BIN:
            print("Configurer VCE_DOTS et VCE_BASEX dans .env")
            return 2
        api_port = urlparse(cfg.API).port or 8081
        stop_port = api_port + 10
        exe = os.path.join(cfg.BASEX_BIN, "basexhttp.bat" if os.name == "nt" else "basexhttp")
        return run_cmd([exe, "-l", f"-h{api_port}", f"-s{stop_port}"], cwd=cfg.DOTS)

    if args.cmd == "vue":
        if not cfg.DOTS_VUE:
            print("Configurer VCE_DOTS_VUE dans .env")
            return 2
        app_port = urlparse(cfg.APP).port or 5175
        node = os.environ.get("VCE_NODE") or shutil.which("node")
        if not node:
            print("Node.js introuvable : installer Node.js ou définir VCE_NODE dans .env")
            return 2
        env = os.environ.copy()
        env["CUSTOM_SETTINGS_PATH"] = cfg.SETTINGS.replace("\\", "/")
        vite = os.path.join(cfg.DOTS_VUE, "node_modules", "vite", "bin", "vite.js")
        return subprocess.run([node, vite, "--mode", "development", "--port", str(app_port), "--strictPort"],
                              cwd=cfg.DOTS_VUE, env=env).returncode

    if args.cmd == "rapide":
        return run_cmd([py, ROOT / "rapide.py", "--coll", args.coll, "--passe", args.passe, "--phase", args.phase])

    if args.cmd == "v3":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        cmd = [py, ROOT / "valider_images.py", "--coll", args.coll, "--api", cfg.API, "--app", cfg.APP,
               "--depots", cfg.DEPOTS, "--limit", str(args.limit), "--sans-captures", "--sortie", str(out_dir)]
        if cfg.PUBLIC_DIR:
            cmd += ["--public", cfg.PUBLIC_DIR]
        if args.repartir:
            cmd.append("--repartir")
        return run_cmd(cmd)

    if args.cmd == "v6":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets" / "v6"
        return run_cmd([py, ROOT / "service" / "couverture_texte.py", "--api", cfg.API, "--coll", args.coll, "--sortie", out_dir])

    if args.cmd == "portail":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        return run_cmd([py, ROOT / "service" / "controle_portail.py", "--coll", args.coll, "--sortie", out_dir])

    if args.cmd == "a11y":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        return run_cmd([py, ROOT / "service" / "controle_accessibilite.py", "--coll", args.coll, "--sortie", out_dir])

    if args.cmd == "navigateurs":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        return run_cmd([py, ROOT / "service" / "controle_navigateurs.py", "--coll", args.coll, "--sortie", out_dir])

    if args.cmd == "forensics":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        return run_cmd([py, ROOT / "service" / "forensics_donnees.py", "--coll", args.coll, "--sortie", out_dir])

    if args.cmd == "synchro":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        cmd = [py, ROOT / "service" / "controle_synchro.py", "--coll", args.coll, "--sortie", out_dir]
        if args.exclure:
            cmd += ["--exclure", args.exclure]
        return run_cmd(cmd)

    if args.cmd == "configs-tei":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        cmd = [py, ROOT / "service" / "controle_configs_tei.py", "--coll", args.coll, "--sortie", out_dir]
        if args.exclure:
            cmd += ["--exclure", args.exclure]
        return run_cmd(cmd)

    if args.cmd == "couvertures":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        cmd = [py, ROOT / "service" / "controle_couvertures_api.py", "--coll", args.coll, "--sortie", out_dir]
        if args.exclure:
            cmd += ["--exclure", args.exclure]
        if args.live:
            cmd.append("--live")
        return run_cmd(cmd)

    if args.cmd == "consolider":
        return run_cmd([py, ROOT / "consolider.py", "--passe", args.passe, "--depuis", args.depuis])

    if args.cmd == "tout-rapide":
        out_dir = ROOT / "rapports" / "rapide" / args.passe / "complets"
        out_dir.mkdir(parents=True, exist_ok=True)
        codes = []
        codes.append(run_cmd([py, ROOT / "rapide.py", "--coll", args.coll, "--passe", args.passe, "--phase", "web"]))
        codes.append(run_cmd([py, ROOT / "service" / "couverture_texte.py", "--api", cfg.API, "--coll", args.coll, "--sortie", out_dir / "v6"]))
        codes.append(run_cmd([py, ROOT / "service" / "controle_portail.py", "--coll", args.coll, "--sortie", out_dir]))
        codes.append(run_cmd([py, ROOT / "service" / "controle_accessibilite.py", "--coll", args.coll, "--sortie", out_dir]))
        codes.append(run_cmd([py, ROOT / "service" / "controle_navigateurs.py", "--coll", args.coll, "--sortie", out_dir]))
        if args.v3_limit > 0:
            v3_cmd = [py, ROOT / "valider_images.py", "--coll", args.coll, "--api", cfg.API, "--app", cfg.APP,
                      "--depots", cfg.DEPOTS, "--limit", str(args.v3_limit), "--sans-captures", "--repartir",
                      "--sortie", str(out_dir)]
            if cfg.PUBLIC_DIR:
                v3_cmd += ["--public", cfg.PUBLIC_DIR]
            codes.append(run_cmd(v3_cmd))
        codes.append(run_cmd([py, ROOT / "consolider.py", "--passe", args.passe]))
        return 1 if any(c != 0 for c in codes) else 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
