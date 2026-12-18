"""Cherche les defauts d'affichage d'un corpus — a l'ecran (4 largeurs) ET a l'impression.

    python service/controle_affichage.py --coll christofle --resources christofle_1437 --limit 6
    python service/controle_affichage.py --coll monumentshistoriques --resources ... --pdf

Pourquoi : `verify_corpus.py` compte des liens et des images cassees ; il ne voit RIEN de ce qui
est mal affiche — un texte de la couleur du fond, un bloc qui deborde, une regle qui ecrase une
hauteur a zero, ou une page qui s'imprime avec 300 px de bandeaux d'interface et sans son texte.

Ce que le script mesure, par unite :

  A l'ECRAN, a 390 / 768 / 1280 / 1500 px
    - debordement horizontal de la page (tolerance 15 px : la barre de defilement en vaut 14) ;
    - blocs qui debordent leur propre conteneur (scrollWidth > clientWidth) ;
    - texte a contraste quasi nul (rapport de luminance < 2 avec le fond effectif remonte
      d'ancetre en ancetre) — c'est ainsi qu'un texte « invisible » se detecte sans le lire ;
    - elements porteurs de texte dont la hauteur rendue est 0 : ils existent dans le DOM, le
      lecteur ne les voit pas (piege connu : `details > * { display: none }` de html.css) ;
    - elements dont le cadre sort de la fenetre ;
    - `<span></span>` vides, symptome du method="xml" des XSL de projet.

  A l'IMPRESSION (media emule `print`)
    - combien de signes du texte de l'article restent visibles, compares a l'ecran : une perte
      est un texte que le lecteur n'imprimera pas ;
    - combien de signes d'INTERFACE (tout ce qui est hors `#article`) s'impriment quand meme ;
    - debordement de la largeur de page.

Aucune de ces mesures ne decide seule : elles nomment des endroits a regarder. Le rapport porte
pour chaque cas le selecteur, le texte et la valeur mesuree.

Sorties : logs/affichage_<tag>.json et .md.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("playwright est requis : pip install playwright && playwright install chromium")
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import LOGS, API, APPS, conf_de              # noqa: E402
from dts import echantillon                               # noqa: E402
LARGEURS = (390, 768, 1280, 1500)

# Ce que l'ecran seul ne dit pas : vignettes cassees, panneau masque qui occupe la place,
# deux sommaires dans le contenu editorial, et la signature du sommaire de gauche (pour
# comparer une unite a l'autre). Sonde separee : elle n'a de sens qu'une fois, a 1280.
SONDE_PLUS = r"""
() => {
  const art = document.querySelector('#main #article') || document.querySelector('#article') || document.querySelector('.mh-edition')
           || document.querySelector('.document') || document.body;
  const out = {images: 0, vignettes_cassees: [], panneaux_fantomes: [], sommaires: [],
               bascules: 0, nav_signature: []};

  // 48 — une image presente qui ne s'affiche pas
  for (const im of art.querySelectorAll('img')) {
    out.images++;
    if (im.complete && im.naturalWidth === 0)
      out.vignettes_cassees.push((im.getAttribute('src') || '(sans src)').slice(0, 140));
  }

  // 73 — masque mais encombrant. Deux exclusions indispensables :
  //  - un element en position absolute/fixed ne prend AUCUNE place dans le flux : meme
  //    invisible, il n'encombre rien ;
  //  - les .aside-noteref* sont les notes que DoTS-vue montre au survol. Elles sont
  //    volontairement cachees ; les signaler reviendrait a rapporter le fonctionnement
  //    normal de l'application comme un defaut (16 a 21 par page sur arbrissel).
  for (const el of art.querySelectorAll('*')) {
    const st = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const invisible = st.visibility === 'hidden' || st.opacity === '0';
    const dansLeFlux = st.position === 'static' || st.position === 'relative';
    if (!invisible || !dansLeFlux || r.height <= 8) continue;
    if ((el.textContent || '').trim().length <= 3) continue;
    if (el.closest('[class*="noteref"], [popover], [role="tooltip"], [role="dialog"]')) continue;
    out.panneaux_fantomes.push({sel: el.tagName.toLowerCase() + (el.id ? '#' + el.id : ''),
                                hauteur: Math.round(r.height)});
  }
  for (const d of art.querySelectorAll('details:not([open])')) {
    let h = 0;
    for (const f of d.children)
      if (f.tagName !== 'SUMMARY') h += f.getBoundingClientRect().height;
    if (h > 8) out.panneaux_fantomes.push({sel: 'details ferme', hauteur: Math.round(h)});
  }

  // 69 — un sommaire est un bloc qui aligne au moins trois liens internes
  const estSommaire = el => {
    const a = el.querySelectorAll('a[href*="refId="], a[href^="#"], a[href^="/"]');
    return a.length >= 3;
  };
  for (const el of art.querySelectorAll('nav, ul, ol, select, .toc, .sommaire')) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (st.display === 'none' || r.height < 4) continue;
    if (el.closest('aside, .bottom-toc, .breadcrumb, nav[aria-label="breadcrumb"]')) continue;
    if (el.parentElement && el.parentElement.closest('nav, ul, ol')) continue;  // imbrique
    if (estSommaire(el))
      out.sommaires.push(el.tagName.toLowerCase() + '.' +
                         ((el.getAttribute('class') || '').split(/\s+/)[0] || ''));
  }

  // 74/75 — de quoi replier : details fermables et boutons a etat
  out.bascules = document.querySelectorAll('details > summary, [aria-expanded]').length;

  // 76 se mesure APRES avoir ouvert le sommaire (voir interagir) : les liens presents
  // dans une page different d'une page a l'autre par construction, ils ne disent rien.
  return out;
}
"""


SONDE = r"""
() => {
  const art = document.querySelector('#main #article') || document.querySelector('#article') || document.querySelector('.mh-edition')
           || document.querySelector('.document') || document.body;
  const sel = el => {
    if (!el) return '?';
    let s = el.tagName.toLowerCase();
    if (el.id) s += '#' + el.id;
    const c = (el.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean)[0];
    if (c) s += '.' + c;
    return s;
  };
  const lum = c => {
    const m = (c || '').match(/[\d.]+/g);
    if (!m) return null;
    const [r, g, b] = m.slice(0, 3).map(Number);
    const a = m.length > 3 ? Number(m[3]) : 1;
    if (a === 0) return null;
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const fond = el => {
    for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
      const l = lum(getComputedStyle(n).backgroundColor);
      if (l !== null) return l;
    }
    return 1;   // page blanche par defaut
  };
  const out = {deborde_conteneur: [], contraste: [], hauteur_zero: [], hors_cadre: [],
               spans_vides: 0, signes_article: 0, signes_interface: 0};

  out.page_deborde = document.documentElement.scrollWidth - window.innerWidth;

  const vu = new WeakSet();
  for (const el of art.querySelectorAll('*')) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    const txt = (el.textContent || '').trim();
    const propre = Array.from(el.childNodes)
        .filter(n => n.nodeType === 3).map(n => n.nodeValue.trim()).join('');

    // NB : un span vide dans le DOM est le plus souvent pose par l'application au rendu ;
    // le piege du method="xml" se mesure sur le HTML servi (recette_corpus.py, R27).
    if (el.tagName === 'SPAN' && !txt && el.children.length === 0) out.spans_vides++;

    if (el.scrollWidth - el.clientWidth > 2 && st.overflowX === 'visible' && el.clientWidth > 0)
      out.deborde_conteneur.push({sel: sel(el), scroll: el.scrollWidth, client: el.clientWidth,
                                  texte: txt.slice(0, 60)});

    if (propre.length > 3 && r.height === 0 && !vu.has(el)) {
      vu.add(el);
      out.hauteur_zero.push({sel: sel(el), texte: propre.slice(0, 60)});
    }

    if (propre.length > 3 && r.height > 0) {
      const lt = lum(st.color), lf = fond(el);
      if (lt !== null && lf !== null) {
        const ratio = (Math.max(lt, lf) + 0.05) / (Math.min(lt, lf) + 0.05);
        if (ratio < 2) out.contraste.push({sel: sel(el), ratio: Math.round(ratio * 100) / 100,
                                           couleur: st.color, texte: propre.slice(0, 50)});
      }
    }

    if (r.width > 0 && (r.right > window.innerWidth + 2 || r.left < -2))
      out.hors_cadre.push({sel: sel(el), gauche: Math.round(r.left),
                           droite: Math.round(r.right), texte: txt.slice(0, 40)});
  }

  // signes reellement visibles, dans l'article et hors de l'article
  const visible = el => {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const compte = racine => {
    let n = 0;
    const w = document.createTreeWalker(racine, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const t = w.currentNode.nodeValue.trim();
      if (!t) continue;
      const p = w.currentNode.parentElement;
      if (p && visible(p)) n += t.length;
    }
    return n;
  };
  out.signes_article = compte(art);
  let total = compte(document.body);
  out.signes_interface = Math.max(0, total - out.signes_article);
  // ce que le lecteur verra s'imprimer AUTOUR du texte : on le nomme, sinon le compte
  // ne dit pas quoi masquer
  const dehors = [];
  const w2 = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w2.nextNode()) {
    const t = w2.currentNode.nodeValue.trim();
    if (!t) continue;
    const p = w2.currentNode.parentElement;
    if (!p || art.contains(p) || !visible(p)) continue;
    dehors.push(sel(p) + ' : ' + t.slice(0, 40));
  }
  out.interface_texte = dehors.slice(0, 25);
  return out;
}
"""


# zone du texte servi : #article, ou .mh-edition dans les pages des Monuments historiques
ARTICLE = "#article, .mh-edition"

def http(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as r:
        return r.getcode(), r.read()


def app_origine():
    for a in APPS:
        try:
            http(a, timeout=6)
            return a
        except Exception:
            continue
    return None


def interagir(page):
    """14 — une unite s'ouvre-t-elle au clic ? 74 — un menu se replie-t-il ?
    75 — combien de temps cela prend-il ? Rend un dict ; « mesure: False » quand il n'y
    avait rien a actionner : ce n'est pas un succes."""
    out = {"mesure": False}

    # --- 14 et 75 : ouvrir une autre unite depuis le sommaire
    try:
        avant = page.inner_text(ARTICLE)[:400]
        # les liens d'unite ne sont ni dans aside (qui porte les notes) ni forcement dans
        # l'article : les chercher dans toute la page, et eviter celui de l'unite courante
        courant = page.url
        lien = None
        for a in page.query_selector_all("a[href*='refId=']"):
            href = a.get_attribute("href") or ""
            if href and href.split("refId=")[-1] not in courant:
                lien = a
                break
        if lien:
            t0 = time.time()
            lien.click(timeout=15000)
            page.wait_for_selector(ARTICLE, state="attached", timeout=30000)
            page.wait_for_timeout(900)
            apres = page.inner_text(ARTICLE)[:400]
            out["mesure"] = True
            out["clic_secondes"] = round(time.time() - t0, 2)
            out["clic_ouvre"] = bool(apres.strip()) and apres != avant
            out["clic_vide"] = len(apres.strip()) < 40
            page.go_back(timeout=30000)
            page.wait_for_selector(ARTICLE, state="attached", timeout=30000)
    except Exception as e:
        out["clic_erreur"] = type(e).__name__

    # --- 68 : le lien de telechargement de la notice doit rendre un fichier
    try:
        t = page.query_selector("a[download], a[href*='mediaType=application'], "
                                "a[href*='/api/dts/document'], a[href$='.xml'], "
                                "a[href$='.json']")
        if t:
            href = t.get_attribute("href") or ""
            plein = urllib.parse.urljoin(page.url, href)
            r = page.request.get(plein, timeout=30000)
            out["mesure"] = True
            out["telech_url"] = plein[:160]
            out["telech_code"] = r.status
            out["telech_octets"] = len(r.body())
        else:
            out["telech_quoi"] = "aucun lien de telechargement dans cette page"
    except Exception as e:
        out["telech_erreur"] = type(e).__name__

    # --- 74 : ce qui s'ouvre doit se refermer. Un <details> s'il y en a, sinon le bouton
    # a etat de l'application (le sommaire de gauche est derriere [aria-expanded]).
    try:
        d = page.query_selector("details[open] > summary") or page.query_selector(
            "details > summary")
        if d:
            parent = d.evaluate_handle("e => e.parentElement")
            etat0 = parent.get_property("open").json_value()
            t0 = time.time()
            d.click(timeout=10000)
            page.wait_for_timeout(500)
            etat1 = parent.get_property("open").json_value()
            out["bascule_quoi"] = "details"
        else:
            # le bouton du sommaire n'est affiche qu'aux petites largeurs : a 1280 il
            # existe dans le DOM mais n'est pas cliquable. Ne prendre que ce qui est visible.
            b = None
            for c in page.query_selector_all("[aria-expanded]"):
                try:
                    if c.is_visible():
                        b = c
                        break
                except Exception:
                    pass
            if not b:
                out["bascule_quoi"] = "rien de repliable visible a cette largeur"
                return out
            etat0 = b.get_attribute("aria-expanded")
            t0 = time.time()
            b.click(timeout=10000)
            page.wait_for_timeout(600)
            etat1 = b.get_attribute("aria-expanded")
            out["bascule_quoi"] = "bouton aria-expanded"
        out["mesure"] = True
        out["bascule_secondes"] = round(time.time() - t0, 2)
        out["bascule_change"] = etat0 != etat1
        # 76 — le sommaire est ouvert : sa liste doit etre la meme depuis n'importe
        # quelle unite. C'est CA, la navigation ; pas les liens propres a la page.
        # Un sommaire, c'est une liste d'au moins cinq unites affichee en permanence.
        # Trois liens, ce sont les fleches precedent/suivant : elles different d'une page
        # a l'autre par construction et ne prouvent rien. Sans sommaire a l'ecran, on rend
        # null, et le rapport dira « non verifie » au lieu d'inventer un defaut.
        out["nav_signature"] = page.evaluate(
            """() => {
                 const vus = new Set();
                 for (const a of document.querySelectorAll('a[href*="refId="]')) {
                   const r = a.getBoundingClientRect();
                   if (r.width > 0 && r.height > 0) vus.add((a.getAttribute('href')||'')
                        .split('refId=')[1] || '');
                 }
                 const l = [...vus].filter(Boolean).sort();
                 return l.length >= 5 ? l : null;
               }""")
    except Exception as e:
        out["bascule_erreur"] = type(e).__name__
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coll", required=True)
    ap.add_argument("--resources", default="")
    ap.add_argument("--limit", type=int, default=6, help="unites sondees ; 0 = TOUTES")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--pdf", action="store_true",
                    help="ecrit aussi un PDF par unite dans logs/impression_<tag>/")
    a = ap.parse_args()
    tag = a.tag or a.coll

    app = app_origine()
    if not app:
        print("l'application ne repond pas : %s" % " ni ".join(APPS))
        sys.exit(2)

    resources = [r for r in a.resources.split(",") if r]
    if not resources:
        # ressources des sous-collections comprises (le CJC range les siennes par auteur)
        from dts import ressources as ressources_de
        resources = ressources_de(a.coll)
    if not resources:
        print("aucune ressource : passer --resources")
        sys.exit(2)

    unites = []
    for res in resources:
        _, b = http(API + "/navigation?resource=%s&down=-1" % urllib.parse.quote(res))
        m = json.loads(b.decode("utf-8")).get("member") or []
        # une unité dont un ancêtre est édité (citeType dans editByCiteType) ne s'ouvre pas seule :
        # dots-vue l'affiche dans la page de cet ancêtre (sommaire : ?refId=<ancêtre>#<unité>).
        # Ouverte seule, elle reste vide ; elle est mesurée avec son ancêtre.
        edites = set((conf_de(a.coll).get("tableOfContentsSettings") or {}).get("editByCiteType") or [])
        par_id = {x.get("identifier"): x for x in m}

        def dans_un_edite(x):
            p, vus = par_id.get(x.get("parent")), set()
            while p and p.get("identifier") not in vus:
                vus.add(p.get("identifier"))
                if p.get("citeType") in edites:
                    return True
                p = par_id.get(p.get("parent"))
            return False
        incluses = [x.get("identifier") for x in m if x.get("identifier") and dans_un_edite(x)]
        if incluses:
            print("%s : %d unite(s) affichee(s) dans la page de leur ancetre, mesurees avec lui (ex. %s)"
                  % (res, len(incluses), incluses[0]))
        u = [(res, x.get("identifier")) for x in m if x.get("identifier") and x.get("identifier") not in incluses]
        unites += echantillon(u, a.limit)   # réparties sur la ressource ; 0 = toutes les unités

    print("=" * 100)
    print("AFFICHAGE  corpus=%s  %d unite(s)  ecran %s + impression"
          % (a.coll, len(unites), "/".join(str(x) for x in LARGEURS)))
    print("=" * 100)

    rapport = []
    d_pdf = os.path.join(LOGS, "impression_%s" % tag)
    if a.pdf:
        os.makedirs(d_pdf, exist_ok=True)

    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        for res, ref in unites:
            url = "%s/%s/document/%s?refId=%s" % (app, a.coll, urllib.parse.quote(res),
                                                  urllib.parse.quote(ref))
            fiche = {"resource": res, "ref": ref, "ecran": {}, "impression": {}}
            page = nav.new_page(viewport={"width": 1280, "height": 1000})
            # Ce que seul un navigateur voit : une erreur JavaScript, une requete qui
            # echoue, une reponse en erreur. Sans ca, une page qui ne charge pas passerait
            # pour une page sans defaut d'affichage.
            js, reseau, http_ko, console = [], [], [], []
            page.on("pageerror", lambda e: js.append(str(e)[:200]))
            page.on("requestfailed",
                    lambda r: reseau.append("%s %s" % (r.failure or "?", r.url[:160])))
            page.on("response",
                    lambda r: http_ko.append("%d %s" % (r.status, r.url[:160]))
                    if r.status >= 400 else None)
            page.on("console",
                    lambda m: console.append(m.text[:200]) if m.type == "error" else None)
            fiche["js"], fiche["reseau"], fiche["http_ko"], fiche["console"] =                 js, reseau, http_ko, console
            try:
                page.goto(url, timeout=120000)
                # networkidle se declenche AVANT que le fragment ne soit rendu : attendre
                # l'element que la XSL du corpus emet, sinon on mesure la coquille de
                # l'application et on rapporte « 0 defaut » sans avoir rien vu.
                page.wait_for_selector(ARTICLE, state="attached", timeout=90000)
                page.wait_for_timeout(1200)
                try:
                    fiche["signes_page"] = len(page.inner_text("body"))
                except Exception:
                    fiche["signes_page"] = 0
            except Exception as e:
                fiche["erreur"] = type(e).__name__
                fiche["article_absent"] = True
                try:
                    fiche["signes_page"] = len(page.inner_text("body"))
                except Exception:
                    fiche["signes_page"] = 0
                print("%-28s NON MESURE : pas de #article (%s)" % (ref[:28], type(e).__name__))
                rapport.append(fiche)
                page.close()
                continue

            try:
                fiche["plus"] = page.evaluate(SONDE_PLUS)
            except Exception as e:
                fiche["plus"] = {"erreur": type(e).__name__}

            # --- ce qui ne se voit qu'en agissant : ouvrir une unite, replier un menu.
            # Seulement sur les premieres unites : une interaction coute plusieurs secondes
            # et la reponse est la meme d'une unite a l'autre.
            if len([x for x in rapport if x.get("interaction")]) < 3:
                fiche["interaction"] = interagir(page)

            for w in LARGEURS:
                page.set_viewport_size({"width": w, "height": 1000})
                page.wait_for_timeout(350)
                try:
                    fiche["ecran"][str(w)] = page.evaluate(SONDE)
                except Exception as e:
                    fiche["ecran"][str(w)] = {"erreur": type(e).__name__}

            page.set_viewport_size({"width": 1280, "height": 1000})
            page.emulate_media(media="print")
            page.wait_for_timeout(350)
            try:
                fiche["impression"] = page.evaluate(SONDE)
            except Exception as e:
                fiche["impression"] = {"erreur": type(e).__name__}
            if a.pdf:
                try:
                    page.pdf(path=os.path.join(d_pdf, "%s_%s.pdf" % (res, re.sub(r"\W+", "_", ref))),
                             format="A4", print_background=True)
                except Exception:
                    pass
            page.emulate_media(media="screen")
            page.close()

            e = fiche["ecran"].get("1280", {})
            i = fiche["impression"]
            perte = 0
            if e.get("signes_article") and i.get("signes_article") is not None:
                perte = e["signes_article"] - i["signes_article"]
            fiche["perte_impression"] = perte
            vide = not e.get("signes_article")
            fiche["article_vide"] = vide
            print("%-26s %7s signes | ecran: %2d deborde, %2d contraste, %2d hauteur 0, "
                  "%2d hors cadre, %d span vide | impression: -%d signes, +%d d'interface%s"
                  % (ref[:26], e.get("signes_article", 0), len(e.get("deborde_conteneur", [])),
                     len(e.get("contraste", [])), len(e.get("hauteur_zero", [])),
                     len(e.get("hors_cadre", [])), e.get("spans_vides", 0), perte,
                     i.get("signes_interface", 0), "  ARTICLE VIDE" if vide else ""))
            rapport.append(fiche)
        nav.close()

    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, "affichage_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=1)

    def somme(cle, ou="ecran", w="1280"):
        n = 0
        for r in rapport:
            src = r.get(ou, {}).get(w, {}) if ou == "ecran" else r.get(ou, {})
            v = src.get(cle)
            n += len(v) if isinstance(v, list) else int(v or 0)
        return n

    print("\n" + "=" * 100)
    print("BILAN sur %d unite(s), a 1280 px :" % len(rapport))
    for c in ("deborde_conteneur", "contraste", "hauteur_zero", "hors_cadre", "spans_vides"):
        print("  %-20s %d" % (c, somme(c)))
    vides = [r["ref"] for r in rapport if r.get("article_vide")]
    if vides:
        print("  ARTICLE VIDE        : %d unite(s) ne rendent aucun texte — page coquille, "
              "citeType hors editByCiteType (§2.4) : %s" % (len(vides), ", ".join(vides[:8])))
    pertes = [r for r in rapport if r.get("perte_impression", 0) > 0]
    interf = sum(r.get("impression", {}).get("signes_interface", 0) for r in rapport)
    print("  impression          : %d unite(s) perdent du texte ; %d signes d'interface imprimes"
          % (len(pertes), interf))
    largeurs_mauvaises = {w: sum(1 for r in rapport
                                 if (r.get("ecran", {}).get(str(w), {}).get("page_deborde") or 0) > 15)
                          for w in LARGEURS}
    print("  debordement de page : " + ", ".join("%dpx:%d" % (w, n)
                                                 for w, n in largeurs_mauvaises.items()))
    print("Ecrit : logs/affichage_%s.json" % tag)


if __name__ == "__main__":
    main()
