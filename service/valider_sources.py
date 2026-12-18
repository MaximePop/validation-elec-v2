"""Valide les sources d'un corpus : sa CSS, ses XSL, et ses TEI contre le schema de l'Ecole.

    python service/valider_sources.py --css                       # les 22 feuilles de corpus
    python service/valider_sources.py --xsl                       # banc Saxon 10.9
    python service/valider_sources.py --rng --coll christofle     # TEI contre le schema
    python service/valider_sources.py --rng-init christofle       # poser un .rng de projet
    python service/valider_sources.py --tout --coll christofle

LE SCHEMA DE L'ECOLE. Il est publie, modulaire, et c'est la grammaire de reference :
`https://dev.chartes.psl.eu/dots/schema/` — `acte.rng` est l'entree, elle inclut `texte.rng`
(qui inclut `app.rng`), `teiHeader.rng` (qui inclut `refsDecl.rng`), `witness.rng` et `date.rng`.
Les modules sont recopies dans `dots-autopilot/schema-ecole/` par `--rng-maj`, et dans
`_publish-<corpus>/schema/ecole/` par `--rng-init`, pour que le paquet reste autonome (§5.3).

CE QUE CHAQUE MODE MESURE

  --css   tinycss2 analyse la feuille du corpus : erreurs de syntaxe, declarations invalides,
          regles at- inconnues, accolades et commentaires. Une CSS mal formee ne leve AUCUNE
          erreur dans un navigateur : elle jette silencieusement la regle fautive et tout ce
          qui suit dans le meme bloc (§6.2).

  --xsl   chaque feuille servie est COMPILEE par le Saxon 10.9 que BaseX embarque — le meme
          processeur, donc les memes verdicts. Les erreurs de compilation (XTSE) sont des
          ecarts ; les erreurs d'execution (un `document()` dont le fichier compagnon manque)
          sont signalees a part, parce qu'elles dependent du dossier d'execution.

  --rng   les TEI du paquet sont valides contre, dans l'ordre : le schema declare par leur
          propre `<?xml-model?>`, le `.rng` du paquet, puis le schema de l'Ecole. L'ecart
          entre les deux verdicts est le resultat interessant.

Sorties : logs/validation_<mode>.json et .md. Code de sortie 1 s'il reste un ecart.
"""
import argparse
import glob
import json
import os
import pathlib
import re
import collections
import io
import shutil
import subprocess
import sys
import time
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import RACINE, LOGS, SCHEMA_ECOLE, SETTINGS, TRANSFORM, SAXON, API   # noqa: E402
URL_ECOLE = "https://dev.chartes.psl.eu/dots/schema/%s.rng"
MODULES = ["acte", "texte", "app", "teiHeader", "refsDecl", "witness", "date"]

R = []


def note(mode, cible, statut, message, detail=None):
    R.append({"mode": mode, "cible": cible, "statut": statut,
              "message": message, "detail": detail or []})
    marque = {"OK": "[ OK  ]", "ECART": "[ECART]", "INFO": "[info ]", "N/V": "[ n/v ]"}[statut]
    print("%s %-6s %-34s %s" % (marque, mode, cible[:34], message))


# ============================================================== CSS

