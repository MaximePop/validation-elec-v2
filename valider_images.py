"""V3 améliorée — Validation des images, fac-similés IIIF, assets téléchargeables et portabilité prod.

Améliorations v2 (17/12/2026) :
  1. Détecte explicitement les jonctions NTFS / liens symboliques dans dots-vue/public/ :
     une image présente uniquement via jonction locale est signalée en ⚠️ (risque 404 en prod).
  2. Détecte le « 404 déguisé en 200 text/html » sur les images ET sur les pièces jointes (.zip, .pdf).
  3. Distingue clairement :
       - image réelle chargée (naturalWidth > 0) ;
       - hack CSS `img { content: url(...); }` (naturalWidth == 0 mais peint sous Chromium) :
         signalé en ⚠️ non portable (cassé hors Chromium / « Enregistrer l'image » sauve du HTML) ;
       - image réellement cassée (naturalWidth == 0 sans content: url).
  4. Ouvre les unités ÉDITABLES (editByCiteType / editByLevel) quand un conteneur parent porte des <img>,
     évitant le faux-vide observé sur christofle?refId=introduction.
  5. Écrit un JSON structuré (images_<date>.json) en plus du Markdown pour consolidation automatique.
"""
import argparse
import collections
import datetime
import glob
import html as _html
import json
import os
import re
import stat
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from lxml import etree

ICI = os.path.dirname(os.path.abspath(__file__))
RAPPORTS = os.path.join(ICI, "rapports")
sys.path.insert(0, os.path.join(ICI, "service"))
import config as cfg  # noqa: E402
from config import sans_robot  # noqa: E402
from dts import echantillon  # noqa: E402

TEI_NS = "http://www.tei-c.org/ns/1.0"
EXT_IMAGE = re.compile(r"\.(jpe?g|png|gif|tiff?|webp|svg|jp2)$", re.I)
EXT_ASSET = re.compile(r"\.(jpe?g|png|gif|tiff?|webp|svg|jp2|pdf|zip|xml)$", re.I)
INTERFACE = re.compile(r"/@fs/|/src/assets/|/assets/images/logo|/favicon", re.I)
INDICE_IMAGE_TEI = re.compile(
    r"\bfacs\s*=|<(?:\w+:)?(?:graphic|media|facsimile|surface)\b"
    r"|\b(?:url|target|ref|corresp)\s*=\s*\"[^\"]*\.(?:jpe?g|png|gif|tiff?|webp|svg|jp2)(?:[?#][^\"]*)?\"", re.I)

MESURE_JS = r"""
async (attente) => {
  const art = document.querySelector('#main #article') || document.querySelector('#article')
           || document.querySelector('.document') || document.body;
  const imgs = () => [...art.querySelectorAll('img')];
  imgs().forEach(i => { i.loading = 'eager'; });
  const h = document.documentElement.scrollHeight;
  for (let y = 0; y < h; y += 900) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 80)); }
  window.scrollTo(0, 0);
  const fin = i => i.complete ? Promise.resolve()
    : new Promise(r => { i.addEventListener('load', r, {once: true}); i.addEventListener('error', r, {once: true}); });
  await Promise.race([Promise.all(imgs().map(fin)), new Promise(r => setTimeout(r, attente))]);
  const resImgs = imgs().map(i => {
    const cs = getComputedStyle(i);
    const rc = i.getBoundingClientRect();
    const cssUrl = !!(cs.content && cs.content.includes('url('));
    const realOk = i.complete && i.naturalWidth > 0;
    return {
      src: i.getAttribute('src') || i.currentSrc || i.src || '',
      ok: realOk,
      css_hack: !realOk && cssUrl && rc.width > 4 && rc.height > 4,
      visible: cs.display !== 'none' && cs.visibility !== 'hidden',
      rw: Math.round(rc.width),
      rh: Math.round(rc.height)
    };
  });
  const dlAssets = [...art.querySelectorAll('a[href]')].map(a => a.getAttribute('href') || '')
    .filter(h => /\.(zip|pdf)(\?|$)/i.test(h));
  return {
    images: resImgs,
    dl_assets: dlAssets,
    visionneuses: art.querySelectorAll('[data-manifest-url], .mirador-viewer, [id^="mirador"], .pb-component').length,
    texte: (art.innerText || '').trim().length
  };
}
"""


