"""Vérification commune d'un corpus dans DoTS-vue (Playwright, Chromium headless).

Pour chaque fragment de navigation?resource=X&down=-1, affiche /<coll>/document/<X>?refId=<ref> et compte :
appels de note sans cible, retours de note sans cible, ancres « # » mortes, notes d'apparat sans texte,
<img> en erreur (naturalWidth = 0), liens vers « / » ou vers une route/ressource inconnue,
redirection hors du document, erreurs console.

Méthode : un seul Chromium headless (1400x1600) ; pour chaque ressource, navigation?down=-1 donne les
unités, et chacune est visitée par l'URL que le lecteur emploie (/<coll>/document/<res>?refId=<ref>,
jamais excludeFragments). La première unité est chargée par goto, les suivantes sont poussées dans le
routeur Vue de l'application ; on attend networkidle, puis que le refId de l'URL soit celui demandé,
puis 1200 ms (après un router.push le fragment se rend tard). La sonde est bornée à #article et
ignore .aside-noteref-parent, la coquille <aside> qui porte un <a> sans href par unité.

Usage : python service/verify_corpus.py --coll interpares2 --resources interpares2-edition [--limit 5]
        [--tag nom] [--app http://localhost:5173]

L'API et l'application viennent de VCE_API et VCE_APP (service/config.py). Si dots-vue ne répond pas à
l'adresse donnée, la sonde reçoit ERR_CONNECTION_REFUSED sur CHAQUE unité et les compte toutes
« redirigées » : un corpus entièrement « cassé » signale d'abord une mauvaise adresse (vécu le 22/09).

Sorties (dans VCE_LOGS, par défaut rapports/service/) : verify_<tag>.csv = UNE LIGNE PAR FRAGMENT, c'est là que se lisent les totaux ;
          verify_<tag>.json = SEULEMENT les fragments fautifs (5 exemples par compteur, 5 liens
          suspects, 3 messages de console) + les navigations en erreur. Un .json vide signifie « aucun
          défaut », pas « rien mesuré » : ne jamais y compter les fragments.
"""
import argparse
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import API as _API, APP, LOGS, SETTINGS   # noqa: E402  (variables VCE_*, voir config.py)

API = _API + "/"
# APP est surchargeable par --app : Vite 5 n'ecoute parfois que sur ::1,
# et 127.0.0.1 repond alors ERR_CONNECTION_REFUSED sur TOUS les
# fragments, ce qui se lit a tort comme 100 % de redirections.
KEYS = ["notes_sans_cible", "retours_sans_cible", "ancres_mortes", "apparat_sans_texte",
        "img_erreur", "liens_racine_ou_inconnus", "redirige", "erreurs_console"]

CHECK_JS = r"""
() => {
  const root = document.querySelector('#article') || document.querySelector('.document') || document.body;
  const byId = id => document.getElementById(id) || document.querySelector(`[name="${CSS.escape(id)}"]`);
  const hashTarget = a => decodeURIComponent((a.getAttribute('href') || '').slice(1));
  const inAside = el => !!el.closest('.aside-noteref-parent');
  const out = {notes_sans_cible: [], retours_sans_cible: [], ancres_mortes: [], apparat_sans_texte: [],
               img_erreur: [], liens: []};
  for (const a of root.querySelectorAll('a[href^="#"]')) {
    if (inAside(a)) continue;
    const id = hashTarget(a);
    if (!id) continue;
    const t = byId(id);
    const cls = a.className || '';
    if (/\bapp-ref\b/.test(cls)) {
      if (!t || !t.textContent.trim()) out.apparat_sans_texte.push(id);
    } else if (/\bnoteref\b/.test(cls)) {
      if (!t) out.notes_sans_cible.push(id);
    } else if (/\bnoteback\b|\bappback\b/.test(cls)) {
      if (!t) out.retours_sans_cible.push(id);
    } else if (!t) {
      out.ancres_mortes.push(id);
    }
  }
  for (const img of root.querySelectorAll('img')) {
    if (img.complete && img.naturalWidth === 0) out.img_erreur.push(img.getAttribute('src'));
  }
  for (const a of root.querySelectorAll('a')) {
    if (inAside(a)) continue;
    const h = a.getAttribute('href');
    const d = a.getAttribute('data-doc-href');
    if (h === '') out.liens.push('href=""');
    else if (d !== null) out.liens.push(d);
  }
  return out;
}
"""


