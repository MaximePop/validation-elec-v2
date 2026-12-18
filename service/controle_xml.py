"""Contrôle des fichiers XML de chaque dépôt corpus, sans DoTS.

    python service/controle_xml.py                       # tous les corpus de corpus.json
    python service/controle_xml.py --coll montferrand    # un corpus
    python service/controle_xml.py --coll montferrand --fichier montferrand.xml

Les identifiants et les pointeurs se vérifient sur l'ensemble du corpus : un renvoi d'un TEI vers
un id d'un autre TEI du même dépôt n'est pas une erreur. Les exemples egXML (documentation TEI)
ne sont pas contrôlés comme du texte.

Chaque règle rend : le nombre de cas, le premier emplacement (fichier:ligne) et un extrait.
Ce sont des contrôles de SOURCE : ils disent ce qui est mal écrit dans le XML, pas ce que le
lecteur voit (c'est le rôle de service/crawl_complet.py et des contrôles d'affichage).

Rapport : rapports/xml_<date>.md (+ .json). Code de sortie 1 si une règle « erreur » a des cas.
"""
import argparse
import datetime
import json
import os
import re
import sys

from lxml import etree

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from config import DEPOTS  # noqa: E402

RACINE = os.path.dirname(HERE)
TEI = "http://www.tei-c.org/ns/1.0"
XML_NS = "http://www.w3.org/XML/1998/namespace"
RNG = "http://relaxng.org/ns/structure/1.0"  # schémas RelaxNG embarqués dans un ODD : pas du texte
# attributs qui pointent vers un xml:id
POINTEURS = ("target", "ref", "corresp", "lemmaRef", "next", "prev", "sameAs", "synch", "who", "scheme")
# vrai mojibake seulement : Ã suivi d'un caractère de contrôle latin-1, â€, ou Â suivi d'une espace insécable
MOJIBAKE = re.compile("Ã[\x80-\xbf]|â€|Â[\xa0-\xbf]")
ENTITE_ECHAPPEE = re.compile(r"&amp;(lt|gt|amp);")          # &amp;lt;pb/&amp;gt; : texte échappé deux fois
BALISE_EN_TEXTE = re.compile(r"&lt;/?[a-zA-Z][\w:-]*[ />]")  # <pb/> écrit en clair dans le texte
RESIDU = re.compile(r"\b(TODO|FIXME)\b|\{\{|\}\}")            # XXX exclu : chiffre romain (30)
VIDES_SUSPECTS = ("head", "persName", "placeName", "orgName", "title", "gloss")


def ligne_de(elt):
    return getattr(elt, "sourceline", None) or 0


def ident(elt):
    return etree.QName(elt).localname


def dans_egxml(elt):
    """Un exemple de documentation (egXML) n'est pas du document lu : on ne le contrôle pas."""
    return any(etree.QName(a).localname == "egXML" for a in elt.iterancestors())


def ids_et_cibles(racine):
    """Les xml:id définis et les cibles visées (#…) par les pointeurs, d'un fichier."""
    ids, cibles = set(), set()
    for elt in racine.iter():
        if not isinstance(elt.tag, str):
            continue
        v = elt.get("{%s}id" % XML_NS)
        if v:
            ids.add(v)
        for att in POINTEURS:
            for c in (elt.get(att) or "").split():
                if c.startswith("#"):
                    cibles.add(c[1:])
    return ids, cibles


