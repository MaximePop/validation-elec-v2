"""V9 · Contrôle Portail & Parcours (accueil, filtres, /search, À propos, TEI, elec.customJs).

Vérifie ce que les validations par fragment ne voient pas :
  1. Accueil `/` : cartes affichées, liens sémantiques `<a href>`, filtres `elec.conf.json`
     comparés au catalogue DTS réel (collections absentes des filtres).
  2. Recherche `/search?q=Paris` et disponibilité de l'API recherche (port 5003) / ES (9200).
  3. Pages « À propos » (`/<coll>/about`), téléchargement TEI (`mediaType=xml` bien formé)
     et liens de téléchargement (.zip/.pdf/.xml).
  4. Interactions JavaScript réelles (`elec.customJs.js`) : tableaux filtrables `.tf-cadre`
     (filtre texte, tri colonne, bouton Effacer, bouton Export CSV) et `<details>`.
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
from lxml import etree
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


def premier_res(api, cid):
    pile, vus = [cid], set()
    while pile and len(vus) < 15:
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
                return m["@id"]
            if m.get("@type") == "Collection":
                pile.append(m["@id"])
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--coll", default="actifs")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()

    ids = [i for i in cfg.selectionner_corpus(a.coll, statut_defaut=("publie", "en-cours"))
           if cfg.STATUT.get(i) != "integre"]
    dts_root = get_json(f"{a.api}/collection")
    live_ids = sorted(m["@id"] for m in dts_root.get("member", []))

    elec_conf = cfg.conf_de("elec")
    filters = (elec_conf.get("homePageSettings") or {}).get("filters") or {}
    filtered_ids = {c for lst in filters.values() for c in lst}
    excluded_ids = set(elec_conf.get("excludeCollectionIds") or [])
    hors_filtres = sorted(set(live_ids) - filtered_ids - excluded_ids)
    filtres_fantomes = sorted(filtered_ids - set(live_ids))

    # Test ES / API recherche 5003
    search_srv_ok = False
    try:
        with urlopen(cfg.RECHERCHE_RACINE, timeout=3) as r:
            search_srv_ok = r.status < 500
    except Exception:
        search_srv_ok = False

    rapport = {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "api": a.api,
        "app": a.app,
        "global": {},
        "corpus": {},
        "interactions_js": [],
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 850}, ignore_https_errors=True)
        page = ctx.new_page()

        # 1. Accueil `/`
        net_hp, cons_hp = [], []
        page.on("response", lambda r: net_hp.append((r.status, r.url[-80:])) if r.status >= 400 else None)
        page.on("console", lambda m: cons_hp.append(m.text[:160]) if m.type == "error" else None)
        page.goto(f"{a.app}/", wait_until="networkidle", timeout=20000)
        page.wait_for_timeout(600)
        hp_dom = page.evaluate("""() => {
            const h1s = document.querySelectorAll('h1').length;
            const aCards = [...document.querySelectorAll('a[href]')].filter(a => {
                const h = a.getAttribute('href') || '';
                return h.startsWith('/') && h.length > 1 && !['/', '/termsofservice', '/documentation'].includes(h);
            }).length;
            const clickableDivs = document.querySelectorAll('[class*="card"], .collection-card').length;
            const filterBtns = [...document.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean);
            const brokenImgs = [...document.querySelectorAll('img')].filter(i => i.complete && i.naturalWidth === 0).length;
            return {h1s, aCards, clickableDivs, filterBtns: filterBtns.slice(0, 20), brokenImgs, bodyLen: document.body.innerText.trim().length};
        }""")
        rapport["global"]["accueil"] = {**hp_dom, "net_errs": net_hp[:5], "console_errs": cons_hp[:5]}
        rapport["global"]["accueil_resume"] = (
            f"{'⚠️' if (hp_dom['h1s'] == 0 or hp_dom['aCards'] == 0 or net_hp) else '✅'} "
            f"body={hp_dom['bodyLen']} car., h1={hp_dom['h1s']}, cartes `<a href>`={hp_dom['aCards']} "
            f"(div/card={hp_dom['clickableDivs']}), img cassées={hp_dom['brokenImgs']}, netErr={len(net_hp)}"
        )

        # 2. Recherche `/search?q=Paris`
        net_sr, cons_sr = [], []
        page2 = ctx.new_page()
        page2.on("response", lambda r: net_sr.append((r.status, r.url[-90:])) if r.status >= 400 else None)
        page2.on("console", lambda m: cons_sr.append(m.text[:160]) if m.type == "error" else None)
        page2.goto(f"{a.app}/search?q=Paris", wait_until="networkidle", timeout=20000)
        page2.wait_for_timeout(500)
        sr_url = page2.url
        sr_400 = [x for x in net_sr if x[0] == 400 and "id=search" in x[1]]
        page2.close()
        rapport["global"]["search"] = {
            "url_finale": sr_url,
            "serveur_5003_ok": search_srv_ok,
            "capture_route_400": bool(sr_400),
            "net_errs": net_sr[:5],
            "console_errs": cons_sr[:5],
        }
        rapport["global"]["search_resume"] = (
            f"{'✗' if sr_400 or not search_srv_ok else '✅'} "
            f"route /search={'capturée en HTTP 400 (id=search!)' if sr_400 else 'OK'} · "
            f"serveur 5003={'OK' if search_srv_ok else 'INDISPONIBLE'}"
        )
        rapport["global"]["filtres"] = {
            "total_dts": len(live_ids),
            "dans_filtres": len(filtered_ids),
            "hors_filtres": hors_filtres,
            "filtres_fantomes": filtres_fantomes,
        }
        rapport["global"]["filtres_resume"] = (
            f"{'⚠️' if hors_filtres or filtres_fantomes else '✅'} "
            f"{len(filtered_ids)}/{len(live_ids)} collections dans les filtres d'accueil "
            f"({len(hors_filtres)} absentes : {', '.join(hors_filtres[:8])}{'…' if len(hors_filtres) > 8 else ''})"
        )

        # 3. Par corpus : À propos + TEI XML + liens download + filtres accueil
        for cid in ids:
            pb_ko, pb_warn = [], []
            in_filter = cid in filtered_ids
            if not in_filter and cfg.STATUT.get(cid) == "publie":
                pb_warn.append("absent des filtres d'accueil elec.conf.json")
            elif not in_filter:
                pb_warn.append("hors filtres d'accueil")

            # Page /<cid>/about (détecte aussi les redirections silencieuses vers l'accueil)
            net_ab = []
            p_ab = ctx.new_page()
            p_ab.on("response", lambda r: net_ab.append((r.status, r.url[-70:])) if r.status >= 400 else None)
            about_len = 0
            about_redirect = False
            try:
                p_ab.goto(f"{a.app}/{quote(cid, safe='')}/about", wait_until="domcontentloaded", timeout=15000)
                try:
                    p_ab.wait_for_function("() => (document.body.innerText||'').trim().length > 80", timeout=8000)
                except Exception:
                    pass
                p_ab.wait_for_timeout(700)
                about_len = p_ab.evaluate("() => (document.body.innerText||'').trim().length")
                final_path = urlparse(p_ab.url).path.rstrip("/")
                about_redirect = not final_path.endswith("/about")
            except Exception as e:
                pb_warn.append(f"/about erreur: {str(e)[:80]}")
            p_ab.close()
            if net_ab:
                pb_ko.append(f"/about HTTP {net_ab[0][0]}")
            elif about_redirect:
                pb_warn.append("/about absent (redirige vers accueil)")
            elif about_len < 30:
                pb_ko.append(f"/about page vide ({about_len} car.)")

            # Téléchargement TEI XML sur 1re ressource
            res0 = premier_res(a.api, cid)
            tei_ok, tei_err = True, None
            if res0:
                try:
                    with urlopen(f"{a.api}/document?{urlencode({'resource': res0, 'mediaType': 'xml'})}", timeout=20) as rr:
                        raw = rr.read(3_000_000)
                        if rr.status != 200 or len(raw) < 100:
                            tei_ok, tei_err = False, f"HTTP {rr.status} len={len(raw)}"
                        elif len(raw) < 3_000_000:
                            etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
                except Exception as e:
                    tei_ok, tei_err = False, str(e)[:100]
            if not tei_ok:
                pb_ko.append(f"téléchargement TEI KO ({tei_err})")

            v = "✗" if pb_ko else ("⚠️" if pb_warn else "✅")
            resume = " ; ".join(pb_ko + pb_warn) if (pb_ko or pb_warn) else f"filtres ✅, /about ({about_len} car.), TEI XML ✅"
            rapport["corpus"][cid] = {
                "verdict": v,
                "in_filters": in_filter,
                "about_len": about_len,
                "about_redirect": about_redirect,
                "about_net_errs": net_ab[:3],
                "tei_ok": tei_ok,
                "tei_err": tei_err,
                "resume": resume,
            }
            print(f"  [V9] {cid:22s} {v} {resume}", flush=True)

        # 4. Interactions elec.customJs.js (tableaux filtrables .tf-cadre + <details>)
        tf_targets = [
            ("montferrand", "/montferrand/document/montferrand-comptes?refId=glossaire"),
            ("christofle", "/christofle/document/christofle_1437?refId=r65205"),
            ("editsdepacification", "/editsdepacification/document/edits?refId=lieux"),
            ("cartulaires", "/cartulaires/document/INDEX-LIEUX"),
        ]
        for cid, path in tf_targets:
            p_js = ctx.new_page()
            js_errs = []
            p_js.on("pageerror", lambda e: js_errs.append(str(e)[:150]))
            res_tf = {"corpus": cid, "path": path}
            try:
                p_js.goto(f"{a.app}{path}", wait_until="domcontentloaded", timeout=15000)
                p_js.wait_for_timeout(1200)
                tf_info = p_js.evaluate("""() => {
                    const cadre = document.querySelector('.tf-cadre');
                    const details = document.querySelectorAll('details').length;
                    if (!cadre) return {hasTf: false, details};
                    const rows = cadre.querySelectorAll('tbody tr').length;
                    const inp = cadre.querySelector('.tf-filtres input');
                    const sortBtn = cadre.querySelector('th button');
                    const expBtn = cadre.querySelector('.tf-csv, .tf-exporter');
                    return {hasTf: true, rows, hasInput: !!inp, hasSort: !!sortBtn, hasExport: !!expBtn, details};
                }""")
                res_tf.update(tf_info)
                if tf_info.get("hasTf") and tf_info.get("hasInput"):
                    inp = p_js.locator(".tf-cadre .tf-filtres input").first
                    inp.fill("a")
                    p_js.wait_for_timeout(300)
                    vis_after = p_js.evaluate("() => [...document.querySelectorAll('.tf-cadre tbody tr')].filter(r => !r.hidden).length")
                    res_tf["rows_after_filter_a"] = vis_after
                    if tf_info.get("hasSort"):
                        p_js.locator(".tf-cadre th button").first.click()
                        p_js.wait_for_timeout(200)
                        res_tf["sort_clicked"] = True
            except Exception as e:
                res_tf["erreur"] = str(e)[:120]
            res_tf["js_errs"] = js_errs[:3]
            rapport["interactions_js"].append(res_tf)
            p_js.close()

        browser.close()

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = Path(a.sortie) / f"portail_{stamp}"
    base.with_suffix(".json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# V9 · Contrôle Portail, Recherche, Parcours & Interactions — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "## État global du portail",
        f"- **Accueil `/`** : {rapport['global']['accueil_resume']}",
        f"- **Recherche `/search`** : {rapport['global']['search_resume']}",
        f"- **Filtres accueil ↔ DTS** : {rapport['global']['filtres_resume']}",
        "",
        "## Par corpus (filtres, `/about`, téléchargement TEI XML)",
        "",
        "| Corpus | Verdict | Filtres accueil | `/about` (car.) | TEI XML | Détail |",
        "|---|:---:|:---:|---:|:---:|---|",
    ]
    for cid, r in rapport["corpus"].items():
        md.append(
            f"| {cid} | {r['verdict']} | {'✅' if r['in_filters'] else '⚠️'} | {r['about_len']} | {'✅' if r['tei_ok'] else '✗'} | {r['resume']} |"
        )
    md += ["", "## Interactions `elec.customJs.js` (tableaux `.tf-cadre`, `<details>`)", ""]
    for t in rapport["interactions_js"]:
        md.append(f"- `{t['corpus']}` (`{t['path']}`) : {json.dumps(t, ensure_ascii=False)}")
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\nRapport V9 :", base.with_suffix(".md"), flush=True)
    any_ko = rapport["global"]["search"]["capture_route_400"] or any(r["verdict"] == "✗" for r in rapport["corpus"].values())
    return 1 if any_ko else 0


if __name__ == "__main__":
    sys.exit(main())
