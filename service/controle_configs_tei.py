"""V13 · Audit statique des configurations dots-vue-elec-settings, CSS et sources TEI.

Contrôles réalisés sans serveur ni navigateur :
  1. Configurations `.conf.json` :
     - visibilité des crédits `schema:contributor` lorsque `excludeMetadata.onlyDeclared == true` ;
     - cohérence des renommages `metadataRename` entre corpus et détection de clés invalides (ex. `dct:creator:author`) ;
     - présence de `customRoutes.search` et d'URLs CSS distantes dans `elec.conf.json`.
  2. Feuilles CSS (`*.customCss.css`, `*.customFonts.css`) :
     - comptage exhaustif du hack `content: url(...)` ;
     - accolades `{` / `}` non équilibrées ;
     - URLs Wayback Machine (`/web/2025...`) et `url(...)` relatifs cassés dans les CSS chargés en `?raw`.
  3. Fichiers TEI XML des dépôts :
     - licences Creative Commons contradictoires au sein d'un même `<availability>` ;
     - attributs `xml:lang` non conformes BCP 47 (codes ISO 639-2/B `lat`, `fre`, `fra`, `ita`, `spa`, `eng`) ;
     - dépendances aux manifestes IIIF hébergés sur `*.gitpages.huma-num.fr` ;
     - dates impossibles (`@when="0000-..."`) et caractères de contrôle invisibles.

Exemples :
    python service/controle_configs_tei.py --coll actifs
    python service/controle_configs_tei.py --coll tous --exclure mai68,bede,therouanne,architectes
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import config as cfg  # noqa: E402

ISO3_NON_BCP47 = {
    "lat", "fre", "fra", "ger", "deu", "eng", "ita", "spa", "por", "dut", "nld", "gre", "ell", "cat", "oci"
}
RE_XML_LANG = re.compile(r'xml:lang="([^"]+)"')
RE_AVAIL = re.compile(r"<availability\b[^>]*>(.*?)</availability>", re.S | re.I)
RE_CC = re.compile(r"by(?:-[a-z]{2})+", re.I)
RE_GITPAGES = re.compile(r"https?://[^\s\"'<>]*gitpages\.huma-num\.fr[^\s\"'<>]*", re.I)
RE_BAD_DATE = re.compile(r'\b(?:when|notBefore|notAfter)="0000-[^"]*"')
RE_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b-\u200d\ufeff]")
RE_CONTENT_URL = re.compile(r"content\s*:\s*url\(", re.I)
RE_WAYBACK = re.compile(r"/web/\d+im_/|web\.archive\.org", re.I)
RE_CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.I)


def strip_css_comments(txt):
    return re.sub(r"/\*.*?\*/", "", txt, flags=re.S)


def audit_css_for_corpus(settings_dir, cid):
    res = {"content_url_count": 0, "unbalanced_braces": [], "wayback_urls": [], "broken_raw_urls": []}
    folder = os.path.join(settings_dir, cid)
    if not os.path.isdir(folder):
        return res
    for fp in sorted(glob.glob(os.path.join(folder, "**", "*.css"), recursive=True)):
        rel = os.path.relpath(fp, settings_dir)
        raw = Path(fp).read_text(encoding="utf-8", errors="replace")
        clean = strip_css_comments(raw)
        res["content_url_count"] += len(RE_CONTENT_URL.findall(clean))
        op, cl = clean.count("{"), clean.count("}")
        if op != cl:
            res["unbalanced_braces"].append(f"{rel} ({{={op}, }}={cl})")
        wb = RE_WAYBACK.findall(clean)
        if wb:
            res["wayback_urls"].append(f"{rel} (×{len(wb)})")
        if fp.endswith(".customCss.css"):
            for u in RE_CSS_URL.findall(clean):
                u = u.strip()
                if u.startswith(("http://", "https://", "data:", "/", "#")):
                    continue
                target = os.path.normpath(os.path.join(os.path.dirname(fp), u.split("?")[0].split("#")[0]))
                if not os.path.exists(target):
                    res["broken_raw_urls"].append(f"{rel}: url('{u}')")
    return res


def audit_tei_for_corpus(repo_dir):
    res = {
        "xml_files": 0,
        "cc_conflicts": [],
        "non_bcp47_langs": collections.Counter(),
        "gitpages_hosts": set(),
        "bad_dates": [],
        "invisible_chars_files": 0,
    }
    data_dir = os.path.join(repo_dir, "data")
    if not os.path.isdir(data_dir):
        return res
    for fp in sorted(glob.glob(os.path.join(data_dir, "**", "*.xml"), recursive=True)):
        res["xml_files"] += 1
        fn = os.path.basename(fp)
        txt = Path(fp).read_text(encoding="utf-8", errors="replace")
        head = txt[:18000]
        m_av = RE_AVAIL.search(head)
        if m_av:
            ccs = sorted({c.lower() for c in RE_CC.findall(m_av.group(1))})
            if len(ccs) > 1:
                res["cc_conflicts"].append(f"{fn} ({' vs '.join(ccs)})")
        for lg in RE_XML_LANG.findall(txt):
            base = lg.split("-")[0].lower()
            if base in ISO3_NON_BCP47:
                res["non_bcp47_langs"][lg] += 1
        for u in RE_GITPAGES.findall(txt):
            host = u.split("/")[2]
            res["gitpages_hosts"].add(host)
        bd = RE_BAD_DATE.findall(txt)
        if bd:
            res["bad_dates"].append(f"{fn} ({len(bd)}× ex. {bd[0]})")
        if RE_CTRL.search(txt):
            res["invisible_chars_files"] += 1
    res["non_bcp47_langs"] = dict(res["non_bcp47_langs"])
    res["gitpages_hosts"] = sorted(res["gitpages_hosts"])
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="actifs", help="Liste de corpus, 'publies', 'actifs', ou 'tous'")
    ap.add_argument("--exclure", default="", help="Corpus à exclure (séparés par virgules)")
    ap.add_argument("--depots", default=cfg.DEPOTS)
    ap.add_argument("--settings", default=cfg.SETTINGS)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports", "service"))
    a = ap.parse_args()

    excl = {x.strip() for x in a.exclure.split(",") if x.strip()}
    cids = [c for c in cfg.selectionner_corpus(a.coll) if c not in excl]

    rename_drift = collections.defaultdict(lambda: collections.Counter())
    report = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "elec_global": {}, "corpus": {}}
    any_ko = False

    # Vérification globale elec.conf.json + elec.customCss.css
    elec_conf_p = os.path.join(a.settings, "elec.conf.json")
    if os.path.isfile(elec_conf_p):
        ec = json.loads(Path(elec_conf_p).read_text(encoding="utf-8"))
        report["elec_global"] = {
            "remote_css": [u for u in (ec.get("cssUrls") or []) if isinstance(u, str) and u.startswith("http")],
            "has_search_route": "search" in (ec.get("customRoutes") or {}),
            "css": audit_css_for_corpus(a.settings, "elec"),
        }

    for cid in cids:
        conf_p = os.path.join(a.settings, f"{cfg.SETTINGS_NOM.get(cid, cid)}.conf.json")
        anoms = []
        conf_info = {"exists": os.path.isfile(conf_p)}
        if not conf_info["exists"]:
            anoms.append(".conf.json absent")
        else:
            c = json.loads(Path(conf_p).read_text(encoding="utf-8"))
            mdo = c.get("metadataDisplayOrder") or []
            only_decl = bool((c.get("excludeMetadata") or {}).get("onlyDeclared"))
            has_contrib = "schema:contributor" in mdo
            conf_info["only_declared"] = only_decl
            conf_info["has_contributor"] = has_contrib
            conf_info["has_search"] = "search" in (c.get("customRoutes") or {})
            if only_decl and not has_contrib:
                anoms.append("schema:contributor absent de metadataDisplayOrder (masqué par onlyDeclared=true)")
            bad_keys = [k for k in mdo if k.count(":") > 1]
            if bad_keys:
                anoms.append(f"clé metadataDisplayOrder invalide : {', '.join(bad_keys)}")
            for k, v in (c.get("metadataRename") or {}).items():
                if isinstance(v, str):
                    rename_drift[k][v] += 1

        css_info = audit_css_for_corpus(a.settings, cfg.SETTINGS_NOM.get(cid, cid))
        if css_info["unbalanced_braces"]:
            anoms.append("CSS accolades non équilibrées : " + ", ".join(css_info["unbalanced_braces"]))
        if css_info["wayback_urls"]:
            anoms.append("CSS URLs Wayback Machine : " + ", ".join(css_info["wayback_urls"]))
        if css_info["broken_raw_urls"]:
            anoms.append("CSS url() relatif cassé : " + ", ".join(css_info["broken_raw_urls"][:3]))
        if css_info["content_url_count"]:
            anoms.append(f"{css_info['content_url_count']} règle(s) CSS content:url()")

        repo_dir = cfg.chemin_depot(cid, a.depots)
        tei_info = audit_tei_for_corpus(repo_dir)
        if tei_info["cc_conflicts"]:
            anoms.append(f"{len(tei_info['cc_conflicts'])} TEI avec licences CC contradictoires dans <availability>")
        if tei_info["non_bcp47_langs"]:
            tot_lg = sum(tei_info["non_bcp47_langs"].values())
            anoms.append(f"{tot_lg} xml:lang non BCP 47 ({', '.join(sorted(tei_info['non_bcp47_langs']))})")
        if tei_info["bad_dates"]:
            anoms.append("dates impossibles 0000-* : " + ", ".join(tei_info["bad_dates"][:2]))
        if tei_info["gitpages_hosts"]:
            anoms.append("manifestes IIIF sur gitpages.huma-num.fr")

        if anoms:
            any_ko = True
        report["corpus"][cid] = {"conf": conf_info, "css": css_info, "tei": tei_info, "anomalies": anoms}
        print(f"  [CFG/TEI] {cid:22s} {'✗' if anoms else '✅'} " + (" ; ".join(anoms[:3]) if anoms else "OK"), flush=True)

    report["metadata_rename_drift"] = {k: dict(v) for k, v in rename_drift.items() if len(v) > 1}

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = os.path.join(a.sortie, f"configs_tei_{stamp}")
    Path(base + ".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# V13 · Audit statique Configurations, CSS et TEI — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "| Corpus | `schema:contributor` | `content:url()` | Licences CC contradictoires | `xml:lang` non BCP 47 | Autres anomalies |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for cid, rec in report["corpus"].items():
        c = rec["conf"]
        contrib = "✅" if c.get("has_contributor") else ("—" if not c.get("exists") else "✗ masqué")
        cu = rec["css"]["content_url_count"]
        cc = len(rec["tei"]["cc_conflicts"])
        lg = sum(rec["tei"]["non_bcp47_langs"].values())
        others = [x for x in rec["anomalies"] if not any(k in x for k in ("schema:contributor", "content:url()", "licences CC", "xml:lang"))]
        md.append(f"| {cid} | {contrib} | {cu} | {cc} | {lg} | {' ; '.join(others) or '—'} |")
    if report["metadata_rename_drift"]:
        md += ["", "## Dérive des libellés `metadataRename`", ""]
        for k, vals in sorted(report["metadata_rename_drift"].items()):
            md.append(f"- `{k}` : " + ", ".join(f"« {lbl} » (×{n})" for lbl, n in vals.items()))
    Path(base + ".md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"\nRapport configs/TEI : {base}.md", flush=True)
    return 1 if any_ko else 0


if __name__ == "__main__":
    sys.exit(main())
