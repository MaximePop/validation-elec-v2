"""Recette d'un corpus migre : tous les controles d'AVANT INGESTION et de RENDU, en une commande.

    python service/recette_corpus.py --paquet "<...>/_publish-christofle" --coll christofle
    python service/recette_corpus.py --paquet ... --coll ... --phase pre
    python service/recette_corpus.py --coll christofle --resources christofle_1437 --phase rendu

Phase « pre »   : ne lit que le paquet d'import sur disque + la conf du corpus. Aucun service requis.
Phase « rendu » : interroge l'API DoTS (8080) et, si Playwright est la, l'application (5173).

Sorties : logs/recette_<tag>.json et logs/recette_<tag>.md. Code de sortie 1 s'il reste un ecart.

Chaque controle rend un statut, et JAMAIS « OK » par defaut :
  OK      la mesure a ete faite et le temoin est atteint
  ECART   la mesure a ete faite et le temoin n'est pas atteint
  INFO    mesure faite, a lire par un humain (elle ne decide pas seule)
  N/V     non verifie : dependance absente, service eteint, expression non evaluable

Reference : dots-autopilot/VADEMECUM_MIGRATION_CORPUS.md (les numeros de section sont cites).
La table de conformite des metadonnees est derivee de la specification du projet
https://hackmd.io/ekxPGUMBS_yqMFDdfuKgWQ (relevee le 2026-09-22 : tableau de synthese +
Shapes Graph SHACL). Voir SPEC_DCT_REQUIS / SPEC_DCT plus bas.
"""
import argparse
import csv
import html as _html
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, OrderedDict

try:
    from lxml import etree
except ImportError:
    print("lxml est requis : pip install lxml")
    sys.exit(2)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import LOGS, SETTINGS, API, APPS, ETALON, SEARCH, ES, etalon_de   # noqa: E402

NCNAME = re.compile(r"^[A-Za-z_][\w.\-]*$")
AUTORITES = ["wikidata.org", "data.bnf.fr", "biblissima", "idref.fr"]   # ordre impose (§1.6)

# --- Specification DoTS Collection Endpoint, relevee le 2026-09-22 ------------------
# minCount du Shapes Graph SHACL : ce qui est REQUIS dans dts:dublinCore d'un document.
SPEC_DCT_REQUIS = ["dct:identifier", "dct:title", "dct:creator", "dct:publisher",
                   "dct:bibliographicCitation", "dct:description"]
SPEC_DCT_UNIQUE = ["dct:identifier", "dct:title", "dct:bibliographicCitation",
                   "dct:license", "dct:rights"]
# tableau de synthese : n° -> (dct, schema, statut, portee)
SPEC_DCT = OrderedDict([
    ("1",  ("dct:title", "schema:name", "Rec", "CD")),
    ("2",  ("dct:creator", "schema:author", "Rec", "CD")),
    ("3",  ("dct:created", "schema:dateCreated", "Rec", "D")),
    ("4",  ("dct:isVersionOf", "schema:exampleOfWork", "Opt", "D")),
    ("5",  ("dct:language", "schema:inLanguage", "Rec", "D")),
    ("6",  ("dct:contributor", "schema:editor", "Opt", "D")),
    ("7",  ("dct:source", "schema:isBasedOn", "Opt", "D")),
    ("8",  ("dct:publisher", "schema:publisher", "Rec", "CD")),
    ("9",  ("dct:issued", "schema:datePublished", "Rec", "CD")),
    ("10", ("dct:bibliographicCitation", "schema:creditText", "Rec", "D")),
    ("11", ("dct:coverage", "schema:temporalCoverage", "Opt", "D")),
    ("12", ("dct:description", "schema:description", "Opt", "CD")),
    ("13", ("dct:license", "schema:license", "Rec", "D")),
    ("14", ("dct:rights", "schema:usageInfo", "Rec", "D")),
    ("15", (None, "schema:funder", "Opt", "D")),
    ("17", ("dct:identifier", "schema:identifier", "Rec", "D")),
    ("18", (None, "schema:encoding", "Rec", "D")),
    ("19", ("dots:resourceIIIFManifest", "schema:associatedMedia", "Opt", "CD")),
    ("20", ("dct:relation", "schema:subjectOf", "Opt", "D")),
    ("21", ("dots:shortTitle", None, "Opt", "CD")),
    ("22", ("dcat:accessURL", None, "Opt", "CD")),
])
SPEC_URL = "https://hackmd.io/ekxPGUMBS_yqMFDdfuKgWQ"

R = []           # resultats
PAGES = {}       # (ressource, ref) -> HTML servi, telecharge une seule fois
TITRES = {}      # xml:id -> titre recalcule depuis le TEI du disque (compare en phase rendu)


def note(ident, section, titre, statut, message, detail=None):
    R.append({"id": ident, "section": section, "titre": titre, "statut": statut,
              "message": message, "detail": detail or []})
    marque = {"OK": "[ OK  ]", "ECART": "[ECART]", "INFO": "[info ]", "N/V": "[ n/v ]"}[statut]
    print("%s %-5s %-46s %s" % (marque, ident, titre[:46], message))


# ---------------------------------------------------------------- outils XML

# collect_ids=False : sinon lxml refuse de parser un fichier portant deux fois le meme xml:id
# (« ID x already defined ») et un doublon d'identifiant passerait pour un defaut de bien-formation.
PARSEUR = etree.XMLParser(collect_ids=False, huge_tree=True)


def sans_ns(chemin):
    """Arbre lxml dont les elements ont perdu leur espace de noms (les attributs xml: restent)."""
    t = etree.parse(chemin, PARSEUR)
    for el in t.getroot().iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    etree.cleanup_namespaces(t.getroot())
    return t


def est_note(n):
    return isinstance(n.tag, str) and n.tag.split("}")[-1] == "note"


def texte_hors_notes(el):
    """Texte d'un element, notes exclues -- ce que doit donner un citeData bien ecrit.

    itertext() de lxml rend des str ordinaires, pas les « smart strings » de xpath() :
    elles n'ont pas de getparent(). Il faut donc descendre l'arbre a la main pour savoir
    si l'on se trouve sous une <note>."""
    if el is None or est_note(el):
        return ""
    morceaux = []

    def marche(n, racine=False):
        if est_note(n):
            if not racine and n.tail:
                morceaux.append(n.tail)     # le texte qui suit la note, lui, compte
            return
        if n.text:
            morceaux.append(n.text)
        for f in n:
            marche(f)
        if not racine and n.tail:
            morceaux.append(n.tail)

    marche(el, racine=True)
    return re.sub(r"\s+", " ", "".join(morceaux)).strip()


def evalue(noeud, expr):
    """Evalue une XPath de refsDecl. Rend (valeur, mode) ; mode = 'exact', 'approche' ou None."""
    try:
        v = noeud.xpath(expr)
        if isinstance(v, list):
            v = " ".join(x if isinstance(x, str)
                         else ("".join(x.itertext()) if hasattr(x, "itertext") else str(x))
                         for x in v)
        return re.sub(r"\s+", " ", str(v)).strip(), "exact"
    except Exception:
        # XPath 2.0 (string-join, tokenize...) : lxml ne sait pas. Approximation par le <head>.
        if "head" in expr:
            return texte_hors_notes(noeud.find("head")), "approche"
        return None, None


# ================================================================ PHASE PRE

