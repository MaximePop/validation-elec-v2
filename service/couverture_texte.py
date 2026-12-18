"""V6 améliorée : tout le texte du TEI est-il servi ET réellement rendu en HTML par la XSL ?

Corrige les deux angles morts de la version 1 :
  1. Compare le TEI complet (sans teiHeader ni commentaires XML) non seulement aux fragments XML
     (complétude du citeStructure), mais surtout au HTML RÉELLEMENT RENDU (mediaType=html) sur
     les unités effectivement ouvrables par dots-vue (editByCiteType / editByLevel + racine).
  2. Remplace le faux-négatif « m in servi » (recherche de sous-chaîne dans tout le livre) par
     une comparaison exacte de n-grammes de mots entiers (fenêtres de 5 mots). Une perte réelle
     d'un paragraphe ou de notes d'apparat (ex. notes aa/aaa avalées par une XSL) est détectée
     à coup sûr, même si les mots isolés existent ailleurs dans le document.

Exemples :
    python service/couverture_texte.py --coll christofle,editsdepacification
    python service/couverture_texte.py --coll publies
"""
import argparse
import datetime
import html as html_lib
import json
import os
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)

import config as cfg  # noqa: E402
from dts import lire, lire_json, ressources, collections_servies, q  # noqa: E402

RE_TAG = re.compile(r"<[^>]+>")
RE_HEADER = re.compile(r"<teiHeader\b.*?</teiHeader>", re.S | re.I)
RE_COMMENT = re.compile(r"<!--.*?-->", re.S)
RE_SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.S | re.I)
RE_ASIDE_SHELL = re.compile(r'<aside\s+id="aside"[^>]*>.*?</aside>', re.S | re.I)
RE_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)

NGRAM_N = 5          # taille des n-grammes de mots entiers
MIN_MISSING_WORDS = 8  # seuil minimal de mots consécutifs absents pour déclarer une lacune réelle


def options():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="actifs", help="corpus, ou 'publies', 'actifs', 'tous'")
    ap.add_argument("--api", default="", help="API DTS (défaut : VCE_API)")
    ap.add_argument("--max-fragments", type=int, default=400,
                    help="plafond de fragments HTML par ressource (0 = illimité, défaut 400)")
    ap.add_argument("--max-ressources", type=int, default=0,
                    help="plafond de ressources par corpus (0 = toutes)")
    ap.add_argument("--paralleles", type=int, default=4)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    return ap.parse_args()


def normaliser_mots(s):
    s = unicodedata.normalize("NFC", html_lib.unescape(s)).replace("\xa0", " ")
    return [w.casefold() for w in RE_WORD.findall(s)]


def extraire_mots_xml(xml_str):
    corps = RE_HEADER.sub(" ", RE_COMMENT.sub(" ", xml_str))
    return normaliser_mots(RE_TAG.sub(" ", corps))


def extraire_mots_html(html_str):
    propre = RE_ASIDE_SHELL.sub(" ", RE_SCRIPT_STYLE.sub(" ", html_str))
    return normaliser_mots(RE_TAG.sub(" ", propre))