def est_jonction(chemin):
    """Vrai si chemin est un lien symbolique ou une jonction NTFS Windows."""
    try:
        if os.path.islink(chemin):
            return True
        st = os.lstat(chemin)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return False


def detecter_jonctions_public(public):
    jonctions = []
    if not public or not os.path.isdir(public):
        return jonctions
    for root, dirs, _ in os.walk(public):
        if "node_modules" in root:
            continue
        for d in list(dirs):
            full = os.path.join(root, d)
            if est_jonction(full):
                rel = os.path.relpath(full, public).replace("\\", "/")
                jonctions.append(rel)
    return sorted(jonctions)


def http_json(url, timeout=60):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_texte(url, timeout=60):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def cle(url):
    u = urllib.parse.unquote(url or "").strip()
    m = re.search(r"(ark:/\d+/[^/]+)/(f\d+)", u)
    if m:
        return (m.group(1) + "/" + m.group(2)).lower()
    m = re.match(r"^(.*?)/(full|max|square|pct:[^/]+|\d+,\d+,\d+,\d+)/[^/]+/[^/]+/[^/]+$", u)
    if m and "iiif" in u.lower():
        return m.group(1).split("/iiif/", 1)[-1].lower()
    base = u.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    base = re.sub(r"(_ptt|-small\d*|_thumb|_vignette)?\.[a-z0-9]+$", "", base, flags=re.I)
    return base.lower()


def nature(ref):
    if "nakala.fr" in ref:
        return "nakala"
    if ref.startswith(("http://", "https://", "//")):
        return "distante"
    return "locale"


def teis(depot):
    fs = sorted(glob.glob(os.path.join(depot, "data", "**", "*.xml"), recursive=True))
    return [f for f in fs if ".bak" not in os.path.basename(f) and ".avant" not in os.path.basename(f)]


def images_attendues(depot):
    refs, illisibles = collections.Counter(), []
    parseur = etree.XMLParser(recover=False, resolve_entities=False, huge_tree=True)
    for f in teis(depot):
        try:
            racine = etree.parse(f, parseur).getroot()
        except Exception as e:
            illisibles.append("%s : %s" % (os.path.basename(f), str(e)[:80]))
            continue
        for el in racine.iter():
            if not isinstance(el.tag, str):
                continue
            for v in (el.get("facs") or "").split():
                if not v.startswith("#"):
                    refs[v] += 1
            if etree.QName(el).localname in ("graphic", "media") and el.get("url"):
                refs[el.get("url")] += 1
    return refs, illisibles


def index_public(public):
    idx = collections.defaultdict(list)
    if not public or not os.path.isdir(public):
        return idx
    for d, _, fs in os.walk(public, followlinks=True):
        if "node_modules" in d:
            continue
        for f in fs:
            if EXT_IMAGE.search(f):
                idx[f.lower()].append(os.path.relpath(os.path.join(d, f), public).replace("\\", "/"))
    return idx


def ressources(api, coll, vues=None):
    vues = vues if vues is not None else set()
    if coll in vues:
        return []
    vues.add(coll)
    d = http_json("%s/collection?id=%s" % (api, urllib.parse.quote(coll)))
    out = []
    for m in d.get("member") or []:
        mid = m.get("@id") or m.get("identifier")
        t = (m.get("@type") or "").lower()
        if t == "resource":
            out.append(mid)
        elif t == "collection" and mid:
            out += ressources(api, mid, vues)
    return out


