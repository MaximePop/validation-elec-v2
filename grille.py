"""Grille d'état des validations : corpus × V1…V8, tirée des rapports existants (ne lance rien).

    python grille.py                   # écrit rapports/grille.md et rapports/grille.json
    python grille.py --sortie autre.md

Pour chaque case : état du dernier rapports/Validation N/<corpus>/resultat.json et sa passe.
Une passe interrompue (progression.json non terminé et processus disparu) est signalée à part,
avec les validations qu'elle avait finies sans encore écrire leur resultat.json.
"""
import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAPPORTS = ROOT / "rapports"
TRAVAIL = RAPPORTS / "_travail"
NOMS = {"1": "Fichiers", "2": "Modifs TEI", "3": "Images", "4": "Liens",
        "5": "Affichage", "6": "Texte servi", "7": "Moisson/parité", "8": "Corpus servi"}
SYMBOLE = {"ok": "✅", "a_corriger": "🟠", "ko": "❌", "sans_objet": "s.o.", "partiel": "◐", "non_joue": "—"}


def lire_json(chemin):
    try:
        return json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def processus_vivant(pid):
    """Vrai si le processus pid existe encore (Windows et POSIX)."""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def date_passe(passe):
    p = passe or ""
    return f"{p[6:8]}/{p[4:6]} {p[9:11]}h{p[11:13]}" if len(p) >= 13 else p


def grille():
    conf = lire_json(ROOT / "corpus.json") or {"corpus": []}
    corpus = [c["id"] for c in conf["corpus"]]
    cases = {}
    for n in NOMS:
        dossier = RAPPORTS / f"Validation {n}"
        for res in dossier.glob("*/resultat.json"):
            d = lire_json(res) or {}
            coll = res.parent.name
            if coll not in corpus:
                corpus.append(coll)
            cases[(coll, n)] = {"etat": d.get("etat"), "passe": d.get("passe"),
                                "ko": [c.get("nom") for c in d.get("commandes", []) if c.get("etat") == "ko"]}
    prog = lire_json(TRAVAIL / "progression.json") or {}
    interrompue = None
    if prog and not prog.get("termine"):
        postes = [lire_json(f) or {} for f in prog.get("postes", [])] if prog.get("postes") else [prog]
        vivants = [p for p in postes if processus_vivant(p.get("pid"))]
        if not vivants:
            interrompue = {"passe": prog.get("passe"), "corpus": prog.get("corpus"),
                           "terminees": [t for p in postes for t in p.get("terminees", [])],
                           "en_cours": [p.get("en_cours") for p in postes if p.get("en_cours")]}
    return corpus, cases, interrompue


def ecrire_md(corpus, cases, interrompue):
    lignes = ["# Grille des validations", "",
              "Dernier `resultat.json` de chaque case (date de la passe). Vide = jamais écrit.", "",
              "| Corpus | " + " | ".join(f"V{n} {nom}" for n, nom in NOMS.items()) + " |",
              "|---" * (len(NOMS) + 1) + "|"]
    for coll in corpus:
        cel = []
        for n in NOMS:
            c = cases.get((coll, n))
            if not c:
                cel.append("—")
            else:
                cel.append(f"{SYMBOLE.get(c['etat'], c['etat'] or '?')} {date_passe(c['passe'])}")
        lignes.append(f"| {coll} | " + " | ".join(cel) + " |")
    if interrompue:
        lignes += ["", f"## Passe interrompue {interrompue['passe']} ({', '.join(interrompue['corpus'] or [])})", "",
                   "Processus disparu sans avoir écrit `termine`. Étapes finies, pas encore dans la grille :", ""]
        for t in interrompue["terminees"]:
            raison = f" — {t['raison']}" if t.get("raison") else ""
            lignes.append(f"- {t['coll']} V{t['validation']} {t['nom']} : {t['etat']}{raison} ({t.get('heure', '')})")
        for e in interrompue["en_cours"]:
            lignes.append(f"- **arrêtée pendant** {e.get('coll')} V{e.get('validation')} {e.get('nom')} "
                          f"(début {e.get('debut', '')})")
    ko = [(coll, n, c["ko"]) for (coll, n), c in cases.items() if c["etat"] == "ko"]
    if ko:
        lignes += ["", "## Cases ko : outils en échec", ""]
        for coll, n, outils in sorted(ko):
            lignes.append(f"- {coll} V{n} : {', '.join(o for o in outils if o) or '?'}")
    return "\n".join(lignes) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sortie", default=str(RAPPORTS / "grille.md"))
    a = ap.parse_args()
    corpus, cases, interrompue = grille()
    Path(a.sortie).write_text(ecrire_md(corpus, cases, interrompue), encoding="utf-8")
    Path(a.sortie).with_suffix(".json").write_text(json.dumps(
        {"cases": {f"{c}|{n}": v for (c, n), v in cases.items()}, "interrompue": interrompue},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(a.sortie)


if __name__ == "__main__":
    main()
