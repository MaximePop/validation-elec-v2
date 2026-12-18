"""Les contrôles qui manquaient : ceux qu'on mesure sans navigateur.

    python service/controles_manquants.py --coll arbrissel --paquet <dossier> --limit 0

Chacun couvre une case de `PROBLEMES_A_DETECTER.md` qui était jusqu'ici « jamais regardée ».
Les contrôles qui demandent un navigateur (vignette, menus, clic, lenteur d'interaction) sont
dans `controle_affichage.py`, qui ouvre déjà les pages : les refaire ici coûterait une seconde
passe pour rien.

    M01  n° 77   unités en double dans la navigation
    M02  n° 63   doublons dans le switcher de collections
    M03  n° 85   @maxCiteDepth d'accord avec le refsDecl
    M04  n° 49   compte des fac-similés : @facs du TEI contre ce que rend la page
    M05  n° 51   le paquet du dépôt est-il au même état que la base
    M06  n° 100  titre servi qu'on ne retrouve nulle part dans le TEI
    M07  n° 70   unités trop lentes (seuil explicite)
    M08  n° 64   registre de fragments : les identifiants sont-ils stables
    M09  n° 67   permalien affiché qui ne ramène pas à sa propre unité
    M10  n° 54   un résultat de recherche mène-t-il à sa page

RÈGLE. Un contrôle qui n'a pas pu mesurer rend N/V, jamais OK. Sortie :
`logs/manquants_<corpus>.json` (+ un résumé à l'écran).
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import LOGS, API, RECHERCHE, ES              # noqa: E402
SEUIL_LENT = 3.0          # secondes : au-delà, une unité est signalée
PARSEUR = etree.XMLParser(collect_ids=False, huge_tree=True, recover=True)
TEI = {"t": "http://www.tei-c.org/ns/1.0"}

R = []


def note(ident, titre, statut, message, detail=None):
    R.append({"id": ident, "titre": titre, "statut": statut,
              "message": message, "detail": detail or []})
    marque = {"OK": "[ OK  ]", "ECART": "[ECART]", "INFO": "[info ]", "N/V": "[ n/v ]"}[statut]
    print("%s %-5s %-44s %s" % (marque, ident, titre[:44], message[:110]))


def http(url, timeout=90, methode="GET"):
    req = urllib.request.Request(url, method=methode, headers={"Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.getcode(), r.read(), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, b"", time.time() - t0
    except Exception:
        return 0, b"", time.time() - t0


def jget(url, timeout=120):
    c, b, _ = http(url, timeout)
    if c != 200 or not b:
        raise RuntimeError("HTTP %s" % c)
    return json.loads(b.decode("utf-8"))


def texte_visible(h):
    """Le texte d'un fragment HTML, balises et scripts retirés."""
    h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", h)).strip()


def mots(t):
    return set(re.findall(r"[a-zà-öø-ÿ]{4,}", (t or "").lower()))


def aplati(t):
    """Meme normalisation des deux cotes d'une comparaison de titre : minuscules, ponctuation
    et espaces insecables ramenes a un espace simple, espaces multiples replies."""
    t = (t or "").replace(" ", " ").replace("’", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^\wà-öø-ÿ]+", " ", t.lower())).strip()


# ============================================================ M01 · n° 77

def unites_en_double(resources):
    total, doublons = 0, {}
    for res in resources:
        try:
            nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        except Exception as e:
            note("M01", "unités en double dans la navigation", "N/V",
                 "navigation de %s injoignable : %s" % (res, e))
            return
        ids = [m.get("identifier") for m in (nav.get("member") or []) if m.get("identifier")]
        total += len(ids)
        for i, n in collections.Counter(ids).items():
            if n > 1:
                doublons["%s/%s" % (res, i)] = n
    note("M01", "unités en double dans la navigation", "ECART" if doublons else "OK",
         "%d unité(s) ; %d identifiant(s) servis plusieurs fois" % (total, len(doublons)),
         ["%s x%d" % kv for kv in list(doublons.items())[:10]])


# ============================================================ M02 · n° 63

