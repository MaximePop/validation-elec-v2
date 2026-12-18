"""Audit orthogonal approfondi des données affichées (7 méthodes inédites hors V1–V8).

Complète V1–V11 en cherchant des classes de bugs invisibles aux validations classiques :
  1. Diff XML → HTML par balise TEI (détecte les éléments silencieusement avalés par la XSL :
     <note>, <rdg>, <figDesc>, <opener>, <closer>, <signed>, <dateline>, <head>, <del>, <orig>…).
  2. Chasse aux anciens identifiants renommés (/edits/, /obituaires/, /formulaires/, /sanctoral_elec/),
     préfixes /elec/ codés en dur, contenu mixte http:// et fuites localhost/file://.
  3. Forensics texte rendu : mots soudés imputables à la XSL, fuites littérales (undefined, NaN,
     None, [object Object], {{), titres dupliqués consécutifs dans la page.
  4. Anomalies géométriques DOM : texte tronqué (overflow:hidden), chevauchement de blocs texte,
     tableaux qui débordent leur conteneur, polices web en échec, en-tête collant qui masque
     la cible d'une note/ancre au clic !
  5. Audit Impression (`media="print"`) : part du texte d'article perdue et volume d'interface imprimé.
  6. Cohérence métadonnées JSON-LD/DTS : noms d'auteurs collés (camelCase), dates 2026 suspectes,
     valeurs « None », titres en double dans le sommaire, URLs d'accès pointant vers d'anciens IDs.
  7. Profiling poids DOM & latence API : fragments géants (>5 000 nœuds DOM ou >100 Ko) et temps >2 s.
"""
import argparse
import collections
import datetime
import html as html_lib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen
from lxml import etree, html as lhtml
from playwright.sync_api import sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
import config as cfg  # noqa: E402

TEI_CHECK_TAGS = {
    "note", "app", "lem", "rdg", "figDesc", "head", "bibl", "opener", "closer",
    "signed", "dateline", "trailer", "argument", "epigraph", "del", "add",
    "orig", "reg", "corr", "sic", "caption", "label", "docAuthor", "docDate"
}
RE_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)
RE_OLD_IDS = re.compile(r"(?:/|^|=)(edits|obituaires|formulaires|sanctoral_elec)(?:/|\?|$|&|#)", re.I)
RE_ELEC_PREFIX = re.compile(r'(?:href|src)\s*=\s*"(/elec/[^"]+)"', re.I)
RE_MIXED_IMG = re.compile(r'<img[^>]+src\s*=\s*"(http://[^"]+)"', re.I)
RE_LEAK_TEXT = re.compile(r"\b(?:undefined|NaN|\[object Object\]|TODO|FIXME|Lorem ipsum)\b|\{\{[^}]+\}\}|file:///|C:\\Users\\", re.I)
RE_GLUED_NAME = re.compile(r"[a-zàâäéèêëîïôöùûüç][A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ][a-zàâäéèêëîïôöùûüç]{2,}")


def get_json(url, timeout=20):
    with urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def get_text(url, timeout=25):
    t0 = time.monotonic()
    with urlopen(url, timeout=timeout) as r:
        data = r.read().decode("utf-8", "replace")
    return data, round(time.monotonic() - t0, 2)


def norm_words(s):
    s = unicodedata.normalize("NFC", html_lib.unescape(s or "")).casefold()
    return RE_WORD.findall(s)