def controler(chemin, ids_corpus, cibles_corpus):
    """Rend la liste des cas trouvés dans un fichier : (règle, gravité, ligne, extrait)."""
    cas = []
    raw = open(chemin, "rb").read()
    try:
        racine = etree.parse(chemin, etree.XMLParser(recover=False, huge_tree=True)).getroot()
    except etree.XMLSyntaxError as e:
        return [("bien-formé", "erreur", e.lineno or 0, str(e.msg)[:160])]

    # 1. encodage
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError as e:
        cas.append(("encodage UTF-8", "erreur", 0, "octet invalide à %d" % e.start))
    if raw[:3] == b"\xef\xbb\xbf":
        cas.append(("BOM en tête", "avertissement", 1, "fichier commencé par un BOM"))

    # 2. racine dans l'espace TEI. Un schéma (RelaxNG, ODD) n'est pas un document : on s'arrête là.
    if etree.QName(racine).namespace != TEI:
        if ident(racine) in ("grammar", "schema", "elementSpec", "TEI") or "relaxng" in (racine.nsmap.get(None) or ""):
            return cas
        cas.append(("racine TEI", "erreur", 1, "racine %s hors de l'espace TEI" % ident(racine)))

    # 3. éléments hors TEI (hors exemples egXML)
    hors = {}
    for elt in racine.iter():
        if not isinstance(elt.tag, str) or dans_egxml(elt):
            continue
        q = etree.QName(elt)
        if q.namespace not in (TEI, RNG) and q.localname != "egXML":
            hors.setdefault((q.namespace or "(sans espace de noms)", q.localname), ligne_de(elt))
    for (ns, nom), ln in sorted(hors.items(), key=lambda x: x[1]):
        cas.append(("élément hors TEI : %s" % nom, "erreur", ln, "espace de noms %s" % ns))

    # 4. xml:id en double dans le fichier ; pointeurs vers un id absent du corpus
    vus = {}
    for elt in racine.iter():
        if isinstance(elt.tag, str):
            v = elt.get("{%s}id" % XML_NS)
            if v:
                vus.setdefault(v, []).append(ligne_de(elt))
    for v, lignes in vus.items():
        if len(lignes) > 1:
            cas.append(("xml:id en double", "erreur", lignes[1], "%s (aussi ligne %d)" % (v, lignes[0])))
    for elt in racine.iter():
        if not isinstance(elt.tag, str) or dans_egxml(elt):
            continue
        for att in POINTEURS:
            for cible in (elt.get(att) or "").split():
                if cible.startswith("#") and cible[1:] not in ids_corpus:
                    cas.append(("pointeur sans cible : @%s" % att, "erreur", ligne_de(elt),
                                "%s → %s" % (ident(elt), cible)))

    # 5. texte : mojibake, balises en clair, résidus de travail, entités échappées deux fois
    for elt in racine.iter():
        if not isinstance(elt.tag, str) or dans_egxml(elt):
            continue
        for morceau in (elt.text, elt.tail):
            if not morceau or not morceau.strip():
                continue
            ln = ligne_de(elt)
            if MOJIBAKE.search(morceau):
                cas.append(("mojibake", "erreur", ln, morceau.strip()[:120]))
            if BALISE_EN_TEXTE.search(morceau):
                cas.append(("balise écrite en clair dans le texte", "erreur", ln, morceau.strip()[:120]))
            if RESIDU.search(morceau):
                cas.append(("résidu de travail (TODO, {{…}})", "avertissement", ln, morceau.strip()[:120]))
    brut = raw.decode("utf-8", "replace")
    for m in ENTITE_ECHAPPEE.finditer(brut):
        ln = brut.count("\n", 0, m.start()) + 1
        cas.append(("entité échappée deux fois (&amp;lt;)", "erreur", ln, brut[m.start():m.start() + 60]))

    # 6. éléments vides là où il devrait y avoir un contenu
    for elt in racine.iter():
        if not isinstance(elt.tag, str) or dans_egxml(elt):
            continue
        if etree.QName(elt).namespace == TEI and ident(elt) in VIDES_SUSPECTS \
                and not len(elt) and not (elt.text or "").strip() and not elt.attrib:
            cas.append(("élément vide : %s" % ident(elt), "avertissement", ligne_de(elt), "<%s/>" % ident(elt)))

    # 7. note sans appel dans le corpus
    for elt in racine.iter():
        if isinstance(elt.tag, str) and ident(elt) == "note" and not dans_egxml(elt):
            v = elt.get("{%s}id" % XML_NS)
            if v and v not in cibles_corpus:
                cas.append(("note jamais appelée", "avertissement", ligne_de(elt), v))

    return cas


