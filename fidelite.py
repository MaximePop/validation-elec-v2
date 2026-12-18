"""Fidélité de la rétroconversion HTML → TEI (Validation 1, cas 2) : le TEI a-t-il perdu du texte du site ?

Ne demande ni DoTS ni navigateur : lit le dump HTML de l'ancien site et les TEI des dépôts, n'écrit rien
ailleurs que dans rapports/.

    python fidelite.py                                  # tous les volets de fidelite.json
    python fidelite.py --volets mh-texte,mh-index       # quelques volets
    python fidelite.py --depots C:/chemin/des/clones    # TEI ailleurs que dans ./depots
    python fidelite.py --fenetre 8 --seuil 99           # réglages de la mesure (valeurs par défaut)

Les volets (corpus, dump, bloc de texte, habillage, TEI) sont décrits dans fidelite.json.

CORPUS À TEI D'ORIGINE (--coll). Le même contrôle sert de PARITÉ avec l'ancien site : le volet est
construit depuis la moisson (service/moissonner_elec.py), habillage retiré. Avec couverture_texte.py
(le TEI est-il entièrement servi ?), il montre que le texte du site est servi. Limite : les pages que
l'ancienne XSL FABRIQUAIT (index, tables, listes calculées) ne sont pas du texte du TEI et sortent
basses ; elles se lisent comme des pages calculées, à vérifier dans le rendu, pas comme des pertes.

    python fidelite.py --coll christofle,montferrand

MESURE DU TEXTE (volets « texte »), page par page
  - vocabulaire : part des mots de la page qu'on retrouve quelque part dans le TEI. C'est la mesure
    des rapports du 04/10 ; elle ne voit ni l'ordre ni le contexte.
  - séquences : la page est découpée en fenêtres de 8 mots consécutifs (--fenetre) ; un mot est
    « retrouvé » si au moins une fenêtre qui le contient existe telle quelle dans le TEI. C'est la
    mesure principale : elle vérifie que les mots sont présents ET dans le même ordre, au moins à
    l'échelle de la phrase. Les mots non retrouvés forment des passages, listés avec leur texte.
  - ordre : les fenêtres retrouvées à un seul endroit du TEI doivent s'y suivre dans l'ordre de la
    page ; la part de fenêtres « dans l'ordre » (plus longue sous-suite croissante) mesure l'ordre à
    l'échelle de la page — un paragraphe déplacé fait baisser ce taux.
  Le TEI est lu en deux états quand il en a deux (choice : reg/corr/expan puis orig/sic/abbr ; del
  ignoré puis gardé ; app : lem puis rdg), et ses notes à part, comme le site les affichait.
  En sens inverse, la part du vocabulaire du TEI absente du site mesure ce que le TEI a en plus.

MESURE DES INDEX (volets « index »), entrée par entrée
  - Monuments historiques : chaque entrée du site (vedette + liste d'occurrences, chaque occurrence
    = une année et une ancre du procès-verbal) doit avoir dans le TEI une entrée aux occurrences
    IDENTIQUES ; puis on contrôle que la vedette du site se lit dans cette entrée. Les occurrences
    sont aussi comparées une à une, index par index.
  - Bellelay : chaque ligne de l'index du manuscrit (genre, mode, incipit, précisions, fête,
    feuillets avec leur lien, commentaire) doit exister à l'identique dans le TEI.

Rapport : rapports/fidelite_<date>.md (+ .json). Verdict d'un volet de texte sur l'ensemble de ses pages :
vocabulaire retrouvé >= 99 % (--seuil-vocabulaire) et séquences >= 97 % (--seuil-sequences). Les pages
perdues (moins de 50 % retrouvés) et les pages faibles sont listées dans le rapport, à relire, sans faire
échouer. Code de sortie 1 si un volet est sous ses seuils, n'a pas pu être mesuré, ou si une entrée
d'index manque.
"""
import argparse
import bisect
import collections
import datetime
import glob
import json
import os
import re
import sys
import unicodedata

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from lxml import etree, html as lhtml

ICI = os.path.dirname(os.path.abspath(__file__))
RAPPORTS = os.path.join(ICI, "rapports")
TEI = "{http://www.tei-c.org/ns/1.0}"

BLOC_HTML = set("p div td th tr li ul ol br h1 h2 h3 h4 h5 h6 section article table thead tbody tfoot dd dt dl "
                "blockquote hr header footer figure figcaption nav aside pre center option caption".split())
SAUTER_HTML = {"script", "style", "noscript", "select", "button", "input", "textarea", "head", "title"}
BLOC_TEI = set("p div head item cell row l lg list table ab lb cb pb label trailer opener closer salute signed "
               "dateline byline docTitle titlePart titlePage bibl listBibl entry figure desc argument epigraph "
               "front back body text group castList sp speaker stage quote cit".split())
SAUTER_TEI = {"teiHeader", "facsimile", "surface", "graphic", "fw"}
A_PART = {"note", "figDesc"}                      # lus comme des textes séparés, comme le site les affichait
PREFERE = {"A": ("reg", "corr", "expan"), "B": ("orig", "sic", "abbr")}


# ============================================================ texte et mots

def mots(s):
    return re.findall(r"\w+", unicodedata.normalize("NFC", s).lower())