def pre(paquet, coll, conf):
    teis = []
    d_data = os.path.join(paquet, "data")
    d_meta = os.path.join(paquet, "metadata")

    # --- P01/P02 structure du paquet (§1.1) -----------------------------
    manquants = [d for d in ("data", "metadata", "transform")
                 if not os.path.isdir(os.path.join(paquet, d))]
    vides = [d for d in ("data", "metadata", "transform")
             if os.path.isdir(os.path.join(paquet, d)) and not os.listdir(os.path.join(paquet, d))]
    if manquants or vides:
        note("P01", "1.1", "structure du paquet d'import", "ECART",
             "manquants: %s ; vides: %s" % (manquants or "-", vides or "-"))
    else:
        note("P01", "1.1", "structure du paquet d'import", "OK",
             "data/ metadata/ transform/ presents et non vides")
    note("P02", "1.1", "README.md du paquet",
         "OK" if os.path.isfile(os.path.join(paquet, "README.md")) else "ECART",
         "present" if os.path.isfile(os.path.join(paquet, "README.md")) else "absent")

    # --- P03 depot GitHub (§1.1, §5.3) ----------------------------------
    # le dépôt GitHub ne porte pas toujours l'id du corpus (abrissel, editsdepacification, architecte…)
    try:
        from config import GITHUB, depot_de
        nom_gh = GITHUB.get(os.path.basename(depot_de(coll)), coll)
    except Exception:
        nom_gh = coll
    url = "https://github.com/chartes/%s.git" % nom_gh
    try:
        p = subprocess.run(["git", "ls-remote", "--exit-code", "-h", url],
                           capture_output=True, timeout=60)
        if p.returncode == 0:
            note("P03", "5.3", "depot chartes/%s" % coll, "OK", "le depot distant repond")
        else:
            note("P03", "5.3", "depot chartes/%s" % coll, "ECART",
                 "aucun depot distant : XSL, CSS et side-cars ne sont sauvegardes nulle part")
    except Exception as e:
        note("P03", "5.3", "depot chartes/%s" % coll, "N/V",
             "git indisponible ou sans reseau (%s)" % type(e).__name__)

    # --- P04/P05 encodage et bien-formation (§1.2, §1.5) ----------------
    fichiers = sorted(f for f in os.listdir(d_data)
                      if f.endswith(".xml")) if os.path.isdir(d_data) else []
    mauvais_utf8, mal_formes = [], []
    for f in fichiers:
        c = os.path.join(d_data, f)
        try:
            open(c, encoding="utf-8").read()
        except UnicodeDecodeError:
            mauvais_utf8.append(f)
        try:
            teis.append((f, sans_ns(c)))
        except Exception as e:
            mal_formes.append("%s : %s" % (f, e))
    note("P04", "1.2", "encodage UTF-8 de data/*.xml",
         "ECART" if mauvais_utf8 else ("OK" if fichiers else "N/V"),
         "%d fichier(s), %d non UTF-8" % (len(fichiers), len(mauvais_utf8)), mauvais_utf8)
    note("P05", "1.5", "bien-formation XML",
         "ECART" if mal_formes else ("OK" if fichiers else "N/V"),
         "%d mal forme(s)" % len(mal_formes), mal_formes)

    # --- P06/P07 unicite des identifiants, cibles internes (§1.4) -------
    for f, t in teis:
        ids = t.xpath("//@xml:id")
        doubles = [k for k, v in Counter(ids).items() if v > 1]
        cibles = [x.lstrip("#") for x in t.xpath("//@target|//@ref|//@corresp") if x.startswith("#")]
        morts = sorted(set(cibles) - set(ids))
        note("P06", "1.4", "xml:id uniques (%s)" % f, "ECART" if doubles else "OK",
             "%d xml:id, %d en double" % (len(ids), len(doubles)), doubles[:20])
        note("P07", "1.4", "cibles internes (%s)" % f, "INFO" if morts else "OK",
             "%d cible(s) interne(s), %d sans destination -- a expliquer AVANT, pas apres"
             % (len(cibles), len(morts)), morts[:20])

    # --- P08 resolvabilite de la ressource (§1.3) -----------------------
    for f, t in teis:
        rid = t.getroot().get("{http://www.w3.org/XML/1998/namespace}id")
        base = os.path.splitext(f)[0]
        if rid and NCNAME.match(rid):
            note("P08", "1.3", "ressource resolvable (%s)" % f, "OK",
                 "xml:id NCName = %s (regle 1 de findPath)" % rid)
        elif rid:
            note("P08", "1.3", "ressource resolvable (%s)" % f, "ECART",
                 "xml:id « %s » n'est pas un NCName" % rid)
        elif NCNAME.match(base):
            note("P08", "1.3", "ressource resolvable (%s)" % f, "INFO",
                 "aucun xml:id sur <TEI> : la resolution passera par le chemin, donc le document "
                 "doit etre stocke SANS extension dans la base (regle 2, §1.3)")
        else:
            note("P08", "1.3", "ressource resolvable (%s)" % f, "ECART",
                 "ni xml:id NCName ni nom de fichier exploitable : HTTP 500 sur tous les fragments")

    # --- P09 teiHeader (§1.6) -------------------------------------------
    for f, t in teis:
        h = t.find("teiHeader")
        if h is None:
            note("P09", "1.6", "teiHeader (%s)" % f, "ECART", "absent")
            continue
        attendus = OrderedDict([("fileDesc/titleStmt", "titleStmt"),
                                ("fileDesc/publicationStmt", "publicationStmt"),
                                ("fileDesc/sourceDesc", "sourceDesc"),
                                ("encodingDesc", "encodingDesc"),
                                ("profileDesc", "profileDesc"),
                                ("revisionDesc", "revisionDesc")])
        abs_ = [n for c, n in attendus.items() if h.find(c) is None]
        lic = h.findall(".//availability") + h.findall(".//licence")
        msg = "manquants: %s" % (", ".join(abs_) if abs_ else "aucun")
        if not lic:
            msg += " ; aucune <availability>/<licence>"
        note("P09", "1.6", "teiHeader complet (%s)" % f,
             "ECART" if (abs_ or not lic) else "OK", msg, abs_)

    # --- P10 ordre des autorites (§1.6) ---------------------------------
    for f, t in teis:
        tous = t.xpath("//teiHeader//@ref")
        refs = [r for r in tous if "http" in r]
        nones = [r for r in tous if r.strip().lower() == "none"]
        desordre = []
        for r in refs:
            rangs = [next((i for i, a in enumerate(AUTORITES) if a in u), 99)
                     for u in r.split() if u.startswith("http")]
            rangs = [x for x in rangs if x != 99]
            if rangs and rangs != sorted(rangs):
                desordre.append(r)
        st = "ECART" if (desordre or nones) else ("OK" if refs else "INFO")
        note("P10", "1.6", "autorites en ordre (%s)" % f, st,
             "%d @ref d'autorite, %d hors ordre Wikidata>BnF>Biblissima>IdRef, %d valeur(s) « None »"
             % (len(refs), len(desordre), len(nones)), (desordre + nones)[:10])

    # --- P11..P17 refsDecl (§2.1, §2.2) ---------------------------------
    unites = []
    for f, t in teis:
        rd = t.find(".//refsDecl")
        if rd is None:
            note("P11", "2.1", "refsDecl (%s)" % f, "ECART",
                 "aucun refsDecl : pas de structure de citation, donc pas de sommaire")
            continue
        defauts, sans_dct, sans_schema, longs, egal_type, notes_titre = [], [], [], [], [], []
        approches = [0]

        def marche(cs, ctx):
            m = cs.get("match") or "."
            try:
                noeuds = [n for c in ctx for n in c.xpath(m)]
            except Exception:
                noeuds = []
            unite = cs.get("unit") or "?"
            unites.append(unite)
            props = [cd.get("property") for cd in cs.findall("citeData")]
            if "dct:title" not in props:
                sans_dct.append("%s (%s)" % (unite, ", ".join(p for p in props if p) or "aucun citeData"))
            if "schema:name" not in props:
                sans_schema.append(unite)
            if cs.get("use") == "default":
                defauts.append(unite)
            cd = next((c for c in cs.findall("citeData") if c.get("property") == "dct:title"), None)
            expr = cd.get("use") if cd is not None else None
            litteral = bool(expr) and bool(re.match(r"^\s*'[^']*'\s*$|^\s*\"[^\"]*\"\s*$", expr))
            if expr:
                for n in noeuds[:400]:
                    v, mode = evalue(n, expr)
                    if mode is None:
                        continue
                    if mode == "approche":
                        approches[0] += 1
                    nid = n.get("{http://www.w3.org/XML/1998/namespace}id")
                    if nid and v:
                        TITRES[nid] = v
                    if v and len(v) > 110:
                        longs.append("%s: %d car." % (unite, len(v)))
                    # un titre litteral EGAL au citeType est voulu, pas un defaut
                    if v and v.strip() == unite.strip() and not litteral:
                        egal_type.append(unite)
                    h = n.find("head")
                    if (h is not None and h.findall(".//note")
                            and "ancestor::note" not in (cd.get("use") or "")):
                        notes_titre.append(unite)
            for f2 in cs.findall("citeStructure"):
                marche(f2, noeuds)
            return noeuds

        racines = rd.findall("citeStructure")
        blocs = [marche(cs, [t.getroot()]) for cs in racines]
        if len(racines) > 1:
            rang = {}
            for i, n in enumerate(t.getroot().iter()):
                rang[id(n)] = i
            suite = [rang.get(id(n), -1) for bloc in blocs for n in bloc]
            trie = suite == sorted(suite)
            note("P11", "2.1", "citeStructure : %d soeurs a la racine" % len(racines),
                 "OK" if trie else "ECART",
                 "l'ordre de navigation %s l'ordre du document (DoTS construit le registre "
                 "citeStructure par citeStructure)" % ("suit" if trie else "NE SUIT PAS"))
        else:
            note("P11", "2.1", "citeStructure en arbre", "OK",
                 "une seule racine : l'ordre du document est garanti")

        note("P12", "2.2", "citeData property=dct:title (%s)" % f,
             "ECART" if sans_dct else "OK",
             "%d niveau(x) sans dct:title -- le sommaire y affichera le citeType" % len(sans_dct),
             sans_dct)
        note("P13", "2.2", "citeData property=schema:name (%s)" % f,
             "INFO" if sans_schema else "OK",
             "%d niveau(x) sans schema:name (convention du chantier)" % len(sans_schema), sans_schema)
        note("P14", "2.2", "titres courts (%s)" % f, "ECART" if longs else "OK",
             "sur le TEI du DISQUE, donc ce que produira la prochaine ingestion : "
             "%d titre(s) de plus de 110 caracteres%s"
             % (len(longs), " (%d evalues par approximation)" % approches[0] if approches[0] else ""),
             longs[:10])
        note("P15", "2.2", "titre different du citeType (%s)" % f,
             "INFO" if egal_type else "OK",
             "%d unite(s) dont le titre calcule vaut le citeType -- legitime quand le <head> dit "
             "vraiment cela, suspect sinon (la regle dure est P12)" % len(set(egal_type)),
             sorted(set(egal_type)))
        note("P16", "2.2", "notes exclues du titre (%s)" % f,
             "ECART" if notes_titre else "OK",
             "%d niveau(x) dont le <head> porte une <note> sans [not(ancestor::note)]"
             % len(set(notes_titre)), sorted(set(notes_titre)))
        note("P17", "2.2", "identifiants stables (%s)" % f, "ECART" if defauts else "OK",
             "%d niveau(x) en use=\"default\" : identifiants r+node-id, instables a chaque reingestion"
             % len(defauts), defauts)

    # --- P18..P27 metadonnees (§4) --------------------------------------
    mapping = os.path.join(d_meta, "dots_metadata_mapping.xml")
    if not os.path.isfile(mapping):
        note("P18", "4.1", "dots_metadata_mapping.xml", "ECART",
             "absent : la collection s'affichera sous son identifiant nu")
        return teis, unites
    mt = etree.parse(mapping)
    fichiers_meta = set(os.listdir(d_meta))
    sources = set(re.sub(r"^\./", "", s) for s in mt.xpath("//@source"))
    absents = sorted(s for s in sources if s not in fichiers_meta)
    note("P18", "4.2", "@source du mapping = fichiers reels",
         "ECART" if absents else "OK",
         "%d source(s) declaree(s), %d introuvable(s) dans metadata/" % (len(sources), len(absents)),
         absents)

    for src in sorted(sources):
        p = os.path.join(d_meta, src)
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", newline="") as fh:
            lignes = list(csv.DictReader(fh, delimiter="\t"))
        cols = set(lignes[0].keys()) if lignes else set()
        voulues = set()
        for e in mt.iter():
            if not isinstance(e.tag, str) or re.sub(r"^\./", "", e.get("source") or "") != src:
                continue
            for x in [e] + list(e.iter()):
                v = (x.get("value") or "").strip()
                if v:
                    voulues.add(v)
        manque = sorted(voulues - cols)
        vides = []
        for i, l in enumerate(lignes, 2):
            for c in sorted(voulues & cols):
                if not (l.get(c) or "").strip():
                    vides.append("l.%d %s" % (i, c))
        note("P19", "4.3", "%s : colonnes et cellules" % src,
             "ECART" if (manque or vides) else "OK",
             "%d ligne(s) -- une par collection ET par sous-collection ; %d colonne(s) demandee(s) "
             "absente(s) ; %d cellule(s) vide(s)" % (len(lignes), len(manque), len(vides)),
             manque + vides[:20])

    regles = [(e, e.get("xpath")) for e in mt.iter()
              if isinstance(e.tag, str) and e.get("scope") == "document" and e.get("xpath")]
    vides, non_eval = [], []
    for e, xp in regles:
        nom = etree.QName(e).localname
        trouve = False
        for f, t in teis:
            try:
                v = t.xpath(xp)
            except Exception:
                non_eval.append("%s : %s" % (nom, xp))
                trouve = True
                break
            if isinstance(v, list):
                trouve = trouve or bool(v)
            elif isinstance(v, str):
                trouve = trouve or bool(v.strip())
            else:
                trouve = True
        if not trouve:
            vides.append("%s : %s" % (nom, xp))
    note("P20", "4.3", "regles scope=document non vides",
         "ECART" if vides else ("INFO" if non_eval else "OK"),
         "%d regle(s) ; %d systematiquement vide(s) ; %d non evaluable(s) par lxml (XPath 2.0)"
         % (len(regles), len(vides), len(set(non_eval))),
         vides[:15] + sorted(set(non_eval))[:10])

    sans_id = [f for f, t in teis
               if not t.getroot().get("{http://www.w3.org/XML/1998/namespace}id")]
    sur_xmlid = [xp for _, xp in regles if "/TEI/@xml:id" in xp]
    note("P21", "4.3", "aucune regle batie sur /TEI/@xml:id sans xml:id",
         "ECART" if (sans_id and sur_xmlid) else "OK",
         "%d TEI sans xml:id, %d regle(s) qui s'y appuient" % (len(sans_id), len(sur_xmlid)),
         sur_xmlid[:8])

    ids_chaine = [op.get("xpath") for op in
                  mt.xpath("//*[local-name()='objectProperty'][@name='@id']")
                  if "@ref" in (op.get("xpath") or "") and "tokenize" not in (op.get("xpath") or "")]
    note("P22", "4.3", "@id JSON-LD = premier URI",
         "ECART" if ids_chaine else "OK",
         "%d regle(s) @id prennent la chaine @ref entiere au lieu de tokenize(@ref)[1] : "
         "la decision « Wikidata en tete » reste alors sans effet" % len(ids_chaine),
         ids_chaine[:8])

    # --- P23/P24 le mapping doit etre ENGENDRE, pas ecrit a la main -----
    builder = os.path.join(HERE, "mapping_builder_ext.xq")
    brut = open(mapping, "rb").read()
    if not os.path.isfile(builder):
        note("P23", "4.3", "mapping engendre par le script", "N/V",
             "scripts/mapping_builder_ext.xq introuvable")
    elif b"mapping_builder" in brut or b"engendr" in brut:
        note("P23", "4.3", "mapping engendre par le script", "OK",
             "le fichier porte la trace de mapping_builder_ext.xq")
    else:
        note("P23", "4.3", "mapping engendre par le script", "INFO",
             "rien n'atteste que ce mapping vienne du generateur : le regenerer et comparer -- "
             "basex -b dirPath=<paquet> -b projectId=%s scripts/mapping_builder_ext.xq" % coll)
    if "documents_metadata.tsv" in fichiers_meta and "document.tsv" not in fichiers_meta:
        note("P24", "4.2", "nom du TSV de documents", "INFO",
             "le paquet porte documents_metadata.tsv ; mapping_builder_ext.xq lit metadata/document.tsv "
             "-- regenerer sans renommer produirait un mapping ampute de ses regles de document")

    # --- P25..P27 conformite a la specification (§4.1) ------------------
    pfxs = {"http://purl.org/dc/terms/": "dct", "https://schema.org/": "schema",
            "https://github.com/chartes/dots/": "dots", "http://www.w3.org/ns/dcat#": "dcat"}
    par_portee = {"document": set(), "collection": set()}
    for e in mt.iter():
        if not isinstance(e.tag, str) or e.get("scope") not in par_portee:
            continue
        q = etree.QName(e)
        pfx = pfxs.get(q.namespace or "", "")
        par_portee[e.get("scope")].add("%s:%s" % (pfx, q.localname) if pfx else q.localname)
    declarees = par_portee["document"] | par_portee["collection"]
    # le Shapes Graph SHACL vise dcterms:BibliographicResource, c'est-a-dire la notice de DOCUMENT :
    # une regle scope="collection" ne satisfait donc pas la contrainte.
    manquants_req = [x for x in SPEC_DCT_REQUIS if x not in par_portee["document"]]
    ailleurs = [x for x in manquants_req if x in par_portee["collection"]]
    note("P25", "4.1", "spec : proprietes REQUISES (SHACL, portee document)",
         "ECART" if manquants_req else "OK",
         "%d/%d declarees en scope=document ; manquent : %s%s"
         % (len(SPEC_DCT_REQUIS) - len(manquants_req), len(SPEC_DCT_REQUIS),
            ", ".join(manquants_req) or "aucune",
            " (dont %s declaree(s) seulement en scope=collection)" % ", ".join(ailleurs)
            if ailleurs else ""), manquants_req)
    manquants_rec = ["%s (%s)" % (n, d or s) for n, (d, s, st, sc) in SPEC_DCT.items()
                     if st == "Rec" and (not d or d not in declarees) and (not s or s not in declarees)]
    note("P26", "4.1", "spec : proprietes RECOMMANDEES",
         "INFO" if manquants_rec else "OK",
         "%d recommandation(s) non couverte(s) : %s"
         % (len(manquants_rec), ", ".join(manquants_rec) or "aucune"), manquants_rec)
    oeuvre = any(("isVersionOf" in x) or ("exampleOfWork" in x) for x in declarees)
    src_oeuvre = any(t.xpath("//teiHeader//titleStmt/title/@ref") for _, t in teis)
    note("P27", "4.1", "spec §4 : liage de l'oeuvre editee",
         "OK" if (oeuvre and src_oeuvre) else "INFO",
         "mapping: %s ; titleStmt/title/@ref dans le TEI: %s -- source attendue par la spec : "
         "/TEI/teiHeader/fileDesc/titleStmt/title/@ref ou les colonnes work_* du TSV ; "
         "decision en attente n°6 (Koha n'est pas une autorite d'oeuvre)"
         % ("oui" if oeuvre else "non", "oui" if src_oeuvre else "non"))

    # --- P28..P32 conf du corpus vs refsDecl (§2.4) ---------------------
    if conf:
        toc = conf.get("tableOfContentsSettings", {}) or {}
        ebt = toc.get("editByCiteType") or []
        inconnus = [c for c in ebt if c not in set(unites)]
        note("P28", "2.4", "editByCiteType inclus dans les unites du refsDecl",
             "ECART" if (inconnus or not ebt) else "OK",
             "%d citeType declare(s), %d inconnu(s) du refsDecl : %s"
             % (len(ebt), len(inconnus), ", ".join(inconnus) or "-"), inconnus)
        jamais = sorted(set(unites) - set(ebt))
        note("P29", "2.4", "unites sans page propre", "INFO",
             "%d unite(s) hors editByCiteType : leurs enfants seront replies ou rediriges vers "
             "elles (page blanche si l'unite n'est qu'une coquille) : %s"
             % (len(jamais), ", ".join(jamais[:12])), jamais)
        lvl = toc.get("editByLevel")
        note("P30", "2.4", "editByLevel superieur ou egal a 1",
             "OK" if (lvl or 0) >= 1 else "ECART",
             "editByLevel = %s (sans lui, aucun lien de resultat de recherche n'est construit)" % lvl)
        note("P31", "2.4", "tableOfContentDepth", "INFO",
             "tableOfContentDepth = %s -- doit couvrir la profondeur du refsDecl, sinon le sommaire "
             "masque les unites non editables" % toc.get("tableOfContentDepth"))
        note("P32", "2.4", "displayLeftToc",
             "OK" if toc.get("displayLeftToc") else "INFO",
             "displayLeftToc = %s : les lettres et unites d'index vont dans le sommaire de gauche, "
             "jamais dans la page" % toc.get("displayLeftToc"))
    else:
        note("P28", "2.4", "conf du corpus", "N/V", "%s.conf.json introuvable dans elec-settings" % coll)

    # --- P33..P36 XSL et side-cars (§5) ---------------------------------
    d_tr = os.path.join(paquet, "transform")
    if os.path.isdir(d_tr):
        xsls = [f for f in os.listdir(d_tr) if f.endswith(".xsl")]
        compagnons, defauts_xsl = set(), []
        for x in xsls:
            s = open(os.path.join(d_tr, x), encoding="utf-8", errors="replace").read()
            compagnons |= set(re.findall(r"document\(\s*['\"]([^'\"]+)['\"]", s))
            if 'indent="yes"' in s:
                defauts_xsl.append("%s : indent=\"yes\" (Vue soude les mots entre balises)" % x)
            if "<script" in s:
                defauts_xsl.append("%s : <script> (jamais execute dans un fragment Vue)" % x)
            if 'href=""' in s:
                defauts_xsl.append("%s : href=\"\" (route vers l'accueil)" % x)
        note("P33", "5.4", "feuille(s) XSL du corpus",
             "ECART" if defauts_xsl else ("OK" if xsls else "ECART"),
             "%d feuille(s), %d defaut(s) de forme" % (len(xsls), len(defauts_xsl)), defauts_xsl)
        absents = sorted(c for c in compagnons
                         if not os.path.isfile(os.path.join(d_tr, os.path.basename(c))))
        note("P34", "5.3", "side-cars lus par document()",
             "ECART" if absents else "OK",
             "%d fichier(s) compagnon(s) appele(s), %d absent(s) de transform/"
             % (len(compagnons), len(absents)), absents)
    else:
        note("P34", "5.3", "dossier transform/", "ECART", "absent du paquet")

    css = os.path.join(SETTINGS, coll, "assets", "css", "%s.customCss.css" % coll)
    if os.path.isfile(css):
        s = open(css, encoding="utf-8", errors="replace").read()
        eq = s.count("{") == s.count("}") and s.count("/*") == s.count("*/")
        mecs = [m for m in (".dots-target", ".bottom-toc") if m not in s]
        note("P35", "6.4", "CSS du corpus", "ECART" if (not eq or mecs) else "OK",
             "accolades/commentaires %s ; mecanismes transverses absents : %s"
             % ("equilibres" if eq else "DESEQUILIBRES", ", ".join(mecs) or "aucun"), mecs)
        note("P36", "6.3", "CSS scopee", "INFO" if "#main #article" not in s else "OK",
             "la customCss est injectee GLOBALEMENT : scoper sur #main #article "
             "(%s)" % ("scope present" if "#main #article" in s else "aucun #main #article trouve"))
    else:
        note("P35", "6.1", "CSS du corpus", "N/V", "%s introuvable" % os.path.basename(css))
    return teis, unites