def unites_ouvrables_v3(api, res, conf):
    """Retourne les unités ouvrables par dots-vue (feuilles/éditables) pour éviter les conteneurs vides."""
    try:
        nav = http_json("%s/navigation?resource=%s&down=-1" % (api, urllib.parse.quote(res)))
        membres = nav.get("member") or []
    except Exception as e:
        return [], str(e)[:200]
    toc = (conf or {}).get("tableOfContentsSettings") or {}
    types = [t for t in (toc.get("editByCiteType") or []) if t]
    niveau = toc.get("editByLevel")
    niveau = int(niveau) if isinstance(niveau, (int, float)) and niveau > 0 else 1
    if types and any(m.get("citeType") in types for m in membres):
        u = [m["identifier"] for m in membres if m.get("identifier") and m.get("citeType") in types]
    else:
        u = [m["identifier"] for m in membres if m.get("identifier") and m.get("level") == niveau]
    if not u:
        u = [m["identifier"] for m in membres if m.get("identifier")]
    return u, None


def porte_image(api, res, ref):
    u = "%s/document?resource=%s&mediaType=xml" % (api, urllib.parse.quote(res))
    if ref:
        u += "&ref=" + urllib.parse.quote(ref)
    try:
        _, h = http_texte(u, timeout=60)
        return bool(INDICE_IMAGE_TEI.search(h)), None
    except Exception as e:
        return True, str(e)[:120]


class Ecran:
    def __init__(self, app, attente, captures):
        from playwright.sync_api import sync_playwright
        self.app, self.attente, self.captures = app, attente, captures
        self._pw = sync_playwright().start()
        self.nav = self._pw.chromium.launch(headless=True)
        self.page = self.nav.new_page(viewport={"width": 1400, "height": 1000})
        self.reseau = []
        self.page.on("response", self._reponse)
        self.page.on("requestfailed", self._echec)
        self.page.route(lambda u: sans_robot(u), lambda route: route.abort("blockedbyclient"))

    def _reponse(self, r):
        try:
            q = r.request
            u = r.url
            ct = (r.headers.get("content-type") or "").lower()
            path_l = urllib.parse.urlparse(u).path.lower()
            if q.resource_type == "image" or EXT_ASSET.search(path_l):
                if r.status >= 400:
                    self.reseau.append(("image", u, "HTTP %d" % r.status))
                elif "text/html" in ct:
                    self.reseau.append(("fake200", u, "200 text/html (404 déguisé SPA)"))
                elif q.resource_type == "image" and not INTERFACE.search(u):
                    self.reseau.append(("image_ok", u, ""))
            elif q.resource_type in ("fetch", "xhr") and re.search(r"manifest|info\.json", u, re.I):
                if r.status >= 400:
                    self.reseau.append(("manifeste", u, "HTTP %d" % r.status))
                else:
                    self.reseau.append(("manifeste_ok", u, ""))
        except Exception:
            pass

    def _echec(self, q):
        try:
            if q.resource_type == "image":
                self.reseau.append(("image", q.url, "échec réseau : %s" % (q.failure or "?")))
            elif re.search(r"manifest|info\.json", q.url, re.I):
                self.reseau.append(("manifeste", q.url, "échec réseau : %s" % (q.failure or "?")))
        except Exception:
            pass

    def mesurer(self, chemin, ref, capture):
        self.reseau = []
        p = self.page
        t0 = time.time()
        affichee = True
        try:
            p.goto(self.app + chemin, wait_until="domcontentloaded", timeout=25000)
            try:
                p.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            p.wait_for_timeout(800)
            m = p.evaluate(MESURE_JS, self.attente)
            if "/document/" not in p.evaluate("location.pathname"):
                affichee = False
            # Vérifier aussi les pièces jointes (.zip/.pdf) repérées dans l'article
            for dl in m.get("dl_assets") or []:
                abs_dl = urllib.parse.urljoin(p.url, dl)
                if abs_dl.startswith(self.app):
                    try:
                        req = urllib.request.Request(abs_dl, method="HEAD")
                        with urllib.request.urlopen(req, timeout=8) as rr:
                            ct = (rr.headers.get("Content-Type") or "").lower()
                            if "text/html" in ct:
                                self.reseau.append(("fake200", abs_dl, "pièce jointe servie en 200 text/html"))
                    except Exception as e:
                        self.reseau.append(("image", abs_dl, "pièce jointe KO : %s" % str(e)[:80]))
        except Exception as e:
            m = {"images": [], "visionneuses": 0, "texte": 0, "erreur": str(e)[:160]}
            affichee = False
        if capture and affichee and (m["images"] or m["visionneuses"]):
            try:
                p.screenshot(path=capture, type="jpeg", quality=45)
            except Exception:
                capture = None
        else:
            capture = None

        cassees = sorted({s["src"] for s in m["images"] if s["visible"] and not s["ok"] and not s["css_hack"] and not sans_robot(s["src"])})
        css_hacks = sorted({s["src"] for s in m["images"] if s["css_hack"]})
        fake200 = sorted({(u, why) for k, u, why in self.reseau if k == "fake200" and not sans_robot(u)})
        res_ko = sorted({(u, why) for k, u, why in self.reseau if k == "image" and not sans_robot(u)})
        man_ko = sorted({(u, why) for k, u, why in self.reseau if k == "manifeste" and not sans_robot(u)})
        vues = sorted({s["src"] for s in m["images"] if s["ok"] or s["css_hack"]} |
                      {u for k, u, _ in self.reseau if k == "image_ok"})
        return {
            "affichee": affichee, "erreur": m.get("erreur"),
            "img_article": len(m["images"]), "visionneuses": m["visionneuses"],
            "cassees": cassees, "css_content_url_hack": css_hacks,
            "fake200_html": [list(x) for x in fake200],
            "requetes_ko": [list(x) for x in res_ko],
            "manifestes_ko": [list(x) for x in man_ko],
            "vues": vues, "capture": os.path.basename(capture) if capture else None,
            "secondes": round(time.time() - t0, 1),
        }

    def fermer(self):
        try:
            self.nav.close()
        finally:
            self._pw.stop()