def lire_html(chemin):
    b = open(chemin, "rb").read()
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        s = b.decode("cp1252", "replace")        # pages ELEC restées en latin-1
    s = re.sub(r"^\s*<\?xml[^>]*\?>", "", s)
    # document_fromstring : une page sans <html> ni <body> (Saint-Germain : un avertissement PHP puis
    # le gabarit nu) est lue comme un document entier ; fromstring en ferait un fragment sans <body>,
    # et la page passerait pour « sans bloc de texte »
    return lhtml.document_fromstring(s) if s.strip() else None


def texte_html(racine, exclus=()):
    exclus = set(exclus)
    out = []

    def marche(e):
        if not isinstance(e.tag, str):            # commentaire, instruction
            if e.tail:
                out.append(e.tail)
            return
        t = e.tag.split("}")[-1].lower()
        if t not in SAUTER_HTML and e not in exclus:
            if t in BLOC_HTML:
                out.append("\n")
            if e.text:
                out.append(e.text)
            for c in e:
                marche(c)
            if t in BLOC_HTML:
                out.append("\n")
        if e.tail and e is not racine:
            out.append(e.tail)

    marche(racine)
    return "".join(out)


def textes_tei(racine):
    """Les états du texte (A, B) et les textes à part (notes, légendes), en listes de mots."""
    a_part = []

    def notes_de(branche, collecter):
        """Une branche non lue (l'autre leçon d'un choice, un del) garde ses notes : on les relève."""
        if not collecter:
            return
        for d in branche.iter(TEI + "note", TEI + "figDesc"):
            if not any(etree.QName(x).localname in A_PART for x in d.iterancestors() if x is not branche
                       and branche in x.iterancestors()):
                marche(d, "A", [], True)

    def marche(e, var, out, collecter):
        if not isinstance(e.tag, str):
            if e.tail:
                out.append(e.tail)
            return
        t = etree.QName(e).localname
        if t in SAUTER_TEI:
            pass
        elif t in A_PART:
            if collecter:
                o = []
                for c in [e]:
                    o.append(e.text or "")
                    for d in e:
                        marche(d, "A", o, True)
                a_part.append(" ".join(o))
        elif t == "choice":
            enfants = [c for c in e if isinstance(c.tag, str)]
            choisi = next((c for p in PREFERE[var] for c in enfants if etree.QName(c).localname == p),
                          enfants[0] if enfants else None)
            if choisi is not None:
                marche_contenu(choisi, var, out, collecter)
            for c in enfants:
                if c is not choisi:
                    notes_de(c, collecter)
        elif t == "app":
            lem = e.find(TEI + "lem")
            rdg = e.find(TEI + "rdg")
            choisi = (lem if lem is not None else rdg) if var == "A" else (rdg if rdg is not None else lem)
            if choisi is not None:
                marche_contenu(choisi, var, out, collecter)
            for c in e:
                if isinstance(c.tag, str) and c is not choisi:
                    notes_de(c, collecter)
        elif t == "del" and var == "A":
            notes_de(e, collecter)
        else:
            bloc = t in BLOC_TEI
            if bloc:
                out.append(" ")
            marche_contenu(e, var, out, collecter)
            if bloc:
                out.append(" ")
        if e.tail:
            out.append(e.tail)

    def marche_contenu(e, var, out, collecter):
        if e.text:
            out.append(e.text)
        for c in e:
            marche(c, var, out, collecter)

    corps = racine.find(TEI + "text")
    corps = corps if corps is not None else racine
    oa, ob = [], []
    marche_contenu(corps, "A", oa, True)
    marche_contenu(corps, "B", ob, False)
    ma, mb = mots("".join(oa)), mots("".join(ob))
    return ma, (mb if mb != ma else None), [mots(x) for x in a_part]


# ============================================================ index des fenêtres du TEI

class Reference:
    """Toutes les fenêtres de n mots du TEI, avec leur position quand elle est unique."""

    def __init__(self, fichiers, n, lettres=False, nombres=False):
        self.n = n
        filtre = lambda f: filtrer(f, lettres, nombres)
        self.vocab = set()
        self.pos = {}                              # hash -> position (-1 si plusieurs)
        self.debuts = []                           # début de chaque état, pour l'ordre
        morceaux = []                              # le texte en clair, pour les blocs plus courts qu'une fenêtre
        self._court = {}
        # index mot -> positions dans self.mots (flux mis bout à bout, séparés par None) : un bloc
        # court se cherche autour des occurrences de son mot le plus rare, au lieu de parcourir
        # tout le texte (« cle in self.texte » : des heures sur les 45 cartulaires)
        self.mots, self.index = [], {}
        p = 0
        for f in fichiers:
            racine = etree.parse(f, etree.XMLParser(huge_tree=True, resolve_entities=False)).getroot()
            a, b, notes = textes_tei(racine)
            a, notes = filtre(a), [filtre(x) for x in notes]
            b = filtre(b) if b else None
            for flux, ordonne in [(a, True)] + ([(b, True)] if b else []) + [(x, False) for x in notes]:
                self.vocab.update(flux)
                morceaux.append(" ".join(flux))
                base = len(self.mots)
                for j, w in enumerate(flux):
                    self.index.setdefault(w, []).append(base + j)
                self.mots.extend(flux)
                self.mots.append(None)
                if ordonne:
                    self.debuts.append(p)
                for i in range(max(0, len(flux) - n + 1)):
                    h = hash(tuple(flux[i:i + n]))
                    self.pos[h] = -1 if (h in self.pos or not ordonne) else p + i
                p += len(flux) + n
        self.texte = " \n " + " \n ".join(morceaux) + " \n "

    def contient(self, bloc):
        """Un bloc plus court qu'une fenêtre : cherché d'un seul tenant dans le TEI."""
        cle = " ".join(bloc)
        if cle not in self._court:
            if not bloc or any(not w for w in bloc):
                self._court[cle] = (" %s " % cle) in self.texte
            else:
                bloc = list(bloc)
                k = min(range(len(bloc)), key=lambda j: len(self.index.get(bloc[j], ())))
                L = len(bloc)
                self._court[cle] = any(self.mots[p - k:p - k + L] == bloc
                                       for p in self.index.get(bloc[k], ()) if p >= k)
        return self._court[cle]

    def etat(self, position):
        return bisect.bisect_right(self.debuts, position)