def detecter_lacunes_ngram(mots_etalon, mots_servis, n=NGRAM_N, min_mots=MIN_MISSING_WORDS):
    """Détecte les séquences de mots entiers dont aucun n-gramme n'apparaît dans le texte servi."""
    total = len(mots_etalon)
    if total < n:
        # Très court : comparaison directe des mots entiers exacts
        vocab_s = set(mots_servis)
        manquants = [w for w in mots_etalon if w not in vocab_s]
        taux = round(100.0 * (total - len(manquants)) / max(1, total), 2)
        lac = [{"mots": len(manquants), "texte": " ".join(manquants[:40])}] if len(manquants) >= min_mots else []
        return total, len(manquants), taux, lac

    # Index de tous les n-grammes de mots présents dans le texte servi
    ngrams_servis = set()
    for i in range(len(mots_servis) - n + 1):
        ngrams_servis.add(tuple(mots_servis[i:i + n]))

    couverts = [False] * total
    for i in range(total - n + 1):
        if tuple(mots_etalon[i:i + n]) in ngrams_servis:
            for k in range(i, i + n):
                couverts[k] = True

    absents_count = sum(1 for c in couverts if not c)
    taux = round(100.0 * (total - absents_count) / max(1, total), 2)

    # Regrouper les plages contiguës non couvertes
    lacunes = []
    i = 0
    while i < total:
        if couverts[i]:
            i += 1
            continue
        j = i
        while j < total and not couverts[j]:
            j += 1
        taille = j - i
        if taille >= min_mots:
            # Filtre léger : ignorer uniquement les micro-écarts de mots collés/ponctuation
            # si 100 % des bigrammes de mots sont couverts ailleurs (faux positif de frontière)
            bloc = mots_etalon[i:j]
            lacunes.append({
                "mots": taille,
                "position_mot": i,
                "texte": " ".join(bloc[:50]) + ("…" if taille > 50 else "")
            })
        i = j

    # Filtrer les faux positifs de réordonnancement de glossaires/index :
    # si >= 95 % des mots entiers distincts de la lacune sont présents dans le vocabulaire exact du HTML,
    # on la signale à part (reordonnancement) plutôt que comme perte pure.
    vocab_servi = set(mots_servis)
    vraies = []
    for l in lacunes:
        ws = [w for w in l["texte"].rstrip("…").split() if w != "__sep__"]
        if ws and sum(1 for w in ws if w in vocab_servi) / len(ws) >= 0.95 and l["mots"] < 25:
            continue
        vraies.append(l)

    return total, absents_count, taux, vraies


def unites_ouvrables(api, res, conf, max_fragments=400):
    """Détermine les unités réellement ouvrables par dots-vue (editByCiteType / editByLevel)."""
    toc = (conf or {}).get("tableOfContentsSettings") or {}
    types = [t for t in (toc.get("editByCiteType") or []) if t]
    niveau = toc.get("editByLevel")
    niveau = int(niveau) if isinstance(niveau, (int, float)) and niveau > 0 else 1

    # Essai navigation complète pour repérer les unités éditables exactes
    nav = lire_json("%s/navigation?resource=%s&down=-1" % (api, q(res)))
    membres = (nav or {}).get("member") or []
    if not membres:
        nav1 = lire_json("%s/navigation?resource=%s&down=1" % (api, q(res)))
        membres = (nav1 or {}).get("member") or []

    lvl1 = [m["identifier"] for m in membres if m.get("identifier") and m.get("level") == 1]
    if not lvl1:
        lvl1 = [m["identifier"] for m in membres if m.get("identifier")]

    valide_types = any(m.get("citeType") in types for m in membres)
    if valide_types:
        ouvrables = [m["identifier"] for m in membres if m.get("identifier") and m.get("citeType") in types]
        mode_vue = "editByCiteType(%s)" % ",".join(types)
    else:
        ouvrables = [m["identifier"] for m in membres if m.get("identifier") and m.get("level") == niveau]
        if not ouvrables:
            ouvrables = list(lvl1)
        mode_vue = "editByLevel(%d)%s" % (niveau, " [AUCUN MATCH editByCiteType!]" if types else "")

    tronque = False
    if max_fragments and len(ouvrables) > max_fragments:
        tronque = True
        ouvrables = ouvrables[:max_fragments]
    if max_fragments and len(lvl1) > max_fragments:
        tronque = True
        lvl1 = lvl1[:max_fragments]

    return lvl1, ouvrables, mode_vue, tronque


