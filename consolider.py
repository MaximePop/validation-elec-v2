"""Consolidation reproductible d'une passe (V1–V11) avec dérogations externes versionnées.

Principes v2 (17/12/2026) :
  - AUCUN constat codé en dur dans ce script : tout vient des rapports JSON de la passe.
  - Les dérogations sont lues depuis `derogations.json` (datées, avec responsable et date
    d'expiration) et n'ÉCRASENT JAMAIS le verdict automatique : elles s'affichent à côté.
  - Une dérogation expirée est signalée « ⏰ EXPIRÉE » et ne lève plus le blocage.
"""
import argparse
import datetime
import glob
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "service"))
import config as cfg  # noqa: E402

RANG = {"✅": 0, "s.o.": 0, "⚠️": 1, "—": 1, "✗": 2}


def lire(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def charger_derogations():
    d = lire(ROOT / "derogations.json") or {}
    today = datetime.date.today().isoformat()
    par_corpus = {}
    for item in d.get("derogations") or []:
        c = item.get("corpus")
        exp = item.get("expiration") or ""
        item = dict(item)
        item["expiree"] = bool(exp and exp < today)
        par_corpus.setdefault(c, []).append(item)
    return par_corpus


def dernier_json(motif):
    files = sorted(glob.glob(str(motif)))
    return lire(files[-1]) if files else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--passe", required=True)
    ap.add_argument("--depuis", default="0000")
    a = ap.parse_args()

    P = ROOT / "rapports" / "rapide" / a.passe
    comp = P / "complets"
    derogs = charger_derogations()

    bilan = lire(P / "bilan.json") or {}
    v3_data = dernier_json(comp / "images_*.json") or {}
    v6_data = dernier_json(comp / "v6" / "couverture_texte_*.json") or {}
    v9_data = dernier_json(comp / "portail_*.json") or {}
    v10_data = dernier_json(comp / "accessibilite_*.json") or {}
    v11_data = dernier_json(comp / "navigateurs_*.json") or {}

    ids = list(cfg.CORPUS)
    lignes = []
    recette = {"passe": a.passe, "genere_le": datetime.datetime.now().isoformat(timespec="seconds"),
               "portail_global": v9_data.get("global"), "corpus": {}}

    for cid in ids:
        statut = cfg.STATUT.get(cid, "")
        # V3
        r3 = (v3_data.get("corpus") or {}).get(cid)
        v3 = (
            r3.get("verdict", "—"),
            f"absPublic={len(r3.get('locales_absentes',[]))}, jonctions={len(r3.get('jonctions_locales',[]))}, "
            f"cassées={len(r3.get('cassees',[]))}, fake200={len(r3.get('fake200_html',[]))}, "
            f"cssHack={len(r3.get('css_content_url_hack',[]))}, manKO={len(r3.get('manifestes_ko',[]))}"
        ) if r3 else ("—", "non joué")
        # V5
        r5 = ((bilan.get("corpus") or {}).get(cid) or {}).get("web") or lire(P / f"{cid}.web.json")
        v5 = (r5.get("verdict", "—"), r5.get("detail", "")) if r5 else ("—", "non joué")
        # V6
        r6 = v6_data.get(cid)
        if r6:
            lac = sum(len(x.get("lacunes_html", [])) for x in r6.values() if isinstance(x, dict))
            mots = sum(x.get("mots_perdus_html", 0) for x in r6.values() if isinstance(x, dict))
            xsl_m = sum(x.get("pertes_xsl_estimees", 0) for x in r6.values() if isinstance(x, dict))
            ech = sum(1 for x in r6.values() if isinstance(x, dict) and (x.get("echec") or x.get("echecs_html")))
            tronq = any(x.get("tronque") for x in r6.values() if isinstance(x, dict))
            e6 = "✗" if (ech or (lac and not tronq)) else ("⚠️" if (lac or tronq) else "✅")
            v6 = (e6, f"{len(r6)} res., {lac} lacunes HTML ({mots} mots, dont ~{xsl_m} XSL)")
        else:
            v6 = ("—", "non joué")
        # V9 Portail
        r9 = (v9_data.get("corpus") or {}).get(cid)
        v9 = (r9.get("verdict", "—"), r9.get("resume", "")) if r9 else ("—", "non joué")
        # V10 A11y
        r10 = (v10_data.get("corpus") or {}).get(cid)
        v10 = (r10.get("verdict", "—"), r10.get("resume", "")) if r10 else ("—", "non joué")
        # V11 Multi-navigateurs
        r11 = (v11_data.get("corpus") or {}).get(cid)
        v11 = (r11.get("verdict", "—"), r11.get("resume", "")) if r11 else ("—", "non joué")

        etats = {"V3": v3, "V5": v5, "V6": v6, "V9": v9, "V10": v10, "V11": v11}
        bloquants = [k for k, (e, _) in etats.items() if e == "✗"]
        # Vérifier dérogations actives (non expirées)
        c_derogs = derogs.get(cid, [])
        actives = [d for d in c_derogs if not d["expiree"]]
        expirees = [d for d in c_derogs if d["expiree"]]
        couverts = {v for d in actives for v in d.get("validations", [])}
        non_couverts = [k for k in bloquants if k not in couverts]

        if statut == "hors-perimetre":
            dec = "Hors périmètre"
        elif statut == "integre":
            dec = "Intégré (voir Cartulaires)"
        elif non_couverts:
            dec = f"Bloqué ({', '.join(non_couverts)})"
        elif bloquants and actives:
            dec = f"Bloqué avec dérogation active ({', '.join(bloquants)})"
        elif any(e == "⚠️" for e, _ in etats.values()):
            dec = "À relire"
        elif all(e == "—" for e, _ in etats.values()):
            dec = "Non mesuré"
        else:
            dec = "Prêt (périmètre mesuré)"
        if expirees:
            dec += " · ⏰ dérogation expirée"

        recette["corpus"][cid] = {
            "statut": statut,
            "verdicts": {k: {"etat": e, "detail": d} for k, (e, d) in etats.items()},
            "derogations_actives": actives,
            "derogations_expirees": expirees,
            "decision": dec,
        }
        lignes.append(
            f"| {cfg.NOM.get(cid, cid)} (`{cid}`) | {statut} | {v3[0]} | {v5[0]} | {v6[0]} | {v9[0]} | {v10[0]} | {v11[0]} | {dec} |"
        )

    md = [
        f"# Recette consolidée ÉLEC → DoTS (v2) · passe `{a.passe}`",
        "",
        "Verdicts 100 % automatisés (aucune réécriture manuelle). Les dérogations externes viennent de `derogations.json` et n'effacent jamais un `✗`.",
        "",
    ]
    pg = v9_data.get("global")
    if pg:
        md += [
            "## État global du portail (V9)",
            f"- Accueil `/` : {pg.get('accueil_resume', '—')}",
            f"- Recherche `/search` : {pg.get('search_resume', '—')}",
            f"- Filtres accueil vs DTS : {pg.get('filtres_resume', '—')}",
            "",
        ]
    md += [
        "| Corpus | Statut | V3 Img | V5 Aff | V6 HTML | V9 Port | V10 A11y | V11 Nav | Décision automatique |",
        "|---|---|:---:|:---:|:---:|:---:|:---:|:---:|---|",
        *lignes,
        "",
        "## Détails par corpus",
        "",
    ]
    for cid in ids:
        info = recette["corpus"][cid]
        md += [f"### {cfg.NOM.get(cid, cid)} (`{cid}` — {info['statut']})", ""]
        for k, v in info["verdicts"].items():
            if v["etat"] != "—":
                md.append(f"- **{k}** {v['etat']} : {v['detail']}")
        for d in info["derogations_actives"]:
            md.append(f"- *Dérogation active* ({', '.join(d['validations'])}, exp. {d['expiration']}, {d['responsable']}) : {d['motif']}")
        for d in info["derogations_expirees"]:
            md.append(f"- ⏰ *Dérogation expirée* ({d['expiration']}) : {d['motif']}")
        md.append("")

    P.mkdir(parents=True, exist_ok=True)
    (P / "RECETTE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (P / "recette.json").write_text(json.dumps(recette, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Consolidation écrite :", P / "RECETTE.md", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