def diff_xml_html_elements(xml_str, html_str):
    """Détecte les balises TEI dont le texte disparaît dans le HTML transformé par XSL."""
    drops = collections.Counter()
    examples = {}
    try:
        xroot = etree.fromstring(xml_str.encode("utf-8"), etree.XMLParser(resolve_entities=False, no_network=True))
    except Exception:
        return {}, {}
    try:
        hroot = lhtml.fromstring(html_str)
        for el in hroot.xpath("//script|//style|//aside[@id='aside']"):
            el.drop_tree()
        html_txt = " ".join(" ".join(hroot.itertext()).split())
    except Exception:
        return {}, {}

    html_words = set(norm_words(html_txt))
    html_norm = unicodedata.normalize("NFC", html_txt).casefold()

    # Aussi détecter les mots soudés créés par la XSL : mots de >=9 car. présents dans HTML
    # mais absents du XML découpé avec espaces entre balises, et décomposables en 2 mots adjacents du XML
    xml_space_words = norm_words(" ".join(xroot.itertext()))
    xml_word_set = set(xml_space_words)
    glued_samples = []
    # Paires adjacentes dans XML
    adj_pairs = set()
    for i in range(len(xml_space_words) - 1):
        adj_pairs.add(xml_space_words[i] + xml_space_words[i + 1])
    for w in norm_words(html_txt):
        if len(w) >= 8 and w not in xml_word_set and w in adj_pairs:
            if w not in glued_samples:
                glued_samples.append(w)
            if len(glued_samples) >= 8:
                break

    for el in xroot.iter():
        if not isinstance(el.tag, str):
            continue
        lname = etree.QName(el).localname
        if lname not in TEI_CHECK_TAGS:
            continue
        # Ignorer ce qui est dans teiHeader
        if any(isinstance(a.tag, str) and etree.QName(a).localname == "teiHeader" for a in el.iterancestors()):
            continue
        txt = " ".join(" ".join(el.itertext()).split()).strip()
        ws = norm_words(txt)
        if len(ws) < 3:
            continue
        # Si moins de 30 % des mots de cet élément se retrouvent dans le HTML rendu -> avalé !
        found = sum(1 for w in ws if w in html_words)
        if found / len(ws) < 0.3:
            drops[lname] += 1
            examples.setdefault(lname, txt[:110])

    return dict(drops), {"examples": examples, "glued_xsl": glued_samples}


def audit_metadata_collection(api, cid):
    anoms = []
    try:
        d = get_json(f"{api}/collection?{urlencode({'id': cid})}")
    except Exception as e:
        return [f"collection inaccessible: {e}"]

    def inspect_meta_obj(obj, scope):
        dc = obj.get("dublinCore") or {}
        ext = obj.get("extensions") or {}
        # N'inspecter que les vraies métadonnées (hors @id / navigation / document dynamiques de DoTS)
        raw_meta = json.dumps({"dc": dc, "ext": ext}, ensure_ascii=False)
        if RE_OLD_IDS.search(raw_meta):
            m = RE_OLD_IDS.search(raw_meta)
            anoms.append(f"{scope}: ancien ID '{m.group(1)}' dans métadonnées/URL")
        if "localhost" in raw_meta or "127.0.0.1" in raw_meta:
            anoms.append(f"{scope}: URL localhost figée dans métadonnées")
        if "dev.chartes.psl.eu" in raw_meta:
            anoms.append(f"{scope}: URL dev.chartes.psl.eu dans métadonnées")
        if "elec.enc.sorbonne.fr" in raw_meta:
            anoms.append(f"{scope}: ancien domaine elec.enc.sorbonne.fr dans métadonnées")
        for src_name, blob in (("dc", dc), ("ext", ext)):
            for k, v in blob.items():
                vals = v if isinstance(v, list) else [v]
                for item in vals:
                    s = json.dumps(item, ensure_ascii=False) if isinstance(item, dict) else str(item or "")
                    if s.strip() in ("None", "null", "undefined"):
                        anoms.append(f"{scope}.{src_name}.{k}: valeur '{s.strip()}'")
                    if k in ("creator", "schema:editor", "schema:author", "schema:contributor", "contributor"):
                        # Chercher noms collés hors URLs
                        txt_only = re.sub(r"https?://\S+", "", s)
                        mg = RE_GLUED_NAME.search(txt_only)
                        if mg and not any(ok in mg.group(0) for ok in ("Mac", "Mc", "DeLa", "LeBon", "d'", "l'")):
                            # Écarter les noms de champs JSON comme schema:Person / @type
                            if not any(tok in s for tok in (mg.group(0) + '"', "dct:", "schema:", "Person", "Organization")):
                                anoms.append(f"{scope}.{k}: nom possiblement collé '{mg.group(0)}'")
                    if k in ("issued", "created", "date", "dct:issued", "dct:created") and "2026" in s:
                        anoms.append(f"{scope}.{k}: date 2026 suspecte ({s[:40]})")

    inspect_meta_obj(d, "collection")
    # Inspecter les 2 premières ressources
    res_list = [m for m in d.get("member", []) if m.get("@type") == "Resource"][:2]
    for r in res_list:
        inspect_meta_obj(r, f"res:{r.get('@id')}")
    return list(dict.fromkeys(anoms))[:12]


