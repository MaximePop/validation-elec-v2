"""V11 · Smoke test multi-navigateurs (Chromium, Firefox, WebKit).

Teste en direct la portabilité inter-moteurs (Blink / Gecko / WebKit) sur :
  - l'accueil `/` ;
  - des pages de corps et des pages illustrées utilisant `customFonts.css` (`content: url()`)
    et `@scope (:root) to (.dots-ui, .mirador-view)` ;
  - compare entre moteurs : support réel de CSS `@scope`, chargement et dimensions peintes des `<img>`,
    longueur de l'article, erreurs JS et débordement horizontal.
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import config as cfg  # noqa: E402

# Pages représentatives (corps + illustrations customFonts + CSS custom @scope)
SCENARIOS_DEFAUT = [
    ("accueil", "/", "Accueil portail"),
    ("interpares2", "/interpares2/document/interpares2-edition?refId=annexe2", "Images hack CSS content:url()"),
    ("editsdepacification", "/editsdepacification/document/edits?refId=edit_07", "Édit long + apparat"),
    ("cartulaires", "/cartulaires/document/cartulaire-blanc?refId=sd-les-textes--cartulaire-blanc--introduction", "Cartulaire blanc + carte Cassini"),
    ("monumentshistoriques", "/monumentshistoriques/document/mh-cartes?refId=france_1790", "Carte France MH"),
    ("christofle", "/christofle/document/christofle_1437?refId=r65205", "Index Christofle + CSS custom"),
    ("obituairestmont", "/obituairestmont/document/obituairestmont-edition?refId=folio01", "Obituaire + mobile"),
    ("bellelay", "/bellelay/document/bellelay-edition?refId=introduction", "Bellelay introduction"),
]

PROBE_JS = r"""() => {
    const scopeSupport = !!(window.CSS && CSS.supports && CSS.supports('selector(:scope)'));
    let atScopeActive = false;
    try {
        const st = document.getElementById('customCss');
        if (st && st.sheet) {
            atScopeActive = [...st.sheet.cssRules].some(r => r.cssText && r.cssText.includes('@scope'));
        }
    } catch (e) {}
    const art = document.querySelector('#article') || document.querySelector('main') || document.body;
    const artLen = art ? (art.innerText || '').trim().length : 0;
    const ov = Math.max(0, Math.round(document.documentElement.scrollWidth - document.documentElement.clientWidth));
    const imgs = [...(document.querySelector('#article') || document).querySelectorAll('img')].map(i => {
        const cs = getComputedStyle(i);
        const rc = i.getBoundingClientRect();
        return {
            src: (i.getAttribute('src') || '').slice(-45),
            natW: i.naturalWidth,
            rw: Math.round(rc.width),
            rh: Math.round(rc.height),
            cssUrl: !!(cs.content && cs.content.includes('url(')),
            painted: (i.naturalWidth > 0) || (rc.width > 10 && rc.height > 10),
        };
    });
    const brokenOrUnpainted = imgs.filter(x => !x.painted);
    return {
        scopeSupport, atScopeActive, artLen, ov,
        imgTotal: imgs.length,
        imgBroken: brokenOrUnpainted.length,
        imgDetails: imgs.slice(0, 6),
        fontFamily: art ? getComputedStyle(art).fontFamily.slice(0, 60) : '',
    };
}"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--coll", default="")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()

    filtre = set(cfg.selectionner_corpus(a.coll)) if a.coll and a.coll not in ("tous", "actifs", "publies") else None
    scenarios = [s for s in SCENARIOS_DEFAUT if not filtre or s[0] == "accueil" or s[0] in filtre]

    moteurs = ["chromium", "firefox", "webkit"]
    resultats = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "app": a.app, "moteurs": {}, "corpus": {}}

    with sync_playwright() as pw:
        for eng in moteurs:
            launcher = getattr(pw, eng)
            try:
                browser = launcher.launch(headless=True)
            except Exception as e:
                resultats["moteurs"][eng] = {"erreur": f"non installé ou échec lancement : {str(e)[:120]}"}
                print(f"  [V11] {eng:9s} INDISPONIBLE ({str(e)[:80]})", flush=True)
                continue
            ver = browser.version
            resultats["moteurs"][eng] = {"version": ver, "scenarios": {}}
            ctx = browser.new_context(viewport={"width": 1280, "height": 850}, ignore_https_errors=True)
            page = ctx.new_page()
            for cid, path, desc in scenarios:
                js_errs, req_fails, cons_errs = [], [], []
                def on_err(e):
                    js_errs.append(str(e)[:150])
                def on_rf(req):
                    req_fails.append(f"{req.url[:90]} ({req.failure})")
                def on_cons(m):
                    if m.type == "error":
                        cons_errs.append(m.text[:140])
                page.on("pageerror", on_err)
                page.on("requestfailed", on_rf)
                page.on("console", on_cons)
                rec = {"path": path, "desc": desc}
                try:
                    page.goto(f"{a.app}{path}", wait_until="domcontentloaded", timeout=20000)
                    try:
                        if path == "/":
                            page.wait_for_function("() => (document.body.innerText||'').trim().length > 200", timeout=8000)
                        else:
                            page.wait_for_function("() => [...document.querySelectorAll('#article')].some(x => x.innerText.trim().length > 10)", timeout=10000)
                    except Exception:
                        pass
                    page.wait_for_timeout(600)
                    rec.update(page.evaluate(PROBE_JS))
                except Exception as e:
                    rec["erreur"] = str(e).splitlines()[0][:150]
                rec["js_errs"] = js_errs[:3]
                rec["req_fails"] = req_fails[:4]
                rec["cons_errs"] = cons_errs[:4]
                page.remove_listener("pageerror", on_err)
                page.remove_listener("requestfailed", on_rf)
                page.remove_listener("console", on_cons)
                resultats["moteurs"][eng]["scenarios"][cid] = rec
                print(f"  [V11] {eng:8s} ({ver:10s}) {cid:20s} len={rec.get('artLen',0):6d} @scope={rec.get('atScopeActive')} imgs={rec.get('imgTotal',0)} broken={rec.get('imgBroken',0)} ov={rec.get('ov',0)}px js={len(js_errs)}", flush=True)
            browser.close()

    # Comparer les moteurs par corpus
    dispo = [e for e in moteurs if "scenarios" in resultats["moteurs"].get(e, {})]
    for cid, path, desc in scenarios:
        if cid == "accueil":
            continue
        ecarts = []
        ref_eng = dispo[0] if dispo else None
        for eng in dispo:
            sc = resultats["moteurs"][eng]["scenarios"].get(cid, {})
            if sc.get("erreur"):
                ecarts.append(f"{eng}: erreur chargement")
            if sc.get("imgBroken", 0) > 0:
                ecarts.append(f"{eng}: {sc['imgBroken']} img non peinte(s)")
            if sc.get("js_errs"):
                ecarts.append(f"{eng}: {len(sc['js_errs'])} erreur(s) JS")
            if sc.get("ov", 0) > 15:
                ecarts.append(f"{eng}: overflow {sc['ov']}px")
            if ref_eng and eng != ref_eng:
                ref_sc = resultats["moteurs"][ref_eng]["scenarios"].get(cid, {})
                if ref_sc.get("atScopeActive") and not sc.get("atScopeActive"):
                    ecarts.append(f"{eng}: @scope CSS custom NON appliqué !")
                if ref_sc.get("imgBroken", 0) == 0 and sc.get("imgBroken", 0) > 0:
                    ecarts.append(f"{eng}: divergence image (OK sous {ref_eng}, cassée sous {eng})")
        v = "✗" if any("cassée" in x or "erreur" in x or "non peinte" in x or "@scope" in x for x in ecarts) else ("⚠️" if ecarts else "✅")
        resultats["corpus"][cid] = {
            "verdict": v,
            "resume": " ; ".join(ecarts) if ecarts else f"cohérent sur {', '.join(dispo)}",
            "ecarts": ecarts,
        }

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = Path(a.sortie) / f"navigateurs_{stamp}"
    base.with_suffix(".json").write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# V11 · Matrice Multi-navigateurs ({', '.join(dispo)}) — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "| Scénario | Moteur | Version | Texte | `@scope` actif | Imgs (cassées) | Overflow | Erreurs JS |",
        "|---|---|---|---:|:---:|---:|---:|---:|",
    ]
    for cid, path, desc in scenarios:
        for eng in dispo:
            sc = resultats["moteurs"][eng]["scenarios"].get(cid, {})
            ver = resultats["moteurs"][eng].get("version", "?")
            md.append(
                f"| `{cid}` | {eng} | {ver} | {sc.get('artLen', 0)} | {'✅' if sc.get('atScopeActive') else '—'} | "
                f"{sc.get('imgTotal', 0)} ({sc.get('imgBroken', 0)}) | {sc.get('ov', 0)} px | {len(sc.get('js_errs', []))} |"
            )
    md += ["", "## Synthèse des divergences inter-navigateurs", ""]
    for cid, r in resultats["corpus"].items():
        md.append(f"- **{cid}** {r['verdict']} : {r['resume']}")
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\nRapport V11 :", base.with_suffix(".md"), flush=True)
    return 1 if any(r["verdict"] == "✗" for r in resultats["corpus"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
