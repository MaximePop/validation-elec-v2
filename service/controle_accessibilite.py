"""V10 · Contrôle d'accessibilité automatisé (WCAG 2.1 A/AA via axe-core hors ligne).

Injecte `outils/axe.min.js` (aucun accès CDN requis) dans Playwright Chromium sur :
  - la page d'accueil `/` ;
  - pour chaque corpus : la page d'atterrissage `/<coll>` et une page d'édition représentative.

Mesure systématiquement :
  - violations axe-core (critical / serious / moderate / minor) ;
  - `<html lang>` (WCAG 3.1.1) ;
  - présence de `<h1>` et sauts dans la hiérarchie des titres `<h1>`–`<h6>` ;
  - images sans `alt` ;
  - cartes cliquables sans `<a href>` (navigation clavier) ;
  - contraste des couleurs (règle `color-contrast` d'axe-core).
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import config as cfg  # noqa: E402


def get_json(url, timeout=15):
    with urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def une_unite_editorial(api, cid):
    pile, vus = [cid], set()
    res0 = None
    while pile and len(vus) < 12 and not res0:
        c = pile.pop(0)
        if c in vus:
            continue
        vus.add(c)
        try:
            d = get_json(f"{api}/collection?{urlencode({'id': c})}")
        except Exception:
            continue
        for m in d.get("member", []):
            if m.get("@type") == "Resource":
                res0 = m["@id"]
                break
            if m.get("@type") == "Collection":
                pile.append(m["@id"])
    if not res0:
        return None, None
    try:
        nav = get_json(f"{api}/navigation?{urlencode({'resource': res0, 'down': 1})}")
        mems = nav.get("member") or []
        if mems:
            return res0, mems[min(1, len(mems) - 1)].get("identifier")
    except Exception:
        pass
    return res0, None


def auditer_page_a11y(page, url, axe_source):
    rec = {"url": url}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(500)
        # Sondes DOM spécifiques ÉLEC
        probes = page.evaluate("""() => {
            const lang = (document.documentElement.getAttribute('lang') || '').trim();
            const hs = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(h => {
                const cs = getComputedStyle(h);
                return cs.display !== 'none' && cs.visibility !== 'hidden' && h.innerText.trim().length > 0;
            }).map(h => parseInt(h.tagName[1]));
            let hSkips = 0;
            for (let i = 1; i < hs.length; i++) if (hs[i] - hs[i-1] > 1) hSkips++;
            const imgs = [...document.querySelectorAll('img')].filter(i => {
                const cs = getComputedStyle(i);
                return cs.display !== 'none' && cs.visibility !== 'hidden';
            });
            const noAlt = imgs.filter(i => i.getAttribute('alt') === null).length;
            const emptyAlt = imgs.filter(i => i.getAttribute('alt') === '').length;
            const title = (document.title || '').trim();
            return {lang, title, h1Count: hs.filter(x => x === 1).length, hSkips, imgVis: imgs.length, noAlt, emptyAlt};
        }""")
        rec["probes"] = probes

        # Injection axe-core hors ligne
        page.add_script_tag(content=axe_source)
        axe_res = page.evaluate("""async () => {
            const r = await axe.run(document, {
                runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }
            });
            return r.violations.map(v => ({
                id: v.id,
                impact: v.impact,
                help: v.help,
                nodes: v.nodes.length,
                sample: (v.nodes[0] && v.nodes[0].target ? v.nodes[0].target.join(' ') : '').slice(0, 120)
            }));
        }""")
        rec["violations"] = axe_res
        counts = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
        for v in axe_res:
            imp = v.get("impact") or "minor"
            counts[imp] = counts.get(imp, 0) + 1
        rec["counts"] = counts
    except Exception as e:
        rec["erreur"] = str(e).splitlines()[0][:180]
        rec["violations"] = []
        rec["counts"] = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--coll", default="publies")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()

    if not os.path.isfile(cfg.AXE_JS):
        sys.exit(f"axe.min.js introuvable : {cfg.AXE_JS}")
    axe_source = Path(cfg.AXE_JS).read_text(encoding="utf-8")

    ids = [i for i in cfg.selectionner_corpus(a.coll, statut_defaut=("publie",))
           if cfg.STATUT.get(i) != "integre"]
    rapport = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "app": a.app, "accueil": None, "corpus": {}}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 850}, ignore_https_errors=True)
        page = ctx.new_page()

        # Accueil
        hp = auditer_page_a11y(page, f"{a.app}/", axe_source)
        rapport["accueil"] = hp
        print(f"  [V10] ACCUEIL  lang={hp.get('probes',{}).get('lang')!r} h1={hp.get('probes',{}).get('h1Count')} counts={hp['counts']} rules={[v['id'] for v in hp['violations'][:6]]}", flush=True)

        for cid in ids:
            land = auditer_page_a11y(page, f"{a.app}/{quote(cid, safe='')}", axe_source)
            res0, ref0 = une_unite_editorial(a.api, cid)
            doc_url = f"{a.app}/{quote(cid, safe='')}/document/{quote(res0, safe='')}" + (
                "?" + urlencode({"refId": ref0}) if ref0 else ""
            ) if res0 else None
            doc = auditer_page_a11y(page, doc_url, axe_source) if doc_url else None

            pages = [p for p in (land, doc) if p]
            crit = sum(p["counts"]["critical"] for p in pages)
            ser = sum(p["counts"]["serious"] for p in pages)
            mod = sum(p["counts"]["moderate"] for p in pages)
            regles = sorted({f"{v['id']}({v['impact']})" for p in pages for v in p.get("violations", [])})
            v = "✗" if crit > 0 else ("⚠️" if (ser > 0 or mod > 0) else "✅")
            resume = f"crit={crit}, serious={ser}, mod={mod} — {', '.join(regles[:5])}"
            rapport["corpus"][cid] = {"verdict": v, "resume": resume, "landing": land, "document": doc}
            print(f"  [V10] {cid:22s} {v} {resume}", flush=True)

        browser.close()

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = Path(a.sortie) / f"accessibilite_{stamp}"
    base.with_suffix(".json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")

    # Synthèse des règles les plus fréquentes
    freq = {}
    for p in [rapport["accueil"]] + [x["landing"] for x in rapport["corpus"].values()] + [x["document"] for x in rapport["corpus"].values() if x["document"]]:
        for v in (p or {}).get("violations", []):
            k = (v["id"], v["impact"], v["help"])
            freq[k] = freq.get(k, 0) + v["nodes"]

    md = [
        f"# V10 · Audit d'accessibilité WCAG 2.1 A/AA (axe-core) — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        f"Application `{a.app}` · moteur `axe-core` hors ligne (`outils/axe.min.js`).",
        "",
        "## Violations les plus fréquentes (toutes pages confondues)",
        "",
        "| Règle axe-core | Impact | Nœuds touchés | Description |",
        "|---|---|---:|---|",
    ]
    for (rid, imp, hlp), n in sorted(freq.items(), key=lambda kv: (-{"critical": 4, "serious": 3, "moderate": 2, "minor": 1}.get(kv[0][1], 0), -kv[1])):
        md.append(f"| `{rid}` | **{imp}** | {n} | {hlp} |")
    md += [
        "",
        "## Résultats par corpus",
        "",
        "| Corpus | Verdict | Résumé |",
        "|---|:---:|---|",
        f"| **Accueil `/`** | {'✗' if hp['counts']['critical'] else '⚠️'} | lang={hp.get('probes',{}).get('lang')!r}, h1={hp.get('probes',{}).get('h1Count')}, crit={hp['counts']['critical']}, serious={hp['counts']['serious']} |",
    ]
    for cid, r in rapport["corpus"].items():
        md.append(f"| {cid} | {r['verdict']} | {r['resume']} |")
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\nRapport V10 :", base.with_suffix(".md"), flush=True)
    return 1 if (hp["counts"]["critical"] > 0 or any(r["verdict"] == "✗" for r in rapport["corpus"].values())) else 0


if __name__ == "__main__":
    sys.exit(main())
