"""Validation des corpus ÉLEC migrés vers DoTS / dots-vue — niveau 1 : les fichiers des dépôts.

Ne demande ni DoTS ni navigateur : lit les dépôts, n'y écrit rien.

    python valider.py --installer            # 1re fois : outils (jing, Saxon, schémas) + clones
    python valider.py                        # tous les contrôles, tous les corpus
    python valider.py --coll delescluze,bellelay --controles tei_all,xsl
    python valider.py --maj                  # mettre les clones à jour (git pull) avant de valider
    python valider.py --basex C:/basex       # autre BaseX que outils/basex (posé par --installer)

Contrôles (--controles, séparés par des virgules ; tous par défaut) :
    xml      TEI de data/ bien formés
    rng      TEI valides contre le schéma des corpus de l'École (et contre schema/ du dépôt s'il existe)
    tei_all  TEI valides contre tei_all (TEI P5)
    mapping  metadata/ : collection.tsv, dots_metadata_mapping.xml (bon namespace, XPath qui trouvent leur valeur),
             tout autre .tsv (document.tsv, facultatif) effectivement cité par le mapping ;
             avec --basex : identique à ce que régénère builder/dots_metadata_mapping_elec_builder.xq
    depot    grille de la Validation 3 : data/ avec les TEI ; metadata/collection.tsv (document.tsv facultatif) ;
             metadata/dots_metadata_mapping.xml au namespace dots-suite ; transform/ avec la XSL du corpus,
             teiHeader2html.xsl et les compagnons de document() ; branche attendue, rien de non commité
             ni de non poussé
    xsl      feuilles de transform/ qui compilent avec Saxon HE 10.9 (celui de DoTS), hteiml compris
    compagnons  chaque XML lu par document() est dans transform/, à côté de la feuille (seul transform/
             est déployé : un chemin ../data/ marche depuis le dépôt, pas sur le serveur)
    css      feuille du corpus dans dots-vue-elec-settings bien formée

Rapports : rapports/Validation 1/<corpus>/resultat.md et resultat.json, un dossier par corpus.
Code de sortie : 1 si un contrôle est en ✗.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from lxml import etree

ICI = os.path.dirname(os.path.abspath(__file__))
OUTILS = os.path.join(ICI, "outils")
JING = os.path.join(OUTILS, "jing-20241231.jar")
SAXON = os.path.join(OUTILS, "Saxon-HE-10.9.jar")
TEI_ALL = os.path.join(OUTILS, "tei_all.rng")
# BaseX 12.3, la version qui sert DoTS : seul le jar est nécessaire, le builder est lancé en ligne
# de commande (aucun serveur, aucune base touchée). --basex prend ce dossier par défaut.
BASEX = os.path.join(OUTILS, "basex")
ECOLE = os.path.join(OUTILS, "schema-ecole")
TELECHARGEMENTS = {
    JING: "https://repo1.maven.org/maven2/org/relaxng/jing/20241231/jing-20241231.jar",
    SAXON: "https://repo1.maven.org/maven2/net/sf/saxon/Saxon-HE/10.9/Saxon-HE-10.9.jar",
    TEI_ALL: "https://www.tei-c.org/release/xml/tei/custom/schema/relaxng/tei_all.rng",
    os.path.join(BASEX, "BaseX.jar"): "https://repo1.maven.org/maven2/org/basex/basex/12.3/basex-12.3.jar",
}
URL_ECOLE = "https://dev.chartes.psl.eu/dots/schema/%s.rng"
MODULES_ECOLE = ["acte", "texte", "app", "teiHeader", "refsDecl", "witness", "date"]
NS_DOTS = "https://github.com/dots-suite/dots"
CONTROLES = ["xml", "rng", "tei_all", "mapping", "depot", "xsl", "compagnons", "css"]
TITRES = {"xml": "XML", "rng": "RNG École", "tei_all": "tei_all", "mapping": "Mapping",
          "depot": "Dépôt", "xsl": "XSL", "compagnons": "Compagnons", "css": "CSS"}

# Pour un TEI qui n'est pas un recueil d'actes : acte.rng impose un acte.group sous <text>,
# on prend donc les modules génériques de l'École sous une racine TEI/text/body ordinaire.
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

OK, ECART, AVERT, NV = "✅", "✗", "⚠️", "—"


class Resultats:
    def __init__(self):
        self.r = collections.OrderedDict()

    def note(self, coll, ctrl, etat, resume, details=None):
        self.r.setdefault(coll, {})[ctrl] = (etat, resume, list(details or []))
        print("  %-8s %s %s" % (ctrl, etat, resume))


# ------------------------------------------------------------------ outils

def lancer(cmd, cwd=None, timeout=1800):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def telecharger(url, cible):
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as r:
        b = r.read()
    with open(cible, "wb") as f:
        f.write(b)
    return len(b)


def installer_outils(forcer=False):
    print("Outils dans %s" % OUTILS)
    for cible, url in TELECHARGEMENTS.items():
        if os.path.isfile(cible) and not forcer:
            print("  déjà là : %s" % os.path.basename(cible))
            continue
        print("  %s ... %d o" % (os.path.basename(cible), telecharger(url, cible)))
    os.makedirs(ECOLE, exist_ok=True)
    for m in MODULES_ECOLE:
        cible = os.path.join(ECOLE, m + ".rng")
        if os.path.isfile(cible) and not forcer:
            continue
        print("  schéma de l'École %s.rng ... %d o" % (m, telecharger(URL_ECOLE % m, cible)))
    with open(os.path.join(ECOLE, "_generique.rng"), "w", encoding="utf-8") as f:
        f.write(GENERIQUE)
    rc, out, err = lancer(["java", "-version"])
    print("  java : %s" % ((err or out).splitlines() or ["introuvable"])[0])


def cloner(conf, depots, maj, filtres=None):
    org = conf["organisation"].rstrip("/")
    a_faire = [
        (c.get("github", c["depot"]), c["depot"], c["branche"], os.path.join(depots, c["depot"]))
        for c in conf["corpus"]
        if not filtres or c["id"] in filtres or c["depot"] in filtres
    ]
    a_faire.append((conf["settings"]["depot"], conf["settings"]["depot"], conf["settings"]["branche"],
                    os.path.join(depots, conf["settings"]["depot"])))
    # hteiml à l'emplacement que les XSL attendent : <depot>/transform/../../renderers/hteiml
    a_faire.append((conf["hteiml"]["depot"], conf["hteiml"]["depot"], conf["hteiml"]["branche"],
                    os.path.join(depots, "renderers", "hteiml")))
    for gh_nom, depot, branche, cible in a_faire:
        if os.path.isdir(os.path.join(cible, ".git")):
            if maj:
                rc, out, err = lancer(["git", "-C", cible, "pull", "--ff-only"])
                print("  %-26s pull : %s" % (depot, (out or err).strip().splitlines()[-1:] or ""))
            continue
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        rc, out, err = lancer(["git", "clone", "--branch", branche, "%s/%s.git" % (org, gh_nom), cible])
        print("  %-26s clone %s (%s) : %s" % (depot, branche, gh_nom, "ok" if rc == 0 else err.strip()[-200:]))


# ------------------------------------------------------------------ communs

def teis(depot):
    fs = sorted(glob.glob(os.path.join(depot, "data", "**", "*.xml"), recursive=True))
    return [f for f in fs if not re.search(r"\.(bak|avant)", os.path.basename(f))]


LIGNE_JING = re.compile(r"^(.*?\.xml):(\d+):(\d+): (error|fatal): (.*)$")
_LIGNES = {}


def element_a(fichier, ligne, col):
    """jing ne nomme pas l'élément quand il refuse un attribut : on le lit dans le fichier."""
    if fichier not in _LIGNES:
        with open(fichier, encoding="utf-8", errors="replace") as fh:
            _LIGNES[fichier] = fh.read().split("\n")
    L = _LIGNES[fichier]
    i = int(ligne) - 1
    texte = L[i][:int(col)] if i < len(L) else ""
    for k in range(i - 1, max(i - 8, -1), -1):
        if re.search(r"<[\w:]", texte):
            break
        texte = L[k] + "\n" + texte
    noms = re.findall(r"<([\w:.-]+)", texte)
    return noms[-1] if noms else "?"