def sous_suite_croissante(xs):
    tas = []
    for x in xs:
        i = bisect.bisect_left(tas, x)
        if i == len(tas):
            tas.append(x)
        else:
            tas[i] = x
    return len(tas)


def mesurer_page(blocs, ref):
    """blocs = la page découpée à ses limites de blocs (paragraphe, cellule, item…), en mots.
    Une fenêtre ne franchit pas une limite de bloc : deux cellules voisines sur le site ne le sont
    pas forcément dans le TEI."""
    n = ref.n
    m, vus, positions = [], [], []
    for bloc in blocs:
        v = [False] * len(bloc)
        if len(bloc) < n:
            if ref.contient(bloc):
                v = [True] * len(bloc)
        for i in range(max(0, len(bloc) - n + 1)):
            h = hash(tuple(bloc[i:i + n]))
            if h in ref.pos:
                for k in range(i, i + n):
                    v[k] = True
                if ref.pos[h] >= 0:
                    positions.append(ref.pos[h])
        m += bloc
        vus += v
    # passages non retrouvés : suites de mots non couverts, d'un bloc à l'autre
    passages, debut = [], None
    for i, v in enumerate(vus + [True]):
        if not v and debut is None:
            debut = i
        elif v and debut is not None:
            passages.append(" ".join(m[debut:i]))
            debut = None
    # ordre, état par état
    par_etat = collections.defaultdict(list)
    for p in positions:
        par_etat[ref.etat(p)].append(p)
    dans_ordre = sum(sous_suite_croissante(v) for v in par_etat.values())
    return {"mots": len(m), "vocab": sum(1 for x in m if x in ref.vocab), "couverts": sum(vus),
            "passages": passages, "ordre": (dans_ordre, len(positions))}


def retirer(bloc, libelles, lettres, nombres):
    """Ôte d'un bloc les libellés d'habillage (comparés mot à mot, insensibles à la ponctuation
    et aux espaces insécables) et, si demandé, les lettres isolées (appels de note a, b, c…)."""
    for lib in libelles:
        i, n = 0, len(lib)
        while i <= len(bloc) - n:
            if bloc[i:i + n] == lib:
                del bloc[i:i + n]
            else:
                i += 1
    return filtrer(bloc, lettres, nombres)


def filtrer(flux, lettres, nombres):
    """Appliqué des deux côtés (page et TEI) : lettres isolées (appels a, b, c…) et nombres isolés
    (cotes de page insérées dans le texte par le site)."""
    if lettres:
        flux = [x for x in flux if not (len(x) == 1 and x.isalpha())]
    if nombres:
        flux = [x for x in flux if not x.isdigit()]
    return flux