def switcher():
    try:
        d = jget("%s/collection" % API)
    except Exception as e:
        note("M02", "doublons dans le switcher de collections", "N/V",
             "/collection injoignable : %s" % e)
        return
    ids = [m.get("@id") or m.get("identifier") for m in (d.get("member") or [])]
    ids = [i for i in ids if i]
    doubles = {i: n for i, n in collections.Counter(ids).items() if n > 1}
    note("M02", "doublons dans le switcher de collections", "ECART" if doubles else "OK",
         "%d entrée(s) servies, %d en double" % (len(ids), len(doubles)),
         ["%s x%d" % kv for kv in doubles.items()])


# ============================================================ M03 · n° 85

def maxcitedepth(teis):
    if not teis:
        note("M03", "@maxCiteDepth d'accord avec le refsDecl", "N/V",
             "aucun TEI dans le paquet : rien à comparer")
        return
    ecarts, vus = [], 0
    for f in teis:
        try:
            t = etree.parse(f, PARSEUR)
        except Exception:
            continue
        for rd in t.getroot().iter("{%s}refsDecl" % TEI["t"]):
            declare = rd.get("maxCiteDepth")
            if declare is None:
                continue
            vus += 1

            def profondeur(n):
                fils = [x for x in n if x.tag == "{%s}citeStructure" % TEI["t"]]
                return 1 + max([profondeur(x) for x in fils] or [0]) if fils else 1

            racines = [x for x in rd if x.tag == "{%s}citeStructure" % TEI["t"]]
            reelle = max([profondeur(x) for x in racines] or [0])
            if str(reelle) != str(declare).strip():
                ecarts.append("%s : maxCiteDepth=%s, citeStructure imbriquée sur %d niveau(x)"
                              % (os.path.basename(f), declare, reelle))
    if not vus:
        note("M03", "@maxCiteDepth d'accord avec le refsDecl", "N/V",
             "aucun refsDecl ne porte @maxCiteDepth : rien à vérifier")
        return
    note("M03", "@maxCiteDepth d'accord avec le refsDecl", "ECART" if ecarts else "OK",
         "%d déclaration(s) lue(s), %d en désaccord" % (vus, len(ecarts)), ecarts[:10])


# ============================================================ M04 · n° 49

def facsimiles(teis, resources, limite):
    if not teis:
        note("M04", "compte des fac-similés (TEI contre page rendue)", "N/V",
             "aucun TEI dans le paquet : rien à comparer")
        return
    attendus = 0
    incomplet = False
    for f in teis:
        try:
            t = etree.parse(f, PARSEUR)
        except Exception:
            incomplet = True
            continue
        attendus += len(t.getroot().xpath("//*[@facs]"))
    if incomplet:
        note("M04", "compte des fac-similés (TEI contre page rendue)", "N/V",
             "au moins un TEI illisible, total inconnu")
        return
    if not attendus:
        note("M04", "compte des fac-similés (TEI contre page rendue)", "OK",
             "aucun @facs dans le TEI : il n'y a pas de fac-similé à rendre")
        return
    rendus, sondees = 0, 0
    for res in resources:
        try:
            nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        except Exception:
            incomplet = True
            continue
        ids = [m.get("identifier") for m in (nav.get("member") or []) if m.get("identifier")]
        if not ids or (limite and len(ids) > limite):
            incomplet = True
        for ref in (ids if limite == 0 else ids[:limite]):
            c, b, _ = http("%s/document?resource=%s&ref=%s&mediaType=html"
                           % (API, urllib.parse.quote(res), urllib.parse.quote(ref)), 120)
            if c != 200:
                incomplet = True
                continue
            sondees += 1
            h = b.decode("utf-8", "replace")
            rendus += len(re.findall(r'(?i)<(?:img|iframe)\b[^>]*|data-facs|class="[^"]*facs',  h))
    if not sondees:
        note("M04", "compte des fac-similés (TEI contre page rendue)", "N/V",
             "aucune unité n'a répondu : rien n'a été compté")
        return
    if incomplet:
        note("M04", "compte des fac-similés (TEI contre page rendue)", "N/V",
             "mesure partielle : %d composant(s) sur %d unité(s), total TEI de %d @facs non comparable"
             % (rendus, sondees, attendus))
        return
    manque = attendus - rendus
    note("M04", "compte des fac-similés (TEI contre page rendue)",
         "ECART" if manque > 0 else "OK",
         "%d @facs dans le TEI, %d composant(s) de fac-similé rendu(s) sur %d unité(s)"
         % (attendus, rendus, sondees))