def jing(schema, fichiers):
    """Erreurs [(fichier, ligne, message)] et sortie inattendue éventuelle (mémoire, schéma cassé)."""
    rc, out, err = lancer(["java", "-Xmx4g", "-Duser.language=en", "-Duser.country=US", "-jar", JING, schema] + fichiers)
    erreurs, autres = [], []
    for l in (out + err).splitlines():
        m = LIGNE_JING.match(l)
        if m:
            msg = m.group(5)
            if msg.startswith(("attribute ", "value of attribute ")):
                msg = "<%s> : %s" % (element_a(m.group(1), m.group(2), m.group(3)), msg)
            erreurs.append((m.group(1), m.group(2), msg))
        elif l.strip():
            autres.append(l.strip())
    return erreurs, autres


def signature(msg):
    s = re.sub(r'(ID(?:REF)?S? )"[^"]*"', r'\1"…"', msg)
    s = re.sub(r"; (expected|must be) .*$", "", s)
    return re.sub(r"\d+", "N", s)


def compte_causes(erreurs):
    """Résumé lisible d'une liste d'erreurs jing : causes distinctes et emplacements touchés.
    Une même faute produit souvent plusieurs messages au même endroit (élément refusé, puis son
    texte refusé) : compter les messages gonfle les totaux, on compte donc aussi les emplacements."""
    if not erreurs:
        return "0 erreur"
    causes = len(set(signature(e[2]) for e in erreurs))
    lieux = len(set((e[0], e[1]) for e in erreurs))
    return "%d cause(s) distincte(s), %d emplacement(s) (%d message(s) jing)" % (causes, lieux, len(erreurs))


def resume_erreurs(erreurs, racine, n=12):
    sigs = collections.Counter(signature(e[2]) for e in erreurs)
    premiere = {}
    for f, ln, msg in erreurs:
        premiere.setdefault(signature(msg), "%s:%s" % (os.path.relpath(f, racine), ln))
    return ["%d × %s  (1re : `%s`)" % (k, s, premiere[s]) for s, k in sigs.most_common(n)] + \
        (["… %d autres types d'erreur" % (len(sigs) - n)] if len(sigs) > n else [])


# ------------------------------------------------------------------ contrôles