def api(path):
    with urllib.request.urlopen(API + path, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


_known = {}


def resource_exists(res_id):
    if res_id not in _known:
        try:
            _known[res_id] = api("collection?id=" + urllib.parse.quote(res_id)).get("@type") == "Resource"
        except Exception:
            _known[res_id] = False
    return _known[res_id]


def bad_link(path):
    """Lien interne suspect : racine, route inconnue ou ressource inexistante."""
    if path in ("", "/", 'href=""'):
        return True
    p = urllib.parse.urlsplit(path)
    m = re.fullmatch(r"/([^/]+)/document/([^/]+)", p.path)
    if m:
        return not resource_exists(urllib.parse.unquote(m.group(2)))
    m = re.fullmatch(r"/([^/]+)/([^/]+)/?", p.path)
    if m and m.group(2) in custom_routes(m.group(1)):
        return False
    return not re.fullmatch(r"/[^/]+(/about)?/?", p.path)


_routes = {}


def custom_routes(coll):
    """Chemins déclarés dans customRoutes de <coll>.conf.json (pages DoTS-vue valides)."""
    if coll not in _routes:
        try:
            with open(os.path.join(SETTINGS, coll + ".conf.json"), encoding="utf-8") as f:
                _routes[coll] = {r.get("path") for r in json.load(f).get("customRoutes", [])}
        except Exception:
            _routes[coll] = set()
    return _routes[coll]


def main():
    global APP
    ap = argparse.ArgumentParser()
    ap.add_argument("--coll", required=True)
    ap.add_argument("--resources", required=True)
    ap.add_argument("--limit", type=int, default=0, help="fragments sondes ; 0 = TOUS")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--app", default=None,
                    help="origine de l'application (defaut %s ; essayer http://localhost:5173)" % APP)
    args = ap.parse_args()
    if args.app:
        APP = args.app.rstrip("/")
    tag = args.tag or args.coll
    rows, detail, nav_errors = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 1600})
        console = []
        # « Warning: … » de React (defaultProps de Mirador) passe par console.error : bruit de la
        # visionneuse, pas une erreur du corpus (même filtre que cliquer_liens.py)
        page.on("console", lambda m: console.append(m.text[:200])
                if m.type == "error" and not m.text.startswith("Warning:") else None)
        booted = False
        for res in args.resources.split(","):
            try:
                nav = api("navigation?resource=" + urllib.parse.quote(res) + "&down=-1").get("member", [])
            except Exception as e:  # navigation refusée (ex. HTTP 400) : on le note et on passe à la ressource suivante
                print(f"  NAVIGATION EN ERREUR {res} : {str(e)[:150]}")
                nav_errors.append({"resource": res, "erreur": str(e)[:300]})
                continue
            refs = [m["identifier"] for m in nav]
            if args.limit:
                refs = refs[:args.limit]
            for ref in refs:
                path = f"/{args.coll}/document/{urllib.parse.quote(res)}?refId={urllib.parse.quote(ref)}"
                console.clear()
                t0 = time.time()
                try:
                    if not booted:
                        page.goto(APP + path, wait_until="networkidle", timeout=180000)
                        booted = True
                    else:
                        pushed = page.evaluate(
                            "p => { const a = document.querySelector('#app')?.__vue_app__;"
                            " if (!a) return false; a.config.globalProperties.$router.push(p); return true }", path)
                        if not pushed:  # application rechargée ou plantée : on repart d'un chargement complet
                            page.goto(APP + path, wait_until="networkidle", timeout=180000)
                        page.wait_for_load_state("networkidle", timeout=180000)
                    page.wait_for_function(
                        "r => new URLSearchParams(location.search).get('refId') === r || !location.pathname.includes('/document/')",
                        arg=ref, timeout=60000)
                    page.wait_for_timeout(1200)
                    res_js = page.evaluate(CHECK_JS)
                    redirected = "/document/" not in page.evaluate("location.pathname")
                except Exception as e:  # page non affichée : on la compte comme redirigée
                    res_js = {k: [] for k in ("notes_sans_cible", "retours_sans_cible", "ancres_mortes",
                                              "apparat_sans_texte", "img_erreur", "liens")}
                    redirected = True
                    console.append("EXCEPTION " + str(e)[:150])
                bad = [l for l in res_js["liens"] if bad_link(l)]
                row = {"resource": res, "ref": ref,
                       "notes_sans_cible": len(res_js["notes_sans_cible"]),
                       "retours_sans_cible": len(res_js["retours_sans_cible"]),
                       "ancres_mortes": len(res_js["ancres_mortes"]),
                       "apparat_sans_texte": len(res_js["apparat_sans_texte"]),
                       "img_erreur": len(res_js["img_erreur"]),
                       "liens_racine_ou_inconnus": len(bad),
                       "redirige": int(redirected),
                       "erreurs_console": len(console),
                       "secondes": round(time.time() - t0, 1)}
                rows.append(row)
                if any(row[k] for k in KEYS):
                    detail.append({**row, "exemples": {k: v[:5] for k, v in res_js.items() if v and k != "liens"},
                                   "liens_suspects": bad[:5], "console": console[:3]})
        browser.close()
    with open(os.path.join(LOGS, f"verify_{tag}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["resource"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(LOGS, f"verify_{tag}.json"), "w", encoding="utf-8") as f:
        json.dump(detail + [{"navigation_en_erreur": e} for e in nav_errors], f, ensure_ascii=False, indent=1)
    print(f"{len(rows)} fragments vérifiés")
    for e in nav_errors:
        print(f"  NAVIGATION EN ERREUR {e['resource']} : {e['erreur'][:150]}")
    for res in dict.fromkeys(r["resource"] for r in rows):
        sub = [r for r in rows if r["resource"] == res]
        print(f"  {res:22s} {len(sub):4d} fragments " + " ".join(f"{k}={sum(r[k] for r in sub)}" for k in KEYS))
    tot = {k: sum(r[k] for r in rows) for k in KEYS}
    print("TOTAL " + " ".join(f"{k}={v}" for k, v in tot.items()))
    sys.exit(0 if not any(tot.values()) and not nav_errors else 1)


if __name__ == "__main__":
    main()
