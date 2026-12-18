"""V5 améliorée (passe rapide multi-citeType + cohérence config/DTS).

Corrige le biais d'échantillonnage de la v1 (qui n'ouvrait qu'un seul fragment `choix[0]`,
souvent une introduction de 49 caractères) :
  1. Vérifie systématiquement la cohérence config × DTS :
       - présence de <id>.conf.json ;
       - intersection editByCiteType ∩ citeTypes DTS réels ≠ ∅ ;
       - editByLevel valide (entier > 0, requis pour la recherche).
  2. Échantillonne AU MOINS 1 unité par citeType distinct (introduction, corps/acte/édit,
     index, unité illustrée si disponible), jusqu'à 5 unités variées par corpus.
  3. Teste dans Chromium avec images activées (détecte 200 text/html, cassées, console JS,
     pages blanches < 40 car., débordement desktop 1280 px ET mobile 390 px).
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse
from urllib.request import urlopen

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "service"))
import config as cfg  # noqa: E402

RAW_RID_RE = re.compile(r"^r\d+$")


def get_json(url, timeout=20):
    with urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def premieres_ressources(api, cid, max_res=3):
    pile, vus, res = [cid], set(), []
    while pile and len(vus) < 20 and len(res) < max_res:
        c = pile.pop(0)
        if c in vus:
            continue
        vus.add(c)
        data = get_json(f"{api}/collection?{urlencode({'id': c})}")
        for m in data.get("member", []):
            if m.get("@type") == "Resource":
                res.append(m["@id"])
                if len(res) >= max_res:
                    break
            elif m.get("@type") == "Collection":
                pile.append(m["@id"])
    return res


def selection_multi_citetype(api, cid, conf, max_unites=5):
    """Sélectionne des unités couvrant chaque citeType distinct + contrôle cohérence config."""
    res_list = premieres_ressources(api, cid, max_res=3)
    if not res_list:
        return [], {"erreur": "aucune ressource trouvée dans DTS"}

    toc = (conf or {}).get("tableOfContentsSettings") or {}
    edit_ct = [t for t in (toc.get("editByCiteType") or []) if t]
    edit_lvl = toc.get("editByLevel")
    has_conf = bool(conf)

    nav_cts = set()
    par_ct = {}
    tous_editable = []
    raw_rids = 0

    for rid in res_list:
        try:
            nav1 = get_json(f"{api}/navigation?{urlencode({'resource': rid, 'down': 1})}")
            mems = list(nav1.get("member", []))
        except Exception:
            continue
        # Descendre d'un niveau sur les premiers conteneurs pour découvrir les citeType feuilles
        for m1 in mems[:3]:
            if not edit_ct or m1.get("citeType") not in edit_ct:
                try:
                    nav2 = get_json(f"{api}/navigation?{urlencode({'resource': rid, 'ref': m1['identifier'], 'down': 1})}")
                    mems.extend(nav2.get("member", [])[:20])
                except Exception:
                    pass
        for nm in mems:
            nid = nm.get("identifier")
            if not nid:
                continue
            ct = nm.get("citeType") or f"level{nm.get('level', 1)}"
            nav_cts.add(ct)
            if RAW_RID_RE.match(nid):
                raw_rids += 1
            if not edit_ct or ct in edit_ct:
                par_ct.setdefault(ct, []).append((rid, nid, ct))
                tous_editable.append((rid, nid, ct))
        if len(par_ct) >= max_unites:
            break

    # Vérification cohérence config × DTS
    coherence = {
        "has_conf": has_conf,
        "editByCiteType": edit_ct,
        "editByLevel": edit_lvl,
        "nav_citeTypes": sorted(nav_cts),
        "raw_rids": raw_rids,
        "erreurs_config": [],
    }
    if not has_conf:
        coherence["erreurs_config"].append("fichier <id>.conf.json absent (repli default.conf.json)")
    if edit_ct and nav_cts and not (set(edit_ct) & nav_cts):
        coherence["erreurs_config"].append(
            f"désalignement editByCiteType={edit_ct} vs DTS={sorted(nav_cts)}"
        )
    if has_conf and (not isinstance(edit_lvl, (int, float)) or edit_lvl <= 0):
        coherence["erreurs_config"].append(f"editByLevel invalide ({edit_lvl!r}) : casse les liens de recherche")

    # Construire l'échantillon diversifié : 1 par citeType distinct (en prenant le milieu pour éviter les intros vides)
    choisis = []
    for ct, liste in par_ct.items():
        idx = len(liste) // 2 if len(liste) > 2 else 0
        choisis.append(liste[idx])
        if len(choisis) >= max_unites:
            break
    # Si aucun citeType ne correspondait à editByCiteType, prendre des unités brutes pour tester la page blanche
    if not choisis:
        try:
            nav1 = get_json(f"{api}/navigation?{urlencode({'resource': res_list[0], 'down': 1})}")
            for nm in (nav1.get("member") or [])[:3]:
                choisis.append((res_list[0], nm["identifier"], nm.get("citeType") or "?"))
        except Exception:
            choisis.append((res_list[0], None, "root"))

    return choisis[:max_unites], coherence


def tester_corpus_web(cid, ctx, api, app):
    conf = cfg.conf_de(cid)
    unites, coherence = selection_multi_citetype(api, cid, conf, max_unites=4)
    if not unites:
        return {"id": cid, "coherence": coherence, "erreur": coherence.get("erreur", "aucune unité"), "unites": []}

    page = ctx.new_page()
    resultats_u = []
    for rid, nid, ct in unites:
        url = f"{app}/{quote(cid, safe='')}/document/{quote(rid, safe='')}" + (
            "?" + urlencode({"refId": nid}) if nid else ""
        )
        js_errs, net_errs, fake200 = [], [], []

        def on_pageerr(e):
            js_errs.append(str(e)[:180])

        def on_resp(r):
            st = r.status
            ct_h = (r.headers.get("content-type") or "").lower()
            pl = urlparse(r.url).path.lower()
            if st >= 400:
                net_errs.append(f"HTTP {st} {r.url[-80:]}")
            elif st == 200 and "text/html" in ct_h and any(
                pl.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".pdf", ".zip")
            ):
                fake200.append(r.url[-80:])

        page.on("pageerror", on_pageerr)
        page.on("response", on_resp)
        rec = {"res": rid, "ref": nid, "citeType": ct, "url": url}
        try:
            page.set_viewport_size({"width": 1280, "height": 850})
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            try:
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#article')].some(x => x.innerText.trim().length > 0)",
                    timeout=10000,
                )
            except Exception:
                pass
            page.wait_for_timeout(600)
            m = page.evaluate("""() => {
                const arts = [...document.querySelectorAll('#article')];
                const best = arts.sort((a,b) => (b.innerText||'').length - (a.innerText||'').length)[0];
                const len = best ? best.innerText.trim().length : 0;
                const ovD = Math.max(0, Math.round(document.documentElement.scrollWidth - document.documentElement.clientWidth));
                const imgs = best ? [...best.querySelectorAll('img')] : [];
                let brokenImg = 0, cssHackImg = 0;
                for (const im of imgs) {
                    const cs = getComputedStyle(im);
                    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                    if (!im.complete || im.naturalWidth === 0) {
                        if ((cs.content || '').includes('url(') && im.getBoundingClientRect().width > 4) cssHackImg++;
                        else brokenImg++;
                    }
                }
                const redTags = best ? best.querySelectorAll('.tei-unknown, [style*="color: red"], [style*="color:red"]').length : 0;
                return {len, ovD, imgTotal: imgs.length, brokenImg, cssHackImg, redTags};
            }""")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(200)
            ov_m = page.evaluate(
                "() => Math.max(0, Math.round(document.documentElement.scrollWidth - document.documentElement.clientWidth))"
            )
            rec.update(
                ecran=m["len"],
                blanche=m["len"] < 40,
                debordement_desktop=m["ovD"],
                debordement_mobile=ov_m,
                img_total=m["imgTotal"],
                img_cassees=m["brokenImg"],
                img_css_hack=m["cssHackImg"],
                balises_rouges=m["redTags"],
            )
        except Exception as e:
            rec["erreur"] = str(e).splitlines()[0][:180]
            rec["blanche"] = True
        finally:
            rec["javascript"] = js_errs[:5]
            rec["net_errs"] = net_errs[:5]
            rec["fake200"] = fake200[:5]
            page.remove_listener("pageerror", on_pageerr)
            page.remove_listener("response", on_resp)
        resultats_u.append(rec)

    page.close()
    return {"id": cid, "coherence": coherence, "unites": resultats_u}


def verdict_v5(res):
    if res.get("erreur"):
        return "✗", res["erreur"]
    coh = res.get("coherence") or {}
    unites = res.get("unites") or []
    blanches = [u for u in unites if u.get("blanche") or u.get("erreur")]
    js_ko = [u for u in unites if u.get("javascript")]
    img_ko = sum(u.get("img_cassees", 0) for u in unites)
    fake200 = sum(len(u.get("fake200") or []) for u in unites)
    red_tags = sum(u.get("balises_rouges", 0) for u in unites)
    ov_d = max([u.get("debordement_desktop", 0) for u in unites] or [0])
    ov_m = max([u.get("debordement_mobile", 0) for u in unites] or [0])
    err_cfg = coh.get("erreurs_config") or []
    cfg_bloquant = [e for e in err_cfg if "désalignement" in e or "absent" in e]
    cfg_warn = [e for e in err_cfg if e not in cfg_bloquant]
    css_hack = sum(u.get("img_css_hack", 0) for u in unites)

    pb_ko, pb_warn = [], []
    if blanches:
        pb_ko.append(f"{len(blanches)}/{len(unites)} page(s) blanche(s) ({blanches[0]['ref']})")
    if cfg_bloquant:
        pb_ko.extend(cfg_bloquant)
    if js_ko:
        pb_ko.append(f"{len(js_ko)} erreur(s) JS")
    if img_ko:
        pb_ko.append(f"{img_ko} image(s) cassée(s)")
    if fake200:
        pb_ko.append(f"{fake200} asset(s) 200 text/html")
    if red_tags:
        pb_ko.append(f"{red_tags} balise(s) rouge(s)")
    if ov_d > 15:
        pb_warn.append(f"overflow desktop {ov_d}px")
    if ov_m > 15:
        pb_warn.append(f"overflow mobile {ov_m}px")
    if css_hack:
        pb_warn.append(f"{css_hack} img hack CSS content:url")
    if cfg_warn:
        pb_warn.extend(cfg_warn)

    cts = sorted({u["citeType"] for u in unites})
    resume = f"{len(unites)} unités ({', '.join(cts)})"
    if pb_ko:
        return "✗", resume + " — " + " ; ".join(pb_ko + pb_warn)
    if pb_warn:
        return "⚠️", resume + " — " + " ; ".join(pb_warn)
    return "✅", resume


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--coll", default="actifs")
    ap.add_argument("--passe", default=datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    ap.add_argument("--phase", choices=["sources", "tests", "web", "bilan", "tout"], default="web")
    a = ap.parse_args()

    out = ROOT / "rapports" / "rapide" / a.passe
    out.mkdir(parents=True, exist_ok=True)
    ids = [i for i in cfg.selectionner_corpus(a.coll, statut_defaut=("publie", "en-cours"))
           if cfg.STATUT.get(i) != "integre"]
    servis = {m["@id"] for m in get_json(f"{a.api}/collection").get("member", [])}

    from playwright.sync_api import sync_playwright
    resultats = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 850}, ignore_https_errors=True)
        try:
            for cid in ids:
                if cid not in servis:
                    res = {"id": cid, "erreur": "corpus absent du catalogue DTS", "unites": []}
                else:
                    res = tester_corpus_web(cid, ctx, a.api, a.app)
                v, detail = verdict_v5(res)
                res["verdict"] = v
                res["detail"] = detail
                resultats[cid] = res
                (out / f"{cid}.web.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"  [V5] {cid:22s} {v} {detail}", flush=True)
        finally:
            browser.close()

    # Écriture bilan V5
    lignes = [
        f"# V5 · Affichage multi-citeType & cohérence config · passe {a.passe}",
        "",
        f"API `{a.api}` · App `{a.app}` · {len(ids)} corpus testés.",
        "",
        "| Corpus | Statut | Verdict | Constat |",
        "|---|---|:---:|---|",
    ]
    for cid in ids:
        r = resultats[cid]
        lignes.append(f"| {cid} | {cfg.STATUT.get(cid, '')} | {r['verdict']} | {r['detail'].replace('|', '/')} |")
    (out / "BILAN.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    (out / "bilan.json").write_text(
        json.dumps({"passe": a.passe, "corpus": {k: {"web": v} for k, v in resultats.items()}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nBilan V5 : {out / 'BILAN.md'}", flush=True)
    return 1 if any(r["verdict"] == "✗" for r in resultats.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