def volet_texte(v, a):
    fichiers = sorted({f for motif in v["tei"] for f in glob.glob(os.path.join(a.depots, motif), recursive=True) if ".bak" not in f})
    if not fichiers:
        return {"id": v["id"], "titre": v["titre"], "erreur": "aucun TEI : %s" % ", ".join(v["tei"])}
    pages = sorted(v["pages_liste"]) if "pages_liste" in v else sorted(glob.glob(v["pages"], recursive=True))
    if not pages:
        return {"id": v["id"], "titre": v["titre"], "erreur": "aucune page : %s" % v["pages"]}
    print("  TEI : %d fichier(s) ; pages : %d" % (len(fichiers), len(pages)))
    ref = Reference(fichiers, a.fenetre, v.get("sans_lettres_isolees", False), v.get("sans_nombres", False))
    libelles = [mots(x) for x in v.get("retirer", []) if mots(x)]
    racine_pages = os.path.commonpath(pages) if len(pages) > 1 else os.path.dirname(pages[0])
    res, vides, sans_bloc, vocab_site = [], [], [], set()
    for p in pages:
        nom = os.path.relpath(p, racine_pages).replace("\\", "/")
        try:
            doc = lire_html(p)
        except Exception as e:
            sans_bloc.append("%s (illisible : %s)" % (nom, str(e)[:60]))
            continue
        blocs = doc.xpath(v["contenu"]) if doc is not None else []
        if not blocs:
            sans_bloc.append(nom)
            continue
        exclus = [x for xp in v.get("exclure", []) for x in doc.xpath(xp)]
        t = " ".join(texte_html(b, exclus) for b in blocs)
        blocs_mots = [retirer(b, libelles, v.get("sans_lettres_isolees"), v.get("sans_nombres")) for b in (mots(x) for x in t.split("\n"))]
        blocs_mots = [b for b in blocs_mots if b]
        if not blocs_mots:
            vides.append(nom)
            continue
        for b in blocs_mots:
            vocab_site.update(b)
        r = mesurer_page(blocs_mots, ref)
        r["page"] = nom
        res.append(r)
    tot = lambda k: sum(r[k] for r in res)
    pct = lambda x, y: 100.0 * x / y if y else 0.0
    taux = [(pct(r["couverts"], r["mots"]), r) for r in res]
    desordre = [(pct(*r["ordre"]), r) for r in res if r["ordre"][1] >= 20 and pct(*r["ordre"]) < 98]
    passages = sorted(((len(x.split()), x, r["page"]) for r in res for x in r["passages"]), reverse=True)
    return {
        "id": v["id"], "titre": v["titre"], "tei": [os.path.relpath(f, a.depots) for f in fichiers],
        "pages": len(pages), "mesurees": len(res), "vides": vides, "sans_bloc": sans_bloc,
        "mots": tot("mots"), "vocab": pct(tot("vocab"), tot("mots")), "sequences": pct(tot("couverts"), tot("mots")),
        "pages_seuil": sum(1 for x, _ in taux if x >= a.seuil), "pages_90": sum(1 for x, _ in taux if x < 90),
        "pages_absentes": [r["page"] for x, r in taux if x < 50],
        "ordre": pct(sum(r["ordre"][0] for r in res), sum(r["ordre"][1] for r in res)),
        "desordre": [(round(x, 1), r["page"]) for x, r in sorted(desordre, key=lambda z: z[0])],
        "plus_basses": [(round(x, 2), r["page"], r["mots"]) for x, r in sorted(taux, key=lambda z: z[0])[:a.detail]],
        "passages_manquants": [(n, x[:300], pg) for n, x, pg in passages[:a.detail * 2]],
        "nb_passages": len(passages), "mots_manquants": tot("mots") - tot("couverts"),
        "tei_absent_du_site": pct(len(ref.vocab - vocab_site), len(ref.vocab)),
    }


# ============================================================ index

OCC_SITE = re.compile(r"change_page\('(\d{4})[^']*'\s*,\s*'(\d+)'\)")
# un renvoi vise une affaire (af1848-0035), une séance (s1912-013) ou une année (an1848)
OCC_TEI = re.compile(r"refId=(?:af|s|an)(\d{4})[^#\"]*#a(\d+)")


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", (s or "").replace("\xa0", " "))).strip()


def noter(site, occ, ved, page):
    """Une entrée du site est identifiée par ses occurrences : les vues Mérimée par lettre, région
    et département répètent la même entrée sous trois vedettes ; on en garde une, la plus longue."""
    k = frozenset(occ)
    if k not in site or len(ved) > len(site[k][0]):
        site[k] = (ved, os.path.basename(page))