def ctrl_xml(R, cid, depot):
    fs = teis(depot)
    if not fs:
        return R.note(cid, "xml", ECART, "aucun TEI dans data/")
    p = etree.XMLParser(huge_tree=True, collect_ids=False)
    mauvais = []
    for f in fs:
        try:
            etree.parse(f, p)
        except etree.XMLSyntaxError as e:
            mauvais.append("`%s` : %s" % (os.path.relpath(f, depot), e))
    R.note(cid, "xml", ECART if mauvais else OK,
           "%d/%d TEI bien formés" % (len(fs) - len(mauvais), len(fs)), mauvais)


def est_recueil_actes(f):
    """acte.rng de l'École attend un recueil (TEI/text/group) ; sinon, modules génériques."""
    try:
        t = etree.parse(f, etree.XMLParser(huge_tree=True, collect_ids=False))
        return bool(t.xpath("/t:TEI/t:text/t:group", namespaces={"t": "http://www.tei-c.org/ns/1.0"}))
    except Exception:
        return False


def ctrl_rng(R, cid, depot):
    fs = teis(depot)
    if not fs:
        return R.note(cid, "rng", NV, "aucun TEI")
    if not os.path.isfile(os.path.join(ECOLE, "acte.rng")):
        return R.note(cid, "rng", NV, "schéma de l'École absent : lancer --installer")
    actes = [f for f in fs if est_recueil_actes(f)]
    autres = [f for f in fs if f not in actes]
    erreurs, inattendu, details = [], [], []
    bloquantes = []   # erreurs contre acte.rng : le schéma est fait pour ces TEI, l'écart compte
    for schema, lot, nom in ((os.path.join(ECOLE, "acte.rng"), actes, "acte.rng"),
                             (os.path.join(ECOLE, "_generique.rng"), autres, "modules génériques")):
        if lot:
            e, a = jing(schema, lot)
            erreurs += e
            inattendu += a
            if nom == "acte.rng":
                bloquantes += e
            details.append("%d TEI contre %s de l'École : %s" % (len(lot), nom, compte_causes(e)))
    propres = [s for s in sorted(glob.glob(os.path.join(depot, "schema", "*.rng")))]
    for s in propres[:1]:
        e, a = jing(s, fs)
        if a:
            details.append("schéma du dépôt `schema/%s` INUTILISABLE : %s" % (os.path.basename(s), a[0][:250]))
        else:
            details.append("contre le schéma du dépôt `schema/%s` : %d erreur(s)" % (os.path.basename(s), len(e)))
    details += resume_erreurs(erreurs, depot)
    if inattendu:
        details.insert(0, "sortie inattendue de jing : %s" % inattendu[0])
    # acte.rng est le schéma des recueils d'actes : un écart y est un défaut (✗). Les autres TEI
    # (procès-verbaux, lettres, registres sans group…) sont lus contre les modules génériques,
    # qui ne sont pas faits pour eux : l'écart y est informatif (⚠️), c'est tei_all qui fait foi.
    if inattendu or bloquantes:
        etat = ECART
    elif erreurs:
        etat = AVERT
        details.insert(0, "modules génériques seulement : écart informatif, tei_all fait foi")
    else:
        etat = OK
    R.note(cid, "rng", etat, compte_causes(erreurs) + " contre le schéma de l'École", details)


def ctrl_tei_all(R, cid, depot):
    fs = teis(depot)
    if not fs:
        return R.note(cid, "tei_all", NV, "aucun TEI")
    erreurs, inattendu = jing(TEI_ALL, fs)
    details = (["sortie inattendue de jing : %s" % inattendu[0]] if inattendu else []) + \
        resume_erreurs(erreurs, depot)
    R.note(cid, "tei_all", OK if not erreurs and not inattendu else ECART,
           "%s sur %d TEI" % (compte_causes(erreurs), len(fs)), details)


XS = "http://www.w3.org/1999/XSL/Transform"


def xpath_vides(mapping, fichiers, travail):
    """Évalue avec Saxon chaque XPath scope="document" du mapping sur chaque TEI, en un seul passage."""
    m = etree.parse(mapping)
    props = []
    for e in m.iter():
        if isinstance(e.tag, str) and e.get("scope") == "document" and e.get("xpath"):
            q = etree.QName(e)
            props.append(("%s:%s" % (e.prefix, q.localname) if e.prefix else q.localname, e.get("xpath")))
    if not props:
        return props, {}
    x = etree.Element("{%s}stylesheet" % XS, nsmap={"xsl": XS})
    x.set("version", "3.0")
    x.set("xpath-default-namespace", "http://www.tei-c.org/ns/1.0")
    etree.SubElement(x, "{%s}output" % XS).set("method", "text")
    etree.SubElement(x, "{%s}param" % XS).set("name", "fichiers")
    t = etree.SubElement(x, "{%s}template" % XS)
    t.set("name", "xsl:initial-template")
    fe = etree.SubElement(t, "{%s}for-each" % XS)
    fe.set("select", "tokenize($fichiers, '\\|')")
    v = etree.SubElement(fe, "{%s}variable" % XS)
    v.set("name", "f")
    v.set("select", ".")
    fe2 = etree.SubElement(fe, "{%s}for-each" % XS)
    fe2.set("select", "doc($f)")
    for i, (n, xp) in enumerate(props):
        vv = etree.SubElement(fe2, "{%s}variable" % XS)
        vv.set("name", "v%d" % i)
        vv.set("select", xp)
        etree.SubElement(fe2, "{%s}value-of" % XS).set(
            "select", "concat('%d', '|', count($v%d), '|', $f, codepoints-to-string(10))" % (i, i))
    chk = os.path.join(travail, "_mapping_xpath.xsl")
    with open(chk, "wb") as f:
        f.write(etree.tostring(x))
    uris = "|".join("file:///" + os.path.abspath(f).replace("\\", "/") for f in fichiers)
    rc, out, err = lancer(["java", "-cp", SAXON, "net.sf.saxon.Transform", "-xsl:" + chk,
                           "-it", "fichiers=" + uris])
    if rc != 0:
        raise RuntimeError(err.strip()[-400:])
    trouves = collections.Counter()
    for l in out.splitlines():
        p = l.split("|", 2)
        if len(p) == 3 and int(p[1]) > 0:
            trouves[int(p[0])] += 1
    return props, trouves


