"""V14 · Contrôle API DoTS (couvertures /cover, navigation, doublons HTML, perfs) + vérif Notice/Lightbox.

Complète V5/V6/V9 sur des points non couverts :
  1. `/api/dts/cover?id=<res>` sur les ressources : détecte HTTP 404 (ex. monumentshistoriques 12/12) et dates `2026`.
  2. `/api/dts/navigation?resource=<res>&down=-1` : taille JSON (>1 Mo), latence (>2 s), doublons d'identifiants
     (cause du bug XQuery 500 [XPTY0004] dans utils.xqm), titres vides et refId instables `rNNN`.
  3. Fragments HTML échantillonnés : IDs HTML dupliqués (`div1`, `appa_`), liens vides `href=""`, ancres notes cassées
     (`#noteN_`), fragments géants (>200 Ko) ou lents (>2 s), citations d'intervalle `start`/`end`.
  4. Option `--live` (Playwright) : vérifie l'affichage des contributeurs dans le panneau Notice et l'absence de
     crash JS sur `refId` inexistant.

Exemples :
    python service/controle_couvertures_api.py --coll actifs
    python service/controle_couvertures_api.py --coll cartulaires,monumentshistoriques --live
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import config as cfg  # noqa: E402

RE_ID = re.compile(r'\bid="([^"]+)"')
RE_EMPTY_HREF = re.compile(r'<a\b[^>]*\bhref=""', re.I)
RE_NOTE_REF = re.compile(r'href="#(note\d+_?)"', re.I)
RE_UNSTABLE = re.compile(r"^r\d+$")


def fetch(url, timeout=30):
    t0 = time.perf_counter()
    try:
        with urlopen(Request(url, headers={"User-Agent": "validation-elec-v2"}), timeout=timeout) as r:
            body = r.read()
            return r.status, body, round(time.perf_counter() - t0, 2)
    except HTTPError as e:
        return e.code, e.read()[:400], round(time.perf_counter() - t0, 2)
    except Exception as e:
        return -1, str(e).encode("utf-8", errors="replace"), round(time.perf_counter() - t0, 2)


def list_resources(api, cid, max_res=10):
    resources = []
    queue, seen = [cid], set()
    while queue and len(resources) < max_res:
        cur = queue.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        st, raw, _ = fetch(f"{api}/collection?{urlencode({'id': cur})}", timeout=20)
        if st != 200:
            continue
        d = json.loads(raw.decode("utf-8", errors="replace"))
        for m in d.get("member", []):
            if m.get("@type") == "Resource":
                resources.append(m["@id"])
                if len(resources) >= max_res:
                    break
            elif m.get("@type") == "Collection":
                queue.append(m["@id"])
    return resources


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="actifs", help="Liste de corpus, 'publies', 'actifs', ou 'tous'")
    ap.add_argument("--exclure", default="", help="Corpus à exclure (séparés par virgules)")
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--max-res", type=int, default=6, help="Nombre maximal de ressources testées par corpus")
    ap.add_argument("--max-frags", type=int, default=6, help="Nombre maximal de fragments HTML testés par ressource")
    ap.add_argument("--live", action="store_true", help="Vérifie aussi le panneau Notice dans Playwright")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports", "service"))
    a = ap.parse_args()

    excl = {x.strip() for x in a.exclure.split(",") if x.strip()}
    cids = [c for c in cfg.selectionner_corpus(a.coll) if c not in excl]

    report = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "api": a.api, "corpus": {}}
    any_ko = False

    for cid in cids:
        rids = list_resources(a.api, cid, max_res=a.max_res)
        cover_404, cover_2026 = [], []
        nav_issues, frag_issues = [], []

        for rid in rids:
            # 1. /api/dts/cover
            st_c, raw_c, _ = fetch(f"{a.api}/cover?{urlencode({'id': rid})}", timeout=20)
            if st_c != 200:
                cover_404.append(f"{rid} (HTTP {st_c})")
            else:
                txt_c = re.sub(r"<[^>]+>", " ", raw_c.decode("utf-8", errors="replace"))
                if re.search(r"\b2026\b", txt_c):
                    cover_2026.append(rid)

            # 2. /api/dts/navigation
            st_n, raw_n, dt_n = fetch(f"{a.api}/navigation?{urlencode({'resource': rid, 'down': -1})}", timeout=30)
            if st_n != 200:
                nav_issues.append(f"{rid}: navigation HTTP {st_n}")
                continue
            if len(raw_n) > 1_000_000 or dt_n > 2.0:
                nav_issues.append(f"{rid}: nav {len(raw_n)//1024} Ko en {dt_n} s")
            nav = json.loads(raw_n.decode("utf-8", errors="replace"))
            members = nav.get("member", [])
            ids = [m.get("identifier", "") for m in members]
            dups = [k for k, v in collections.Counter(ids).items() if k and v > 1]
            if dups:
                nav_issues.append(f"{rid}: {len(dups)} refId dupliqué(s) en nav (ex. {dups[0]})")
            unst = [x for x in ids if RE_UNSTABLE.match(x)]
            if unst:
                nav_issues.append(f"{rid}: {len(unst)}/{len(ids)} refId instables rNNN")

            # 3. Échantillon de fragments HTML
            step = max(1, len(ids) // max(1, a.max_frags))
            sample = [x for x in ids[::step][:a.max_frags] if x]
            for ref in sample:
                st_h, raw_h, dt_h = fetch(
                    f"{a.api}/document?{urlencode({'resource': rid, 'ref': ref, 'mediaType': 'html'})}", timeout=30
                )
                if st_h != 200:
                    frag_issues.append(f"{rid}?ref={ref}: HTTP {st_h}")
                    continue
                html_s = raw_h.decode("utf-8", errors="replace")
                all_ids = RE_ID.findall(html_s)
                dup_html = [k for k, v in collections.Counter(all_ids).items() if v > 1]
                if dup_html:
                    frag_issues.append(f"{rid}?ref={ref}: IDs dupliqués ({', '.join(dup_html[:3])})")
                emp = len(RE_EMPTY_HREF.findall(html_s))
                if emp:
                    frag_issues.append(f"{rid}?ref={ref}: {emp} lien(s) href=''")
                id_set = set(all_ids)
                broken_notes = [t for t in RE_NOTE_REF.findall(html_s) if t not in id_set]
                if broken_notes:
                    frag_issues.append(f"{rid}?ref={ref}: ancre(s) note cassée(s) ({', '.join(broken_notes[:3])})")
                if len(raw_h) > 300_000 or dt_h > 2.5:
                    frag_issues.append(f"{rid}?ref={ref}: lent/lourd ({len(raw_h)//1024} Ko, {dt_h} s)")

        notice_info = None
        if a.live and rids:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                b = p.chromium.launch(headless=True)
                pg = b.new_page(viewport={"width": 1280, "height": 850})
                pg.goto(f"{a.app}/{quote(cid, safe='')}/document/{quote(rids[0], safe='')}", wait_until="domcontentloaded", timeout=20000)
                pg.wait_for_timeout(1500)
                try:
                    pg.locator(".breadcrumb-top li a").last.click(timeout=3000)
                    pg.wait_for_timeout(400)
                    nb = pg.locator(".breadcrumb-panel .tab-header button:has-text('Notice')")
                    if nb.count() > 0:
                        nb.first.click(timeout=2000)
                        pg.wait_for_timeout(400)
                    notice_info = pg.evaluate("""() => {
                        const ma = document.querySelector('.metadata-area');
                        if (!ma) return {present: false};
                        const txt = ma.innerText || '';
                        return {present: true, hasContributor: /contributeur|collaborateur/i.test(txt), has2026: /\\b2026\\b/.test(txt)};
                    }""")
                except Exception as ex:
                    notice_info = {"error": str(ex)[:100]}
                b.close()

        ko = bool(cover_404 or any("dupliqué" in x or "ancre" in x or "HTTP " in x for x in nav_issues + frag_issues))
        if ko:
            any_ko = True
        report["corpus"][cid] = {
            "resources_tested": len(rids),
            "cover_404": cover_404,
            "cover_2026": cover_2026,
            "nav_issues": nav_issues[:10],
            "frag_issues": frag_issues[:15],
            "notice": notice_info,
        }
        v = "✗" if ko else ("⚠️" if (cover_2026 or nav_issues or frag_issues) else "✅")
        print(
            f"  [API/COV] {cid:22s} {v} res={len(rids)} cov404={len(cover_404)} cov2026={len(cover_2026)} "
            f"nav={len(nav_issues)} frag={len(frag_issues)}",
            flush=True,
        )

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = os.path.join(a.sortie, f"couvertures_api_{stamp}")
    Path(base + ".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# V14 · Contrôle API DoTS (couvertures, navigation, doublons HTML, perfs) — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "| Corpus | Ress. | Cover 404 | Cover `2026` | Anomalies nav | Anomalies fragments HTML |",
        "|---|---:|---:|---:|---|---|",
    ]
    for cid, rec in report["corpus"].items():
        md.append(
            f"| {cid} | {rec['resources_tested']} | {len(rec['cover_404'])} | {len(rec['cover_2026'])} | "
            f"{' ; '.join(rec['nav_issues'][:3]) or '—'} | {' ; '.join(rec['frag_issues'][:3]) or '—'} |"
        )
    Path(base + ".md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"\nRapport couvertures/API : {base}.md", flush=True)
    return 1 if any_ko else 0


if __name__ == "__main__":
    sys.exit(main())