def valider_corpus(c, a, idx_public, jonctions_pub):
    cid = c["id"]
    route = cid
    depot = cfg.chemin_depot(cid, a.depots)
    conf = cfg.conf_de(cid)
    print("\n=== V3 %s" % cid, flush=True)
    R = {"id": cid, "statut": c.get("statut", ""), "depot": depot}

    # Jonctions locales touchant ce corpus
    jonc_coll = [j for j in jonctions_pub if cid in j or c["depot"] in j]
    R["jonctions_locales"] = jonc_coll

    if os.path.isdir(os.path.join(depot, "data")):
        refs, illisibles = images_attendues(depot)
    else:
        refs, illisibles = collections.Counter(), ["dépôt absent : %s" % depot]
    natures = collections.Counter(nature(r) for r in refs)
    locales_absentes = []
    if idx_public:
        for r in refs:
            if nature(r) == "locale":
                nom = urllib.parse.unquote(r.split("?")[0].rstrip("/").rsplit("/", 1)[-1]).lower()
                if nom not in idx_public:
                    locales_absentes.append(r)
    R.update(attendues=len(refs), occurrences=sum(refs.values()), natures=dict(natures),
             illisibles=illisibles, locales_absentes=sorted(locales_absentes),
             public_verifie=bool(idx_public))

    try:
        les_res = ressources(a.api, cid)
    except Exception as e:
        R["erreur_api"] = "collection %s : %s" % (cid, str(e)[:160])
        return R

    travail, nav_ko = [], []
    # Limiter le nombre de ressources sondées si --limit petit et >10 ressources
    res_pool = les_res if (not a.limit or len(les_res) <= 8) else echantillon(les_res, 6)
    for res in res_pool:
        u, err = unites_ouvrables_v3(a.api, res, conf)
        if err:
            nav_ko.append("%s : %s" % (res, err))
        if a.limit:
            u = echantillon(u, max(a.limit * 3, 12))
        travail += [(res, x) for x in (u or [None])]
    R.update(ressources=len(les_res), unites=len(travail), navigation_ko=nav_ko)

    if a.toutes_unites:
        retenues = travail
    else:
        with ThreadPoolExecutor(max_workers=4) as ex:
            verdicts = list(ex.map(lambda t: porte_image(a.api, *t), travail))
        retenues = [t for t, (oui, _) in zip(travail, verdicts) if oui]
    if a.limit and len(retenues) > a.limit:
        retenues = echantillon(retenues, a.limit)
    R["retenues"] = len(retenues)
    print("  TEI=%d | jonctions=%s | retenues=%d" % (len(refs), jonc_coll or "aucune", len(retenues)), flush=True)

    mesures = []
    if retenues:
        ecran = Ecran(a.app, a.attente, not a.sans_captures)
        try:
            for res, ref in retenues:
                chemin = "/%s/document/%s" % (route, urllib.parse.quote(res))
                if ref:
                    chemin += "?refId=" + urllib.parse.quote(ref)
                x = ecran.mesurer(chemin, ref, None)
                x.update(res=res, ref=ref, url=a.app + chemin)
                mesures.append(x)
        finally:
            ecran.fermer()

    vues = set()
    cassees, css_hacks, fake200, ko, man_ko, non_aff = set(), set(), set(), set(), set(), []
    for x in mesures:
        vues |= {cle(u) for u in x["vues"]}
        cassees |= set(x["cassees"])
        css_hacks |= set(x["css_content_url_hack"])
        fake200 |= {tuple(r) for r in x["fake200_html"]}
        ko |= {tuple(r) for r in x["requetes_ko"]}
        man_ko |= {tuple(r) for r in x["manifestes_ko"]}
        if not x["affichee"]:
            non_aff.append("%s?%s" % (x["res"], x["ref"] or ""))
    R.update(
        mesurees=len(mesures), vues=len(vues),
        cassees=sorted(cassees | {u for u, _ in ko}),
        css_content_url_hack=sorted(css_hacks),
        fake200_html=[list(x) for x in sorted(fake200)],
        requetes_ko=[list(x) for x in sorted(ko)],
        manifestes_ko=[list(x) for x in sorted(man_ko)],
        non_affichees=non_aff,
        visionneuses=sum(1 for x in mesures if x["visionneuses"]),
    )
    print("  ÉCRAN : vues=%d cassées=%d cssHack=%d fake200=%d manKO=%d" % (
        R["vues"], len(R["cassees"]), len(R["css_content_url_hack"]), len(R["fake200_html"]), len(R["manifestes_ko"])
    ), flush=True)
    return R