def fichiers_du_corpus(depot_dir, fichier=""):
    """data/ d'abord (les TEI que DoTS sert), puis les autres XML du dépôt hors mapping."""
    out = []
    for dp, dn, fn in os.walk(depot_dir):
        dn[:] = [d for d in dn if d not in (".git", "node_modules")]
        for f in fn:
            if not f.lower().endswith(".xml"):
                continue
            rel = os.path.relpath(os.path.join(dp, f), depot_dir).replace(os.sep, "/")
            if fichier and os.path.basename(rel) != fichier:
                continue
            if rel.startswith("metadata/") and "mapping" in f:
                continue  # le mapping est contrôlé par valider.py (contrôle « mapping »)
            out.append((rel, os.path.join(dp, f)))
    return sorted(out, key=lambda x: (not x[0].startswith("data/"), x[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="", help="corpus séparés par des virgules (défaut : tous)")
    ap.add_argument("--fichier", default="", help="un seul nom de fichier")
    ap.add_argument("--depots", default=DEPOTS)
    ap.add_argument("--sortie", default="", help="radical de sortie (sans extension) ; défaut : rapports/xml_<date>")
    a = ap.parse_args()

    conf = json.load(open(os.path.join(RACINE, "corpus.json"), encoding="utf-8"))
    voulus = [v for v in a.coll.split(",") if v]
    catalog = conf["corpus"] + [{"id":x, "depot":x} for x in conf.get("references_rapides", []) if x in voulus]
    corpus = [c for c in catalog if not voulus or c["id"] in voulus or c["depot"] in voulus]
    if not corpus or set(voulus) - {x for c in corpus for x in (c["id"], c["depot"])}:
        ap.error("corpus inconnu : " + a.coll)

    resultats = {}
    for c in corpus:
        depot = os.path.join(a.depots, c["depot"])
        if not os.path.isdir(depot):
            resultats[c["id"]] = {"absent": True}
            continue
        fichiers = fichiers_du_corpus(depot, a.fichier)
        # premier passage : les ids et les cibles de tout le corpus
        ids_corpus, cibles_corpus = set(), set()
        for _, chemin in fichiers:
            try:
                r = etree.parse(chemin, etree.XMLParser(huge_tree=True)).getroot()
            except etree.XMLSyntaxError:
                continue
            i, t = ids_et_cibles(r)
            ids_corpus |= i
            cibles_corpus |= t
        # second passage : les contrôles, fichier par fichier
        par_fichier = {}
        for rel, chemin in fichiers:
            trouves = controler(chemin, ids_corpus, cibles_corpus)
            if trouves:
                par_fichier[rel] = trouves
        resultats[c["id"]] = {"absent": False, "fichiers": len(fichiers), "par_fichier": par_fichier}

    maintenant = datetime.datetime.now()
    rap_dir = os.path.join(RACINE, "rapports")
    os.makedirs(rap_dir, exist_ok=True)
    base = a.sortie or os.path.join(rap_dir, "xml_%s" % maintenant.strftime("%Y%m%d-%H%M"))
    L = ["# Contrôle des XML — %s" % maintenant.strftime("%d/%m/%Y %H:%M"), "",
         "| corpus | fichiers | erreurs | avertissements | verdict |", "|---|---|---|---|---|"]
    erreurs_tot = 0
    for coll, r in resultats.items():
        if r["absent"]:
            L.append("| %s | — | — | — | dépôt absent |" % coll)
            continue
        er = av = 0
        for trouves in r["par_fichier"].values():
            for _, gravite, _, _ in trouves:
                if gravite == "erreur":
                    er += 1
                else:
                    av += 1
        erreurs_tot += er
        verdict = "✗" if er else ("⚠️" if av else "✅")
        L.append("| %s | %d | %d | %d | %s |" % (coll, r["fichiers"], er, av, verdict))
    L += ["", "## Détail", ""]
    for coll, r in resultats.items():
        if r.get("absent") or not r["par_fichier"]:
            continue
        L.append("### %s" % coll)
        L.append("")
        for rel, trouves in r["par_fichier"].items():
            L.append("**%s**" % rel)
            regroupe = {}
            for regle, gravite, ln, extrait in trouves:
                regroupe.setdefault((regle, gravite), []).append((ln, extrait))
            for (regle, gravite), lst in sorted(regroupe.items(), key=lambda x: x[0][1] != "erreur"):
                ln, extrait = lst[0]
                L.append("- %s **%s** — %d cas — premier : ligne %d : `%s`"
                         % ("✗" if gravite == "erreur" else "⚠️", regle, len(lst), ln,
                            extrait.replace("`", "'")))
            L.append("")
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(resultats, f, ensure_ascii=False, indent=1, default=list)
    print("Rapport : %s.md" % base)
    sys.exit(1 if erreurs_tot else 0)


if __name__ == "__main__":
    main()