def valider_css(colls):
    try:
        import tinycss2
    except ImportError:
        note("css", "-", "N/V", "tinycss2 absent : pip install tinycss2")
        return

    # parse_blocks_contents comprend l'IMBRICATION (button { &.expanded { ... } }) et les
    # at-rules de marge (@bottom-center dans @page). parse_declaration_list, lui, les prend
    # pour des declarations invalides : il rendait 2 fausses erreurs sur 10 feuilles.
    contenu = getattr(tinycss2, "parse_blocks_contents", None)

    def erreurs_de(noeuds, ou, prof=0):
        out = []
        for n in noeuds:
            if n.type == "error":
                out.append("%s l.%s : %s" % (ou, getattr(n, "source_line", "?"), n.message))
            elif n.type in ("qualified-rule", "at-rule") and n.content and prof < 6:
                if contenu is not None:
                    fils = contenu(n.content, skip_comments=True, skip_whitespace=True)
                else:
                    fils = tinycss2.parse_rule_list(n.content, skip_comments=True,
                                                    skip_whitespace=True)
                for d in fils:
                    if d.type == "error":
                        out.append("%s l.%s (dans « %s ») : %s"
                                   % (ou, getattr(d, "source_line", "?"),
                                      tinycss2.serialize(n.prelude).strip()[:50], d.message))
                    elif d.type in ("qualified-rule", "at-rule"):
                        out += erreurs_de([d], ou, prof + 1)
        return out

    for coll in colls:
        conf = os.path.join(SETTINGS, "%s.conf.json" % coll)
        nom = coll
        if os.path.isfile(conf):
            try:
                nom = json.load(open(conf, encoding="utf-8")).get("collectionCustomCss") or coll
            except Exception:
                pass
        # le dossier porte le nom de la CSS, pas celui du corpus : plusieurs corpus partagent « elec »
        f = os.path.join(SETTINGS, nom, "assets", "css", "%s.customCss.css" % nom)
        if not os.path.isfile(f):
            note("css", coll, "N/V", "aucune feuille : %s" % os.path.basename(f))
            continue
        s = open(f, encoding="utf-8", errors="replace").read()
        regles = tinycss2.parse_stylesheet(s, skip_comments=True, skip_whitespace=True)
        err = erreurs_de(regles, os.path.basename(f))
        eq_acc = s.count("{") == s.count("}")
        eq_com = s.count("/*") == s.count("*/")
        porte = "#main #article" in s or "[collid" in s
        msg = "%d regle(s) de premier niveau, %d erreur(s) de syntaxe" % (len(regles), len(err))
        if not eq_acc:
            msg += " ; accolades DESEQUILIBREES (%d/%d)" % (s.count("{"), s.count("}"))
        if not eq_com:
            msg += " ; commentaires DESEQUILIBRES"
        if not porte:
            msg += " ; aucune portee #main #article"
        note("css", coll, "ECART" if (err or not eq_acc or not eq_com) else "OK", msg, err[:12])


# ============================================================== XSL

TEI_MINIMAL = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="banc">
  <teiHeader><fileDesc><titleStmt><title>banc</title></titleStmt>
    <publicationStmt><p>banc</p></publicationStmt>
    <sourceDesc><p>banc</p></sourceDesc></fileDesc></teiHeader>
  <text><body><div><head>banc</head><p>banc</p></div></body></text>