# ============================================ parite, recherche, images

BALISE = re.compile(r"<[^>]+>")
COMMENTAIRE = re.compile(r"<!--.*?-->", re.S)
SCRIPT = re.compile(r"<(script|style)\b.*?</\1>", re.S | re.I)


def texte_brut(h):
    """Texte d'une page HTML. Les COMMENTAIRES sont retires : un passage commente par
    l'editeur n'est pas un texte perdu, c'est une desactivation (§9.3)."""
    h = COMMENTAIRE.sub(" ", h)
    h = SCRIPT.sub(" ", h)
    return _html.unescape(BALISE.sub(" ", h))


MOT = re.compile(r"[a-z]{6,}")


def mots(t):
    """Vocabulaire distinctif d'un texte : mots de six lettres ou plus, sans accents."""
    return set(MOT.findall(empreinte_mots(t)))


def empreinte_mots(t):
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z]+", " ", t)


def empreinte(t):
    """Reduite aux lettres et aux chiffres : la ponctuation et l'espacement different
    legitimement entre deux mises en page, le texte non."""
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", t)


def texte_servi(coll, resources, ids_par_res, plafond, refaire=False):
    """Empreinte de TOUT le texte servi du corpus, mise en cache sur disque."""
    cache = os.path.join(LOGS, "cache_servi_%s.txt" % coll)
    voulu = min(plafond, sum(len(v) for v in ids_par_res.values()))
    if not refaire and os.path.isfile(cache):
        tete = open(cache, encoding="utf-8").readline()
        m = re.match(r"# v2 unites=(\d+)", tete)
        # une meule constituee sur MOINS d'unites que demande produirait de fausses lacunes
        if m and int(m.group(1)) >= voulu:
            return open(cache, encoding="utf-8").read(), True
    morceaux, pris = [], 0
    for res in resources:
        for ref in ids_par_res.get(res, []):
            if pris >= plafond:
                break
            h = PAGES.get((res, ref))
            if h is None:
                try:
                    _, h = html_fragment(res, ref)
                except Exception:
                    continue
            # empreinte_mots GARDE les separateurs : R13 compare des VOCABULAIRES, et une
            # meule sans frontiere de mot ne rend aucun mot (mesure a 3,3 % le 2026-09-22).
            morceaux.append(empreinte_mots(texte_brut(h)))
            pris += 1
    t = " ".join(morceaux)
    os.makedirs(LOGS, exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        f.write("# v2 unites=" + str(pris) + chr(10))
        f.write(t)
    return t, False


def parite(coll, resources, ids_par_res, plafond, refaire=False):
    """R13..R15 — ce que l'ancien site publiait se retrouve-t-il dans ce qui est servi ?"""
    dossier = os.path.join(ETALON, etalon_de(coll))
    fiche = os.path.join(dossier, "index.json")
    if not os.path.isfile(fiche):
        note("R13", "9.3", "couverture du texte", "N/V",
             "aucun etalon moissonne pour %s : lancer scripts/moissonner_elec.py" % coll)
        return
    index = json.load(open(fiche, encoding="utf-8"))
    vivantes = [(u, v) for u, v in index.items()
                if str(v.get("fichier", "")).startswith("pages/") and not v.get("morte")]
    mortes = [u for u, v in index.items() if v.get("morte")]

    total_unites = sum(len(v) for v in ids_par_res.values())
    servi_texte, du_cache = texte_servi(coll, resources, ids_par_res, plafond, refaire)
    partiel = plafond < total_unites
    if len(servi_texte) < 500:
        note("R13", "9.3", "couverture du texte", "N/V",
             "le texte servi n'a pas pu etre reuni (%d signes)" % len(servi_texte))
        return

    # vocabulaire de l'habillage : les mots presents dans plus du tiers des pages du site
    # (bandeaux, menus, pieds) ne disent rien de l'edition et fausseraient le taux.
    voc_pages, textes = [], {}
    for u, v in vivantes:
        try:
            h = open(os.path.join(dossier, v["fichier"]), encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        m = mots(texte_brut(h))
        textes[u] = m
        voc_pages.append(m)
    if not voc_pages:
        note("R13", "9.3", "couverture du texte", "N/V", "aucune page lisible dans l'etalon")
        return
    freq = Counter()
    for m in voc_pages:
        freq.update(m)
    seuil = max(2, int(len(voc_pages) * .33))
    habillage = {w for w, n in freq.items() if n >= seuil}

    voc_servi = set(MOT.findall(empreinte_mots(servi_texte)))
    absentes, faibles, ignorees, taux_tous = [], [], 0, []
    para = re.compile(r"credit|licence|mention|presentation|a-propos|apropos|about|contact", re.I)
    para_absents = []
    for u, m in textes.items():
        propres = m - habillage
        if len(propres) < 20:        # page de navigation ou de sommaire : rien d'editorial a comparer
            ignorees += 1
            continue
        trouves = propres & voc_servi
        taux = len(trouves) / len(propres)
        taux_tous.append(taux)
        if taux < .10:
            absentes.append("%s (%.0f%%)" % (u, taux * 100))
            if para.search(u):
                para_absents.append(u)
        elif taux < .90:
            manquants = sorted(propres - voc_servi)[:6]
            faibles.append("%s (%.0f%%, ex. %s)" % (u, taux * 100, ", ".join(manquants)))
    moyen = sum(taux_tous) / len(taux_tous) if taux_tous else 0

    note("R13", "9.3", "couverture du texte contre l'etalon ELEC",
         "N/V" if partiel else ("ECART" if absentes else "OK"),
         "%d page(s) comparee(s), recouvrement moyen %.1f%% du vocabulaire propre ; "
         "%d page(s) sous 10%% (texte absent), %d entre 10 et 90%% (a regarder) "
         "[%d trop courtes, ignorees]%s%s"
         % (len(vivantes) - ignorees, moyen * 100, len(absentes), len(faibles), ignorees,
            " [cache]" if du_cache else "",
            "  -- MESURE INVALIDE : le texte servi n'a ete reuni que sur %d unites sur %d, "
            "relancer avec --plafond-couverture %d" % (plafond, total_unites, total_unites)
            if partiel else ""),
         absentes[:15] + faibles[:12])
    note("R14", "9.4", "volumetrie ELEC / DoTS", "INFO",
         "ancien site : %d page(s) vivante(s), %d morte(s) ; servi : %d unite(s)%s"
         % (len(vivantes), len(mortes), total_unites,
            " -- ces pages mortes de l'ancien site, le local les rend" if mortes else ""))
    note("R15", "9.4", "paratextes de l'ancien site",
         "ECART" if para_absents else "OK",
         "%d page(s) de paratexte sans equivalent servi" % len(para_absents), para_absents[:10])


def recherche(coll, resources, servi_echantillon, conf):
    """R16..R20 — la recherche existe-t-elle pour ce corpus ?"""
    debout = []
    for nom, url in (("Elasticsearch", ES), ("API dots-cli-es", SEARCH.rsplit("/api", 1)[0])):
        try:
            http(url, timeout=6)
            debout.append(nom)
        except Exception:
            pass
    if len(debout) < 2:
        note("R16", "8.1", "services de recherche", "N/V",
             "debout : %s -- lancer ES (9200) puis l'API branche dev (5003)"
             % (", ".join(debout) or "aucun"))
        return
    note("R16", "8.1", "services de recherche", "OK", "Elasticsearch et l'API repondent")

    def chercher(q, ids=None):
        u = "%s/search?query=%s&index=dots_document&page[size]=20" % (SEARCH, urllib.parse.quote(q))
        if ids:
            u += "&filter[resource_id]=" + urllib.parse.quote(",".join(ids))
        return jget(u, timeout=60)

    mots = re.findall(r"[A-Za-z\u00c0-\u00ff]{9,}", servi_echantillon)
    mot = mots[len(mots) // 2] if mots else None
    if not mot:
        note("R18", "8.2", "temoin positif", "N/V", "aucun mot long dans l'echantillon servi")
        return
    try:
        pos = chercher(mot, resources)
        neg = chercher("zzqxwvkjhbf", resources)
    except Exception as e:
        note("R18", "8.2", "temoins de recherche", "N/V", "%s : %s" % (type(e).__name__, e))
        return

    def compte(d):
        if isinstance(d, dict):
            for c in ("total", "totalItems", "count"):
                if isinstance(d.get(c), int):
                    return d[c]
            b = d.get("buckets") or []
            return sum(len(x.get("hits") or []) for x in b if isinstance(x, dict))
        return 0

    np, nn = compte(pos), compte(neg)
    note("R17", "8.2", "volumetrie indexee", "INFO",
         "« %s » rend %d resultat(s) sur %s" % (mot, np, ", ".join(resources)))
    note("R18", "8.2", "temoin positif ET temoin negatif",
         "ECART" if (np == 0 or nn > 0) else "OK",
         "present « %s » -> %d ; absent « zzqxwvkjhbf » -> %d (attendu : > 0 puis 0)"
         % (mot, np, nn))

    hors = set()

    def parcourir(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("resource_id", "resourceId") and isinstance(v, str) and v not in resources:
                    hors.add(v)
                parcourir(v)
        elif isinstance(o, list):
            for x in o:
                parcourir(x)
    parcourir(pos)
    note("R20", "8.3", "les resultats restent dans le corpus",
         "ECART" if hors else "OK",
         "%d ressource(s) etrangere(s) dans les resultats : %s"
         % (len(hors), ", ".join(sorted(hors)[:6]) or "aucune"))

    routes = [r.get("path") for r in ((conf or {}).get("customRoutes") or [])]
    note("R19", "8.3", "page /search declaree", "ECART" if "search" not in routes else "OK",
         "customRoutes : %s -- la page /search n'est PAS creee par searchConfig"
         % (", ".join(p for p in routes if p) or "aucune"))


def images(coll, app):
    """R21..R23 — les images et les fichiers joints du HTML servi."""
    if not PAGES:
        note("R21", "7.1", "images du HTML servi", "N/V", "aucun fragment sonde")
        return
    durs, srcs, joints = Counter(), set(), set()
    for h in PAGES.values():
        for src in re.findall(r'<img[^>]+src="([^"]+)"', h):
            if src.startswith(("http://", "https://")):
                durs[urllib.parse.urlparse(src).netloc] += 1
            elif not src.startswith("data:"):
                srcs.add(src)
        for href in re.findall(r'href="([^"]+\.(?:pdf|zip|docx?|xlsx?))"', h, re.I):
            joints.add(href)
    note("R21", "7.1", "aucun hote en dur dans un <img>",
         "ECART" if durs else "OK",
         "%d image(s) a URL absolue : %s -- une URL en dur marche sur dev et casse en local"
         % (sum(durs.values()), ", ".join("%s x%d" % kv for kv in durs.most_common(5)) or "aucune"))

    if not app:
        note("R22", "7.1", "les images sont servies en image/*", "N/V", "application eteinte")
    else:
        mauvaises = []
        # un src relatif se résout contre la page de lecture de dots-vue (/<corpus>/document/<ressource>),
        # comme dans le navigateur : « ../../images/x.jpg » vise /images/x.jpg, pas /../../images/x.jpg
        page = "%s/%s/document/ressource" % (app.rstrip("/"), coll)
        for src in sorted(srcs)[:40]:
            try:
                c, b = http(urllib.parse.urljoin(page, src), timeout=20)
                # 404 deguise : l'application rend son index.html en 200
                if c != 200 or b[:15].lstrip().lower().startswith(b"<!doctype") or len(b) < 200:
                    mauvaises.append("%s -> %d, %d octets" % (src, c, len(b)))
            except Exception as e:
                mauvaises.append("%s -> %s" % (src, type(e).__name__))
        note("R22", "7.1", "les images sont servies en image/*",
             "ECART" if mauvaises else "OK",
             "%d source(s) distincte(s) sondee(s), %d ne rendent pas une image"
             % (min(len(srcs), 40), len(mauvaises)), mauvaises[:10])

    memes = [j for j in joints if j.startswith("/") and not j.startswith("//")]
    note("R23", "7.4", "fichiers joints servis d'une autre origine",
         "ECART" if memes else "OK",
         "%d fichier(s) joint(s), %d de meme origine : le routeur les avale, ils ne s'ouvrent pas"
         % (len(joints), len(memes)), memes[:8])



def api_dts(coll, resources, ids_par_res):
    """R24..R26 — la surface de l'API DTS que les controles par corpus ne touchent pas."""
    # --- R24 : CHAQUE ressource repond ---------------------------------
    try:
        d = jget(API + "/collection?id=" + urllib.parse.quote(coll))
    except Exception as e:
        note("R24", "3.9", "chaque ressource repond", "N/V", "%s" % type(e).__name__)
        return
    # ressources des sous-collections comprises (le CJC range les siennes par auteur)
    from dts import ressources as ressources_de
    tous = [x for x in ressources_de(coll) if x]
    morts = []
    for r in tous:
        try:
            c, _ = http(API + "/navigation?resource=%s&down=1" % urllib.parse.quote(r), timeout=60)
            if c != 200:
                morts.append("%s -> %d" % (r, c))
        except urllib.error.HTTPError as e:
            morts.append("%s -> %d" % (r, e.code))
        except Exception as e:
            morts.append("%s -> %s" % (r, type(e).__name__))
    note("R24", "3.9", "chaque ressource de la collection repond",
         "ECART" if morts else ("OK" if tous else "N/V"),
         "%d ressource(s), %d qui ne repondent pas" % (len(tous), len(morts)), morts[:10])

    if not resources:
        return
    res = resources[0]
    unites = ids_par_res.get(res) or []
    if len(unites) < 4:
        note("R25", "3.9", "citation d'intervalle (start/end)", "N/V",
             "moins de 4 unites dans %s : pas d'intervalle a demander" % res)
    else:
        # trois unites consecutives d'un meme niveau, et une quatrieme comme temoin negatif
        try:
            nav = jget(API + "/navigation?resource=%s&down=-1" % urllib.parse.quote(res))
        except Exception as e:
            note("R25", "3.9", "citation d'intervalle (start/end)", "N/V", "%s" % type(e).__name__)
            nav = None
        if nav:
            par_niveau = {}
            for m in nav.get("member") or []:
                par_niveau.setdefault(m.get("level"), []).append(m.get("identifier"))
            # Un identifiant technique r<n> n'a pas d'xml:id dans le TEI, donc RIEN a emettre
            # dans le HTML : le chercher dans la sortie ferait un faux ecart. Preferer un
            # niveau dont les identifiants sont de vrais xml:id.
            propres = [v for v in par_niveau.values()
                       if len(v) >= 4 and not any(re.match(r"^r\d+$", x or "") for x in v[:4])]
            suite = propres[0] if propres else next(
                (v for v in par_niveau.values() if len(v) >= 4), None)
            technique = not propres and suite is not None
            if not suite:
                note("R25", "3.9", "citation d'intervalle (start/end)", "N/V",
                     "aucun niveau n'a 4 unites consecutives")
            else:
                a, b, c4 = suite[0], suite[2], suite[3]
                q = "resource=%s&start=%s&end=%s" % (urllib.parse.quote(res),
                                                     urllib.parse.quote(a), urllib.parse.quote(b))
                defauts = []
                try:
                    r1 = jget(API + "/navigation?" + q)
                    rendus = [x.get("identifier") for x in (r1.get("member") or [])]
                    if rendus != suite[0:3]:
                        defauts.append("navigation rend %s au lieu de %s" % (rendus[:5], suite[0:3]))
                except Exception as e:
                    defauts.append("navigation : %s" % type(e).__name__)
                if technique:
                    note("R25b", "3.9", "intervalle rendu par document", "N/V",
                         "les unites de ce niveau ont des identifiants techniques r<n> : "
                         "rien a chercher dans le HTML emis")
                else:
                    try:
                        # DoTS attend mediaType=html (text/html rend 404)
                        _, corps = http(API + "/document?" + q + "&mediaType=html",
                                        timeout=180)
                        t = corps.decode("utf-8", "replace")
                        absents = [u for u in suite[0:3] if u not in t]
                        if absents:
                            defauts.append("document n'emet pas %s" % absents)
                        # temoin negatif : la 4e unite ne doit PAS etre la
                        if c4 and c4 in t:
                            defauts.append("document deborde l'intervalle : %s est present" % c4)
                    except Exception as e:
                        defauts.append("document : %s" % type(e).__name__)
                note("R25", "3.9", "citation d'intervalle (start/end)",
                     "ECART" if defauts else "OK",
                     "%s..%s : %s" % (a, b, " ; ".join(defauts) or
                                      "navigation et document rendent exactement l'intervalle"),
                     defauts)

    # --- R26 : la remontee vers le parent -------------------------------
    try:
        d2 = jget(API + "/collection?id=%s&nav=parents" % urllib.parse.quote(res))
        annonces = d2.get("totalParents")
        rendus = [(m.get("@id") or m.get("identifier")) for m in (d2.get("member") or [])]
        ok = bool(rendus) and (annonces is None or len(rendus) == annonces)
        note("R26", "3.9", "collection?nav=parents",
             "OK" if ok else "ECART",
             "totalParents=%s, %d parent(s) rendu(s) : %s"
             % (annonces, len(rendus), ", ".join(str(x) for x in rendus[:4]) or "aucun"))
    except Exception as e:
        note("R26", "3.9", "collection?nav=parents", "N/V", "%s" % type(e).__name__)


# ================================================================ PHASE RENDU


# --- trace des requetes -------------------------------------------------
# Quand RECETTE_TRACE nomme un fichier, chaque appel a l'API y laisse une ligne :
# l'URL exacte, le code, la taille, la duree. C'est ce qu'il faut pour rejouer a la main
# une mesure qui surprend, ou pour voir qu'une sonde n'a jamais demande ce qu'on croyait.
_TRACE = os.environ.get("RECETTE_TRACE")


def _trace(url, code, taille, secondes, souci=""):
    if not _TRACE:
        return
    try:
        with open(_TRACE, "a", encoding="utf-8") as f:
            f.write("%s  %-4s %9s o  %6.2f s  %s%s%s"
                    % (time.strftime("%H:%M:%S"), code, taille, secondes, url,
                       ("   <- " + souci) if souci else "", chr(10)))
    except Exception:
        pass

def http(url, timeout=120):
    req = urllib.request.Request(url, headers={"Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, corps = r.getcode(), r.read()
    except Exception as e:
        _trace(url, getattr(e, "code", "ERR"), 0, time.time() - t0, type(e).__name__)
        raise
    _trace(url, code, len(corps), time.time() - t0)
    return code, corps


def jget(url, timeout=120):
    c, b = http(url, timeout)
    return json.loads(b.decode("utf-8"))


def html_fragment(res, ref, timeout=90):
    c, b = http(API + "/document?resource=%s&ref=%s&mediaType=html"
                % (urllib.parse.quote(res), urllib.parse.quote(ref)), timeout)
    return c, b.decode("utf-8", "replace")


def rendu(coll, resources, limite, tag, conf, plafond_couverture=1200):
    try:
        http(API + "/collection?id=" + urllib.parse.quote(coll), timeout=30)
    except Exception as e:
        note("R01", "3.9", "API DoTS", "N/V",
             "%s ne repond pas (%s) -- phase rendu impossible" % (API, type(e).__name__))
        return

    # --- R01 collection et sous-collections titrees (§4.4) --------------
    d = jget(API + "/collection?id=" + urllib.parse.quote(coll))
    titre = d.get("title") or (d.get("dublinCore") or {}).get("title")
    membres = d.get("member") or []
    nus = [m.get("@id") or m.get("identifier") for m in membres
           if not m.get("title") or m.get("title") == (m.get("@id") or m.get("identifier"))]
    note("R01", "4.4", "collection et sous-collections titrees",
         "ECART" if (not titre or titre == coll or nus) else "OK",
         "title = %r, %d membre(s), %d sous leur identifiant nu" % (titre, len(membres), len(nus)),
         [x for x in nus if x][:10])

    if not resources:
        # ressources des sous-collections comprises (le CJC range les siennes par auteur)
        from dts import ressources as ressources_de
        resources = [r for r in ressources_de(coll) if r]
    if not resources:
        note("R02", "3.9", "ressources", "N/V",
             "aucune ressource trouvee dans la collection : passer --resources")
        return

    ids_par_res = {}
    for res in resources:
        # --- R02/R03 navigation et titres (§2.2, §3.6) ------------------
        try:
            nav = jget(API + "/navigation?resource=%s&down=-1" % urllib.parse.quote(res))
        except Exception as e:
            note("R02", "3.9", "navigation (%s)" % res, "ECART", "%s" % e)
            continue
        m = nav.get("member") or []
        ids = [x.get("identifier") for x in m]
        ids_par_res[res] = [i for i in ids if i]
        techniques = [i for i in ids if i and re.match(r"^r\d+$", i)]
        titres = [(x.get("dublinCore") or {}).get("title") for x in m]
        sans_titre = [i for i, t in zip(ids, titres) if not t]
        trop_longs = [t for t in titres if t and len(t) > 110]
        note("R02", "3.6", "navigation (%s)" % res, "ECART" if techniques else "OK",
             "%d unite(s) ; %d identifiant(s) technique(s) r+node-id, instables a la reingestion"
             % (len(m), len(techniques)), techniques[:10])
        # --- R12 la base est-elle d'accord avec le paquet ? (§3, 2026-09-21) ---
        if TITRES:
            servis = {x.get("identifier"): (x.get("dublinCore") or {}).get("title") for x in m}
            communs = [i for i in servis if i in TITRES]
            divergents = [i for i in communs if (servis[i] or "").strip() != TITRES[i].strip()]
            note("R12", "3.6", "base d'accord avec le paquet (%s)" % res,
                 "ECART" if divergents else ("OK" if communs else "N/V"),
                 "%d unite(s) comparables ; %d titre(s) servis differents de ce que produit le TEI "
                 "du disque -- la base et le depot ne sont pas au meme etat, ne pas reingerer avant "
                 "d'avoir tranche" % (len(communs), len(divergents)),
                 ["%s : base=%r disque=%r" % (i, (servis[i] or "")[:60], TITRES[i][:60])
                  for i in divergents[:8]])

        note("R03", "2.2", "titres du sommaire (%s)" % res,
             "ECART" if (sans_titre or trop_longs) else "OK",
             "%d sans titre, %d de plus de 110 caracteres" % (len(sans_titre), len(trop_longs)),
             sans_titre[:8] + trop_longs[:5])

        # --- R04 fragment de niveau 2 ET de niveau 3 (§3.9) -------------
        niveaux = {}
        for x in m:
            lv = x.get("level")
            if lv is not None and lv not in niveaux:
                niveaux[lv] = x.get("identifier")
        for lv in (2, 3):
            ref = niveaux.get(lv)
            if not ref:
                note("R04", "3.9", "fragment de niveau %d (%s)" % (lv, res), "N/V",
                     "aucune unite de ce niveau dans la navigation")
                continue
            try:
                code, body = html_fragment(res, ref)
                ok = code == 200 and len(body) > 400
                note("R04", "3.9", "fragment de niveau %d (%s)" % (lv, res),
                     "OK" if ok else "ECART",
                     "%s -> HTTP %d, %d caracteres (la ressource entiere repond 200 meme quand "
                     "tous les fragments sont casses)" % (ref, code, len(body)))
            except Exception as e:
                note("R04", "3.9", "fragment de niveau %d (%s)" % (lv, res), "ECART",
                     "%s : %s" % (ref, e))

        # --- R05/R06/R21..R23 : un seul telechargement de l'echantillon -----
        # --limit 0 = TOUTES les unites. Pas de repli silencieux a 40 : un echantillon
        # qu'on n'a pas demande fait lire « 0 defaut » sur une partie jamais ouverte.
        tous_ids = [i for i in ids if i]
        echantillon = tous_ids if limite == 0 else tous_ids[:limite]
        rouges, legacy = Counter(), Counter()
        for ref in echantillon:
            try:
                _, s = html_fragment(res, ref)
            except Exception:
                continue
            PAGES[(res, ref)] = s
            for el in re.findall(r'<span class="error"><b style="color:red">&lt;([A-Za-z:]+)', s):
                rouges[el] += 1
            for h in re.findall(r'href="(https?://[^"]+)"', s):
                host = urllib.parse.urlparse(h).netloc
                if "enc.sorbonne.fr" in host:
                    legacy[host] += 1
        note("R05", "9.3", "balises TEI non traitees (%s)" % res,
             "ECART" if rouges else "OK",
             "%d unite(s) sondee(s), %d element(s) imprime(s) en rouge : %s"
             % (len(echantillon), sum(rouges.values()),
                ", ".join("%s x%d" % kv for kv in rouges.most_common(8)) or "aucun"),
             ["%s x%d" % kv for kv in rouges.most_common()])
        # Le piege du method="xml" se lit dans le HTML SERVI, pas dans le DOM : une fois la
        # page analysee par le navigateur, <span/> a deja avale ses freres et ne se voit plus.
        VOIDS = ("br", "hr", "img", "input", "meta", "link", "area", "col", "source")
        auto = Counter()
        for s_ in PAGES.values():
            for t in re.findall(r"<([a-zA-Z][\w:-]*)[^>]*/>", s_):
                if t.lower() not in VOIDS:
                    auto[t] += 1
        note("R27", "5.4", "aucun element auto-fermant dans le HTML servi (%s)" % res,
             "ECART" if auto else "OK",
             "%d element(s) <x/> non vides : %s -- l'analyseur HTML les lit comme une balise "
             "ouvrante et ils avalent leurs freres"
             % (sum(auto.values()),
                ", ".join("%s x%d" % kv for kv in auto.most_common(5)) or "aucun"),
             ["%s x%d" % kv for kv in auto.most_common()])

        note("R06", "9.3", "liens vers l'ancien site ELEC (%s)" % res,
             "ECART" if legacy else "OK",
             "%d lien(s) : %s" % (sum(legacy.values()),
                                  ", ".join("%s x%d" % kv for kv in legacy.most_common()) or "aucun"))

        # --- R07..R09 conformite de la notice servie (spec) -------------
        try:
            dd = jget(API + "/collection?id=" + urllib.parse.quote(res))
        except Exception:
            dd = {}
        dc = dd.get("dublinCore") or {}
        ext = dd.get("extensions") or {}
        present = set()
        for k in dc:
            present.add(k if ":" in k else "dct:" + k)
        for k in ext:
            present.add(k if ":" in k else "schema:" + k)
        manque_req = [p for p in SPEC_DCT_REQUIS if p not in present]
        note("R07", "4.1", "spec : notice servie (%s)" % res,
             "ECART" if manque_req else "OK",
             "dublinCore: %d cle(s), extensions: %d ; requis manquants : %s"
             % (len(dc), len(ext), ", ".join(manque_req) or "aucun"), manque_req)
        multiples = [p for p in SPEC_DCT_UNIQUE
                     if isinstance(dc.get(p.split(":")[1]), list) and len(dc[p.split(":")[1]]) > 1]
        note("R08", "4.1", "spec : proprietes a valeur unique (%s)" % res,
             "ECART" if multiples else "OK",
             ", ".join(multiples) or "aucune valeur multiple la ou la spec en veut une")
        colles = [k for k, v in list(dc.items()) + list(ext.items())
                  if isinstance(v, str) and re.search(r"[a-zà-ÿ][A-ZÀ-Ý]", v)]
        note("R09", "4.3", "noms composes colles (%s)" % res,
             "INFO" if colles else "OK",
             "%d valeur(s) suspecte(s), string-join manquant dans le mapping : %s"
             % (len(colles), ", ".join(colles[:6])), colles)

    # --- R24..R26 la surface de l'API DTS (§3.9) ------------------------
    api_dts(coll, resources, ids_par_res)

    # --- R13..R15 parite avec l'ancien site (§9.3, §9.4) ----------------
    parite(coll, resources, ids_par_res, plafond_couverture)

    # --- R21..R23 images et fichiers joints (§7) ------------------------
    app = None
    for a in APPS:
        try:
            http(a, timeout=6)
            app = a
            break
        except Exception:
            continue
    images(coll, app)

    # --- R16..R20 recherche (§8) ----------------------------------------
    echantillon_texte = " ".join(texte_brut(h) for h in list(PAGES.values())[:10])
    recherche(coll, resources, echantillon_texte, conf)

    if app is None:
        note("R10", "9.2", "verify_corpus.py : les 8 compteurs", "N/V",
             "l'application ne repond pas : %s" % " ni ".join(APPS))
    else:
        cmd = [sys.executable, os.path.join(HERE, "verify_corpus.py"),
               "--coll", coll, "--resources", ",".join(resources),
               "--limit", str(limite), "--tag", tag, "--app", app]
        j = os.path.join(LOGS, "verify_%s.json" % tag)
        c = os.path.join(LOGS, "verify_%s.csv" % tag)
        for f in (j, c):
            if os.path.isfile(f):
                os.remove(f)   # sinon un echec de sonde laisserait lire le rapport de la veille
        try:
            pr = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        except Exception as e:
            note("R10", "9.2", "verify_corpus.py : les 8 compteurs", "N/V", "%s" % e)
            pr = None
        if pr is not None:
            # le CSV porte UNE LIGNE PAR FRAGMENT ; le JSON ne porte que les fragments fautifs
            if not os.path.isfile(c):
                note("R10", "9.2", "verify_corpus.py : les 8 compteurs", "N/V",
                     "pas de logs/verify_%s.csv -- %s" % (tag, (pr.stderr or "")[-200:]))
            else:
                with open(c, encoding="utf-8", newline="") as fh:
                    lignes = list(csv.DictReader(fh))
                detail = json.load(open(j, encoding="utf-8")) if os.path.isfile(j) else []
                nav_err = [d for d in detail if "navigation_en_erreur" in d]
                injoignables = sum(1 for d in detail
                                   if any(("EXCEPTION Page.goto" in x) or ("ERR_CONNECTION" in x)
                                          for x in (d.get("console") or [])))
                totaux = Counter()
                for l in lignes:
                    for k in ("notes_sans_cible", "retours_sans_cible", "ancres_mortes",
                              "apparat_sans_texte", "img_erreur", "liens_racine_ou_inconnus",
                              "redirige", "erreurs_console"):
                        totaux[k] += int(l.get(k) or 0)
                if not lignes:
                    note("R10", "9.2", "verify_corpus.py : les 8 compteurs", "N/V",
                         "0 fragment sonde : la mesure n'a pas eu lieu")
                elif injoignables:
                    # une sonde qui n'atteint pas la page ne mesure rien : ses compteurs diraient
                    # « 100 %% de redirections » alors que l'application va tres bien.
                    note("R10", "9.2", "verify_corpus.py : les 8 compteurs", "N/V",
                         "%d/%d fragment(s) jamais atteints sur %s : rien n'a ete mesure"
                         % (injoignables, len(lignes), app))
                else:
                    mauvais = {k: v for k, v in totaux.items() if v}
                    note("R10", "9.2", "verify_corpus.py : les 8 compteurs",
                         "ECART" if (mauvais or nav_err) else "OK",
                         "%d fragment(s) ; %s%s"
                         % (len(lignes), "; ".join("%s=%d" % kv for kv in totaux.items()),
                            " ; %d navigation(s) en erreur" % len(nav_err) if nav_err else ""),
                         ["%s=%d" % kv for kv in mauvais.items()])

    # --- R11 affichage 390/768/1280/1500 (§6.6) -------------------------
    if app is None:
        note("R11", "6.6", "affichage responsive", "N/V", "application eteinte")
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        note("R11", "6.6", "affichage responsive", "N/V", "playwright absent")
        return
    debordements, consoles, non_mesures = [], [], []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            for w in (390, 768, 1280, 1500):
                pg = b.new_page(viewport={"width": w, "height": 900})
                # sans les « Warning: … » de React (Mirador) : bruit de la visionneuse
                pg.on("console", lambda msg: consoles.append(msg.text)
                      if msg.type == "error" and not msg.text.startswith("Warning:") else None)
                try:
                    pg.goto("%s/%s/document/%s" % (app, coll, resources[0]), timeout=120000)
                    # networkidle arrive AVANT le rendu du fragment : attendre le #article
                    # emis par la XSL, sinon on mesure la coquille de l'application.
                    pg.wait_for_selector("#article", state="attached", timeout=90000)
                    pg.wait_for_timeout(800)
                    sw, iw = pg.evaluate(
                        "[document.documentElement.scrollWidth, window.innerWidth]")
                    if sw - iw > 15:   # 14 px de barre de defilement ne sont pas un debordement
                        debordements.append("%dpx : scrollWidth %d > innerWidth %d" % (w, sw, iw))
                except Exception as e:
                    non_mesures.append("%dpx : %s" % (w, type(e).__name__))
                pg.close()
            b.close()
    except Exception as e:
        note("R11", "6.6", "affichage responsive", "N/V", "%s" % e)
        return
    if non_mesures:
        # une largeur ou le #article n'est jamais apparu n'a rien mesure : ne pas la dire bonne
        note("R11", "6.6", "affichage 390/768/1280/1500", "N/V",
             "%d largeur(s) sur 4 sans rendu du fragment : %s"
             % (len(non_mesures), "; ".join(non_mesures)), non_mesures)
    else:
        note("R11", "6.6", "affichage 390/768/1280/1500",
             "ECART" if (debordements or consoles) else "OK",
             "%d debordement(s), %d erreur(s) console" % (len(debordements), len(consoles)),
             debordements + consoles[:10])


# ================================================================ main

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paquet", help="dossier _publish-<corpus> (obligatoire en phase pre)")
    ap.add_argument("--coll", required=True, help="identifiant de collection DoTS")
    ap.add_argument("--resources", default="",
                    help="identifiants de ressource, separes par des virgules")
    ap.add_argument("--phase", default="tout", choices=["pre", "rendu", "tout"])
    ap.add_argument("--limit", type=int, default=40,
                    help="unites sondees par ressource ; 0 = TOUTES")
    ap.add_argument("--tag", default=None)
    ap.add_argument("--plafond-couverture", type=int, default=1200,
                    dest="plafond_couverture",
                    help="nombre maximal d'unites reunies pour la couverture du texte (R13)")
    a = ap.parse_args()
    tag = a.tag or a.coll

    conf = None
    cp = os.path.join(SETTINGS, "%s.conf.json" % a.coll)
    if os.path.isfile(cp):
        conf = json.load(open(cp, encoding="utf-8"))

    print("=" * 100)
    print("RECETTE  corpus=%s  phase=%s   (temoins : VADEMECUM_MIGRATION_CORPUS.md)"
          % (a.coll, a.phase))
    print("specification des metadonnees : %s" % SPEC_URL)
    print("=" * 100)

    if a.phase in ("pre", "tout"):
        if not a.paquet:
            note("P00", "1.1", "paquet d'import", "N/V", "--paquet non fourni : phase pre sautee")
        else:
            print("\n--- AVANT INGESTION " + "-" * 79)
            pre(a.paquet, a.coll, conf)
    if a.phase in ("rendu", "tout"):
        print("\n--- AU RENDU " + "-" * 86)
        rendu(a.coll, [r for r in a.resources.split(",") if r], a.limit, tag, conf,
              a.plafond_couverture)

    ecarts = [r for r in R if r["statut"] == "ECART"]
    nv = [r for r in R if r["statut"] == "N/V"]
    print("\n" + "=" * 100)
    print("BILAN : %d controle(s), %d ecart(s), %d non verifie(s), %d info"
          % (len(R), len(ecarts), len(nv), len([r for r in R if r["statut"] == "INFO"])))
    for e in ecarts:
        print("  ECART %-5s §%-4s %s -- %s" % (e["id"], e["section"], e["titre"], e["message"]))
    if nv:
        print("  non verifie : %s" % ", ".join(sorted(set(r["id"] for r in nv))))

    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, "recette_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
    with open(os.path.join(LOGS, "recette_%s.md" % tag), "w", encoding="utf-8") as f:
        f.write("# Recette %s\n\n" % a.coll)
        f.write("| statut | id | § | controle | resultat |\n|---|---|---|---|---|\n")
        for r in R:
            f.write("| %s | %s | %s | %s | %s |\n"
                    % (r["statut"], r["id"], r["section"], r["titre"],
                       r["message"].replace("|", "/")))
    print("Ecrit : logs/recette_%s.json et logs/recette_%s.md" % (tag, tag))
    sys.exit(1 if ecarts else 0)


if __name__ == "__main__":
    main()