def canon(chemin_ou_octets):
    """Le mapping réduit à un ensemble de lignes comparables : sans commentaires ni mise en page."""
    p = etree.XMLParser(remove_comments=True, remove_blank_text=True)
    t = etree.fromstring(chemin_ou_octets, p) if isinstance(chemin_ou_octets, bytes) \
        else etree.parse(chemin_ou_octets, p).getroot()
    lignes = []
    for e in t.iter():
        if isinstance(e.tag, str):
            att = " ".join('%s="%s"' % kv for kv in sorted(e.attrib.items()))
            lignes.append("%s %s %s" % (etree.QName(e).localname, att, (e.text or "").strip()))
    return collections.Counter(lignes)


def ctrl_mapping(R, cid, depot, travail, basex, builder):
    md = os.path.join(depot, "metadata")
    mapping = os.path.join(md, "dots_metadata_mapping.xml")
    details, etat = [], OK
    raisons = []   # ce qui fait le verdict, repris dans la ligne de résumé
    if not os.path.isfile(mapping):
        return R.note(cid, "mapping", ECART, "metadata/dots_metadata_mapping.xml absent")
    if not os.path.isfile(os.path.join(md, "collection.tsv")):
        etat = ECART
        raisons.append("collection.tsv absent")
        details.append("metadata/collection.tsv absent : la collection s'affichera sous son identifiant nu")
    # document.tsv est FACULTATIF : une ligne par document (colonne id), pour des métadonnées absentes
    # du teiHeader. DoTS charge tous les .tsv de metadata/, mais une colonne ne sert que si le mapping
    # la cite (source="./<fichier>.tsv" value="<colonne>") ; le builder ne cite que subjectOf et about.
    texte_map = open(mapping, encoding="utf-8", errors="replace").read()
    for f in sorted(glob.glob(os.path.join(md, "*.tsv"))):
        nom = os.path.basename(f)
        if nom == "collection.tsv":
            continue
        cols = open(f, encoding="utf-8-sig", errors="replace").readline().rstrip("\r\n").split("\t")
        citees = [c for c in cols[1:] if re.search(r'source="\./%s"[^>]*value="%s"' % (re.escape(nom), re.escape(c)), texte_map)]
        if not citees:
            etat = etat if etat == ECART else AVERT
            raisons.append("`%s` cité par aucune ligne du mapping" % nom)
            details.append("`%s` (colonnes : %s) n'est cité par aucune ligne du mapping : chargé dans DoTS mais "
                           "sans effet%s" % (nom, ", ".join(cols[1:]) or "aucune",
                                             " ; le builder ne lit que `document.tsv`" if nom != "document.tsv" else ""))
        else:
            details.append("`%s` : colonnes utilisées par le mapping : %s" % (nom, ", ".join(citees)))
    racine = etree.parse(mapping).getroot()
    if etree.QName(racine).namespace != NS_DOTS:
        etat = ECART
        raisons.append("mauvais namespace")
        details.append("namespace %s au lieu de %s (collection sans titre dans DoTS)"
                       % (etree.QName(racine).namespace, NS_DOTS))
    try:
        props, trouves = xpath_vides(mapping, teis(depot), travail)
        vides = [props[i][0] for i in range(len(props)) if trouves[i] == 0]
        details.append("%d XPath « document » testées sur %d TEI" % (len(props), len(teis(depot))))
        if vides:
            etat = etat if etat == ECART else AVERT
            raisons.append("XPath sans valeur : %s" % ", ".join(vides))
            details.append("sans aucune valeur dans aucun TEI : %s" % ", ".join(vides))
    except Exception as e:
        etat = etat if etat == ECART else AVERT
        raisons.append("XPath non évaluées")
        details.append("XPath non évaluées : %s" % e)
    regen = "non comparé au builder (indiquer --basex)"
    if not (basex and builder and os.path.isfile(builder)):
        # un contrôle qui n'a pas tourné n'est pas réussi
        etat = etat if etat == ECART else AVERT
    if basex and builder and os.path.isfile(builder):
        try:
            produit = regenerer_mapping(cid, depot, travail, basex, builder)
            a, b = canon(mapping), canon(produit)
            if a == b:
                regen = "identique à la sortie du builder"
            else:
                etat = ECART
                regen = "DIFFÉRENT de la sortie du builder (%d ligne(s) en plus, %d en moins)" \
                    % (sum((a - b).values()), sum((b - a).values()))
                details += ["en plus dans le dépôt : %s" % l for l in list((a - b))[:5]]
                details += ["absent du dépôt : %s" % l for l in list((b - a))[:5]]
        except Exception as e:
            etat = etat if etat == ECART else AVERT
            regen = "builder en échec : %s" % str(e)[:300]
    R.note(cid, "mapping", etat, "; ".join([regen] + raisons), details)


