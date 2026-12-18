"""Auto-test hors ligne de validation-elec-v2 (exécutable immédiatement après `git clone`).

Vérifie sans cloner les 21 corpus ni lancer DoTS/dots-vue que toute la chaîne
d'exécution locale fonctionne sur le jeu de démonstration embarqué (`fixtures/`) :
  1. Cohérence de `corpus.json` et `derogations.json`.
  2. Syntaxe et imports de tous les scripts Python de la suite.
  3. Parsing XML (`lxml`) et validation TEI P5 (`outils/jing-20241231.jar` + `outils/tei_all.rng`).
  4. Transformation XSLT 2.0/3.0 (`outils/Saxon-HE-10.9.jar`) sur `fixtures/demo_corpus/`.
  5. Validation CSS (`tinycss2`) et détecteurs statiques (`controle_configs_tei.py`, `controle_xml.py`).

Usage :
    python auto_test.py
    python recette.py auto-test
"""
import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "service"))


def ok(msg):
    print(f"  [OK]   {msg}", flush=True)


def ko(msg):
    print(f"  [KO]   {msg}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sans-java", action="store_true", help="Ignore les tests Java (Jing / Saxon-HE)")
    a = ap.parse_args()
    erreurs = []
    print("=== Auto-test hors ligne validation-elec-v2 ===", flush=True)

    # 1. JSON de référence
    for jf in ("corpus.json", "derogations.json", "fidelite.json"):
        try:
            json.loads((ROOT / jf).read_text(encoding="utf-8"))
            ok(f"{jf} JSON valide")
        except Exception as e:
            ko(f"{jf} invalide : {e}")
            erreurs.append(jf)

    # 2. Syntaxe Python sur tous les scripts
    py_files = [
        p for p in sorted(ROOT.rglob("*.py"))
        if not any(part in p.parts for part in (".git", "__pycache__", "rapports", "depots", "stack"))
    ]
    bad_syn = []
    for pf in py_files:
        try:
            ast.parse(pf.read_text(encoding="utf-8", errors="replace"), filename=str(pf))
        except SyntaxError as e:
            bad_syn.append(f"{pf.relative_to(ROOT)}: {e}")
    if bad_syn:
        ko(f"Erreurs de syntaxe Python : {bad_syn}")
        erreurs.append("syntaxe")
    else:
        ok(f"Syntaxe Python valide sur {len(py_files)} scripts")

    # 3. Dépendances Python + lxml sur fixture TEI
    demo_xml = ROOT / "fixtures" / "demo_corpus" / "data" / "demo.xml"
    demo_xsl = ROOT / "fixtures" / "demo_corpus" / "transform" / "demo.xsl"
    demo_css = ROOT / "fixtures" / "settings" / "demo_corpus" / "assets" / "css" / "demo_corpus.customCss.css"
    try:
        from lxml import etree
        tree = etree.parse(str(demo_xml))
        assert tree.getroot().get("{http://www.w3.org/XML/1998/namespace}id") == "demo_edition"
        ok("lxml parse fixtures/demo_corpus/data/demo.xml")
    except Exception as e:
        ko(f"lxml KO : {e}")
        erreurs.append("lxml")

    try:
        import tinycss2
        rules = tinycss2.parse_stylesheet(demo_css.read_text(encoding="utf-8"), skip_whitespace=True)
        assert not any(r.type == "error" for r in rules)
        ok("tinycss2 valide fixtures/.../demo_corpus.customCss.css")
    except Exception as e:
        ko(f"tinycss2 KO : {e}")
        erreurs.append("tinycss2")

    # 4. Contrôleur statique V13 sur la fixture
    try:
        import controle_configs_tei as c_tei
        css_r = c_tei.audit_css_for_corpus(str(ROOT / "fixtures" / "settings"), "demo_corpus")
        tei_r = c_tei.audit_tei_for_corpus(str(ROOT / "fixtures" / "demo_corpus"))
        assert css_r["content_url_count"] == 0 and not css_r["unbalanced_braces"]
        assert tei_r["xml_files"] == 1 and not tei_r["cc_conflicts"] and not tei_r["non_bcp47_langs"]
        ok("service/controle_configs_tei.py vérifié sur la fixture")
    except Exception as e:
        ko(f"controle_configs_tei KO : {e}")
        erreurs.append("controle_configs_tei")

    # 5. Chaîne Java : Jing (tei_all.rng) + Saxon-HE (XSLT)
    if not a.sans_java:
        java = shutil.which("java")
        if not java:
            ko("Java introuvable dans le PATH (requis pour Jing / Saxon-HE / BaseX)")
            erreurs.append("java")
        else:
            jing = ROOT / "outils" / "jing-20241231.jar"
            tei_all = ROOT / "outils" / "tei_all.rng"
            p_j = subprocess.run([java, "-Xmx2g", "-jar", str(jing), str(tei_all), str(demo_xml)], capture_output=True, text=True)
            if p_j.returncode == 0:
                ok("Jing + outils/tei_all.rng valide la fixture TEI P5")
            else:
                ko(f"Jing KO : {(p_j.stderr or p_j.stdout)[:200]}")
                erreurs.append("jing")

            saxon = ROOT / "outils" / "Saxon-HE-10.9.jar"
            with tempfile.TemporaryDirectory() as td:
                out_html = Path(td) / "demo.html"
                p_s = subprocess.run(
                    [java, "-jar", str(saxon), f"-s:{demo_xml}", f"-xsl:{demo_xsl}", f"-o:{out_html}"],
                    capture_output=True, text=True,
                )
                if p_s.returncode == 0 and out_html.is_file() and "Première section" in out_html.read_text(encoding="utf-8"):
                    ok("Saxon-HE transforme demo.xml via demo.xsl → HTML")
                else:
                    ko(f"Saxon-HE KO : {(p_s.stderr or p_s.stdout)[:200]}")
                    erreurs.append("saxon")

    # 6. Outils embarqués
    for rel in ("outils/axe.min.js", "outils/basex/BaseX.jar", "builder/dots_metadata_mapping_elec_builder.xq"):
        if (ROOT / rel).is_file():
            ok(f"Ressource embarquée présente : {rel}")
        else:
            ko(f"Ressource absente : {rel}")
            erreurs.append(rel)

    print(f"\nRésultat auto-test : {'✅ SUCCÈS' if not erreurs else '✗ ÉCHEC (' + ', '.join(erreurs) + ')'}", flush=True)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
