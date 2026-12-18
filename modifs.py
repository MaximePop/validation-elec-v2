"""Validation 2 — liste des modifications apportées aux TEI d'un corpus.

Compare chaque TEI de data/ à sa version de référence et produit un brouillon du tableau de la
Validation 2 : une ligne par modification (élément, attribut, déplacement, renommage, texte), avec
sa portée chiffrée et les commits qui l'ont produite. Les colonnes éditoriales (Produit par,
Validation, Commentaire) restent à remplir à la relecture.

Référence (« avant ») :
    - par défaut, la version du fichier dans le premier commit du dépôt qui l'a ajouté
      (renommages suivis) ;
    - --reference FICHIER_OU_URL : un TEI de l'ancienne ÉLEC, pour un corpus dont le premier
      commit est déjà retouché (un seul fichier data/ dans ce cas, ou --fichier pour choisir).

    python modifs.py --coll montferrand
    python modifs.py --coll chroniqueslatines --depots ../dubourg-propre/_ref
    python modifs.py --coll montferrand --reference http://elec.enc.sorbonne.fr/.../comptes.xml
    python modifs.py --coll montferrand --sans-historique      # pas d'attribution aux commits

Le dépôt doit avoir tout son historique : un clone superficiel (--depth) est recloné en entier
dans rapports/_travail/clones/ sans toucher au clone d'origine.

Rapport : rapports/modifs_<corpus>_<date>.md
"""
import argparse
import collections
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from lxml import etree

ICI = os.path.dirname(os.path.abspath(__file__))
TEI = "http://www.tei-c.org/ns/1.0"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
# attributs qui pointent vers un @xml:id du même fichier quand leur valeur commence par #
POINTEURS = {"target", "ref", "corresp", "lemmaRef", "facs", "source", "sameAs", "copyOf", "next",
             "prev", "hand", "resp", "who", "wit", "ana", "synch", "select", "spanTo", "start", "end"}
ZONES = ("teiHeader", "front", "body", "back")
# blancs XML seulement : une espace insécable ajoutée est une modification du texte
BLANCS = re.compile(r"[ \t\r\n]+")


# ------------------------------------------------------------------ git