def index_mh(v, a):
    familles = collections.defaultdict(list)
    for f in sorted(glob.glob(v["pages"])):
        m = re.match(r"index_(nominum|rapporteurs|merimee|palissy|extraneum|toursit)(?:_(.+))?\.html$",
                     os.path.basename(f))
        if m:
            fam = m.group(1) + ("-nr" if m.group(2) == "NR" and m.group(1) == "merimee" else "")
            familles[fam].append(f)
    if not familles:
        raise FileNotFoundError("aucune page d’index : " + v["pages"])
    dossier_tei = os.path.join(a.depots, v["tei"])
    # ancre -> affaire : le TEI a retiré les redites (plusieurs renvois d'une entrée vers la même
    # affaire, 60 018 selon le guide) ; on compare donc aussi au niveau de l'affaire
    affaire = {}
    pv = os.path.join(dossier_tei, "mh-pv.xml")
    if os.path.isfile(pv):
        pile = []
        for ev, el in etree.iterparse(pv, events=("start", "end"), huge_tree=True):
            i = el.get("{http://www.w3.org/XML/1998/namespace}id") or ""
            if re.match(r"af\d{4}-", i):
                if ev == "start":
                    pile.append(i)
                else:
                    pile.pop()
            elif ev == "start" and pile and re.match(r"a\d+$", i):
                affaire[int(i[1:])] = pile[-1]
            if ev == "end" and not pile:
                el.clear()
    a_aff = lambda occ: {affaire.get(n, "?%s-%d" % (y, n)) for y, n in occ}
    sortie = []
    for fam, pages in sorted(familles.items()):
        f_tei = os.path.join(dossier_tei, "mh-index-%s.xml" % fam)
        if not os.path.isfile(f_tei):
            sortie.append({"famille": fam, "erreur": "pas de TEI %s" % os.path.basename(f_tei)})
            continue
        # --- le site : une entrée = une vedette et ses occurrences
        site = {}
        for numero, p in enumerate(pages, 1):
            if numero == 1 or numero % 10 == 0 or numero == len(pages):
                print(f"  {fam} : page {numero}/{len(pages)}", flush=True)
            doc = lire_html(p)
            art = (doc.xpath("//div[@id='article_Index']") or [doc])[0]
            # Même première cible que .//*[@id=$i][0] en ordre documentaire.
            cibles_page = {}
            for cible in art.iterdescendants():
                if isinstance(cible.tag, str) and cible.get("id"):
                    cibles_page.setdefault(cible.get("id"), cible)
            traites = set()
            for el in art.iter():
                oc = el.get("onclick") or "" if isinstance(el.tag, str) else ""
                m = re.search(r"showDiv\('([^']+)'\)", oc)
                if not m:
                    continue
                cible = cibles_page.get(m.group(1))
                if cible is None:
                    continue
                occ = set()
                for x in cible.iter():
                    if isinstance(x.tag, str):
                        occ |= {(y, int(n)) for y, n in OCC_SITE.findall(x.get("onclick") or "")}
                        traites.add(x)
                parent = el.getparent()
                ved = texte_html(parent, [el])
                com = parent.xpath("preceding::span[@class='infoCom'][1]")
                if com and "infoTico" in (parent.get("class") or ""):
                    ved = texte_html(com[0]) + " " + ved
                ved = norm(re.sub(r"[-:]\s*$", "", norm(ved)))
                noter(site, occ, ved, p)
            for el in art.iter():
                if isinstance(el.tag, str) and el not in traites:
                    occ = {(y, int(n)) for y, n in OCC_SITE.findall(el.get("onclick") or "")}
                    if occ:
                        # entrée à occurrence unique, sans liste dépliable : la vedette est le bloc
                        # « info… » qui précède, sinon le libellé de l'occurrence elle-même
                        info = el.xpath("ancestor-or-self::span[starts-with(@class,'info')][1]"
                                        " | preceding::span[starts-with(@class,'info')][1]")
                        ved = texte_html(info[-1], [el]) if info else texte_html(el) + " " + (el.get("title") or "")
                        noter(site, occ, norm(re.sub(r"[-:]\s*$", "", norm(ved))), p)
        # --- le TEI : une entrée = un item qui porte ses renvois
        racine = etree.parse(f_tei).getroot()
        tei = collections.defaultdict(list)
        for it in racine.iter(TEI + "item"):
            renv = [c for c in it if c.tag == TEI + "list" and c.get("type") == "renvois"]
            directs = [c for c in it if c.tag == TEI + "ref"]
            if renv:
                cibles = [x.get("target") or "" for r in renv for x in r.iter(TEI + "ref")]
            elif directs and it.getparent().get("type") != "renvois":
                cibles = [x.get("target") or "" for x in directs]
            else:
                continue
            occ = {(y, int(n)) for c in cibles for y, n in OCC_TEI.findall(c)}
            txt = " ".join(norm("".join(c.itertext())) for c in it if c not in renv)
            tei[frozenset(occ)].append(set(mots(txt)))
        occ_site = set().union(*site.keys()) if site else set()
        occ_tei = set().union(*tei.keys()) if tei else set()
        aff_tei = collections.defaultdict(list)
        for k, v_ in tei.items():
            aff_tei[frozenset(a_aff(k))] += v_
        tous_aff_tei = a_aff(occ_tei)
        apparies, intitules, sans_pair, par_affaire = 0, [], [], 0
        for occ, (ved, page) in sorted(site.items(), key=lambda z: z[1][0]):
            cands = tei.get(occ)
            if cands is None and affaire:
                cands = aff_tei.get(frozenset(a_aff(occ)))
                if cands is not None:
                    par_affaire += 1
            if cands is not None:
                apparies += 1
                mv = [x for x in mots(ved) if not x.isdigit() and x not in ("occurrences", "occurrence")]
                if mv and max(sum(1 for x in mv if x in cand) / len(mv) for cand in cands) < 0.8:
                    intitules.append("%s (%s)" % (ved[:120], page))
            else:
                manque = sorted(a_aff(occ) - tous_aff_tei) if affaire else []
                sans_pair.append("%s — %d occurrence(s) (%s)%s" % (
                    ved[:120] or "(sans vedette)", len(occ), page,
                    " ; affaires absentes de l'index TEI : %s" % ", ".join(manque[:5]) if manque else ""))
        sortie.append({
            "famille": fam, "pages": len(pages), "entrees_site": len(site),
            "entrees_tei": sum(len(x) for x in tei.values()), "appariees": apparies,
            "sans_pair": sans_pair, "intitules_differents": intitules,
            "occ_site": len(occ_site), "occ_tei": len(occ_tei),
            "occ_manquantes": sorted(occ_site - occ_tei)[:50], "nb_occ_manquantes": len(occ_site - occ_tei),
            "nb_occ_en_trop": len(occ_tei - occ_site), "appariees_par_affaire": par_affaire,
            "aff_site": len(a_aff(occ_site)), "aff_tei": len(tous_aff_tei),
            "aff_manquantes": sorted(a_aff(occ_site) - tous_aff_tei)[:50],
            "nb_aff_manquantes": len(a_aff(occ_site) - tous_aff_tei)})
    return {"id": v["id"], "titre": v["titre"], "type": "mh", "familles": sortie}