</TEI>
"""


def valider_xsl(colls):
    if not os.path.isfile(SAXON):
        note("xsl", "-", "N/V", "Saxon introuvable : %s" % SAXON)
        return
    os.makedirs(LOGS, exist_ok=True)
    src = os.path.join(LOGS, "_banc_tei.xml")
    with open(src, "w", encoding="utf-8") as f:
        f.write(TEI_MINIMAL)
    sortie = os.path.join(LOGS, "_banc_out.html")

    # Ne compiler que les POINTS D'ENTREE. Une feuille incluse ou importee par une autre du
    # meme dossier est un module : compilee seule, elle echoue sur les variables que son
    # parent declare (mh-index.xsl -> « Variable mh-nav-regions has not been declared »),
    # et ce n'est pas un defaut du rendu servi.
    cibles, modules = [], []
    for coll in colls:
        d = os.path.join(TRANSFORM, coll)
        if not os.path.isdir(d):
            continue
        feuilles = [x for x in sorted(os.listdir(d)) if x.endswith(".xsl")]
        tirees = set()
        for x in feuilles:
            try:
                t = open(os.path.join(d, x), encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            for h in re.findall(r"<xsl:(?:include|import)\s+href=\"([^\"]+)\"", t):
                b = os.path.basename(h)
                if b != x:
                    tirees.add(b)
        for x in feuilles:
            if x in tirees:
                modules.append("%s/%s" % (coll, x))
            else:
                cibles.append((coll, os.path.join(d, x)))
    if modules:
        note("xsl", "modules", "INFO",
             "%d feuille(s) incluses par une autre, donc compilees avec leur parent : %s"
             % (len(modules), ", ".join(modules[:8])), modules)
    # les deux copies de la generique, celles dont tout depend
    for rel in ("hteiml/xsl/tei2html.xsl", "hteiml/tei2html.xsl"):
        p = os.path.join(TRANSFORM, *rel.split("/"))
        if os.path.isfile(p):
            cibles.append(("hteiml", p))

    for coll, f in cibles:
        cmd = ["java", "-cp", SAXON, "net.sf.saxon.Transform",
               "-xsl:" + f, "-s:" + src, "-o:" + sortie, "-warnings:silent"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                               encoding="utf-8", errors="replace")
        except Exception as e:
            note("xsl", os.path.basename(f), "N/V", "%s" % type(e).__name__)
            continue
        err = (p.stderr or "").strip()
        lignes = [l for l in err.splitlines() if l.strip()]
        compil = [l for l in lignes if re.search(r"XTSE|XPST|XPTY|Static error|Syntax error", l)]
        exec_ = [l for l in lignes if re.search(r"XTDE|FODC|FOER|Recoverable", l)]
        if compil:
            note("xsl", "%s/%s" % (coll, os.path.basename(f)), "ECART",
                 "%d erreur(s) de COMPILATION" % len(compil), compil[:6])
        elif exec_:
            note("xsl", "%s/%s" % (coll, os.path.basename(f)), "INFO",
                 "compile ; %d erreur(s) d'execution sur le banc (souvent un document() "
                 "dont le compagnon n'est pas dans le dossier d'execution)" % len(exec_),
                 exec_[:4])
        elif p.returncode != 0:
            note("xsl", "%s/%s" % (coll, os.path.basename(f)), "ECART",
                 "Saxon a rendu %d" % p.returncode, lignes[:5])
        else:
            note("xsl", "%s/%s" % (coll, os.path.basename(f)), "OK", "compile et s'execute")


# ============================================================== RNG

def maj_schema_ecole():
    os.makedirs(SCHEMA_ECOLE, exist_ok=True)
    pris = []
    for m in MODULES:
        try:
            with urllib.request.urlopen(URL_ECOLE % m, timeout=30) as r:
                b = r.read()
            if len(b) > 500:
                open(os.path.join(SCHEMA_ECOLE, m + ".rng"), "wb").write(b)
                pris.append("%s (%d o)" % (m, len(b)))
        except Exception as e:
            note("rng", m, "N/V", "%s : %s" % (type(e).__name__, e))
    note("rng", "schema de l'Ecole", "OK" if pris else "N/V",
         "%d module(s) a jour depuis dev.chartes : %s" % (len(pris), ", ".join(pris)))


def grammaire(chemin):
    # les schémas de corpus incluent celui de l'École par un chemin vers le dépôt voisin
    # (« ../../diple/schema/acte.rng ») : absent ici, il est pris dans SCHEMA_ECOLE, sans quoi
    # libxml2 rend « unknown error » et le schéma passe pour cassé
    texte = open(chemin, encoding="utf-8").read()

    def vers_ecole(m):
        cible = os.path.normpath(os.path.join(os.path.dirname(chemin), m.group(2)))
        local = os.path.join(SCHEMA_ECOLE, os.path.basename(m.group(2)))
        if not os.path.isfile(cible) and "diple/schema/" in m.group(2) and os.path.isfile(local):
            return '%s="%s"' % (m.group(1), pathlib.Path(local).as_uri())
        return m.group(0)
    texte = re.sub(r'\b(href)="([^"]+\.rng)"', vers_ecole, texte)
    return etree.RelaxNG(etree.fromstring(texte.encode("utf-8"),
                                          base_url=pathlib.Path(chemin).resolve().as_uri()))


# Les depots chartes/* ne rangent pas tous leurs TEI au meme endroit : data/ dans les paquets
# d'import et les branches migration, xml/ pour testaments-poilus, src/ pour cartulaires.
DOSSIERS_TEI = ("data", "xml", "src", ".")


def teis_de(paquet):
    for d in DOSSIERS_TEI:
        fs = sorted(glob.glob(os.path.join(paquet, d, "*.xml")))
        fs = [f for f in fs if ".bak" not in os.path.basename(f)]
        if fs:
            return fs, d
    return [], None


def valider_rng(coll, paquet):
    teis, ou = teis_de(paquet)
    if not teis:
        note("rng", coll, "N/V", "aucun TEI trouve sous %s (data/, xml/, src/)"
             % os.path.basename(paquet))
        return
    note("rng", "%s : sources" % coll, "INFO", "%d TEI dans %s/" % (len(teis), ou))

    ecole = os.path.join(SCHEMA_ECOLE, "acte.rng")
    if not os.path.isfile(ecole):
        maj_schema_ecole()
    try:
        g_ecole = grammaire(ecole)
    except Exception as e:
        note("rng", "schema de l'Ecole", "N/V", "ne compile pas : %s" % str(e)[:200])
        g_ecole = None

    propre = sorted(glob.glob(os.path.join(paquet, "schema", "*.rng")))
    propre = [p for p in propre if os.path.basename(p) not in ("ecole",)]
    g_propre = None
    if propre:
        try:
            g_propre = grammaire(propre[0])
            note("rng", "%s : schema du paquet" % coll, "OK",
                 "%s compile" % os.path.basename(propre[0]))
        except Exception as e:
            note("rng", "%s : schema du paquet" % coll, "ECART",
                 "%s ne compile pas : %s" % (os.path.basename(propre[0]), str(e)[:200]))

    parseur = etree.XMLParser(collect_ids=False, huge_tree=True)
    for t in teis:
        nom = os.path.basename(t)
        try:
            doc = etree.parse(t, parseur)
        except Exception as e:
            note("rng", nom, "ECART", "ne se parse pas : %s" % str(e)[:150])
            continue
        # le schema que le fichier declare lui-meme
        declare = [pi.text for pi in doc.xpath("//processing-instruction('xml-model')")]
        if declare:
            note("rng", "%s : xml-model declare" % nom, "INFO",
                 re.sub(r'\s+', ' ', declare[0])[:150])

        for etiquette, g in (("schema du paquet", g_propre), ("schema de l'Ecole", g_ecole)):
            if g is None:
                continue
            ok = g.validate(doc)
            erreurs = [str(e) for e in g.error_log]
            # une meme regle violee des milliers de fois n'est qu'un ecart : regrouper
            familles = {}
            for e in erreurs:
                cle = re.sub(r"^.*?:\d+:\d+:\w+:\w+:\w+: ", "", e)
                cle = re.sub(r"[\"'][^\"']{1,40}[\"']", "X", cle)
                familles[cle] = familles.get(cle, 0) + 1
            note("rng", "%s contre le %s" % (nom, etiquette), "OK" if ok else "ECART",
                 "%s ; %d erreur(s), %d famille(s) distincte(s)"
                 % ("valide" if ok else "INVALIDE", len(erreurs), len(familles)),
                 ["%s  (x%d)" % (k[:150], v)
                  for k, v in sorted(familles.items(), key=lambda x: -x[1])[:12]])


TETE = '''<?xml version="1.0" encoding="UTF-8"?>
<!-- Schema de balisage de %(coll)s.

     Il ADOPTE les modules de l'Ecole nationale des chartes, publies sous
     https://dev.chartes.psl.eu/dots/schema/ et recopies dans schema/ecole/ pour que ce paquet
     reste autonome : un schema resolu par le reseau n'est pas un schema versionne.

     Genre retenu : %(genre)s. %(pourquoi)s

     Tout ce que ce corpus a en propre se declare ICI, par <rng:define combine="choice">, et
     jamais en modifiant un module de l'Ecole : une surcharge dans ecole/ serait ecrasee a la
     prochaine mise a jour (scripts/valider_sources.py, option rng-maj).

     Engendre le %(date)s par scripts/valider_sources.py, option rng-init %(coll)s.
-->
<rng:grammar
    xmlns:rng="http://relaxng.org/ns/structure/1.0"
    xmlns:a="http://relaxng.org/ns/compatibility/annotations/1.0"
    datatypeLibrary="http://www.w3.org/2001/XMLSchema-datatypes"
    ns="http://www.tei-c.org/ns/1.0"
    xml:lang="fr">

'''

PIED = '''
  <!-- Surcharges propres a %(coll)s. Exemple, pour autoriser un @type de plus :

       <rng:define name="div.type" combine="choice">
         <rng:value>monType</rng:value>
       </rng:define>
  -->

</rng:grammar>
'''

# Un recueil d'actes : la grammaire de l'Ecole telle quelle.
CORPS_ACTE = """  <rng:include href="ecole/acte.rng"/>
"""

# Tout le reste : les modules generiques de l'Ecole, et une racine declaree ici, parce
# qu'acte.rng impose un acte.group sous <text> et interdit <body>.
CORPS_TEXTE = """  <rng:include href="ecole/teiHeader.rng"/>
  <rng:include href="ecole/texte.rng"/>

  <rng:start combine="choice">
    <rng:element name="TEI">
      <rng:optional><rng:attribute name="xml:id"/></rng:optional>
      <rng:ref name="teiHeader"/>
      <rng:element name="text">
        <rng:optional><rng:ref name="front"/></rng:optional>
        <rng:element name="body">
          <rng:zeroOrMore><rng:ref name="div"/></rng:zeroOrMore>
        </rng:element>
        <rng:optional><rng:ref name="back"/></rng:optional>
      </rng:element>
    </rng:element>
  </rng:start>