def git(depot, *args, binaire=False):
    p = subprocess.run(["git", "-C", depot] + list(args), capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("git %s : %s" % (" ".join(args), p.stderr.decode("utf-8", "replace").strip()[-300:]))
    return p.stdout if binaire else p.stdout.decode("utf-8", "replace")


def clone_complet(depot, travail):
    """Un clone superficiel n'a pas le premier commit : on reclone en entier à part."""
    if git(depot, "rev-parse", "--is-shallow-repository").strip() != "true":
        return depot
    url = git(depot, "remote", "get-url", "origin").strip()
    branche = git(depot, "rev-parse", "--abbrev-ref", "HEAD").strip()
    cible = os.path.join(travail, "clones", os.path.basename(os.path.normpath(depot)))
    if os.path.isdir(os.path.join(cible, ".git")):
        git(cible, "fetch", "-q", "origin")
        git(cible, "checkout", "-q", branche)
        git(cible, "reset", "-q", "--hard", "origin/" + branche)
    else:
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--branch", branche, url, cible], check=True)
    print("  clone superficiel : historique complet pris dans %s" % cible)
    return cible


def premiere_version(depot, chemin):
    """(commit, chemin d'alors, renommages suivis ?) du commit qui a ajouté le fichier.
    --follow devine les renommages par ressemblance et se trompe parfois (mh-autorites.xml « suivi »
    jusqu'à un fichier de transform/) : on ne le croit que s'il reste dans data/."""
    def ajout(*opts):
        log = git(depot, "log", *opts, "--diff-filter=A", "--name-only", "--format=@%h", "--", chemin)
        blocs = [b.strip().splitlines() for b in log.split("@") if b.strip()]
        return (blocs[-1][0], blocs[-1][-1]) if blocs else (None, None)
    commit, nom = ajout("--follow")
    if commit and nom.split("/")[0] == chemin.split("/")[0]:
        return commit, nom, True
    commit, nom = ajout()
    return commit, nom, False


def commits_du_fichier(depot, chemin, suivre=True):
    """Commits qui ont touché le fichier, du plus ancien au plus récent : (hash, date, auteur, sujet, chemin)."""
    log = git(depot, "log", *(["--follow"] if suivre else []), "--name-only", "--date=short",
              "--format=@%h\t%ad\t%an\t%s", "--", chemin)
    res = []
    for b in log.split("\n@"):
        lignes = [l for l in b.lstrip("@").splitlines() if l.strip()]
        if not lignes:
            continue
        h, d, a, s = (lignes[0].split("\t") + ["", "", "", ""])[:4]
        res.append((h, d, a, s, lignes[-1] if len(lignes) > 1 else chemin))
    return list(reversed(res))


# ------------------------------------------------------------------ lecture d'un TEI

def lire(octets):
    # collect_ids=False : un @xml:id en double ne doit pas empêcher la lecture, il est compté par Inventaire
    parser = etree.XMLParser(remove_blank_text=False, huge_tree=True, resolve_entities=False, collect_ids=False)
    return etree.fromstring(octets, parser)


def nom(el):
    q = etree.QName(el)
    return q.localname if q.namespace in (TEI, None) else "%s:%s" % (q.namespace.rsplit("/", 1)[-1], q.localname)


def nom_attr(a):
    if a == XML_ID:
        return "xml:id"
    if a.startswith("{http://www.w3.org/XML/1998/namespace}"):
        return "xml:" + a.split("}")[1]
    return a.split("}")[-1]


def zone(el):
    for anc in el.iterancestors():
        n = nom(anc)
        if n in ZONES:
            return n
    return nom(el) if nom(el) in ZONES else "TEI"


def texte(el, ignorer=()):
    """Texte de l'élément, espaces normalisés (les retraits et retours à la ligne ne comptent pas).
    `ignorer` : noms d'éléments dont le contenu ne compte pas (le texte de leurs suites, si)."""
    if not ignorer:
        return BLANCS.sub(" ", "".join(el.itertext())).strip(" ")
    morceaux = []

    def parcourir(e):
        if e is not el and isinstance(e.tag, str) and nom(e) in ignorer:
            return
        if isinstance(e.tag, str) and e.text:
            morceaux.append(e.text)
        for f in e:
            parcourir(f)
            if f.tail:
                morceaux.append(f.tail)
    parcourir(el)
    return BLANCS.sub(" ", "".join(morceaux)).strip(" ")


def chemin(el):
    """Chemin lisible : noms des ancêtres jusqu'à la zone, avec l'@xml:id le plus proche."""
    parts = []
    for e in [el] + list(el.iterancestors()):
        n = nom(e)
        if e.get(XML_ID):
            parts.append("%s[@xml:id='%s']" % (n, e.get(XML_ID)))
            break
        parts.append(n)
        if n in ZONES:
            break
    return "/".join(reversed(parts))


class Inventaire:
    """Ce qu'on compte d'un TEI pour le comparer à un autre."""

    def __init__(self, racine):
        self.racine = racine
        self.elements = collections.Counter()      # (zone, parent, nom)
        self.attributs = collections.Counter()     # (nom élément, nom attribut)
        self.valeurs = collections.Counter()       # (nom élément, attribut, valeur) pour les attributs typants
        self.ids = {}                              # xml:id -> élément
        self.doublons = collections.Counter()
        self.pointeurs = []                        # (élément, attribut, cible sans #)
        for el in racine.iter():
            if not isinstance(el.tag, str):
                continue
            n = nom(el)
            p = el.getparent()
            self.elements[(zone(el), nom(p) if p is not None else "-", n)] += 1
            for a, v in el.attrib.items():
                an = nom_attr(a)
                self.attributs[(n, an)] += 1
                if an in ("type", "subtype", "rend", "place", "unit", "level", "n") and len(v) < 40 and an != "n":
                    self.valeurs[(n, an, v)] += 1
                if an in POINTEURS:
                    for t in v.split():
                        if t.startswith("#"):
                            self.pointeurs.append((n, an, t[1:]))
            i = el.get(XML_ID)
            if i:
                if i in self.ids:
                    self.doublons[i] += 1
                self.ids[i] = el

    def pendants(self):
        return [(n, a, t) for n, a, t in self.pointeurs if t not in self.ids]


# ------------------------------------------------------------------ comparaison

def delta(avant, apres):
    cles = set(avant) | set(apres)
    return {k: (avant.get(k, 0), apres.get(k, 0)) for k in cles if avant.get(k, 0) != apres.get(k, 0)}


def comparer(A, B):
    """Les modifications, groupées par nature. Chaque entrée : dict(nature, quoi, portee, detail, cle)."""
    mods = []

    # 1. éléments : par (zone, parent, nom), puis repérage des renommages et des déplacements
    d_el = delta(A.elements, B.elements)
    par_nom = collections.defaultdict(lambda: [0, 0])
    for (z, p, n), (x, y) in d_el.items():
        par_nom[n][0] += x
        par_nom[n][1] += y
    total_A = collections.Counter()
    total_B = collections.Counter()
    for (z, p, n), c in A.elements.items():
        total_A[n] += c
    for (z, p, n), c in B.elements.items():
        total_B[n] += c

    disparus = {n for n in total_A if total_B.get(n, 0) == 0}
    apparus_ou_accrus = {n: total_B[n] - total_A.get(n, 0) for n in total_B if total_B[n] > total_A.get(n, 0)}
    renommes = {}
    for n in sorted(disparus):
        # même nombre (à 5 % près) apparu sous le même parent, ou sous un élément du nom disparu
        parents_A = {p for (z, p, m) in A.elements if m == n}
        cands = []
        for m, gain in apparus_ou_accrus.items():
            if m in renommes.values():
                continue
            parents_B = {p for (z, p, k), (x, y) in d_el.items() if k == m and y > x}
            if abs(gain - total_A[n]) <= max(1, total_A[n] // 20) and (parents_A & parents_B or m in parents_B):
                cands.append(m)
        if len(cands) == 1:
            renommes[n] = cands[0]
            mods.append(dict(nature="renommage", cle="ren:%s" % n,
                             quoi="`%s` remplacé par `%s`" % (n, cands[0]),
                             portee="%d `%s` → %d `%s` ajoutés" % (total_A[n], n, apparus_ou_accrus[cands[0]], cands[0]),
                             detail=sorted("%s/%s" % (z, p) for (z, p, m) in A.elements if m == n)[:6]))

    for n, (x, y) in sorted(par_nom.items()):
        if n in renommes or n in renommes.values():
            continue
        lignes = sorted(((z, p), xa, yb) for (z, p, m), (xa, yb) in d_el.items() if m == n)
        if x == y:
            # même nombre au total : des éléments ont changé de place
            depl = ["%s/%s : %d → %d" % (z, p, xa, yb) for (z, p), xa, yb in lignes]
            mods.append(dict(nature="déplacement", cle="depl:%s" % n,
                             quoi="`%s` déplacés" % n, portee="%d `%s` concernés" % (sum(max(0, yb - xa) for _, xa, yb in lignes), n),
                             detail=depl))
        else:
            sens = "ajoutés" if y > x else "retirés"
            x, y = total_A.get(n, 0), total_B.get(n, 0)
            sens = "ajoutés" if y > x else "retirés"
            mods.append(dict(nature="élément", cle="el:%s" % n,
                             quoi="`%s` %s" % (n, sens),
                             portee="%d → %d (%+d)" % (x, y, y - x),
                             detail=["%s/%s : %d → %d" % (z, p, xa, yb) for (z, p), xa, yb in lignes][:8]))

    # 2. attributs : nombre d'occurrences par (élément, attribut)
    for (n, a), (x, y) in sorted(delta(A.attributs, B.attributs).items()):
        if n in renommes or n in renommes.values():
            continue
        if (n not in total_A or n not in total_B) and a != "xml:id":
            continue  # élément entièrement ajouté ou retiré : déjà compté avec lui
        mods.append(dict(nature="attribut", cle="at:%s@%s" % (n, a),
                         quoi="`@%s` sur `%s` %s" % (a, n, "ajouté" if y > x else "retiré"),
                         portee="%d → %d (%+d)" % (x, y, y - x), detail=[]))
    for (n, a, v), (x, y) in sorted(delta(A.valeurs, B.valeurs).items()):
        if n in renommes or n in renommes.values() or (n not in total_A or n not in total_B):
            continue
        mods.append(dict(nature="valeur", cle="val:%s@%s=%s" % (n, a, v),
                         quoi="`%s[@%s='%s']`" % (n, a, v), portee="%d → %d (%+d)" % (x, y, y - x), detail=[]))

    # 3. éléments identifiés présents des deux côtés : changement de place ou d'identifiant
    communs = set(A.ids) & set(B.ids)
    places = collections.Counter()
    exemples = collections.defaultdict(list)
    for i in communs:
        a, b = A.ids[i], B.ids[i]
        za, zb = zone(a), zone(b)
        pa, pb = a.getparent(), b.getparent()
        pa = nom(pa) if pa is not None else "-"
        pb = nom(pb) if pb is not None else "-"
        if (za, pa) != (zb, pb):
            k = (nom(b), "%s/%s" % (za, pa), "%s/%s" % (zb, pb))
            places[k] += 1
            if len(exemples[k]) < 4:
                exemples[k].append(i)
    for (n, de, vers), c in places.most_common():
        mods.append(dict(nature="déplacement", cle="mv:%s:%s:%s" % (n, de, vers),
                         quoi="`%s` identifiés déplacés de `%s` vers `%s`" % (n, de, vers),
                         portee="%d" % c, detail=["ex. " + ", ".join(exemples[(n, de, vers)])]))
    ids_retires = sorted(set(A.ids) - set(B.ids))
    ids_ajoutes = sorted(set(B.ids) - set(A.ids))
    if ids_retires:
        mods.append(dict(nature="identifiant", cle="id-", quoi="`@xml:id` disparus",
                         portee="%d" % len(ids_retires), detail=["ex. " + ", ".join(ids_retires[:8])]))
    if ids_ajoutes:
        par_el = collections.Counter(nom(B.ids[i]) for i in ids_ajoutes)
        mods.append(dict(nature="identifiant", cle="id+", quoi="`@xml:id` nouveaux",
                         portee="%d (%s)" % (len(ids_ajoutes), ", ".join("%s %d" % kv for kv in par_el.most_common(6))),
                         detail=["ex. " + ", ".join(ids_ajoutes[:8])]))

    # 4. teiHeader : comparaison fine, nœud par nœud (petit, et chaque retouche compte)
    mods += comparer_entete(A.racine, B.racine)

    # 5. texte : mots changés, unité par unité (éléments à @xml:id présents des deux côtés)
    # texte : le contenu du balisage ajouté ou retiré est déjà compté avec lui ; un renommage garde le sien
    ren = set(renommes) | set(renommes.values())
    gagnes = {n for n in total_B if total_B[n] > total_A.get(n, 0)} - ren
    perdus = {n for n in total_A if total_A[n] > total_B.get(n, 0)} - ren
    mods += comparer_texte(A, B, communs, gagnes, perdus)
    return mods, renommes


def feuilles_entete(racine):
    h = racine.find("{%s}teiHeader" % TEI)
    res = collections.OrderedDict()
    if h is None:
        return res
    for el in h.iter():
        if not isinstance(el.tag, str):
            continue
        c = chemin_entete(el)
        if len(el) == 0 and texte(el):
            res.setdefault(c, []).append(texte(el))
        for a, v in el.attrib.items():
            res.setdefault("%s/@%s" % (c, nom_attr(a)), []).append(v)
    return res


def chemin_entete(el):
    parts = []
    for e in [el] + list(el.iterancestors()):
        n = nom(e)
        if n == "TEI":
            break
        parts.append(n)
    return "/".join(reversed(parts))


def comparer_entete(RA, RB):
    fa, fb = feuilles_entete(RA), feuilles_entete(RB)
    mods = []
    groupes = collections.OrderedDict()
    for c in list(fa) + [k for k in fb if k not in fa]:
        va, vb = fa.get(c, []), fb.get(c, [])
        if va == vb:
            continue
        # regrouper sous le 3e niveau (fileDesc/titleStmt/…) pour une ligne lisible par bloc
        bloc = "/".join(c.split("/")[:3]).split("/@")[0]
        if not va:
            groupes.setdefault(bloc, []).append("+ `%s` = %s" % (c, court(" | ".join(vb))))
        elif not vb:
            groupes.setdefault(bloc, []).append("− `%s` (était %s)" % (c, court(" | ".join(va))))
        else:
            groupes.setdefault(bloc, []).append("~ `%s` : %s → %s" % (c, court(" | ".join(va)), court(" | ".join(vb))))
    for bloc, det in groupes.items():
        mods.append(dict(nature="teiHeader", cle="hd:%s" % bloc, quoi="`%s` modifié" % bloc,
                         portee="%d changement(s)" % len(det), detail=det[:15] + (["… %d de plus" % (len(det) - 15)] if len(det) > 15 else [])))
    return mods


def court(s, n=90):
    s = s.replace("|", "¦")
    return s if len(s) <= n else s[:n - 1] + "…"


def unites(inv, communs):
    """Unités de texte : éléments à @xml:id des deux côtés, sans autre unité dedans (les plus fines),
    hors teiHeader."""
    retenus = []
    for i in communs:
        el = inv.ids[i]
        if zone(el) == "teiHeader":
            continue
        if any(d.get(XML_ID) in communs for d in el.iterdescendants() if isinstance(d.tag, str)):
            continue
        retenus.append(i)
    return retenus


def mots(el):
    return texte(el).split(" ")


def texte_marque(el, marques):
    """Texte de l'unité caractère par caractère, avec pour chacun : est-il dans un élément d'un des
    types `marques` ? Blancs XML normalisés comme dans texte()."""
    car, drap = [], []

    def parcourir(e, dedans):
        d = dedans or (e is not el and isinstance(e.tag, str) and nom(e) in marques)
        if isinstance(e.tag, str) and e.text:
            car.extend(e.text)
            drap.extend([d] * len(e.text))
        for f in e:
            parcourir(f, d)
            if f.tail:
                car.extend(f.tail)
                drap.extend([dedans] * len(f.tail))
    parcourir(el, False)
    t, f, blanc = [], [], False
    for c, d in zip(car, drap):
        if c in " \t\r\n":
            if not blanc and t:
                t.append(" ")
                f.append(d)
            blanc = True
        else:
            t.append(c)
            f.append(d)
            blanc = False
    while t and t[-1] == " ":
        t.pop()
        f.pop()
    # un blanc qui borde un élément marqué va avec lui (l'espace avant un <listRef> ajouté n'est pas du texte)
    for k, c in enumerate(t):
        if c == " " and not f[k] and ((k > 0 and f[k - 1]) or (k + 1 < len(t) and f[k + 1])):
            f[k] = True
    return "".join(t), f


def contexte(t, a, b):
    """Étend [a, b) aux limites de mots pour un extrait lisible."""
    while a > 0 and t[a - 1] != " ":
        a -= 1
    while b < len(t) and t[b] != " ":
        b += 1
    return t[a:b]


def comparer_texte(A, B, communs, gagnes, perdus):
    """Texte changé, caractère par caractère, dans chaque unité identifiée des deux côtés.
    N'est pas compté comme texte : ce qui est inséré à l'intérieur d'un élément d'un type qui a
    gagné des occurrences (renvois, titres, auteurs ajoutés…), ni ce qui est retiré à l'intérieur
    d'un type qui en a perdu — c'est le contenu du balisage ajouté ou retiré, déjà compté avec lui."""
    changes = []
    for i in unites(A, communs):
        ta, fa = texte_marque(A.ids[i], perdus)
        tb, fb = texte_marque(B.ids[i], gagnes)
        if ta == tb:
            continue
        sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
        for op, a1, a2, b1, b2 in sm.get_opcodes():
            if op == "equal":
                continue
            reste_a = "".join(c for c, d in zip(ta[a1:a2], fa[a1:a2]) if not d)
            reste_b = "".join(c for c, d in zip(tb[b1:b2], fb[b1:b2]) if not d)
            if reste_a == reste_b:
                continue
            changes.append((i, contexte(ta, a1, a2), contexte(tb, b1, b2)))
    vis = lambda t: t.replace("\u00a0", "⍽").replace("\u202f", "⍽")
    sans_blancs = lambda t: re.sub(r"[ \u00a0\u202f]", "", t)
    # typographie (seuls les blancs diffèrent) à part : elle noierait les vraies modifications
    typo = [(i, vis(av), vis(ap)) for i, av, ap in changes if sans_blancs(av) == sans_blancs(ap)]
    changes = [(i, vis(av), vis(ap)) for i, av, ap in changes if sans_blancs(av) != sans_blancs(ap)]
    mods = []
    if typo:
        m = collections.Counter((av, ap) for _, av, ap in typo)
        mods.append(dict(nature="texte", cle="typo", quoi="typographie : blancs et espaces insécables",
                         portee="%d changement(s), %d unité(s)" % (len(typo), len({i for i, _, _ in typo})),
                         detail=["« %s » → « %s » ×%d" % (av, ap, c) for (av, ap), c in m.most_common(10)]
                         + ["⍽ = espace insécable"]))
    if not changes:
        return mods
    # regrouper les changements identiques (même avant/après) : une coquille corrigée partout = 1 ligne
    motifs = collections.Counter((av, ap) for _, av, ap in changes)
    ex = {}
    for i, av, ap in changes:
        ex.setdefault((av, ap), i)
    det = ["« %s » → « %s » ×%d (ex. %s)" % (court(av, 60) or "∅", court(ap, 60) or "∅", c, ex[(av, ap)])
           for (av, ap), c in motifs.most_common(30)]
    if len(motifs) > 30:
        det.append("… %d autres motifs" % (len(motifs) - 30))
    det.append("Contenu inséré dans du balisage ajouté (%s) ou retiré dans du balisage retiré (%s) "
               "non compté comme texte."
               % (", ".join("`%s`" % n for n in sorted(gagnes)) or "—", ", ".join("`%s`" % n for n in sorted(perdus)) or "—"))
    return mods + [dict(nature="texte", cle="txt", quoi="texte modifié (hors typographie et contenu du balisage ajouté ou retiré)",
                        portee="%d changement(s), %d unité(s)" % (len(changes), len({i for i, _, _ in changes})),
                        detail=det)]


# ------------------------------------------------------------------ attribution aux commits

def signature(inv):
    """Ce qui permet de dire qu'une modification a bougé entre deux commits."""
    s = {}
    for (z, p, n), c in inv.elements.items():
        s["el:%s" % n] = s.get("el:%s" % n, 0) + c
        s["pl:%s:%s/%s" % (n, z, p)] = c
    for (n, a), c in inv.attributs.items():
        s["at:%s@%s" % (n, a)] = c
    for (n, a, v), c in inv.valeurs.items():
        s["val:%s@%s=%s" % (n, a, v)] = c
    s["ids"] = len(inv.ids)
    s["pendants"] = len(inv.pendants())
    for c, v in feuilles_entete(inv.racine).items():
        bloc = "/".join(c.split("/")[:3]).split("/@")[0]
        s["hd:%s" % bloc] = hash((s.get("hd:%s" % bloc, 0), c, tuple(v)))
    s["txt"] = hash(texte(inv.racine.find("{%s}text" % TEI) if inv.racine.find("{%s}text" % TEI) is not None else inv.racine))
    return s


def attribuer(depot, commits, mods, renommes):
    """Pour chaque modification, les commits où la grandeur qui la mesure a changé."""
    precedent = None
    par_commit = []
    for h, d, a, s, ch in commits:
        try:
            inv = Inventaire(lire(git(depot, "show", "%s:%s" % (h, ch), binaire=True)))
        except Exception as e:
            par_commit.append((h, d, a, s, None, str(e)[:80]))
            continue
        sig = signature(inv)
        par_commit.append((h, d, a, s, sig, ""))
    res = collections.defaultdict(list)
    for k in range(1, len(par_commit)):
        h, d, a, s, sig, err = par_commit[k]
        prev = next((p[4] for p in reversed(par_commit[:k]) if p[4] is not None), None)
        if sig is None or prev is None:
            continue
        for m in mods:
            if touche(m, prev, sig, renommes):
                res[m["cle"]].append(h)
    return res, par_commit


def touche(m, prev, sig, renommes):
    c = m["cle"]
    g = lambda k: (prev.get(k, 0), sig.get(k, 0))
    if c.startswith("ren:"):
        n = c[4:]
        x, y = g("el:%s" % n)
        x2, y2 = g("el:%s" % renommes[n])
        return x != y or x2 != y2
    if c.startswith("el:") or c.startswith("depl:"):
        n = c.split(":", 1)[1]
        pl = [k for k in set(prev) | set(sig) if k.startswith("pl:%s:" % n)]
        return any(prev.get(k, 0) != sig.get(k, 0) for k in pl)
    if c.startswith("mv:"):
        n = c.split(":")[1]
        pl = [k for k in set(prev) | set(sig) if k.startswith("pl:%s:" % n)]
        return any(prev.get(k, 0) != sig.get(k, 0) for k in pl)
    if c.startswith("at:") or c.startswith("val:"):
        x, y = g(c)
        return x != y
    if c.startswith("id"):
        x, y = g("ids")
        return x != y
    if c.startswith("hd:"):
        x, y = g(c)
        return x != y
    if c in ("txt", "typo"):
        return prev["txt"] != sig["txt"]
    return False


# ------------------------------------------------------------------ contrôles automatiques

def controles(A, B):
    L = []
    L.append(("`@xml:id` uniques", "%d doublon(s)" % sum(A.doublons.values()),
              "%d doublon(s)" % sum(B.doublons.values()), sum(B.doublons.values()) == 0))
    pa, pb = A.pendants(), B.pendants()
    det = collections.Counter((n, a) for n, a, t in pb)
    L.append(("renvois `#id` sans cible", "%d" % len(pa),
              "%d%s" % (len(pb), (" (" + ", ".join("%s/@%s %d" % (n, a, c) for (n, a), c in det.most_common(5)) + ")") if pb else ""),
              len(pb) == 0))
    def orphelines(inv):
        vises = {t for _, _, t in inv.pointeurs}
        return sorted(i for i, el in inv.ids.items() if nom(el) == "note" and zone(el) != "teiHeader"
                      and el.getparent() is not None and i not in vises
                      and any(nom(a) == "back" for a in el.iterancestors()))
    oa, ob = orphelines(A), orphelines(B)
    L.append(("notes du `back` qu'aucun renvoi ne vise", "%d" % len(oa),
              "%d%s" % (len(ob), (" (" + ", ".join(ob[:6]) + ("…" if len(ob) > 6 else "") + ")") if ob else ""),
              len(ob) == 0))
    na = sum(c for (z, p, n), c in A.elements.items() if n == "note" and z != "teiHeader")
    nb = sum(c for (z, p, n), c in B.elements.items() if n == "note" and z != "teiHeader")
    L.append(("nombre de `note` (hors teiHeader)", "%d" % na, "%d" % nb, na == nb))
    ta = len(texte(A.racine.find("{%s}text" % TEI)).split()) if A.racine.find("{%s}text" % TEI) is not None else 0
    tb = len(texte(B.racine.find("{%s}text" % TEI)).split()) if B.racine.find("{%s}text" % TEI) is not None else 0
    L.append(("mots du `text`", "%d" % ta, "%d (%+d)" % (tb, tb - ta), None))
    return L


# ------------------------------------------------------------------ rapport

ORDRE = ["teiHeader", "identifiant", "élément", "renommage", "déplacement", "attribut", "valeur", "texte"]


def ecrire(sortie, cid, fichier, ref_desc, mods, attrib, par_commit, ctrl):
    L = ["# Validation 2 — modifications du TEI : %s" % cid, "",
         "Fichier : `%s` · référence : %s · produit le %s par `modifs.py`." % (
             fichier, ref_desc, datetime.datetime.now().strftime("%d/%m/%Y %H:%M")), "",
         "Brouillon : les lignes sont regroupées par nature, à fusionner en modifications éditoriales "
         "(un `re` retiré + un `entry` ajouté = une seule décision). Colonnes Produit par / Validation / "
         "Commentaire à remplir à la relecture.", "",
         "## Contrôles automatiques", "",
         "| Contrôle | Référence | Actuel | État |", "|---|---|---|---|"]
    for nomc, av, ap, ok in ctrl:
        L.append("| %s | %s | %s | %s |" % (nomc, av, ap, "—" if ok is None else ("✅" if ok else "⚠️")))
    L += ["", "## Modifications", "",
          "| # | Nature | Modification | Portée | Commits | Produit par | Validation | Commentaire |",
          "|---|---|---|---|---|---|---|---|"]
    mods = sorted(mods, key=lambda m: (ORDRE.index(m["nature"]) if m["nature"] in ORDRE else 99, m["quoi"]))
    for k, m in enumerate(mods, 1):
        cs = attrib.get(m["cle"], [])
        cst = ", ".join(cs[:4]) + (" +%d" % (len(cs) - 4) if len(cs) > 4 else "")
        L.append("| %d | %s | %s | %s | %s | | ✗ | |" % (k, m["nature"], m["quoi"], m["portee"], cst or "—"))
    L += ["", "## Détail", ""]
    for k, m in enumerate(mods, 1):
        if m["detail"]:
            L.append("**%d. %s** — %s" % (k, m["quoi"], m["portee"]))
            L += ["- %s" % d for d in m["detail"]]
            L.append("")
    if par_commit:
        touches = collections.defaultdict(list)
        for k, m in enumerate(mods, 1):
            for h in attrib.get(m["cle"], []):
                touches[h].append(str(k))
        L += ["## Commits qui ont touché le fichier", "",
              "| Commit | Date | Auteur | Message | Lignes du tableau |", "|---|---|---|---|---|"]
        for h, d, a, s, sig, err in par_commit:
            L.append("| %s | %s | %s | %s | %s |" % (h, d, a, court(s, 100),
                                                    ("illisible : " + err) if err else (", ".join(touches.get(h, [])) or "—")))
    with open(sortie, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


# ------------------------------------------------------------------ principal

def lire_reference(ref):
    if re.match(r"https?://", ref):
        with urllib.request.urlopen(ref, timeout=120) as r:
            return r.read()
    with open(ref, "rb") as f:
        return f.read()


def cloner_depuis_github(conf, c, depots, maj):
    """Clone complet du dépôt du corpus (organisation et branche de corpus.json) s'il manque ;
    avec --maj, le met à jour."""
    cible = os.path.join(depots, c["depot"])
    url = "%s/%s.git" % (conf["organisation"].rstrip("/"), c["depot"])
    if not os.path.isdir(os.path.join(cible, ".git")):
        os.makedirs(depots, exist_ok=True)
        print("  clone %s (%s)" % (url, c["branche"]))
        subprocess.run(["git", "clone", "-q", "--branch", c["branche"], url, cible], check=True)
    elif maj:
        git(cible, "fetch", "-q", "origin")
        git(cible, "checkout", "-q", c["branche"])
        git(cible, "merge", "-q", "--ff-only", "origin/" + c["branche"])
    return cible


def traiter(conf, c, a, travail, quand):
    """Un corpus : un rapport par fichier de data/. Rend la liste des (fichier, erreur)."""
    depot = clone_complet(cloner_depuis_github(conf, c, a.depots, a.maj), travail)
    fichiers = sorted(git(depot, "ls-files", "data").split())
    fichiers = [f for f in fichiers if f.endswith(".xml") and (not a.fichier or f.endswith(a.fichier))]
    if a.reference and len(fichiers) != 1:
        sys.exit("--reference : préciser le fichier comparé avec --fichier (%d fichiers dans data/)" % len(fichiers))
    echecs = []
    for f in fichiers:
        print("\n== %s : %s" % (c["id"], f))
        try:
            suivre = True
            if a.reference:
                av, ref_desc = lire_reference(a.reference), "`%s`" % a.reference
            else:
                h, ch, suivre = premiere_version(depot, f)
                av = git(depot, "show", "%s:%s" % (h, ch), binaire=True)
                ref_desc = "premier commit `%s` (`%s`)%s" % (h, ch, "" if suivre else " — renommages non suivis")
            A = Inventaire(lire(av))
            with open(os.path.join(depot, f), "rb") as fh:
                B = Inventaire(lire(fh.read()))
            mods, renommes = comparer(A, B)
            attrib, par_commit = ({}, [])
            if not a.sans_historique:
                commits = commits_du_fichier(depot, f, suivre)
                print("  %d commits à parcourir" % len(commits))
                attrib, par_commit = attribuer(depot, commits, mods, renommes)
            sortie = os.path.join(ICI, "rapports", "modifs_%s_%s_%s.md" % (
                c["id"], os.path.splitext(os.path.basename(f))[0], quand))
            ecrire(sortie, c["id"], f, ref_desc, mods, attrib, par_commit, controles(A, B))
            print("  %d modifications · rapport : %s" % (len(mods), sortie))
        except Exception as e:
            echecs.append((f, "%s: %s" % (type(e).__name__, str(e)[:200])))
            print("  ÉCHEC %s : %s" % (f, echecs[-1][1]))
    return echecs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coll", default="", help="corpus séparés par des virgules (défaut : tous ceux de corpus.json)")
    ap.add_argument("--depots", default=os.path.join(ICI, "depots"),
                    help="dossier des clones ; un corpus absent y est cloné depuis GitHub (défaut : ./depots)")
    ap.add_argument("--maj", action="store_true", help="mettre les clones à jour depuis GitHub avant de comparer")
    ap.add_argument("--reference", default="", help="TEI de référence (fichier ou URL) au lieu du premier commit")
    ap.add_argument("--fichier", default="", help="fichier de data/ à comparer (défaut : tous)")
    ap.add_argument("--sans-historique", action="store_true", help="ne pas attribuer les modifications aux commits")
    a = ap.parse_args()

    conf = json.load(open(os.path.join(ICI, "corpus.json"), encoding="utf-8"))
    voulus = [v for v in a.coll.split(",") if v]
    corpus = [c for c in conf["corpus"] if not voulus or c["id"] in voulus or c["depot"] in voulus]
    inconnus = [v for v in voulus if not any(v in (c["id"], c["depot"]) for c in conf["corpus"])]
    if inconnus:
        sys.exit("corpus inconnu(s) : %s" % ", ".join(inconnus))
    if a.reference and len(corpus) != 1:
        sys.exit("--reference : un seul corpus à la fois (--coll)")
    travail = os.path.join(ICI, "rapports", "_travail")
    quand = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    bilan = []
    for c in corpus:
        print("\n##### %s" % c["id"])
        try:
            bilan.append((c["id"], traiter(conf, c, a, travail, quand)))
        except Exception as e:
            bilan.append((c["id"], [("(dépôt)", "%s: %s" % (type(e).__name__, str(e)[:200]))]))
            print("  ÉCHEC : %s" % bilan[-1][1][0][1])
    ko = [(cid, e) for cid, e in bilan if e]
    print("\n%d corpus, %d avec un échec" % (len(bilan), len(ko)))
    for cid, es in ko:
        for f, e in es:
            print("  %s · %s : %s" % (cid, f, e))
    sys.exit(1 if ko else 0)


if __name__ == "__main__":
    main()