def index_bellelay(v, a):
    def ligne(cellules, feuillets):
        return tuple(norm(c) for c in cellules[:5]) + (tuple(feuillets), norm(cellules[6]))

    site = collections.Counter()
    pages = sorted(glob.glob(v["pages"]))
    if not pages:
        raise FileNotFoundError("aucune page d’index : " + v["pages"])
    for p in pages:
        doc = lire_html(p)
        for tr in doc.xpath("//tr"):
            tds = tr.xpath("./td[contains(@class,'rowindex')]")
            if len(tds) != 7:
                continue
            fts = [(re.sub(r"\D", "", a_.get("href") or ""), norm(a_.text_content())) for a_ in tds[5].xpath(".//a")]
            site[ligne([texte_html(t) for t in tds], fts)] += 1
    racine = etree.parse(os.path.join(a.depots, v["tei"]), etree.XMLParser(huge_tree=True)).getroot()
    tei = collections.Counter()
    for row in racine.iter(TEI + "row"):
        if row.get("rend") != "index-entry":
            continue
        cs = [c for c in row if c.tag == TEI + "cell"]
        if len(cs) != 7:
            continue
        fts = [(re.sub(r"\D", "", r.get("target") or ""), norm("".join(r.itertext()))) for r in cs[5].iter(TEI + "ref")]
        tei[ligne(["".join(c.itertext()) for c in cs], fts)] += 1
    manquantes, en_trop = site - tei, tei - site
    par_incipit = collections.defaultdict(list)
    for k in tei:
        par_incipit[(k[0], k[2])].append(k)

    def dire(k):
        proches = par_incipit.get((k[0], k[2]), [])
        diff = ""
        if proches:
            noms = ("genre", "mode", "incipit", "précisions", "fête", "feuillets", "commentaire")
            d = [noms[i] + " « %s » / TEI « %s »" % (k[i], proches[0][i]) for i in range(7) if k[i] != proches[0][i]]
            diff = " — écart : " + " ; ".join(d)
        return "%s, %s, %s, %s%s" % (k[0], k[1] or "-", k[2], k[4], diff)

    return {"id": v["id"], "titre": v["titre"], "type": "bellelay", "pages": len(pages),
            "lignes_site": sum(site.values()), "lignes_tei": sum(tei.values()),
            "identiques": sum((site & tei).values()),
            "manquantes": [dire(k) for k in list(manquantes.elements())[:60]], "nb_manquantes": sum(manquantes.values()),
            "en_trop": [dire(k) for k in list(en_trop.elements())[:30]], "nb_en_trop": sum(en_trop.values())}


# ============================================================ rapport

