"""V12 · Contrôle de synchronisation locale : dépôts Git ↔ bases BaseX ↔ XSL DoTS ↔ public/.

Détecte sans navigateur ni serveur actif :
  1. Dépôts corpus locaux (_ref) en retard ou contenant des fichiers modifiés / non suivis (ex. images oubliées).
  2. Bases BaseX (dots/data/<db>) plus anciennes que le dernier commit du dépôt corpus correspondant.
  3. Feuilles XSL déployées dans dots/webapp/static/transform/<db>/ :
     - feuilles anciennes qui masquent une feuille plus récente (ex. edits.xsl vs editsdepacification.xsl,
       obituaires.xsl vs obituairestmont.xsl, sanctoral_elec.xsl vs sanctoral.xsl) ;
     - écarts de contenu entre la XSL déployée dans DoTS et celle du dépôt ;
     - présence d'ancres instables generate-id(), indent="yes", ou préfixes figés /elec et elec.enc.sorbonne.fr.
  4. Jonctions NTFS / liens symboliques dans dots-vue/public/ (risque de duplication de build ou 404 prod).

Exemples :
    python service/controle_synchro.py --coll actifs
    python service/controle_synchro.py --coll tous --exclure mai68,bede,therouanne,architectes
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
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


def git_info(repo_dir):
    if not os.path.isdir(os.path.join(repo_dir, ".git")):
        return None
    def run_g(args):
        p = subprocess.run(["git", "-C", repo_dir] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return p.stdout.strip() if p.returncode == 0 else ""
    branch = run_g(["rev-parse", "--abbrev-ref", "HEAD"])
    head_ts = run_g(["log", "-1", "--format=%ct"])
    head_iso = run_g(["log", "-1", "--format=%ci"])
    head_sha = run_g(["rev-parse", "--short", "HEAD"])
    status = [l for l in run_g(["status", "--porcelain"]).splitlines() if l.strip()]
    return {
        "branch": branch,
        "head_sha": head_sha,
        "head_ts": int(head_ts) if head_ts.isdigit() else 0,
        "head_iso": head_iso,
        "dirty_count": len(status),
        "dirty_sample": status[:8],
    }


def latest_mtime(directory):
    if not directory or not os.path.isdir(directory):
        return 0
    best = 0
    for r, _, fs in os.walk(directory):
        for f in fs:
            try:
                mt = os.path.getmtime(os.path.join(r, f))
                if mt > best:
                    best = mt
            except OSError:
                pass
    return best


def is_link_or_junction(path):
    if os.path.islink(path):
        return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
            return bool(getattr(st, "st_file_attributes", 0) & 0x400)
        except OSError:
            return False
    return False


def scan_xsl_file(path):
    txt = Path(path).read_text(encoding="utf-8", errors="replace")
    return {
        "size": os.path.getsize(path),
        "mtime": os.path.getmtime(path),
        "indent_yes": bool(re.search(r'<xsl:output\b[^>]*indent\s*=\s*["\']yes["\']', txt, re.I)),
        "generate_id": len(re.findall(r"\bgenerate-id\s*\(", txt)),
        "elec_enc_urls": len(re.findall(r"elec\.enc\.sorbonne\.fr", txt, re.I)),
        "hardcoded_elec_base": bool(re.search(r"select\s*=\s*['\"]'/elec'['\"]|href\s*=\s*['\"]/elec/", txt)),
        "swapped_edits_links": len(re.findall(r"\.\./\.\./edits/document/editsdepacification", txt)),
    }


def audit_public_links(public_dir):
    findings = []
    if not public_dir or not os.path.isdir(public_dir):
        return findings
    for entry in sorted(os.listdir(public_dir)):
        full = os.path.join(public_dir, entry)
        if is_link_or_junction(full):
            target = ""
            try:
                target = os.path.realpath(full)
            except OSError:
                pass
            findings.append({"path": entry, "type": "junction/symlink", "target": target})
    imgs = os.path.join(public_dir, "images")
    if os.path.isdir(imgs):
        for entry in sorted(os.listdir(imgs)):
            full = os.path.join(imgs, entry)
            if is_link_or_junction(full):
                findings.append({"path": f"images/{entry}", "type": "junction/symlink", "target": os.path.realpath(full)})
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="actifs", help="Liste de corpus, 'publies', 'actifs', ou 'tous'")
    ap.add_argument("--exclure", default="", help="Corpus à exclure (séparés par virgules)")
    ap.add_argument("--depots", default=cfg.DEPOTS)
    ap.add_argument("--dots-data", default=cfg.DOTS_DATA)
    ap.add_argument("--transform", default=cfg.TRANSFORM)
    ap.add_argument("--public", default=cfg.PUBLIC_DIR)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports", "service"))
    a = ap.parse_args()

    excl = {x.strip() for x in a.exclure.split(",") if x.strip()}
    cids = [c for c in cfg.selectionner_corpus(a.coll) if c not in excl]

    report = {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "public_links": audit_public_links(a.public),
        "corpus": {},
    }
    any_ko = False

    for cid in cids:
        meta = cfg.CORPUS_META.get(cid, {})
        db_name = meta.get("ancien_id") or cid
        repo_dir = cfg.chemin_depot(cid, a.depots)
        g = git_info(repo_dir)
        db_dir = os.path.join(a.dots_data, db_name) if a.dots_data else ""
        if db_dir and not os.path.isdir(db_dir) and os.path.isdir(os.path.join(a.dots_data, cid)):
            db_name = cid
            db_dir = os.path.join(a.dots_data, cid)
        db_mtime = latest_mtime(db_dir)

        anoms = []
        if g is None:
            anoms.append(f"dépôt local absent ({repo_dir})")
        else:
            if g["dirty_count"]:
                anoms.append(f"{g['dirty_count']} fichier(s) modifié(s) ou non suivi(s) dans le dépôt")
            if db_mtime and g["head_ts"] > db_mtime + 60:
                dt_db = datetime.datetime.fromtimestamp(db_mtime).strftime("%Y-%m-%d %H:%M")
                anoms.append(f"base BaseX '{db_name}' ({dt_db}) plus ancienne que HEAD ({g['head_iso'][:16]})")

        # Contrôle des feuilles XSL dans transform/<db_name>/ vs _ref/<depot>/transform/
        tr_dir = os.path.join(a.transform, db_name) if a.transform else ""
        if tr_dir and not os.path.isdir(tr_dir) and a.transform and os.path.isdir(os.path.join(a.transform, cid)):
            tr_dir = os.path.join(a.transform, cid)
        xsl_info = {}
        if tr_dir and os.path.isdir(tr_dir):
            xsls = sorted(glob.glob(os.path.join(tr_dir, "*.xsl")))
            names = {os.path.basename(x): x for x in xsls}
            # Masquage par ancien nom de base (ex. obituaires.xsl masque obituairestmont.xsl)
            if meta.get("ancien_id") and f"{meta['ancien_id']}.xsl" in names and f"{cid}.xsl" in names:
                old_f, new_f = names[f"{meta['ancien_id']}.xsl"], names[f"{cid}.xsl"]
                if Path(old_f).read_bytes() != Path(new_f).read_bytes():
                    anoms.append(
                        f"XSL masquée : {meta['ancien_id']}.xsl est servie en priorité à la place de {cid}.xsl"
                    )
            ref_tr = os.path.join(repo_dir, "transform")
            for fn, fp in names.items():
                if fn in ("bibliographie.xsl", "tableau-filtrable.xsl"):
                    continue
                info = scan_xsl_file(fp)
                xsl_info[fn] = info
                if info["swapped_edits_links"]:
                    anoms.append(f"{fn} : {info['swapped_edits_links']} lien(s) inversé(s) ../../edits/document/editsdepacification")
                if info["hardcoded_elec_base"]:
                    anoms.append(f"{fn} : préfixe '/elec' figé en dur")
                if info["generate_id"] and fn != "teiHeader2html.xsl":
                    anoms.append(f"{fn} : {info['generate_id']} appel(s) generate-id()")
                if fn == "teiHeader2html.xsl" and info["indent_yes"]:
                    anoms.append(f"{fn} : indent='yes' actif (risque de mots soudés sur page de garde)")
                ref_fp = os.path.join(ref_tr, fn)
                if os.path.isfile(ref_fp) and Path(fp).read_bytes() != Path(ref_fp).read_bytes():
                    anoms.append(f"{fn} diverge entre dots/transform et le dépôt local")
            if "teiHeader2html.xsl" not in names and meta.get("statut") != "integre":
                anoms.append("teiHeader2html.xsl absent (couverture /api/dts/cover risque 404)")

        if anoms:
            any_ko = True
        report["corpus"][cid] = {
            "db_name": db_name,
            "repo_dir": repo_dir,
            "git": g,
            "db_mtime_iso": datetime.datetime.fromtimestamp(db_mtime).strftime("%Y-%m-%d %H:%M") if db_mtime else None,
            "xsl": xsl_info,
            "anomalies": anoms,
        }
        flag = "✗" if anoms else "✅"
        print(f"  [SYNCHRO] {cid:22s} {flag} " + (" ; ".join(anoms[:3]) if anoms else "OK"), flush=True)

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = os.path.join(a.sortie, f"synchro_{stamp}")
    Path(base + ".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# V12 · Synchronisation locale (Git ↔ BaseX ↔ XSL ↔ public/) — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
    ]
    if report["public_links"]:
        md += ["## Jonctions / liens symboliques dans `dots-vue/public/`", ""]
        for lk in report["public_links"]:
            md.append(f"- `{lk['path']}` ({lk['type']}) → `{lk['target']}`")
        md.append("")
    md += ["## Synthèse par corpus", "", "| Corpus | Base | Verdict | Anomalies |", "|---|---|---|---|"]
    for cid, rec in report["corpus"].items():
        v = "✗" if rec["anomalies"] else "✅"
        md.append(f"| {cid} | `{rec['db_name']}` | {v} | {' ; '.join(rec['anomalies']) or '—'} |")
    Path(base + ".md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"\nRapport synchro : {base}.md", flush=True)
    return 1 if any_ko else 0


if __name__ == "__main__":
    sys.exit(main())