def verdict_v3(R):
    if R.get("erreur_api"):
        return "—"
    if R.get("cassees") or R.get("manifestes_ko") or R.get("locales_absentes") or R.get("fake200_html"):
        return "✗"
    if R.get("css_content_url_hack") or R.get("jonctions_locales") or R.get("non_affichees"):
        return "⚠️"
    return "✅"


def rapport(resultats, a, jonctions_pub, quand):
    os.makedirs(a.sortie, exist_ok=True)
    L = [
        "# V3 · Validation des images, IIIF & portabilité prod — %s" % quand.strftime("%d/%m/%Y %H:%M"),
        "",
        "API `%s` · application `%s` · public/ `%s`" % (a.api, a.app, a.public or "non fourni"),
        "",
    ]
    if jonctions_pub:
        L += [
            "> **ALERTE PORTABILITÉ** : %d jonction(s) locale(s) détectée(s) dans `public/` : `%s`." % (
                len(jonctions_pub), "`, `".join(jonctions_pub)),
            "> Une image affichée en local via jonction NTFS **n'existe pas** en production.",
            "",
        ]
    L += [
        "| Corpus | Verdict | Attendues | Absentes public/ | Jonction locale | Cassées | Fake 200 HTML | Hack CSS `content:url` | Manifestes KO |",
        "|---|:---:|---:|---:|:---:|---:|---:|---:|---:|",
    ]
    for R in resultats:
        v = verdict_v3(R)
        R["verdict"] = v
        L.append("| %s | %s | %d | %s | %s | %d | %d | %d | %d |" % (
            R["id"], v, R.get("attendues", 0),
            len(R["locales_absentes"]) if R.get("public_verifie") else "—",
            "⚠️" if R.get("jonctions_locales") else "—",
            len(R.get("cassees", [])), len(R.get("fake200_html", [])),
            len(R.get("css_content_url_hack", [])), len(R.get("manifestes_ko", [])),
        ))
    L += ["", "## Détails des anomalies", ""]
    for R in resultats:
        anoms = []
        for k, lbl in (("locales_absentes", "Locales absentes de public/"),
                       ("jonctions_locales", "Jonctions NTFS locales (non versionnées)"),
                       ("fake200_html", "404 déguisés en 200 text/html"),
                       ("css_content_url_hack", "Hack CSS content: url() (non portable)"),
                       ("cassees", "Images cassées"),
                       ("manifestes_ko", "Manifestes IIIF en échec")):
            if R.get(k):
                anoms.append((lbl, R[k]))
        if anoms:
            L.append("### %s (%s)" % (R["id"], R["verdict"]))
            for lbl, vals in anoms:
                L.append("- **%s** (%d) : %s" % (lbl, len(vals), ", ".join("`%s`" % (x[0] if isinstance(x, list) else x) for x in vals[:5])))
            L.append("")
    base = os.path.join(a.sortie, "images_%s" % quand.strftime("%Y%m%d_%H%M"))
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    with open(base + ".json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"date": quand.isoformat(timespec="seconds"), "jonctions_public": jonctions_pub,
                   "corpus": {R["id"]: R for R in resultats}}, f, ensure_ascii=False, indent=2)
    return base + ".md", any(R["verdict"] == "✗" for R in resultats)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="actifs")
    ap.add_argument("--depots", default=cfg.DEPOTS)
    ap.add_argument("--api", default=cfg.API)
    ap.add_argument("--app", default=cfg.APP)
    ap.add_argument("--public", default=cfg.PUBLIC_DIR)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--toutes-unites", action="store_true")
    ap.add_argument("--attente", type=int, default=8000)
    ap.add_argument("--sans-captures", action="store_true")
    ap.add_argument("--repartir", action="store_true")
    ap.add_argument("--sortie", default=RAPPORTS)
    a = ap.parse_args()
    a.api, a.app = a.api.rstrip("/"), a.app.rstrip("/")

    ids = cfg.selectionner_corpus(a.coll, statut_defaut=("publie", "en-cours"))
    choisis = [cfg.CORPUS_META[i] for i in ids if i in cfg.CORPUS_META and cfg.CORPUS_META[i].get("statut") != "integre"]
    idx = index_public(a.public)
    jonctions_pub = detecter_jonctions_public(a.public)
    if jonctions_pub:
        print("ALERTE : jonctions NTFS dans public/ :", jonctions_pub, flush=True)
    quand = datetime.datetime.now()
    resultats = [valider_corpus(c, a, idx, jonctions_pub) for c in choisis]
    md, echec = rapport(resultats, a, jonctions_pub, quand)
    print("\nRapport V3 :", md, flush=True)
    return 1 if echec else 0


if __name__ == "__main__":
    sys.exit(main())