# ============================================================ M05 · n° 51

def depot_contre_base(teis, resources, plafond=200000):
    """Le TEI du dépôt et ce que sert la base disent-ils le même texte ?"""
    if not teis:
        note("M05", "le dépôt est-il au même état que la base", "N/V",
             "aucun TEI dans le paquet : rien à comparer")
        return
    disque = set()
    for f in teis:
        try:
            disque |= mots(texte_visible(open(f, encoding="utf-8", errors="replace").read()))
        except Exception:
            pass
    # document?resource=X SANS ref ne rend que la page de garde : il faut parcourir les
    # unites, sinon on compare 200 ko de TEI a 9 ko de front et on annonce 5 % de couverture.
    servi = set()
    for res in resources:
        try:
            nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        except Exception:
            continue
        for m in (nav.get("member") or []):
            ref = m.get("identifier")
            if not ref:
                continue
            c, b, _ = http("%s/document?resource=%s&ref=%s&mediaType=html"
                           % (API, urllib.parse.quote(res), urllib.parse.quote(ref)), 180)
            if c == 200 and b:
                servi |= mots(texte_visible(b.decode("utf-8", "replace")))
    if not disque or not servi:
        note("M05", "le dépôt est-il au même état que la base", "N/V",
             "disque=%d mot(s), base=%d mot(s) : la comparaison n'a pas eu lieu"
             % (len(disque), len(servi)))
        return
    absents = disque - servi          # écrit sur le disque, jamais servi
    inedits = servi - disque          # servi, absent du disque
    part = 100.0 * len(disque & servi) / max(1, len(disque))
    note("M05", "le dépôt est-il au même état que la base",
         "ECART" if part < 90 else "OK",
         "%.1f %% du vocabulaire du dépôt se retrouve servi ; %d mot(s) du disque jamais "
         "servis, %d mot(s) servis absents du disque" % (part, len(absents), len(inedits)),
         ["disque seulement : " + ", ".join(sorted(absents)[:15]),
          "base seulement : " + ", ".join(sorted(inedits)[:15])])


# ============================================================ M06 · n° 100

def titres_a_la_main(teis, resources, limite):
    """Un titre servi qui ne se retrouve nulle part dans le TEI a été écrit à la main :
    il ne survivra pas au prochain rechargement du registre."""
    if not teis:
        note("M06", "titre servi introuvable dans le TEI", "N/V",
             "aucun TEI dans le paquet : rien à comparer")
        return
    # Il faut retirer les notes du TEI avant de comparer : un titre encode
    # « de frere Andre<note>...</note>, ou : comment... » est servi SANS la note — c'est le
    # comportement attendu du citeData. Sans ce retrait, tout titre coupe par une note serait
    # rapporte comme ecrit a la main.
    source = ""
    for f in teis:
        try:
            t = etree.parse(f, PARSEUR)
        except Exception:
            continue
        r = t.getroot()
        tags = {n.tag for n in r.xpath("//*[local-name()='note']") if isinstance(n.tag, str)}
        if tags:
            # with_tail=False : la note disparait, mais le texte qui la SUIT reste accroche
            # au titre. Retirer la queue couperait le titre en deux et ferait passer pour
            # « ecrit a la main » tout titre qui contient un appel de note.
            etree.strip_elements(r, *tags, with_tail=False)
        source += " " + " ".join(r.itertext())
    source = aplati(source)
    if not source.strip():
        note("M06", "titre servi introuvable dans le TEI", "N/V", "TEI illisible")
        return
    orphelins, vus = [], 0
    for res in resources:
        try:
            nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        except Exception:
            continue
        membres = nav.get("member") or []
        for m in (membres if limite == 0 else membres[:limite]):
            titre = ((m.get("dublinCore") or {}).get("title") or "").strip()
            if not titre or len(titre) < 8:
                continue
            vus += 1
            noyau = aplati(titre)
            if noyau and noyau not in source:
                orphelins.append("%s : %r" % (m.get("identifier"), titre[:70]))
    if not vus:
        note("M06", "titre servi introuvable dans le TEI", "N/V",
             "aucun titre servi assez long pour être comparé")
        return
    note("M06", "titre servi introuvable dans le TEI", "ECART" if orphelins else "OK",
         "%d titre(s) comparés, %d introuvable(s) dans le TEI du dépôt" % (vus, len(orphelins)),
         orphelins[:10])