DOM_FORENSICS_JS = r"""() => {
    const arts = [...document.querySelectorAll('#article')];
    const art = arts.sort((a, b) => (b.innerText || '').length - (a.innerText || '').length)[0]
        || document.querySelector('main') || document.body;
    if (!art) return {noArt: true};
    const dupArticleId = arts.length > 1;

    // 1. Titres/blocs visibles dupliqués consécutivement DANS #article (hors fil d'Ariane et sommaire caché)
    const visibleBlocks = [...art.querySelectorAll('h1, h2, h3, h4, h5, h6, .head, p')]
        .filter(el => {
            const cs = getComputedStyle(el);
            const r = el.getBoundingClientRect();
            return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 10 && r.height > 4;
        })
        .map(el => (el.innerText || '').replace(/\s+/g, ' ').trim())
        .filter(s => s.length >= 8 && s.length <= 120);
    const dupConsec = [];
    for (let i = 1; i < visibleBlocks.length; i++) {
        if (visibleBlocks[i] === visibleBlocks[i-1] && !dupConsec.includes(visibleBlocks[i])) dupConsec.push(visibleBlocks[i]);
    }

    // 2. Texte tronqué (overflow: hidden / clip avec débordement réel)
    const clipped = [];
    for (const el of art.querySelectorAll('p, div, h1, h2, h3, h4, td, th, li, span, a')) {
        const cs = getComputedStyle(el);
        if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && el.clientWidth > 20 && el.scrollWidth > el.clientWidth + 6) {
            const t = (el.innerText || '').trim().slice(0, 50);
            if (t && clipped.length < 5) clipped.push({tag: el.tagName.toLowerCase(), cls: (el.className||'').toString().slice(0,30), overPx: Math.round(el.scrollWidth - el.clientWidth), text: t});
        }
    }

    // 3. Tableaux qui débordent leur conteneur
    const wideTables = [];
    for (const tbl of art.querySelectorAll('table')) {
        const p = tbl.parentElement;
        if (p && tbl.scrollWidth > p.clientWidth + 10 && getComputedStyle(p).overflowX !== 'auto' && getComputedStyle(p).overflowX !== 'scroll') {
            wideTables.push({overPx: Math.round(tbl.scrollWidth - p.clientWidth), cols: tbl.rows[0] ? tbl.rows[0].cells.length : 0});
        }
    }

    // 4. Chevauchement de blocs texte frères (p, h1-h6, blockquote, figure)
    const blocks = [...art.querySelectorAll('p, h1, h2, h3, h4, blockquote, figure')].filter(el => {
        const cs = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 20 && r.height > 8 && (el.innerText||'').trim().length > 5;
    }).slice(0, 120);
    const overlaps = [];
    for (let i = 0; i < blocks.length - 1; i++) {
        const a = blocks[i], b = blocks[i + 1];
        if (a.contains(b) || b.contains(a)) continue;
        const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
        const ox = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
        const oy = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
        if (ox > 15 && oy > 8) {
            overlaps.push({a: a.tagName + ':' + (a.innerText||'').trim().slice(0,25), b: b.tagName + ':' + (b.innerText||'').trim().slice(0,25), oy: Math.round(oy)});
            if (overlaps.length >= 4) break;
        }
    }

    // 5. Polices web en échec
    const failedFonts = [];
    if (document.fonts) {
        for (const f of document.fonts) {
            if (f.status === 'error') failedFonts.push(f.family);
        }
    }

    // 6. Poids DOM
    const domNodes = document.querySelectorAll('*').length;
    const artText = (art.innerText || '').trim();
    const uiTextLen = Math.max(0, (document.body.innerText || '').trim().length - artText.length);

    // 7. Liens d'ancre / notes disponibles pour test de clic (sticky header occlusion)
    const noteLinks = [...art.querySelectorAll('a[href^="#"]')].filter(a => {
        const h = a.getAttribute('href') || '';
        return h.length > 1 && document.getElementById(h.slice(1));
    }).map(a => a.getAttribute('href')).slice(0, 3);

    return {
        dupArticleId,
        dupConsec: dupConsec.slice(0, 5),
        clipped, wideTables: wideTables.slice(0, 3), overlaps,
        failedFonts: [...new Set(failedFonts)],
        domNodes, artLen: artText.length, uiTextLen,
        noteLinks,
    };
}"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--coll", default="tous")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    a = ap.parse_args()

    ids = [i for i in cfg.selectionner_corpus(a.coll) if cfg.STATUT.get(i) != "integre"]
    servis = {m["@id"] for m in get_json(f"{a.api}/collection").get("member", [])}

    findings = {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "corpus": {},
        "summary": collections.Counter(),
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 850}, ignore_https_errors=True)
        page = ctx.new_page()

        for cid in ids:
            if cid not in servis:
                continue
            print(f"=== FORENSICS {cid} ===", flush=True)
            conf = cfg.conf_de(cid)
            meta_anoms = audit_metadata_collection(a.api, cid)

            # Trouver 1re ressource + 2 unités (corps + éventuel index/note)
            pile, vus, res0 = [cid], set(), None
            while pile and len(vus) < 12 and not res0:
                c = pile.pop(0)
                if c in vus:
                    continue
                vus.add(c)
                try:
                    d = get_json(f"{a.api}/collection?{urlencode({'id': c})}")
                except Exception:
                    continue
                for m in d.get("member", []):
                    if m.get("@type") == "Resource":
                        res0 = m["@id"]
                        break
                    if m.get("@type") == "Collection":
                        pile.append(m["@id"])

            c_rec = {"statut": cfg.STATUT.get(cid, ""), "meta_anoms": meta_anoms, "units": []}
            if not res0:
                findings["corpus"][cid] = c_rec
                continue

            # Sélectionner 2 unités éditables (1 corps, 1 autre/fin)
            toc = (conf or {}).get("tableOfContentsSettings") or {}
            edit_ct = set(toc.get("editByCiteType") or [])
            mems = []
            try:
                nav1 = get_json(f"{a.api}/navigation?{urlencode({'resource': res0, 'down': 1})}")
                mems = list(nav1.get("member") or [])
                for m1 in mems[:2]:
                    if not edit_ct or m1.get("citeType") not in edit_ct:
                        try:
                            nav2 = get_json(f"{a.api}/navigation?{urlencode({'resource': res0, 'ref': m1['identifier'], 'down': 1})}")
                            mems.extend((nav2.get("member") or [])[:15])
                        except Exception:
                            pass
            except Exception:
                pass

            # Vérifier titres en double dans la navigation
            nav_titles = collections.Counter()
            for nm in mems:
                t = (nm.get("dublinCore") or {}).get("title") or (nm.get("extensions") or {}).get("schema:name") or ""
                if isinstance(t, list):
                    t = " ".join(str(x) for x in t)
                t = str(t).strip()
                if t:
                    nav_titles[t] += 1
            dup_toc_titles = [(t, n) for t, n in nav_titles.items() if n >= 3]
            c_rec["dup_toc_titles"] = dup_toc_titles[:5]

            editable = [m for m in mems if not edit_ct or m.get("citeType") in edit_ct] or mems
            picks = []
            if editable:
                picks.append(editable[min(len(editable) // 2, len(editable) - 1)]["identifier"])
                if len(editable) > 1:
                    last_id = editable[-1]["identifier"]
                    if last_id != picks[0]:
                        picks.append(last_id)
            else:
                picks.append(None)

            for uid in picks[:2]:
                u_rec = {"res": res0, "ref": uid}
                q = {"resource": res0, "mediaType": "xml"}
                if uid:
                    q["ref"] = uid
                try:
                    xml_s, t_xml = get_text(f"{a.api}/document?{urlencode(q)}")
                    q["mediaType"] = "html"
                    html_s, t_html = get_text(f"{a.api}/document?{urlencode(q)}")
                    u_rec["api_html_sec"] = t_html
                    u_rec["api_html_kb"] = round(len(html_s.encode("utf-8")) / 1024, 1)

                    # 1) Diff XML -> HTML par élément TEI + mots soudés XSL
                    drops, extra_diff = diff_xml_html_elements(xml_s, html_s)
                    u_rec["xsl_dropped_tags"] = drops
                    u_rec["xsl_dropped_examples"] = extra_diff.get("examples", {})
                    u_rec["glued_words_xsl"] = extra_diff.get("glued_xsl", [])

                    # 2) Anciens IDs, /elec/, mixed content, fuites texte
                    u_rec["old_id_links"] = sorted(set(RE_OLD_IDS.findall(html_s)))
                    u_rec["elec_prefix_links"] = sorted(set(RE_ELEC_PREFIX.findall(html_s)))[:5]
                    u_rec["mixed_http_imgs"] = sorted(set(RE_MIXED_IMG.findall(html_s)))[:5]
                    plain_h = " ".join(lhtml.fromstring(html_s).itertext()) if html_s.strip() else ""
                    u_rec["text_leaks"] = sorted(set(RE_LEAK_TEXT.findall(plain_h)))[:5]
                except Exception as e:
                    u_rec["api_err"] = str(e)[:120]

                # 3) Sondes DOM + Sticky header occlusion + Print CSS dans Playwright
                url = f"{a.app}/{quote(cid, safe='')}/document/{quote(res0, safe='')}" + (
                    "?" + urlencode({"refId": uid}) if uid else ""
                )
                u_rec["url"] = url
                try:
                    page.emulate_media(media="screen")
                    page.goto(url, wait_until="domcontentloaded", timeout=18000)
                    try:
                        page.wait_for_function("() => [...document.querySelectorAll('#article')].some(x => x.innerText.trim().length > 10)", timeout=10000)
                    except Exception:
                        pass
                    page.wait_for_timeout(600)
                    dom = page.evaluate(DOM_FORENSICS_JS)
                    u_rec["dom"] = dom

                    # Test d'occlusion par la barre collante au clic sur la 1re ancre/note
                    if dom.get("noteLinks"):
                        href_n = dom["noteLinks"][0]
                        try:
                            loc = page.locator(f'#article a[href="{href_n}"]').first
                            loc.scroll_into_view_if_needed(timeout=2000)
                            loc.click(timeout=2000)
                            page.wait_for_timeout(500)
                            occ = page.evaluate("""(targetId) => {
                                const el = document.getElementById(targetId);
                                const nav = document.querySelector('.layout-navbar, header, nav.navbar');
                                if (!el || !nav) return null;
                                const er = el.getBoundingClientRect();
                                const nr = nav.getBoundingClientRect();
                                return {targetTop: Math.round(er.top), navBottom: Math.round(nr.bottom), occluded: er.top < nr.bottom - 2 && er.top > -100};
                            }""", href_n[1:])
                            if occ:
                                u_rec["sticky_occlusion"] = occ
                        except Exception:
                            pass

                    # Test media="print"
                    page.emulate_media(media="print")
                    page.wait_for_timeout(200)
                    pr = page.evaluate("""() => {
                        const arts = [...document.querySelectorAll('#article')];
                        const art = arts.sort((a, b) => (b.innerText || '').length - (a.innerText || '').length)[0]
                            || document.querySelector('main');
                        const visLen = (el) => {
                            if (!el) return 0;
                            let n = 0;
                            const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
                            let node;
                            while ((node = w.nextNode())) {
                                const t = node.nodeValue.trim();
                                if (!t) continue;
                                const p = node.parentElement;
                                if (!p) continue;
                                const cs = getComputedStyle(p);
                                if (cs.display !== 'none' && cs.visibility !== 'hidden') n += t.length;
                            }
                            return n;
                        };
                        const artPrint = visLen(art);
                        const totalPrint = visLen(document.body);
                        const uiVisibleBlocks = [...document.querySelectorAll('.dots-ui, footer, .footer')]
                            .filter(el => {
                                const cs = getComputedStyle(el);
                                return cs.display !== 'none' && cs.visibility !== 'hidden' && (el.innerText || '').trim().length > 5;
                            }).length;
                        return {artPrint, uiPrint: Math.max(0, totalPrint - artPrint), uiVisibleBlocks};
                    }""")
                    page.emulate_media(media="screen")
                    screen_art = dom.get("artLen") or 0
                    loss_pct = round(100.0 * max(0, screen_art - pr["artPrint"]) / max(1, screen_art), 1) if screen_art > 40 else 0.0
                    u_rec["print"] = {**pr, "screenArt": screen_art, "lossPct": loss_pct}
                except Exception as e:
                    u_rec["dom_err"] = str(e).splitlines()[0][:140]

                c_rec["units"].append(u_rec)
                # Log concis
                flags = []
                if u_rec.get("xsl_dropped_tags"):
                    flags.append(f"XSL_DROP={u_rec['xsl_dropped_tags']}")
                if u_rec.get("glued_words_xsl"):
                    flags.append(f"GLUED={u_rec['glued_words_xsl'][:3]}")
                if u_rec.get("old_id_links"):
                    flags.append(f"OLD_IDS={u_rec['old_id_links']}")
                if u_rec.get("elec_prefix_links"):
                    flags.append(f"ELEC_PREFIX={len(u_rec['elec_prefix_links'])}")
                if u_rec.get("mixed_http_imgs"):
                    flags.append(f"HTTP_IMG={len(u_rec['mixed_http_imgs'])}")
                if u_rec.get("text_leaks"):
                    flags.append(f"LEAK={u_rec['text_leaks']}")
                d_info = u_rec.get("dom") or {}
                if d_info.get("dupConsec"):
                    flags.append(f"DUP_HDR={d_info['dupConsec'][:2]}")
                if d_info.get("clipped"):
                    flags.append(f"CLIPPED={len(d_info['clipped'])}")
                if d_info.get("wideTables"):
                    flags.append(f"WIDE_TBL={len(d_info['wideTables'])}")
                if d_info.get("overlaps"):
                    flags.append(f"OVERLAP={len(d_info['overlaps'])}")
                if (u_rec.get("sticky_occlusion") or {}).get("occluded"):
                    flags.append(f"STICKY_OCCLUDED(top={u_rec['sticky_occlusion']['targetTop']}<nav={u_rec['sticky_occlusion']['navBottom']})")
                pr_info = u_rec.get("print") or {}
                if pr_info.get("lossPct", 0) > 10 or pr_info.get("uiPrint", 0) > 400:
                    flags.append(f"PRINT(loss={pr_info.get('lossPct')}%,ui={pr_info.get('uiPrint')}c)")
                if d_info.get("domNodes", 0) > 5000 or u_rec.get("api_html_sec", 0) > 2.0:
                    flags.append(f"PERF(nodes={d_info.get('domNodes')},t={u_rec.get('api_html_sec')}s,{u_rec.get('api_html_kb')}KB)")
                print(f"  [{uid}] " + (" | ".join(flags) if flags else "RAS"), flush=True)

            if meta_anoms:
                print(f"  [META] {meta_anoms[:4]}", flush=True)
            if dup_toc_titles:
                print(f"  [DUP_TOC] {dup_toc_titles[:3]}", flush=True)
            findings["corpus"][cid] = c_rec

        browser.close()

    os.makedirs(a.sortie, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    base = Path(a.sortie) / f"forensics_{stamp}"
    base.with_suffix(".json").write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")

    # Rapport Markdown synthétique
    md = [
        f"# Audit orthogonal des données affichées (Forensics) — {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "Méthodes inédites : diff XML→HTML par balise TEI, mots soudés XSL, anciens IDs, préfixes `/elec/`, "
        "texte tronqué/chevauchant, occlusion par barre collante, audit impression `media=print`, métadonnées JSON-LD, poids DOM.",
        "",
    ]
    for cid, c_rec in findings["corpus"].items():
        bloc = []
        if c_rec.get("meta_anoms"):
            bloc.append("- **Métadonnées JSON-LD** : " + " ; ".join(c_rec["meta_anoms"]))
        if c_rec.get("dup_toc_titles"):
            bloc.append("- **Titres répétés dans le sommaire** : " + ", ".join(f"« {t} » (×{n})" for t, n in c_rec["dup_toc_titles"]))
        for u in c_rec.get("units", []):
            ref = u.get("ref") or "(racine)"
            if u.get("xsl_dropped_tags"):
                bloc.append(f"- `{ref}` **Balises TEI avalées par la XSL** : {u['xsl_dropped_tags']} (ex. {u['xsl_dropped_examples']})")
            if u.get("glued_words_xsl"):
                bloc.append(f"- `{ref}` **Mots soudés par la XSL** : `{', '.join(u['glued_words_xsl'])}`")
            if u.get("old_id_links"):
                bloc.append(f"- `{ref}` **Anciens IDs renommés dans HTML** : {u['old_id_links']}")
            if u.get("elec_prefix_links"):
                bloc.append(f"- `{ref}` **Préfixes `/elec/` codés en dur** : {u['elec_prefix_links']}")
            if u.get("mixed_http_imgs"):
                bloc.append(f"- `{ref}` **Images HTTP (contenu mixte)** : {u['mixed_http_imgs']}")
            if u.get("text_leaks"):
                bloc.append(f"- `{ref}` **Fuites techniques dans le texte** : {u['text_leaks']}")
            d = u.get("dom") or {}
            if d.get("dupConsec"):
                bloc.append(f"- `{ref}` **Titres/lignes dupliqués consécutivement** : {d['dupConsec']}")
            if d.get("clipped"):
                bloc.append(f"- `{ref}` **Texte tronqué (`overflow:hidden`)** : {d['clipped'][:3]}")
            if d.get("wideTables"):
                bloc.append(f"- `{ref}` **Tableaux débordant leur conteneur** : {d['wideTables']}")
            if d.get("overlaps"):
                bloc.append(f"- `{ref}` **Chevauchement de blocs texte** : {d['overlaps']}")
            if (u.get("sticky_occlusion") or {}).get("occluded"):
                bloc.append(f"- `{ref}` **Barre collante masque la cible d'ancre au clic** : {u['sticky_occlusion']}")
            pr = u.get("print") or {}
            if pr.get("lossPct", 0) > 10 or pr.get("uiPrint", 0) > 400:
                bloc.append(f"- `{ref}` **Impression `media=print`** : perte article={pr.get('lossPct')} %, UI imprimée={pr.get('uiPrint')} car.")
            if d.get("domNodes", 0) > 5000 or u.get("api_html_sec", 0) > 2.0:
                bloc.append(f"- `{ref}` **Performance/Poids** : {d.get('domNodes')} nœuds DOM, {u.get('api_html_kb')} Ko HTML, {u.get('api_html_sec')} s API")
        if bloc:
            md += [f"## {cid} ({c_rec['statut']})", "", *bloc, ""]
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\nRapport Forensics :", base.with_suffix(".md"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
