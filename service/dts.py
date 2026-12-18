"""Accès commun à l'API DTS de DoTS, pour les outils de service/.

Toutes les adresses viennent de config.py (VCE_API). Lecture seule.

    from dts import ressources, membres, unites, html_unite, echantillon
"""
import json
import random
import urllib.error
import urllib.parse
import urllib.request

from config import API

q = urllib.parse.quote


def lire(url, timeout=600):
    """Le corps de la réponse (texte), ou None si la requête échoue."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def lire_json(url, timeout=600):
    t = lire(url, timeout)
    try:
        return json.loads(t) if t else None
    except ValueError:
        return None


def collections_servies():
    d = lire_json("%s/collection" % API) or {}
    return [m.get("@id") for m in d.get("member", []) if m.get("@id")]


def ressources(coll, profondeur=4):
    """Les ressources d'une collection, sous-collections comprises."""
    out, pile, vus = [], [(coll, 0)], set()
    while pile:
        c, p = pile.pop()
        if c in vus:
            continue
        vus.add(c)
        d = lire_json("%s/collection?id=%s" % (API, q(c))) or {}
        for m in d.get("member", []):
            i = m.get("@id") or m.get("identifier")
            if not i:
                continue
            if m.get("@type") == "Resource":
                out.append(i)
            elif p < profondeur:
                pile.append((i, p + 1))
    return sorted(set(out))


def membres(res):
    """Les membres de navigation d'une ressource (down=-1), ou [] si elle n'en a pas."""
    d = lire_json("%s/navigation?resource=%s&down=-1" % (API, q(res))) or {}
    return [m for m in d.get("member", []) if m.get("identifier")]


def unites(res):
    return [m["identifier"] for m in membres(res)]


def affichees_seules(mbs, edites):
    """Les identifiants que dots-vue ouvre seuls. Une unité dont un ancêtre a son citeType dans
    editByCiteType (`edites`) s'affiche DANS la page de cet ancêtre (?refId=<ancêtre>#<unité>) :
    lue seule, elle n'a ni ses notes ni son contexte, et on la juge avec son ancêtre."""
    par_id = {m.get("identifier"): m for m in mbs}

    def incluse(m):
        p, vus = par_id.get(m.get("parent")), set()
        while p and p.get("identifier") not in vus:
            vus.add(p.get("identifier"))
            if p.get("citeType") in edites:
                return True
            p = par_id.get(p.get("parent"))
        return False
    return [m["identifier"] for m in mbs if m.get("identifier") and not incluse(m)]


def html_unite(res, ref=None, timeout=600):
    """Le HTML que dots-vue demande pour une unité (mediaType=html, sans excludeFragments) ;
    sans ref, le document entier. None si la requête échoue."""
    url = "%s/document?resource=%s&mediaType=html" % (API, q(res))
    if ref:
        url += "&ref=" + q(ref)
    return lire(url, timeout)


def echantillon(ids, n, graine=0):
    """n identifiants répartis sur toute la liste (0 = tous)."""
    if not n or len(ids) <= n:
        return list(ids)
    pas = len(ids) / float(n)
    return [ids[int(i * pas)] for i in range(n)]


def tirage(ids, n, graine=0):
    """n identifiants tirés au sort (graine fixe : un passage est rejouable)."""
    if not n or len(ids) <= n:
        return list(ids)
    return random.Random(graine).sample(list(ids), n)