# ============================================================ M07 · n° 70

def lenteur(coll):
    f = os.path.join(LOGS, "crawl_%s.json" % coll)
    if not os.path.isfile(f):
        note("M07", "unités plus lentes que %.0f s" % SEUIL_LENT, "N/V",
             "pas de logs/crawl_%s.json : la durée n'a pas été mesurée" % coll)
        return
    try:
        pages = json.load(open(f, encoding="utf-8")).get("pages") or []
    except Exception as e:
        note("M07", "unités plus lentes que %.0f s" % SEUIL_LENT, "N/V", str(e))
        return
    durees = [(p.get("ref"), p.get("duree") or 0) for p in pages]
    lentes = [(r, d) for r, d in durees if d > SEUIL_LENT]
    if not durees:
        note("M07", "unités plus lentes que %.0f s" % SEUIL_LENT, "N/V", "0 unité mesurée")
        return
    pire = max(d for _, d in durees)
    note("M07", "unités plus lentes que %.0f s" % SEUIL_LENT, "ECART" if lentes else "OK",
         "%d unité(s) sur %d dépassent %.0f s ; la plus lente : %.1f s"
         % (len(lentes), len(durees), SEUIL_LENT, pire),
         ["%s : %.1f s" % x for x in sorted(lentes, key=lambda x: -x[1])[:10]])


# ============================================================ M08 · n° 64

def registre_stable(resources):
    """Deux appels successifs doivent rendre les mêmes identifiants. Un identifiant de la
    forme r<nombre> est un node-id de BaseX : il change à la réingestion."""
    if not resources:
        note("M08", "registre de fragments stable", "N/V", "aucune ressource")
        return
    res = resources[0]
    try:
        a = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        b = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
    except Exception as e:
        note("M08", "registre de fragments stable", "N/V", "navigation injoignable : %s" % e)
        return
    ia = [m.get("identifier") for m in (a.get("member") or [])]
    ib = [m.get("identifier") for m in (b.get("member") or [])]
    techniques = [i for i in ia if i and re.match(r"^r\d+$", i)]
    if ia != ib:
        note("M08", "registre de fragments stable", "ECART",
             "deux appels successifs ne rendent pas les mêmes identifiants "
             "(%d puis %d unités) : le registre bouge tout seul" % (len(ia), len(ib)))
    else:
        note("M08", "registre de fragments stable", "ECART" if techniques else "OK",
             "%d unité(s), identiques d'un appel à l'autre ; %d identifiant(s) r+node-id, "
             "qui ne survivront pas à une réingestion" % (len(ia), len(techniques)),
             techniques[:10])


# ============================================================ M09 · n° 67

PERMA = re.compile(r'(?is)(permalien|url de cette page|adresse de cette page|citer cette)'
                   r'.{0,400}?href="([^"]+)"')


def permaliens(resources, limite):
    trouves, fautifs, sondees = 0, [], 0
    for res in resources:
        try:
            nav = jget("%s/navigation?resource=%s&down=-1" % (API, urllib.parse.quote(res)))
        except Exception:
            continue
        ids = [m.get("identifier") for m in (nav.get("member") or []) if m.get("identifier")]
        for ref in (ids if limite == 0 else ids[:limite]):
            c, b, _ = http("%s/document?resource=%s&ref=%s&mediaType=html"
                           % (API, urllib.parse.quote(res), urllib.parse.quote(ref)), 120)
            if c != 200:
                continue
            sondees += 1
            for _, href in PERMA.findall(b.decode("utf-8", "replace")):
                trouves += 1
                # un permalien doit désigner CETTE unité, et pas un serveur qui ferme
                if re.search(r"(?i)\.enc\.sorbonne\.fr|elec\.enc\.sorbonne", href):
                    fautifs.append("%s -> ancien site : %s" % (ref, href[:90]))
                elif urllib.parse.quote(ref, safe="") not in urllib.parse.quote(href, safe="") \
                        and ref not in href:
                    fautifs.append("%s -> ne contient pas son propre identifiant : %s"
                                   % (ref, href[:90]))
    if not sondees:
        note("M09", "permalien affiché qui ramène à sa propre unité", "N/V",
             "aucune unité n'a répondu")
        return
    if not trouves:
        note("M09", "permalien affiché qui ramène à sa propre unité", "OK",
             "aucun champ de permalien dans %d unité(s) : il n'y a rien à vérifier" % sondees)
        return
    note("M09", "permalien affiché qui ramène à sa propre unité",
         "ECART" if fautifs else "OK",
         "%d permalien(s) trouvés sur %d unité(s), %d fautif(s)"
         % (trouves, sondees, len(fautifs)), fautifs[:10])