def regenerer_mapping(cid, depot, travail, basex, builder):
    """Lance le builder XQuery du superviseur (ses variables $dirPath et $projectId sont rendues
    externes dans une copie) et rend le mapping produit."""
    src = open(builder, encoding="utf-8").read()
    for var in ("dirPath", "projectId"):
        src = re.sub(r'declare variable \$%s\s*:=\s*"[^"]*"\s*;' % var,
                     "declare variable $%s external;" % var, src)
    copie = os.path.join(travail, "_builder_ext.xq")
    with open(copie, "w", encoding="utf-8") as f:
        f.write(src)
    cp = os.pathsep.join([os.path.join(basex, "BaseX.jar"), os.path.join(basex, "lib", "*"),
                          os.path.join(basex, "lib", "custom", "*")])
    rc, out, err = lancer(["java", "-cp", cp, "org.basex.BaseX",
                           "-b", "dirPath=" + os.path.abspath(depot).replace("\\", "/"),
                           "-b", "projectId=" + cid, copie])
    if rc != 0 or "metadataMap" not in out:
        raise RuntimeError((err or out).strip()[-300:])
    produit = out.encode("utf-8")
    with open(os.path.join(travail, "mapping_%s.xml" % cid), "wb") as f:
        f.write(produit)
    return produit


def ctrl_depot(R, cid, depot, branche):
    """Grille de la Validation 3, point par point, puis l'état git du clone."""
    points = []   # (etat, texte)

    def ok(cond, texte_ok, texte_ko, grave=ECART):
        points.append((OK, texte_ok) if cond else (grave, texte_ko))

    # data/
    ok(bool(teis(depot)), "`data/` : %d TEI" % len(teis(depot)), "`data/` absent ou sans TEI")
    # metadata/
    md = os.path.join(depot, "metadata")
    ok(os.path.isfile(os.path.join(md, "collection.tsv")), "`metadata/collection.tsv` présent",
       "`metadata/collection.tsv` ABSENT")
    # document.tsv est facultatif : sa présence est seulement notée
    points.append((OK, "`metadata/document.tsv` présent" if os.path.isfile(os.path.join(md, "document.tsv"))
                   else "`metadata/document.tsv` absent (facultatif)"))
    mapping = os.path.join(md, "dots_metadata_mapping.xml")
    if os.path.isfile(mapping):
        try:
            ns = etree.QName(etree.parse(mapping).getroot()).namespace
        except Exception as e:
            ns = "illisible (%s)" % e
        ok(ns == NS_DOTS, "`metadata/dots_metadata_mapping.xml` présent, namespace `%s`" % NS_DOTS,
           "`metadata/dots_metadata_mapping.xml` : namespace `%s` au lieu de `%s` (à corriger)" % (ns, NS_DOTS))
    else:
        points.append((ECART, "`metadata/dots_metadata_mapping.xml` ABSENT"))
    # transform/
    tr = os.path.join(depot, "transform")
    xsl = sorted(x for x in os.listdir(tr) if x.endswith(".xsl")) if os.path.isdir(tr) else []
    autres = [x for x in xsl if x != "teiHeader2html.xsl"]
    ok(bool(autres), "`transform/` : XSL du corpus (%s)" % ", ".join(autres[:6]),
       "`transform/` absent ou sans XSL du corpus")
    ok("teiHeader2html.xsl" in xsl, "`transform/teiHeader2html.xsl` présent (page de titre)",
       "`transform/teiHeader2html.xsl` ABSENT (page de titre)")
    if os.path.isdir(tr):
        e, vus, det = analyse_compagnons(depot)
        if not vus and e == OK:
            points.append((OK, "`transform/` : aucune feuille ne lit de fichier compagnon"))
        else:
            points += [(e if ("ABSENT" in d or "absent" in d or "appelle" in d) else OK, "compagnon : " + d) for d in det]
    # git
    if os.path.isdir(os.path.join(depot, ".git")):
        rc, br, _ = lancer(["git", "-C", depot, "branch", "--show-current"])
        ok(br.strip() == branche, "branche `%s`" % branche, "branche `%s` au lieu de `%s`" % (br.strip(), branche))
        rc, st, _ = lancer(["git", "-C", depot, "status", "--porcelain"])
        modifs = [l[3:] for l in st.splitlines() if l.strip()]
        ok(not modifs, "rien de non commité",
           "%d fichier(s) NON COMMITÉ(S) : %s" % (len(modifs), ", ".join(modifs[:6])), AVERT)
        rc, ab, _ = lancer(["git", "-C", depot, "rev-list", "--left-right", "--count", "origin/%s...HEAD" % branche])
        if rc == 0:
            derriere, devant = (int(x) for x in ab.split())
            ok(not devant, "rien de non poussé", "%d commit(s) local(aux) NON POUSSÉ(S)" % devant, AVERT)
            if derriere:
                points.append((AVERT, "%d commit(s) sur GitHub absents du clone (lancer --maj)" % derriere))
        rc, qui, _ = lancer(["git", "-C", depot, "log", "-1", "--format=%h %an <%ae> %ad", "--date=short"])
        points.append((OK, "dernier commit : %s" % qui.strip()))
    else:
        points.append((NV, "pas un clone git : branche et envoi non vérifiés"))

    etat = ECART if any(e == ECART for e, _ in points) else AVERT if any(e == AVERT for e, _ in points) else OK
    pb = [t for e, t in points if e in (ECART, AVERT)]
    R.note(cid, "depot", etat, " ; ".join(pb) if pb else "structure et branche conformes",
           ["%s %s" % (e, t) for e, t in points])