def rapport(R, a, quand):
    L = ["# Fidélité de la rétroconversion HTML → TEI — %s" % quand.strftime("%d/%m/%Y %H:%M"), "",
         "TEI lus dans `%s` · fenêtre de %d mots · seuil %s %%" % (a.depots, a.fenetre, a.seuil), "",
         "## Texte", "",
         "| Volet | Pages mesurées | Mots du site | Vocabulaire retrouvé | Séquences retrouvées (%d mots) "
         "| Pages ≥ %s %% | Pages < 90 %% | Ordre respecté | Vocabulaire du TEI absent du site |" % (a.fenetre, a.seuil),
         "|---|---|---|---|---|---|---|---|---|"]
    textes = [r for r in R if "sequences" in r or ("erreur" in r and "familles" not in r and "type" not in r)]
    for r in textes:
        if "erreur" in r:
            L.append("| %s | — | — | — | — | — | — | — | %s |" % (r["id"], r["erreur"]))
            continue
        L.append("| %s | %d / %d | %s | %.2f %% | **%.2f %%** | %d | %d | %.2f %% | %.2f %% |" % (
            r["id"], r["mesurees"], r["pages"], format(r["mots"], ",").replace(",", " "), r["vocab"],
            r["sequences"], r["pages_seuil"], r["pages_90"], r["ordre"], r["tei_absent_du_site"]))
    L += ["", "*Vocabulaire* : mots de la page présents quelque part dans le TEI (mesure du 04/10). "
          "*Séquences* : mots couverts par une fenêtre de %d mots consécutifs retrouvée telle quelle dans le TEI "
          "(présence et ordre local). *Ordre respecté* : part des fenêtres qui se suivent dans le TEI dans "
          "l'ordre de la page (un paragraphe déplacé le fait baisser)." % a.fenetre, ""]
    for r in textes:
        if "erreur" in r:
            continue
        L += ["### %s" % r["titre"], "", "- TEI : %s" % ", ".join("`%s`" % x for x in r["tei"]),
              "- %d passage(s) non retrouvé(s), %d mot(s)" % (r["nb_passages"], r["mots_manquants"])]
        if r["pages_absentes"]:
            L.append("- **Pages presque absentes du TEI (< 50 %%)** : %s" % ", ".join("`%s`" % x for x in r["pages_absentes"][:30]))
        if r["sans_bloc"]:
            L.append("- Pages sans bloc de texte (`contenu` introuvable) : %d, ex. %s"
                     % (len(r["sans_bloc"]), ", ".join("`%s`" % x for x in r["sans_bloc"][:5])))
        if r["vides"]:
            L.append("- Pages au bloc vide : %d" % len(r["vides"]))
        if r["desordre"]:
            L.append("- Pages dont l'ordre diffère (< 98 %%) : %s" % ", ".join("`%s` %s %%" % (p, x) for x, p in r["desordre"][:15]))
        L += ["", "Pages les moins couvertes :", ""] + ["- `%s` : %.2f %% de %d mots" % (p, x, n) for x, p, n in r["plus_basses"]]
        L += ["", "Passages non retrouvés les plus longs :", ""] + ["- `%s` (%d mots) : « %s »" % (pg, n, x) for n, x, pg in r["passages_manquants"]]
        L.append("")
    L += ["## Index", ""]
    for r in R:
        if r.get("type") == "mh":
            L += ["### %s" % r["titre"], "",
                  "| Index | Entrées du site | Entrées du TEI | Appariées | dont par affaire (redites retirées) | Sans équivalent "
                  "| Vedette différente | Renvois (ancres) site / TEI | Affaires site / TEI | Affaires absentes du TEI |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for f in r["familles"]:
                if "erreur" in f:
                    L.append("| %s | %s |  |  |  |  |  |  |  |  |" % (f["famille"], f["erreur"]))
                    continue
                L.append("| %s | %d | %d | %d | %d | %d | %d | %d / %d | %d / %d | **%d** |" % (
                    f["famille"], f["entrees_site"], f["entrees_tei"], f["appariees"], f["appariees_par_affaire"],
                    len(f["sans_pair"]), len(f["intitules_differents"]), f["occ_site"], f["occ_tei"],
                    f["aff_site"], f["aff_tei"], f["nb_aff_manquantes"]))
            L += ["", "*Une entrée est appariée quand une entrée du TEI a exactement les mêmes renvois (ancres) ; à défaut, "
                  "les mêmes affaires : le TEI a retiré les redites, plusieurs renvois d'une même entrée vers une même "
                  "affaire. Une affaire absente du TEI est un renvoi réellement perdu.*", ""]
            for f in r["familles"]:
                if f.get("aff_manquantes"):
                    L.append("- **%s — affaires du site absentes de l'index TEI** : %s"
                             % (f["famille"], ", ".join("`%s`" % x for x in f["aff_manquantes"][:20])))
            for f in r["familles"]:
                for titre, cle_ in (("sans équivalent dans le TEI", "sans_pair"), ("vedette différente", "intitules_differents")):
                    if f.get(cle_):
                        L.append("- **%s — %d entrée(s) %s**, les premières :" % (f["famille"], len(f[cle_]), titre))
                        L += ["  - %s" % x for x in f[cle_][:a.detail]]
            L.append("")
        elif r.get("type") == "bellelay":
            L += ["### %s" % r["titre"], "",
                  "- %d pages moissonnées : **%d lignes** sur le site, **%d** dans le TEI, **%d identiques** "
                  "(genre, mode, incipit, précisions, fête, feuillets et leurs liens, commentaire)"
                  % (r["pages"], r["lignes_site"], r["lignes_tei"], r["identiques"]),
                  "- Lignes du site sans équivalent identique dans le TEI : %d" % r["nb_manquantes"]]
            L += ["  - %s" % x for x in r["manquantes"][:a.detail * 2]]
            L.append("- Lignes du TEI absentes du site : %d" % r["nb_en_trop"])
            L += ["  - %s" % x for x in r["en_trop"][:a.detail]]
            L.append("")
        elif "erreur" in r and r in [x for x in R if x not in textes]:
            L += ["### %s" % r["id"], "", "- %s" % r["erreur"], ""]
    os.makedirs(RAPPORTS, exist_ok=True)
    base = os.path.join(RAPPORTS, "fidelite_%s" % quand.strftime("%Y%m%d_%H%M"))
    open(base + ".md", "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(R, open(base + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=list)
    return base + ".md"


HABILLAGE_XPATH = ["//nav", "//header", "//footer", "//form", "//*[@id='menu']", "//*[@id='header']",
                   "//*[@id='footer']", "//*[contains(@class,'menu')]", "//*[contains(@class,'breadcrumb')]"]


def volet_etalon(coll, a):
    """Volet automatique d'un corpus qui a un TEI d'origine : les pages vivantes de la moisson de
    l'ancien site (service/moissonner_elec.py) contre les TEI de son dépôt. L'habillage est retiré
    deux fois : par les éléments de navigation courants (HABILLAGE_XPATH), puis par les lignes de
    texte présentes dans plus du tiers des pages (menus, bandeaux, pieds propres au site)."""
    sys.path.insert(0, os.path.join(ICI, "service"))
    from config import ETALON, depot_de, etalon_de
    dossier = os.path.join(ETALON, etalon_de(coll))
    fiche = os.path.join(dossier, "index.json")
    v = {"id": coll, "titre": "%s — pages de l'ancien site (moisson) contre le TEI" % coll,
         "pages": os.path.join(dossier, "pages"), "pages_liste": [], "contenu": "//body",
         "exclure": HABILLAGE_XPATH, "retirer": [], "tei": [os.path.join(depot_de(coll), "data", "**", "*.xml")]}
    if not os.path.isfile(fiche):
        return v
    index = json.load(open(fiche, encoding="utf-8"))
    pages = [os.path.join(dossier, x["fichier"]) for x in index.values()
             if str(x.get("fichier", "")).startswith("pages/") and not x.get("morte")]
    v["pages_liste"] = [p for p in pages if os.path.isfile(p)]
    compte = collections.Counter()
    for p in v["pages_liste"]:
        try:
            doc = lire_html(p)
        except Exception:
            continue
        if doc is None:
            continue
        exclus = [x for xp in HABILLAGE_XPATH for x in doc.xpath(xp)]
        lignes = {" ".join(mots(l)) for b in doc.xpath("//body") for l in texte_html(b, exclus).split("\n")}
        compte.update(l for l in lignes if l)
    seuil = max(3, len(v["pages_liste"]) // 3)
    v["retirer"] = sorted((l for l, n in compte.items() if n >= seuil), key=len, reverse=True)
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus à TEI d'origine, séparés par des virgules : volet automatique "
                    "tiré de la moisson de l'ancien site (à la place des volets de fidelite.json)")
    ap.add_argument("--config", default=os.path.join(ICI, "fidelite.json"))
    ap.add_argument("--depots", default=os.path.join(ICI, "depots"), help="dossier des clones (défaut : ./depots)")
    ap.add_argument("--volets", default="", help="identifiants de fidelite.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--fenetre", type=int, default=8, help="mots par fenêtre (défaut 8)")
    ap.add_argument("--seuil", type=float, default=99, help="taux de couverture d'une page jugée complète (défaut 99)")
    ap.add_argument("--seuil-vocabulaire", type=float, default=99, dest="seuil_vocab",
                    help="verdict : vocabulaire retrouvé minimal sur tout le volet (défaut 99 %%)")
    ap.add_argument("--seuil-sequences", type=float, default=97, dest="seuil_seq",
                    help="verdict : séquences retrouvées minimales sur tout le volet (défaut 97 %%)")
    ap.add_argument("--detail", type=int, default=15, help="lignes de détail par volet dans le rapport")
    a = ap.parse_args()
    conf = json.load(open(a.config, encoding="utf-8"))
    from service.config import ETALON
    for groupe in ("volets", "index"):
        for v in conf.get(groupe, []):
            pages = v.get("pages", "")
            if "{etalon}" in pages:
                v["pages"] = pages.replace("{etalon}", ETALON.replace("\\", "/"))
    choix = set(a.volets.split(",")) if a.volets else None
    if choix and a.coll:
        ap.error("utiliser --coll ou --volets séparément")
    if choix:
        inconnus = choix - {v["id"] for v in conf["volets"] + conf.get("index", [])}
        if inconnus:
            ap.error("volets inconnus : " + ", ".join(sorted(inconnus)))
    quand = datetime.datetime.now()
    R = []
    volets = [volet_etalon(c, a) for c in a.coll.split(",") if c] if a.coll else conf["volets"]
    for v in volets:
        if choix and v["id"] not in choix:
            continue
        print("\n=== %s" % v["titre"])
        r = volet_texte(v, a)
        R.append(r)
        if "erreur" in r:
            print("  " + r["erreur"])
        else:
            print("  %d pages, %d mots : vocabulaire %.2f %% ; séquences %.2f %% ; ordre %.2f %% ; %d page(s) < 90 %%"
                  % (r["mesurees"], r["mots"], r["vocab"], r["sequences"], r["ordre"], r["pages_90"]))
    for v in ([] if a.coll else conf.get("index", [])):
        if choix and v["id"] not in choix:
            continue
        print("\n=== %s" % v["titre"])
        try:
            r = index_mh(v, a) if v["type"] == "mh" else index_bellelay(v, a)
        except Exception as e:
            r = {"id": v["id"], "titre": v["titre"], "type": "erreur", "erreur": "%s : %s" % (type(e).__name__, e)}
            print("  " + r["erreur"])
        R.append(r)
        if r.get("type") == "mh":
            for f in r["familles"]:
                print("  %-12s %s" % (f["famille"], f.get("erreur") or
                      "%d entrées site / %d TEI, %d appariées (%d par affaire), %d sans équivalent ; affaires %d / %d, %d absentes du TEI"
                      % (f["entrees_site"], f["entrees_tei"], f["appariees"], f["appariees_par_affaire"], len(f["sans_pair"]),
                         f["aff_site"], f["aff_tei"], f["nb_aff_manquantes"])))
        elif r.get("type") == "bellelay":
            print("  %d lignes site / %d TEI, %d identiques, %d sans équivalent"
                  % (r["lignes_site"], r["lignes_tei"], r["identiques"], r["nb_manquantes"]))
    sortie = rapport(R, a, quand)
    print("\nRapport : %s" % sortie)
    # volets de texte : jugés sur les taux globaux ; les pages perdues (< 50 %) sont listées dans le
    # rapport, à relire, sans faire échouer (licences, pages mortes, menus de l'ancien site)
    for r in R:
        if "sequences" in r:
            print("  verdict %s : vocabulaire %.2f %% (seuil %s) ; séquences %.2f %% (seuil %s) ; pages perdues à relire : %s"
                  % (r["id"], r["vocab"], a.seuil_vocab, r["sequences"], a.seuil_seq,
                     ", ".join(r["pages_absentes"]) or "aucune"))
    echec_texte = any("sequences" in r and (r["vocab"] < a.seuil_vocab or r["sequences"] < a.seuil_seq)
                      for r in R)
    echec = echec_texte or any(r.get("type") == "erreur" for r in R) or any(r.get("nb_manquantes") for r in R) or \
        any(f.get("erreur") or f.get("nb_aff_manquantes") for r in R for f in r.get("familles", []))
    sys.exit(1 if echec else 0)


if __name__ == "__main__":
    main()