# ============================================================ M10 · n° 54

def resultat_vers_sa_page(coll, resources):
    debout = []
    for nom, u in (("ES", ES), ("api-recherche", RECHERCHE + "/collection")):
        if http(u, 6)[0]:
            debout.append(nom)
    if len(debout) < 2:
        note("M10", "un résultat de recherche mène à sa page", "N/V",
             "debout : %s — lancer Elasticsearch (9200) puis l'API branchée dev (5003)"
             % (", ".join(debout) or "aucun"))
        return
    try:
        d = jget("%s/search?query=%s&index=dots_document&page[size]=5"
                 % (RECHERCHE, urllib.parse.quote(coll)))
    except Exception as e:
        note("M10", "un résultat de recherche mène à sa page", "N/V",
             "la recherche n'a pas répondu : %s" % e)
        return
    hits = d.get("member") or d.get("hits") or []
    if not hits:
        note("M10", "un résultat de recherche mène à sa page", "N/V",
             "aucun résultat pour %r : rien à suivre" % coll)
        return
    morts = []
    for h in hits[:5]:
        res = h.get("resource") or h.get("collection") or (resources[0] if resources else "")
        ref = h.get("ref") or h.get("identifier") or ""
        if not (res and ref):
            morts.append("résultat sans resource/ref exploitables : %s" % str(h)[:90])
            continue
        c, b, _ = http("%s/document?resource=%s&ref=%s&mediaType=html"
                       % (API, urllib.parse.quote(res), urllib.parse.quote(ref)), 90)
        if c != 200 or len(texte_visible(b.decode("utf-8", "replace"))) < 40:
            morts.append("%s/%s -> HTTP %s" % (res, ref, c))
    note("M10", "un résultat de recherche mène à sa page", "ECART" if morts else "OK",
         "%d résultat(s) suivis, %d qui ne mènent nulle part" % (min(5, len(hits)), len(morts)),
         morts[:10])


# ============================================================ main

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", required=True)
    ap.add_argument("--paquet", default="")
    ap.add_argument("--resources", default="")
    ap.add_argument("--limit", type=int, default=40, help="unités par ressource ; 0 = toutes")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    tag = a.tag or a.coll

    resources = [r for r in a.resources.split(",") if r]
    if not resources:
        try:
            d = jget("%s/collection?id=%s" % (API, urllib.parse.quote(a.coll)))
            # ressources des sous-collections comprises (le CJC range les siennes par auteur)
            from dts import ressources as ressources_de
            resources = [r for r in ressources_de(a.coll) if r]
        except Exception:
            resources = []

    teis = []
    if a.paquet:
        for d in ("data", "src"):
            teis += [f for f in glob.glob(os.path.join(a.paquet, d, "*.xml"))
                     if ".bak" not in os.path.basename(f)]

    print("=" * 100)
    print("CONTROLES MANQUANTS  corpus=%s  %d ressource(s)  %d TEI  %s"
          % (a.coll, len(resources), len(teis),
             datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    print("=" * 100)

    unites_en_double(resources)
    switcher()
    maxcitedepth(teis)
    facsimiles(teis, resources, a.limit)
    depot_contre_base(teis, resources)
    titres_a_la_main(teis, resources, a.limit)
    lenteur(a.coll)
    registre_stable(resources)
    permaliens(resources, a.limit)
    resultat_vers_sa_page(a.coll, resources)

    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, "manquants_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
    ec = [x for x in R if x["statut"] == "ECART"]
    nv = [x for x in R if x["statut"] == "N/V"]
    print("-" * 100)
    print("BILAN : %d controle(s), %d ecart(s), %d non verifie(s)" % (len(R), len(ec), len(nv)))
    print("Ecrit : logs/manquants_%s.json" % tag)


if __name__ == "__main__":
    main()