def ctrl_xsl(R, cid, depot, hteiml, travail):
    tr = os.path.join(depot, "transform")
    if not os.path.isdir(tr):
        return R.note(cid, "xsl", NV, "pas de transform/ : rendu hteiml seul")
    # Reproduire la disposition du serveur DoTS : static/transform/<corpus>/ et static/renderers/hteiml
    banc = os.path.join(travail, "_banc_xsl")
    rend = os.path.join(banc, "renderers", "hteiml")
    if hteiml and not os.path.isdir(rend):
        shutil.copytree(hteiml, rend, ignore=shutil.ignore_patterns(".git"))
    cible = os.path.join(banc, "transform", cid)
    shutil.rmtree(cible, ignore_errors=True)
    shutil.copytree(tr, cible)
    feuilles = sorted(x for x in os.listdir(cible) if x.endswith(".xsl"))
    tirees = set()
    for x in feuilles:
        t = open(os.path.join(cible, x), encoding="utf-8", errors="replace").read()
        tirees |= {os.path.basename(h) for h in re.findall(r'<xsl:(?:include|import)\s+href="([^"]+)"', t)
                   if os.path.basename(h) != x}
    # Une feuille importée par une autre est un module : elle se compile avec son parent.
    entrees = [x for x in feuilles if x not in tirees]
    mauvaises, details = [], []
    for x in entrees:
        rc, out, err = lancer(["java", "-cp", SAXON, "net.sf.saxon.Transform",
                               "-xsl:" + os.path.join(cible, x), "-nogo"], timeout=600)
        lignes = [l.strip() for l in err.splitlines()
                  if re.search(r"XTSE|XPST|XPTY|XTDE|Error|rror at|not found|FileNotFound|I/O", l)]
        if rc != 0:
            mauvaises.append(x)
            details.append("`%s` NE COMPILE PAS : %s" % (x, " | ".join(lignes[:3]) or err.strip()[-200:]))
        else:
            details.append("`%s` compile" % x)
    if not hteiml:
        details.insert(0, "hteiml non fourni : les feuilles qui l'importent échouent")
    details.append("modules compilés avec leur parent : %s" % (", ".join(sorted(tirees & set(feuilles))) or "aucun"))
    R.note(cid, "xsl", ECART if mauvaises else OK,
           "%d/%d feuille(s) d'entrée compilent" % (len(entrees) - len(mauvaises), len(entrees)), details)


def analyse_compagnons(depot):
    """Le serveur DoTS ne reçoit que transform/ (static/transform/<corpus>/) : tout XML qu'une feuille
    ouvre par document()/doc() doit s'y trouver. On relève les noms de fichier écrits en clair dans
    les feuilles (hors commentaires) et on regarde où ils sont."""
    tr = os.path.join(depot, "transform")
    etat, details, vus = OK, [], 0
    for x in sorted(f for f in os.listdir(tr) if f.endswith(".xsl")):
        t = re.sub(r"<!--.*?-->", "", open(os.path.join(tr, x), encoding="utf-8", errors="replace").read(), flags=re.S)
        if not re.search(r"\b(document|doc|doc-available)\(", t):
            continue
        for url in sorted(set(re.findall(r"(?:document|doc)\(\s*'(https?://[^']+)'", t))):
            etat = etat if etat == ECART else AVERT
            details.append("`%s` appelle %s : une feuille ne doit pas rappeler l'API (interblocage de BaseX)" % (x, url))
        noms = sorted(set(n for n in re.findall(r"'([^'$()]+\.xml)'", t) if not n.startswith("http")))
        locaux = [n for n in noms if not n.startswith("../")]
        hors = [n for n in noms if n.startswith("../")]
        for n in locaux:
            vus += 1
            if os.path.isfile(os.path.join(tr, n)):
                details.append("`%s` lit `%s` : présent dans transform/" % (x, n))
                continue
            etat = ECART
            ailleurs = [h for h in hors if os.path.basename(h) == os.path.basename(n)
                        and os.path.isfile(os.path.normpath(os.path.join(tr, h)))]
            dans_data = glob.glob(os.path.join(depot, "data", "**", os.path.basename(n)), recursive=True)
            details.append("`%s` lit `%s` : ABSENT de transform/%s" % (x, n,
                           " (trouvé seulement par `%s`, qui n'existe pas une fois déployé)" % ailleurs[0] if ailleurs
                           else " (il est dans data/ : à copier à côté de la feuille)" if dans_data else ""))
        if re.search(r"concat\([^)]*\$", t) and re.search(r"\b(document|doc)\(", t) and not locaux:
            vus += 1
            dossiers = sorted(set(re.findall(r"concat\(\s*'([\w-]+/)'", t)))
            manquants = [d for d in dossiers if not d.startswith("..") and not os.path.isdir(os.path.join(tr, d))]
            if manquants:
                etat = etat if etat == ECART else AVERT
                details.append("`%s` calcule le nom du fichier lu ($resource…) dans %s : dossier absent de "
                               "transform/, à fournir au déploiement" % (x, ", ".join("`%s`" % d for d in manquants)))
            else:
                details.append("`%s` calcule le nom du fichier lu : à vérifier au déploiement" % x)
    return etat, vus, details