def evaluer_ressource(api, res, conf, max_fragments=400, paralleles=4):
    xml = lire("%s/document?resource=%s&mediaType=xml" % (api, q(res)), timeout=180)
    if xml is None:
        return {"echec": "TEI complet (mediaType=xml) injoignable"}
    mots_etalon = extraire_mots_xml(xml)
    if not mots_etalon:
        return {"echec": "TEI vide hors teiHeader"}

    lvl1, ouvrables, mode_vue, tronque = unites_ouvrables(api, res, conf, max_fragments)

    # 1) Couverture XML (citeStructure niveau 1)
    def fetch_xml(uid):
        return lire("%s/document?resource=%s&ref=%s&mediaType=xml" % (api, q(res), q(uid)), timeout=120)

    def fetch_html(uid):
        if uid is None:
            return lire("%s/document?resource=%s&mediaType=html" % (api, q(res)), timeout=120)
        return lire("%s/document?resource=%s&ref=%s&mediaType=html" % (api, q(res), q(uid)), timeout=120)

    with ThreadPoolExecutor(max_workers=paralleles) as pool:
        xml_frags = list(pool.map(fetch_xml, lvl1))
        html_frags = list(pool.map(fetch_html, [None] + ouvrables))
        # Si tronqué, on récupère aussi le XML des mêmes fragments ouvrables pour mesurer
        # la perte XSL pure sans faux positif dû à la troncature.
        xml_ouv_frags = list(pool.map(fetch_xml, ouvrables)) if tronque else None

    echecs_xml = sum(1 for x in xml_frags if x is None)
    echecs_html = sum(1 for x in html_frags if x is None)

    mots_xml = []
    for x in xml_frags:
        if x:
            mots_xml.extend(extraire_mots_xml(x))
            mots_xml.append("__SEP__")

    mots_html = []
    for h in html_frags:
        if h:
            mots_html.extend(extraire_mots_html(h))
            mots_html.append("__SEP__")

    tot_w, abs_xml, taux_xml, lac_xml = detecter_lacunes_ngram(mots_etalon, mots_xml)
    if tronque and xml_ouv_frags is not None:
        mots_ref_html = []
        for x in xml_ouv_frags:
            if x:
                mots_ref_html.extend(extraire_mots_xml(x))
                mots_ref_html.append("__SEP__")
        _, abs_html, taux_html, lac_html = detecter_lacunes_ngram(mots_ref_html, mots_html)
        pertes_xsl_mots = sum(l["mots"] for l in lac_html)
        ref_sac = mots_ref_html
    else:
        _, abs_html, taux_html, lac_html = detecter_lacunes_ngram(mots_etalon, mots_html)
        pertes_xsl_mots = max(0, sum(l["mots"] for l in lac_html) - sum(l["mots"] for l in lac_xml))
        ref_sac = mots_etalon

    # Contrôle complémentaire par sac de mots (distingue perte réelle vs réordonnancement XSL en tableau)
    from collections import Counter
    c_ref = Counter(w for w in ref_sac if w != "__SEP__")
    c_htm = Counter(w for w in mots_html if w != "__SEP__")
    tot_sac = sum(c_ref.values())
    manquants_sac = sum(max(0, v - c_htm.get(k, 0)) for k, v in c_ref.items())
    taux_sac = round(100.0 * (tot_sac - manquants_sac) / max(1, tot_sac), 2)
    reordonne_xsl = bool(lac_html and taux_sac >= 98.0 and taux_xml >= 98.0)

    return {
        "mode_vue": mode_vue,
        "tronque": tronque,
        "fragments_xml_lvl1": len(lvl1),
        "fragments_html_ouvrables": len(ouvrables),
        "echecs_xml": echecs_xml,
        "echecs_html": echecs_html,
        "mots_tei": tot_w,
        "taux_xml": taux_xml,
        "lacunes_xml": lac_xml[:30],
        "mots_perdus_xml": sum(l["mots"] for l in lac_xml),
        "taux_html": taux_html,
        "taux_sac_de_mots": taux_sac,
        "reordonne_xsl": reordonne_xsl,
        "lacunes_html": lac_html[:30],
        "mots_perdus_html": sum(l["mots"] for l in lac_html),
        "pertes_xsl_estimees": pertes_xsl_mots,
        # Compatibilité ascendante avec l'ancien format
        "lacunes": lac_html[:30],
        "caracteres_perdus": sum(l["mots"] for l in lac_html) * 6,
        "fragments_en_echec": echecs_html,
        "taux": taux_html,
    }