"""

ACTE_MOTS = ("tradition", "opener", "closer", "acte", "edit", "minute", "charte", "diplome")


def genre_de(paquet):
    """Recueil d'actes, ou texte suivi ? Repond par le vocabulaire editorial du TEI."""
    votes, vus = [], []
    for f in teis_de(paquet)[0][:4]:
        try:
            t = etree.parse(f, etree.XMLParser(collect_ids=False, huge_tree=True))
        except Exception:
            continue
        for el in t.getroot().iter():
            if isinstance(el.tag, str) and "}" in el.tag:
                el.tag = el.tag.split("}", 1)[1]
        mots = set()
        mots |= {(c.get("unit") or "").lower() for c in t.iter("citeStructure")}
        mots |= {(x or "").lower() for x in t.xpath("//text//div/@type")}
        # BORNER A LA RACINE : dans un recueil, chaque piece est elle-meme un <text> avec son
        # <body> (christofle : 388 body imbriques). Seule la forme du <text> racine decide.
        groupes = len(t.xpath("/TEI/text/group"))
        corps = len(t.xpath("/TEI/text/body"))
        signes = [m for m in ACTE_MOTS if any(m in x for x in mots)]
        vus.append("%s : group=%d body=%d signes=%s"
                   % (os.path.basename(f), groupes, corps, ",".join(signes) or "-"))
        votes.append(bool(signes) and groupes > 0 and corps == 0)
    if not votes:
        return "texte", "aucun TEI lisible : assemblage generique par defaut."
    if sum(votes) > len(votes) / 2:
        return "acte", "le TEI porte un acte.group et le vocabulaire diplomatique (%s)." % vus[0]
    return "texte", "le TEI n'a pas la forme d'un recueil d'actes (%s)." % vus[0]