def ctrl_compagnons(R, cid, depot):
    if not os.path.isdir(os.path.join(depot, "transform")):
        return R.note(cid, "compagnons", NV, "pas de transform/")
    etat, vus, details = analyse_compagnons(depot)
    if not details:
        return R.note(cid, "compagnons", OK, "aucune feuille ne lit de fichier externe")
    R.note(cid, "compagnons", etat, "%d fichier(s) compagnon(s) attendu(s)" % vus, details)


def ctrl_css(R, cid, settings_id, settings):
    try:
        import tinycss2
    except ImportError:
        return R.note(cid, "css", NV, "tinycss2 absent : pip install -r requirements.txt")
    if not settings or not os.path.isdir(settings):
        return R.note(cid, "css", NV, "dots-vue-elec-settings introuvable")
    nom = settings_id
    conf = os.path.join(settings, "%s.conf.json" % settings_id)
    if os.path.isfile(conf):
        try:
            nom = json.load(open(conf, encoding="utf-8")).get("collectionCustomCss") or settings_id
        except Exception as e:
            return R.note(cid, "css", ECART, "%s.conf.json illisible : %s" % (settings_id, e))
    else:
        return R.note(cid, "css", ECART, "%s.conf.json absent des settings" % settings_id)
    f = os.path.join(settings, nom, "assets", "css", "%s.customCss.css" % nom)
    if not os.path.isfile(f):
        return R.note(cid, "css", NV, "pas de feuille propre (%s.customCss.css)" % nom)
    s = open(f, encoding="utf-8", errors="replace").read()
    contenu = getattr(tinycss2, "parse_blocks_contents", None)

    def erreurs_de(noeuds, prof=0):
        out = []
        for n in noeuds:
            if n.type == "error":
                out.append("l.%s : %s" % (getattr(n, "source_line", "?"), n.message))
            elif n.type in ("qualified-rule", "at-rule") and n.content and prof < 6:
                fils = contenu(n.content, skip_comments=True, skip_whitespace=True) if contenu \
                    else tinycss2.parse_rule_list(n.content, skip_comments=True, skip_whitespace=True)
                for d in fils:
                    if d.type == "error":
                        out.append("l.%s (dans « %s ») : %s" % (getattr(d, "source_line", "?"),
                                                              tinycss2.serialize(n.prelude).strip()[:50], d.message))
                    elif d.type in ("qualified-rule", "at-rule"):
                        out += erreurs_de([d], prof + 1)
        return out

    regles = tinycss2.parse_stylesheet(s, skip_comments=True, skip_whitespace=True)
    err = erreurs_de(regles)
    if s.count("{") != s.count("}"):
        err.append("accolades déséquilibrées (%d ouvrantes, %d fermantes)" % (s.count("{"), s.count("}")))
    if s.count("/*") != s.count("*/"):
        err.append("commentaires déséquilibrés")
    R.note(cid, "css", ECART if err else OK,
           "`%s.customCss.css` : %d règle(s), %d erreur(s)" % (nom, len(regles), len(err)), err[:15])


# ------------------------------------------------------------------ rapport