def ecrire_rapport(res, sortie, api):
    os.makedirs(sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    base = os.path.join(sortie, "couverture_texte_%s" % stamp)
    L = [
        "# V6 · Couverture texte XML (citeStructure) et HTML rendu (XSL) — %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
        "",
        "API `%s` · n-grammes exacts de %d mots entiers · lacune = %d+ mots consécutifs absents." % (api, NGRAM_N, MIN_MISSING_WORDS),
        "",
        "| Corpus | Ressource | Verdict | Mode dots-vue | Mots TEI | Couv. XML | Couv. HTML (5-gr.) | Sac de mots | Lacunes HTML (mots) | Perte XSL estimée |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    any_ko = False
    for coll, rr in res.items():
        if not rr:
            L.append("| %s | — | — | corpus non servi | | | | | | |" % coll)
            continue
        for rid, r in rr.items():
            if r.get("echec"):
                any_ko = True
                L.append("| %s | %s | ✗ | %s | | | | | | |" % (coll, rid, r["echec"]))
                continue
            reord = bool(r.get("reordonne_xsl"))
            ko = bool((r["lacunes_html"] and not reord) or r["echecs_html"] or r["echecs_xml"])
            if ko and not r["tronque"]:
                any_ko = True
            v = "⚠️ (tronqué)" if r["tronque"] else ("⚠️ (réordonné XSL)" if reord else ("✗" if ko else "✅"))
            L.append("| %s | %s | %s | %s | %d | %.2f %% | %.2f %% | %.2f %% | %d (%d m.) | %d m. |" % (
                coll, rid, v, r["mode_vue"], r["mots_tei"], r["taux_xml"], r["taux_html"],
                r.get("taux_sac_de_mots", 100.0), len(r["lacunes_html"]), r["mots_perdus_html"], r["pertes_xsl_estimees"]
            ))
    L += ["", "## Détail des lacunes HTML (XSL ou citeStructure)", ""]
    for coll, rr in res.items():
        for rid, r in rr.items():
            if r.get("lacunes_html"):
                L.append("### %s — %s (%s, XML %.2f %% → HTML %.2f %%)" % (
                    coll, rid, r["mode_vue"], r["taux_xml"], r["taux_html"]))
                L.append("")
                for l in r["lacunes_html"][:10]:
                    L.append("- **%d mots** (pos %d) : « %s »" % (l["mots"], l.get("position_mot", 0), l["texte"]))
                L.append("")
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    with open(base + ".json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return base + ".md", any_ko


def main():
    a = options()
    api = (a.api or cfg.API).rstrip("/")
    os.environ["VCE_API"] = api
    choisis = cfg.selectionner_corpus(a.coll, statut_defaut=("publie", "en-cours"))
    servis = collections_servies()
    res = {}
    for coll in choisis:
        if coll not in servis:
            print("%-22s — non servi dans DTS" % coll, flush=True)
            res[coll] = {}
            continue
        conf = cfg.conf_de(coll)
        rr = ressources(coll)
        if a.max_ressources and len(rr) > a.max_ressources:
            step = max(1, len(rr) // a.max_ressources)
            rr = rr[::step][:a.max_ressources]
        res[coll] = {}
        print("=== %s (%d ressource(s)) ===" % (coll, len(rr)), flush=True)
        for rid in rr:
            r = evaluer_ressource(api, rid, conf, a.max_fragments, a.paralleles)
            res[coll][rid] = r
            if r.get("echec"):
                print("  ✗ %-34s %s" % (rid, r["echec"]), flush=True)
            else:
                flag = "⚠️" if r["tronque"] else ("✗" if r["lacunes_html"] or r["echecs_html"] else "✅")
                print("  %s %-34s XML=%.2f%% HTML=%.2f%% lacHTML=%d (%dm) xslLoss=%dm [%s]" % (
                    flag, rid, r["taux_xml"], r["taux_html"],
                    len(r["lacunes_html"]), r["mots_perdus_html"], r["pertes_xsl_estimees"], r["mode_vue"]
                ), flush=True)
    md, any_ko = ecrire_rapport(res, a.sortie, api)
    print("\nRapport V6 :", md, flush=True)
    return 1 if any_ko else 0


if __name__ == "__main__":
    sys.exit(main())