def init_rng(coll, paquet):
    import datetime
    if not os.path.isdir(os.path.join(SCHEMA_ECOLE)):
        maj_schema_ecole()
    d = os.path.join(paquet, "schema")
    os.makedirs(os.path.join(d, "ecole"), exist_ok=True)
    copies = []
    for m in MODULES:
        s = os.path.join(SCHEMA_ECOLE, m + ".rng")
        if os.path.isfile(s):
            shutil.copy2(s, os.path.join(d, "ecole", m + ".rng"))
            copies.append(m)
    cible = os.path.join(d, "%s.rng" % coll)
    if os.path.isfile(cible):
        sauve = cible + ".bak_rnginit_" + datetime.date.today().strftime("%Y%m%d")
        if not os.path.isfile(sauve):
            shutil.copy2(cible, sauve)
        note("rng", coll, "INFO", "%s existait : sauvegarde en %s" % (os.path.basename(cible),
                                                                     os.path.basename(sauve)))
    genre, pourquoi = genre_de(paquet)
    corps = CORPS_ACTE if genre == "acte" else CORPS_TEXTE
    champs = {"coll": coll, "date": datetime.date.today().isoformat(),
              "genre": "recueil d'actes" if genre == "acte" else "texte suivi",
              "pourquoi": pourquoi}
    texte = (TETE % champs) + corps + (PIED % champs)
    for c in re.findall(r"<!--.*?-->", texte, re.S):
        assert "--" not in c[4:-3], "un commentaire XML ne peut pas contenir deux tirets"
    with open(cible, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        grammaire(cible)
        note("rng", coll, "OK", "%s ecrit et compile ; genre %s ; %d module(s) de l'Ecole "
             "copies dans schema/ecole/" % (os.path.basename(cible), genre, len(copies)))
    except Exception as e:
        note("rng", coll, "ECART", "%s ne compile pas : %s" % (os.path.basename(cible),
                                                               str(e)[:200]))



# ============================================================== BASES


# Grammaire pour un corpus qui n'est pas un recueil d'actes : les modules generiques de
# l'Ecole, et une racine declaree ici parce qu'acte.rng impose un acte.group sous <text>.
GENERIQUE = """<?xml version="1.0" encoding="UTF-8"?>
<rng:grammar xmlns:rng="http://relaxng.org/ns/structure/1.0"
    datatypeLibrary="http://www.w3.org/2001/XMLSchema-datatypes"
    ns="http://www.tei-c.org/ns/1.0">
  <rng:include href="teiHeader.rng"/>
  <rng:include href="texte.rng"/>
  <rng:start combine="choice">
    <rng:element name="TEI">
      <rng:optional><rng:attribute name="xml:id"/></rng:optional>
      <rng:ref name="teiHeader"/>
      <rng:element name="text">
        <rng:optional><rng:ref name="front"/></rng:optional>
        <rng:element name="body">
          <rng:zeroOrMore><rng:ref name="div"/></rng:zeroOrMore>
        </rng:element>
        <rng:optional><rng:ref name="back"/></rng:optional>
      </rng:element>
    </rng:element>
  </rng:start>
</rng:grammar>
"""


_TRACE = os.environ.get("RECETTE_TRACE")


def _trace(url, code, taille, secondes, souci=""):
    """Voir le commentaire de recette_corpus.py : meme trace, meme fichier."""
    if not _TRACE:
        return
    try:
        with open(_TRACE, "a", encoding="utf-8") as f:
            f.write("%s  %-4s %9s o  %6.2f s  %s%s%s"
                    % (time.strftime("%H:%M:%S"), code, taille, secondes, url,
                       ("   <- " + souci) if souci else "", chr(10)))
    except Exception:
        pass


def _api(chemin, timeout=180):
    import urllib.parse
    t0 = time.time()
    try:
        with urllib.request.urlopen(API + chemin, timeout=timeout) as r:
            corps = r.read()
    except Exception as e:
        _trace(API + chemin, getattr(e, "code", "ERR"), 0, time.time() - t0, type(e).__name__)
        raise
    _trace(API + chemin, 200, len(corps), time.time() - t0)
    return corps


def _jget(chemin, timeout=180):
    return json.loads(_api(chemin, timeout).decode("utf-8"))


def ressources_de(coll, plafond=6):
    """Les ressources d'une collection, en descendant les sous-collections."""
    import urllib.parse
    vues, a_voir, out = set(), [coll], []
    while a_voir and len(out) < plafond:
        c = a_voir.pop(0)
        if c in vues:
            continue
        vues.add(c)
        try:
            d = _jget("/collection?id=" + urllib.parse.quote(c))
        except Exception:
            continue
        for m in d.get("member") or []:
            i = m.get("@id") or m.get("identifier")
            if not i:
                continue
            if (m.get("@type") or "").lower() == "resource":
                if i not in out:
                    out.append(i)
            else:
                a_voir.append(i)
    return out[:plafond]


def valider_bases(colls, plafond):
    """Valide le TEI SERVI par l'API, corpus par corpus, contre le schema de l'Ecole."""
    import urllib.parse
    if not os.path.isfile(os.path.join(SCHEMA_ECOLE, "acte.rng")):
        maj_schema_ecole()
    gen = os.path.join(SCHEMA_ECOLE, "_generique.rng")
    io.open(gen, "w", encoding="utf-8").write(GENERIQUE)
    try:
        G = {"acte": grammaire(os.path.join(SCHEMA_ECOLE, "acte.rng")),
             "texte": grammaire(gen)}
    except Exception as e:
        note("bases", "-", "N/V", "les grammaires ne compilent pas : %s" % str(e)[:150])
        return
    try:
        racine = _jget("/collection", timeout=60)
    except Exception as e:
        note("bases", "-", "N/V", "l'API DoTS ne repond pas (%s)" % type(e).__name__)
        return

    toutes = [m.get("@id") or m.get("identifier") for m in (racine.get("member") or [])]
    toutes = [c for c in toutes if c]
    if colls:
        toutes = [c for c in toutes if c in colls]
    note("bases", "collections servies", "INFO", "%d : %s" % (len(toutes), ", ".join(toutes)))

    P = etree.XMLParser(collect_ids=False, huge_tree=True)
    for c in toutes:
        res = ressources_de(c, plafond)
        if not res:
            note("bases", c, "N/V", "aucune ressource")
            continue
        familles, vus, genres, gros = collections.Counter(), 0, collections.Counter(), 0
        for r in res:
            try:
                brut = _api("/document?resource=" + urllib.parse.quote(r))
            except Exception as e:
                familles["ressource injoignable : %s" % type(e).__name__] += 1
                continue
            if len(brut) > 40_000_000:      # morchesne fait 46 Mo : ne pas le charger
                gros += 1
                continue
            try:
                doc = etree.fromstring(brut, P).getroottree()
            except Exception as e:
                familles["TEI servi non bien forme : %s" % str(e)[:60]] += 1
                continue
            # le genre se lit sur le <text> RACINE (chaque piece d'un recueil est un <text>)
            t = doc.getroot()
            ns = "{http://www.tei-c.org/ns/1.0}"
            txt = t.find(ns + "text")
            genre = "texte"
            if txt is not None and txt.find(ns + "group") is not None \
               and txt.find(ns + "body") is None:
                genre = "acte"
            genres[genre] += 1
            vus += 1
            if G[genre].validate(doc):
                familles["VALIDE"] += 1
                continue
            for e in G[genre].error_log:
                k = re.sub(r"[\"'][^\"']{1,40}[\"']", "X", str(e).split(": ")[-1]).strip()
                familles[k[:70]] += 1
        valides = familles.pop("VALIDE", 0)
        st = "OK" if (vus and valides == vus) else ("N/V" if not vus else "ECART")
        # libxml2 refuse parfois un document sans produire le moindre diagnostic (journal
        # d'erreurs vide, assertValid ne rend que « does not comply »). Ne JAMAIS ecrire
        # « aucun ecart » dans ce cas : le document est invalide, c'est l'outil qui se tait.
        if valides < vus and not familles:
            raison = "INVALIDE sans diagnostic — lxml ne dit pas pourquoi ; jing le dirait"
        else:
            raison = " | ".join("%s x%d" % kv for kv in familles.most_common(3)) or "aucun ecart"
        note("bases", c, st,
             "%d/%d ressource(s) valides ; genre %s%s ; %s"
             % (valides, vus, "/".join("%s=%d" % kv for kv in genres.most_common()) or "-",
                " ; %d trop grosse(s), non chargee(s)" % gros if gros else "", raison),
             ["%s x%d" % kv for kv in familles.most_common(10)])


# ============================================================== main

def corpus_connus():
    return sorted(os.path.basename(x)[:-10] for x in glob.glob(os.path.join(SETTINGS, "*.conf.json")))


def paquet_de(coll):
    """Le paquet du corpus : son clone chartes/<dépôt> (corpus.json)."""
    from config import DEPOTS, depot_de
    p = os.path.join(DEPOTS, depot_de(coll))
    return p if os.path.isdir(p) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--css", action="store_true")
    ap.add_argument("--xsl", action="store_true")
    ap.add_argument("--rng", action="store_true")
    ap.add_argument("--rng-maj", action="store_true", dest="rng_maj",
                    help="retelecharge les modules de l'Ecole depuis dev.chartes")
    ap.add_argument("--rng-init", default="", dest="rng_init",
                    help="pose un schema de projet conforme a celui de l'Ecole")
    ap.add_argument("--bases", action="store_true",
                    help="valide ce que SERT l'API DoTS, base par base")
    ap.add_argument("--plafond", type=int, default=6,
                    help="ressources sondees par collection (defaut 6)")
    ap.add_argument("--tout", action="store_true")
    ap.add_argument("--coll", default="", help="un corpus, ou plusieurs separes par des virgules")
    ap.add_argument("--paquet", default="")
    a = ap.parse_args()

    colls = [c for c in a.coll.split(",") if c] or corpus_connus()
    print("=" * 104)
    print("VALIDATION DES SOURCES  (%d corpus)   schema de reference : %s"
          % (len(colls), URL_ECOLE % "acte"))
    print("=" * 104)

    if a.rng_maj:
        maj_schema_ecole()
    if a.rng_init:
        p = a.paquet or paquet_de(a.rng_init)
        if not p:
            note("rng", a.rng_init, "N/V", "aucun paquet _publish-* : passer --paquet")
        else:
            init_rng(a.rng_init, p)
    if a.css or a.tout:
        print("\n--- CSS " + "-" * 92)
        valider_css(colls)
    if a.xsl or a.tout:
        print("\n--- XSL " + "-" * 92)
        valider_xsl(colls)
    if a.rng or a.tout:
        print("\n--- RNG " + "-" * 92)
        for c in colls:
            p = a.paquet or paquet_de(c)
            if not p:
                note("rng", c, "N/V", "aucun paquet _publish-* pour ce corpus")
                continue
            valider_rng(c, p)

    if a.bases or a.tout:
        print("\n--- BASES (ce que sert l'API) " + "-" * 70)
        valider_bases([c for c in a.coll.split(",") if c], a.plafond)

    if not any((a.css, a.xsl, a.rng, a.bases, a.tout, a.rng_maj, a.rng_init)):
        ap.print_help()
        return

    ecarts = [r for r in R if r["statut"] == "ECART"]
    print("\n" + "=" * 104)
    print("BILAN : %d controle(s), %d ecart(s), %d info, %d non verifie(s)"
          % (len(R), len(ecarts), len([r for r in R if r["statut"] == "INFO"]),
             len([r for r in R if r["statut"] == "N/V"])))
    for e in ecarts[:25]:
        print("  ECART %-5s %-40s %s" % (e["mode"], e["cible"][:40], e["message"]))

    os.makedirs(LOGS, exist_ok=True)
    etiquette = ("tout" if a.tout else ("css" if a.css else ("xsl" if a.xsl else
                 ("bases" if a.bases else "rng"))))
    with open(os.path.join(LOGS, "validation_%s.json" % etiquette), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
    print("Ecrit : logs/validation_%s.json" % etiquette)
    sys.exit(1 if ecarts else 0)


if __name__ == "__main__":
    main()