def rapports_par_corpus(R, choisis, sortie, entete):
    """Écrire exactement un Markdown et un JSON dans Validation 1/<corpus>/."""
    for cid, ctrls in R.r.items():
        dossier = os.path.join(sortie, cid)
        os.makedirs(dossier, exist_ok=True)
        donnees = {"validation": 1, "corpus": cid, "entete": entete,
                   "controles": {c: {"etat": ctrls.get(c, (NV, "non vérifié", []))[0],
                                      "resume": ctrls.get(c, (NV, "non vérifié", []))[1],
                                      "details": ctrls.get(c, (NV, "non vérifié", []))[2]}
                                 for c in choisis}}
        with open(os.path.join(dossier, "resultat.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(donnees, f, ensure_ascii=False, indent=2)
            f.write("\n")

        L = ["# Validation 1 — Fichiers", "", "Corpus : **%s**" % cid, "", entete, "",
             "Légende : %s conforme · %s à corriger · %s à regarder · %s non vérifié" %
             (OK, ECART, AVERT, NV), "", "| Contrôle | État | Résultat |", "|---|---|---|"]
        annexes = []
        for c in choisis:
            etat, resume, details = ctrls.get(c, (NV, "non vérifié", []))
            L.append("| %s | %s | %s |" % (TITRES[c], etat, resume.replace("|", r"\|").replace("\n", " ")))
            if details:
                annexes += ["", "## %s" % TITRES[c], ""]
                annexes += ["- %s" % str(detail).replace("<", "&lt;") for detail in details]
        L += annexes
        with open(os.path.join(dossier, "resultat.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(L) + "\n")


def main():
    sys.path.insert(0, os.path.join(ICI, "service"))
    import config as cfg  # noqa: E402

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--installer", action="store_true", help="télécharger les outils et cloner les dépôts")
    ap.add_argument("--maj", action="store_true", help="git pull des clones avant de valider")
    ap.add_argument("--coll", default="", help="corpus séparés par des virgules (défaut : tous)")
    ap.add_argument("--controles", default=",".join(CONTROLES))
    ap.add_argument("--depots", default=cfg.DEPOTS,
                    help="dossier des clones chartes/<depot> (défaut : VCE_DEPOTS ou ./depots)")
    ap.add_argument("--hteiml", default="", help="clone de hteiml (défaut : <depots>/renderers/hteiml)")
    ap.add_argument("--settings", default=cfg.SETTINGS if os.path.isdir(cfg.SETTINGS) else "",
                    help="clone de dots-vue-elec-settings (défaut : VCE_SETTINGS ou <depots>/dots-vue-elec-settings)")
    ap.add_argument("--basex", default=BASEX if os.path.isfile(os.path.join(BASEX, "BaseX.jar")) else "",
                    help="dossier de BaseX 12 (avec BaseX.jar), pour régénérer le mapping "
                         "(défaut : outils/basex, posé par --installer)")
    ap.add_argument("--builder", default=os.path.join(ICI, "builder", "dots_metadata_mapping_elec_builder.xq"),
                    help="script XQuery qui produit dots_metadata_mapping.xml (défaut : celui de builder/)")
    a = ap.parse_args()

    conf = json.load(open(os.path.join(ICI, "corpus.json"), encoding="utf-8"))
    hteiml = a.hteiml or os.path.join(a.depots, "renderers", "hteiml")
    settings = a.settings or os.path.join(a.depots, conf["settings"]["depot"])
    filtres_clone = set(cfg.selectionner_corpus(a.coll)) if a.coll else None
    if a.installer:
        installer_outils()
        cloner(conf, a.depots, a.maj, filtres=filtres_clone)
    elif a.maj:
        cloner(conf, a.depots, True, filtres=filtres_clone)
    manque = [p for p in (JING, SAXON, TEI_ALL) if not os.path.isfile(p)]
    if manque:
        sys.exit("Outils absents (%s) : lancer d'abord  python valider.py --installer"
                 % ", ".join(os.path.basename(p) for p in manque))

    choisis = [c for c in a.controles.split(",") if c in CONTROLES]
    if not choisis or set(a.controles.split(",")) - set(CONTROLES):
        ap.error("contrôles possibles : " + ", ".join(CONTROLES))
    voulus = [c for c in a.coll.split(",") if c]
    corpus = [c for c in conf["corpus"] if not voulus or c["id"] in voulus or c["depot"] in voulus]
    inconnus = set(voulus) - {nom for c in corpus for nom in (c["id"], c["depot"])}
    if not corpus or inconnus:
        ap.error("corpus inconnu ou vide : %s" % a.coll)
    os.makedirs(os.path.join(ICI, "rapports"), exist_ok=True)
    travail = os.path.join(ICI, "rapports", "_travail")
    shutil.rmtree(os.path.join(travail, "_banc_xsl", "transform"), ignore_errors=True)
    os.makedirs(travail, exist_ok=True)

    R = Resultats()
    for c in corpus:
        depot = cfg.chemin_depot(c["id"], a.depots)
        print("\n== %s  (%s)" % (c["id"], depot))
        if not os.path.isdir(depot):
            for k in choisis:
                R.note(c["id"], k, NV, "clone absent : lancer --installer")
            continue
        for k in choisis:
            try:
                if k == "xml":
                    ctrl_xml(R, c["id"], depot)
                elif k == "rng":
                    ctrl_rng(R, c["id"], depot)
                elif k == "tei_all":
                    ctrl_tei_all(R, c["id"], depot)
                elif k == "mapping":
                    ctrl_mapping(R, c["id"], depot, travail, a.basex, a.builder)
                elif k == "depot":
                    ctrl_depot(R, c["id"], depot, c["branche"])
                elif k == "xsl":
                    ctrl_xsl(R, c["id"], depot, hteiml if os.path.isdir(hteiml) else "", travail)
                elif k == "compagnons":
                    ctrl_compagnons(R, c["id"], depot)
                elif k == "css":
                    ctrl_css(R, c["id"], c["settings"], settings)
            except Exception as e:
                R.note(c["id"], k, NV, "le contrôle a planté : %s: %s" % (type(e).__name__, str(e)[:200]))

    quand = datetime.datetime.now()
    sortie = os.environ.get("VCE_SORTIE_V1") or os.path.join(ICI, "rapports", "Validation 1")
    rapports_par_corpus(R, choisis, sortie,
                        "Passage du %s · dépôts : `%s` · tei_all P5 (tei-c.org) · Saxon HE 10.9 · jing 20241231"
                        % (quand.strftime("%d/%m/%Y %H:%M"), a.depots))
    print("\nRapports : %s/<corpus>/resultat.md et resultat.json" % sortie)
    # verdict par gravité (service/gravite.py) : rng (schéma de l'École) = info, tei_all/xml/mapping/xsl = bloquant
    sys.path.insert(0, os.path.join(ICI, "service"))
    import gravite as G
    gravites = [G.CONTROLES_V1.get(k, G.A_CORRIGER)
                for ctrls in R.r.values() for k, v in ctrls.items() if v[0] == ECART]
    if any(ctrls.get(k, (NV,))[0] == NV for ctrls in R.r.values() for k in choisis):
        gravites.append(G.A_CORRIGER)
    sys.exit(G.code_sortie(gravites))


if __name__ == "__main__":
    main()
