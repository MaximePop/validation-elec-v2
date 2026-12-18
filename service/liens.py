"""Les liens du HTML servi par DoTS mènent-ils quelque part ? Trois relevés, corpus par corpus.

    python service/liens.py --coll christofle
    python service/liens.py --coll delescluze,bellelay --unites 200
    python service/liens.py --unites 0                      # tous les corpus, toutes les unités (long)
    python service/liens.py --api http://localhost:8081/api/dts --coll interpares2

1. LIENS INERTES (dans chaque unité lue)
     sans_href    <a> qui porte une intention (classe, titre, gestionnaire) mais pas de href : un
                  mot souligné qui ne fait rien. Ne sont pas comptés : le <a> NU que DoTS pose
                  autour de chaque fragment, et le <a id|name="x"> seul, qui est une ancre.
     href_vide    href="" : dots-vue renvoie à l'accueil.
     ancre_morte  href="#x" sans id="x" ni name="x" dans le fragment. DoTS sert chaque fragment
                  sans ses voisins : une ancre pure ne vise que l'intérieur du fragment. Les ancres
                  sont cherchées dans TOUT le HTML, <aside> des notes compris. Les liens de la
                  coquille de hteiml (<aside id="aside">, un sommaire vide que dots-vue n'affiche
                  pas) ne sont pas lus.
   Ne sont pas des défauts : javascript:, http(s)://, et les liens internes, contrôlés en 2.

2. LIENS INTERNES : /<coll>/document/<ressource>?refId=<unité>, et la forme relative ?refId=<unité>
   (qui vise la ressource courante ; elle marche dans dots-vue, vérifié le 08/10)
     inconnu      la ressource ou l'unité n'existe pas dans la navigation DTS ;
     vers_hash    l'unité existe, mais dots-vue ne sait pas l'ouvrir par un clic : c'est une
                  descendante d'une unité éditée en entier (editByCiteType, sinon editByLevel de
                  la configuration du corpus). Un clic ouvre une page VIDE ; la forme correcte est
                  ?refId=<premier ancêtre ouvrable>#<unité>, donnée dans le rapport.
   Règle reproduite de dots-vue (src/views/DocumentPage.vue).

3. ANCIENS SITES (*.enc.sorbonne.fr)
     tout src, srcset ou href qui vise encore un hôte de l'ancienne ÉLEC : une image ou un
     lien qui cassera à la fermeture. Les URL sont listées, distinctes, avec une unité d'exemple.
     C'est un ⚠️ et non un ✗ : un renvoi peut être voulu (crédit de l'ancienne édition). Les
     attributs data-* (data-legacy-source…) sont des traces de provenance : listés, pas comptés.

Lecture : les unités sont prises à intervalle régulier sur toute la ressource (--unites par
ressource, 0 = toutes) ; avec --racine, aussi le document entier de chaque ressource. Trois requêtes en parallèle au plus
(--paralleles) : BaseX sature au-delà.

Rapport : rapports/liens_<date>.md (+ .json). Code de sortie 1 si un défaut est relevé.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)


def options():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--coll", default="", help="corpus de corpus.json, séparés par des virgules (défaut : tous)")
    ap.add_argument("--api", default="", help="API DTS (défaut : VCE_API, sinon http://localhost:8080/api/dts)")
    ap.add_argument("--unites", type=int, default=60, help="unités lues par ressource ; 0 = toutes (défaut 60)")
    ap.add_argument("--racine", action="store_true", help="lire aussi le document entier de chaque ressource")
    ap.add_argument("--paralleles", type=int, default=3)
    ap.add_argument("--sortie", default=os.path.join(RACINE, "rapports"))
    return ap.parse_args()


A = options() if __name__ == "__main__" else None
if A and A.api:
    os.environ["VCE_API"] = A.api
sys.path.insert(0, ICI)
from config import API, CORPUS, conf_de          # noqa: E402
from dts import ressources, membres, html_unite, echantillon, collections_servies, affichees_seules   # noqa: E402

# coquille de hteiml : un sommaire vide (<aside id="aside"><nav><header><a href="">) posé dans
# chaque fragment, que dots-vue n'affiche pas. Ses liens ne sont pas lus ; ses ancres, si.
RE_COQUILLE = re.compile(r'<aside id="aside">.*?</aside>', re.S)
RE_SANS_ANCRE = re.compile(r'\b(?:id|name|xml:id)\s*=\s*"[^"]*"', re.I)
RE_A = re.compile(r"<a\b([^>]*)>", re.I)
RE_HREF = re.compile(r'href\s*=\s*"([^"]*)"', re.I)
RE_ANCRE = re.compile(r'\b(?:id|name)\s*=\s*"([^"]+)"', re.I)
RE_ANCIEN = re.compile(r'\b(src|href|srcset|data-[\w-]+)\s*=\s*"(https?://[^"]*\.enc\.sorbonne\.fr[^"]*)"', re.I)
INERTES = ("sans_href", "href_vide", "ancre_morte")


def modele(mbs, conf):
    """Quelles unités dots-vue sait ouvrir par un clic (cf. DocumentPage.vue)."""
    toc = conf.get("tableOfContentsSettings", {}) or {}
    types = [t for t in (toc.get("editByCiteType") or []) if t]
    niveau = toc.get("editByLevel") if isinstance(toc.get("editByLevel"), (int, float)) else 0
    valide = any(m.get("citeType") in types for m in mbs)
    a_editer = {m["identifier"] for m in mbs
                if (m.get("citeType") in types if valide else m.get("level") == niveau)}
    parent = {m["identifier"]: m.get("parent") for m in mbs}
    enfants = collections.defaultdict(list)
    for m in mbs:
        enfants[m.get("parent")].append(m["identifier"])
    caches, pile = set(), [c for t in a_editer for c in enfants.get(t, [])]
    while pile:
        n = pile.pop()
        if n not in caches:
            caches.add(n)
            pile.extend(enfants.get(n, []))

    def cible(u):
        while u in caches and parent.get(u):
            u = parent[u]
        return u
    return {"ids": set(parent), "caches": caches, "cible": cible}


def examiner(coll, res, ref, modeles):
    h = html_unite(res, ref)
    ou = "%s?refId=%s" % (res, ref or "(racine)")
    d, ex, anciens = collections.Counter(), {}, {}
    if h is None:
        d["injoignable"] += 1
        ex["injoignable"] = (ou, "le document ne répond pas")
        return d, ex, anciens

    def exemple(k, texte):
        d[k] += 1
        ex.setdefault(k, (ou, texte))

    ancres = set(RE_ANCRE.findall(h))
    # un préfixe de déploiement (/elec/ sur le serveur) est admis devant /<corpus>/document/
    interne = re.compile(r"^(?:/[^/?#]+)?/" + re.escape(coll) + r"/document/([^?#/]+)\?refId=([^#&]+)(?:#(.*))?$")
    relatif = re.compile(r"^\?refId=([^#&]+)(?:#(.*))?$")
    for attrs in RE_A.findall(RE_COQUILLE.sub("", h)):
        m = RE_HREF.search(attrs)
        if not m:
            # <a id="x"> ou <a name="x"> seul est une ancre (une cible), pas un lien
            if RE_SANS_ANCRE.sub("", attrs).strip():
                exemple("sans_href", attrs.strip()[:80])
            continue
        href = m.group(1).strip()
        d["liens"] += 1
        if href == "" and re.search(r'class="bookmark"', attrs):
            # « § » de hteiml à côté des titres : masqué par la CSS (visibility: hidden), un clic
            # laisse sur l'unité. Compté à part, pas comme lien inerte.
            d["bookmark_masque"] += 1
        elif href == "":
            exemple("href_vide", 'href=""')
        elif href.startswith("#"):
            # le navigateur décode la cible (« #fran%C3%A7aises » trouve id="françaises")
            if href[1:] not in ancres and urllib.parse.unquote(href[1:]) not in ancres:
                exemple("ancre_morte", href[:80])
        else:
            mi = interne.match(href) or relatif.match(href)
            if mi:
                d["internes"] += 1
                if href.startswith("?"):
                    d["relatifs"] += 1
                res2, x = (mi.group(1), mi.group(2)) if mi.re is interne else (res, mi.group(1))
                m2 = modeles.get(res2)
                if m2 is None or x not in m2["ids"]:
                    exemple("inconnu", href[:100])
                elif x in m2["caches"]:
                    exemple("vers_hash", "%s → corriger en ?refId=%s#%s" % (href[:80], m2["cible"](x), x))
    for attr, u in RE_ANCIEN.findall(h):
        genre = "image" if attr.lower() in ("src", "srcset") else ("lien" if attr.lower() == "href" else attr)
        if genre in ("image", "lien"):
            d["ancien_" + genre] += 1
        else:
            d["provenance"] += 1      # data-* : une trace de provenance, pas un lien
        anciens.setdefault(u, [genre, 0, ou])[1] += 1
    return d, ex, anciens


def corpus(coll, n_unites, paralleles, racine=False):
    conf = conf_de(coll)
    ress = ressources(coll)
    modeles, travaux = {}, []
    for r in ress:
        mbs = membres(r)
        modeles[r] = modele(mbs, conf)
        edites = set((conf.get("tableOfContentsSettings") or {}).get("editByCiteType") or [])
        travaux += ([(r, None)] if racine else []) + [(r, u) for u in echantillon(affichees_seules(mbs, edites), n_unites)]
    tot, ex, anciens = collections.Counter(), {}, {}
    with ThreadPoolExecutor(max_workers=paralleles) as p:
        for d, e, a in p.map(lambda t: examiner(coll, t[0], t[1], modeles), travaux):
            tot.update(d)
            for k, v in e.items():
                ex.setdefault(k, v)
            for u, (g, n, ou) in a.items():
                anciens.setdefault(u, [g, 0, ou])[1] += n
    tot["unites_lues"] = len(travaux)
    return {"ressources": ress, "compte": dict(tot), "exemples": ex,
            "anciens": dict(sorted(anciens.items(), key=lambda kv: -kv[1][1]))}


def verdict(r):
    c = r["compte"]
    if not r["ressources"]:
        return "—"
    defauts = sum(c.get(k, 0) for k in INERTES + ("inconnu", "vers_hash", "injoignable"))
    if defauts:
        return "✗"
    return "⚠️" if c.get("ancien_image") or c.get("ancien_lien") else "✅"


def ecrire(res, horodatage, n_unites):
    os.makedirs(A.sortie, exist_ok=True)
    base = os.path.join(A.sortie, "liens_%s" % horodatage)
    L = ["# Validation des liens — %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "",
         "API `%s` · %s unités par ressource, plus la racine" % (API, n_unites or "toutes"), "",
         "| corpus | verdict | unités lues | liens | sans href | href vide | ancre morte | "
         "internes (dont relatifs) | inconnus | vers une unité non ouvrable | anciens sites (images / liens) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for coll, r in res.items():
        c = r["compte"]
        L.append("| %s | %s | %d | %d | %d | %d | %d | %d (%d) | %d | %d | %d / %d |" % (
            coll, verdict(r), c.get("unites_lues", 0), c.get("liens", 0), c.get("sans_href", 0),
            c.get("href_vide", 0), c.get("ancre_morte", 0), c.get("internes", 0), c.get("relatifs", 0),
            c.get("inconnu", 0), c.get("vers_hash", 0), c.get("ancien_image", 0), c.get("ancien_lien", 0)))
    L += ["", "✗ = au moins un lien inerte, un lien interne faux, un renvoi vers l'ancien site ou une unité "
          "injoignable ; ⚠️ = seulement des renvois vers l'ancien site, à regarder ; — = corpus non servi par cette API.", ""]
    for coll, r in res.items():
        if verdict(r) not in ("✗", "⚠️"):
            continue
        L += ["## %s" % coll, ""]
        for k, (ou, t) in r["exemples"].items():
            L.append("- **%s** (%d) — 1er exemple : `%s` : `%s`" % (k, r["compte"].get(k, 0), ou, t))
        vrais = [(u, v) for u, v in r["anciens"].items() if v[0] in ("image", "lien")]
        if vrais:
            L += ["", "Images et liens vers l'ancien site encore servis (%d adresses distinctes) :" % len(vrais), ""]
            for u, (g, n, ou) in vrais[:40]:
                L.append("- %s ×%d `%s` (ex. `%s`)" % (g, n, u, ou))
        if r["compte"].get("provenance"):
            L += ["", "Traces de provenance (data-*) vers l'ancien site, non comptées : %d." % r["compte"]["provenance"]]
        L.append("")
    with open(base + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return base + ".md"


def main():
    servies = set(collections_servies())
    if not servies:
        print("L'API ne répond pas : %s" % API)
        return 2
    choisis = [c for c in (A.coll.split(",") if A.coll else CORPUS) if c]
    res = {}
    for coll in choisis:
        if coll not in servies:
            print("%-22s non servi par %s" % (coll, API))
            res[coll] = {"ressources": [], "compte": {}, "exemples": {}, "anciens": {}}
            continue
        r = corpus(coll, A.unites, A.paralleles, A.racine)
        res[coll] = r
        c = r["compte"]
        print("%-22s %s %5d unités | %6d liens | inertes %d | inconnus %d | non ouvrables %d | anciens sites %d"
              % (coll, verdict(r), c.get("unites_lues", 0), c.get("liens", 0),
                 sum(c.get(k, 0) for k in INERTES), c.get("inconnu", 0), c.get("vers_hash", 0),
                 sum(v for k, v in c.items() if k.startswith("ancien_"))))
    md = ecrire(res, datetime.datetime.now().strftime("%Y%m%d-%H%M"), A.unites)
    print("Rapport : %s" % md)
    return 1 if any(verdict(r) == "✗" for r in res.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
