"""Moissonne les anciens sites ELEC tant qu'ils repondent, pour garder l'etalon de comparaison.

    python service/moissonner_elec.py                      # tous les corpus
    python service/moissonner_elec.py --corpus christofle,sanctoral_elec
    python service/moissonner_elec.py --max-pages 500      # plafond par corpus

Ecrit dans etalon-elec/<corpus>/ :
  pages/<nom aplati>.html   le HTML brut, tel que servi
  assets/<nom aplati>       les feuilles CSS (dont celle d'impression) et les scripts
  index.json                une entree par URL : chemin local, code HTTP, taille, titre, morte ?

Pourquoi maintenant : les hotes historiques repondaient encore le 2026-09-22 (verifie), mais rien
ne garantit qu'ils repondront demain. Sans cet etalon, la couverture du texte (§9.3) et la parite
d'arborescence (§9.4) deviennent invérifiables pour toujours.

Trois precautions tirees du journal :
  - ELEC repond HTTP 200 avec un corps « Erreur interne (pas de fichier demande) » : un comptage
    par code de retour conclut a tort que tout va bien. Ces pages sont marquees mortes et ne sont
    pas suivies.
  - les sites ne repondent qu'en HTTP (https ne repond pas) ;
  - on ne fait que LIRE des pages publiques ; rien n'est envoye, rien n'est modifie ailleurs.

Le moissonnage est REPRENABLE : une page deja sur le disque n'est pas redemandee.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import ETALON as RACINE                      # noqa: E402
UA = {"User-Agent": "Mozilla/5.0 (moissonnage d'archive ELEC, poste local ENC)"}
TIMEOUT = 30

# Adresses relevees dans les idno des TEI servis (scripts/d14e_legacy_probe.py, logs/d5_idno_res.json).
# CLEM et ENCPOS n'ont aucune adresse ELEC qui reponde ; ducange et NDCH sont hors perimetre.
SITES = {
    "actesroyauxdupoitou": "http://corpus.enc.sorbonne.fr/actesroyauxdupoitou/",
    "bellelay": "http://el.enc.sorbonne.fr/bellelay/",
    "delescluze": "http://elec.enc.sorbonne.fr/delescluze/",
    "monumentshistoriques": "http://elec.enc.sorbonne.fr/monumentshistoriques/",
    "arbrissel": "http://elec.enc.sorbonne.fr/arbrissel/",
    "cartulaires": "http://elec.enc.sorbonne.fr/cartulaires/",
    "christofle": "http://elec.enc.sorbonne.fr/christofle/",
    "chroniqueslatines": "http://elec.enc.sorbonne.fr/chroniqueslatines/",
    "cid": "http://elec.enc.sorbonne.fr/cid/",
    "cjc": "http://elec.enc.sorbonne.fr/josticeetplet/",
    "comptes": "http://elec.enc.sorbonne.fr/montferrand/",
    "dubourg": "http://elec.enc.sorbonne.fr/dubourg/",
    "edits": "http://elec.enc.sorbonne.fr/editsdepacification/",
    "formulaires": "http://elec.enc.sorbonne.fr/morchesne/",
    "interpares2": "http://elec.enc.sorbonne.fr/interpares2/",
    "miroir": "http://elec.enc.sorbonne.fr/miroir/",
    "obituaires": "http://elec.enc.sorbonne.fr/obituairestmont/",
    "saint-denis": "http://saint-denis.enc.sorbonne.fr/",
    "saintgermaindespres": "http://elec.enc.sorbonne.fr/saintgermaindespres/",
    "sanctoral_elec": "http://elec.enc.sorbonne.fr/sanctoral/",
    "testaments-poilus": "http://elec.enc.sorbonne.fr/testaments-de-poilus/",
}

MORTE = re.compile(r"Erreur interne\s*\(pas de fichier demand", re.I)
BINAIRE = re.compile(r"\.(jpe?g|png|gif|tiff?|svg|ico|pdf|zip|gz|mp[34]|avi|mov|docx?|xlsx?|odt)$", re.I)
ASSET = re.compile(r"\.(css|js)$", re.I)


class Liens(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.liens, self.titre, self._t = [], "", False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "a" and d.get("href"):
            self.liens.append(d["href"])
        elif tag == "link" and d.get("href"):
            self.liens.append(d["href"])          # feuilles de style, dont l'impression
        elif tag == "script" and d.get("src"):
            self.liens.append(d["src"])
        elif tag == "frame" and d.get("src"):
            self.liens.append(d["src"])
        elif tag == "title":
            self._t = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._t = False

    def handle_data(self, data):
        if self._t:
            self.titre += data.strip()[:200]


def nom_local(url, base):
    """Nom de fichier plat et lisible, derive du chemin de l'URL."""
    p = urllib.parse.urlsplit(url)
    chemin = p.path[len(urllib.parse.urlsplit(base).path):].strip("/")
    if p.query:
        chemin += "__" + p.query
    if not chemin:
        chemin = "index"
    chemin = re.sub(r"[^A-Za-z0-9._-]+", "_", chemin).strip("_")[:150]
    return chemin or "index"


def telecharger(url):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.getcode(), r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, b"", ""
    except Exception as e:
        return 0, str(e).encode("utf-8", "replace"), "erreur"


def moissonner(corpus, base, max_pages, verrou):
    dossier = os.path.join(RACINE, corpus)
    d_pages = os.path.join(dossier, "pages")
    d_assets = os.path.join(dossier, "assets")
    for d in (d_pages, d_assets):
        os.makedirs(d, exist_ok=True)
    fiche = os.path.join(dossier, "index.json")
    index = {}
    if os.path.isfile(fiche):
        try:
            index = json.load(open(fiche, encoding="utf-8"))
        except Exception:
            index = {}

    hote = urllib.parse.urlsplit(base).netloc
    prefixe = urllib.parse.urlsplit(base).path
    a_faire, vus = [base], {base}
    pages, mortes, assets, erreurs = 0, 0, 0, 0
    injoignable = False
    t0 = time.time()

    while a_faire and pages < max_pages:
        url = a_faire.pop(0)
        deja = index.get(url)
        if deja and deja.get("fichier") and os.path.isfile(os.path.join(dossier, deja["fichier"])):
            corps = open(os.path.join(dossier, deja["fichier"]), "rb").read()
            code, ctype = deja.get("code", 200), deja.get("content_type", "text/html")
        elif injoignable:
            erreurs += 1                          # l'ancien site ne répond plus : on ne compte que la moisson déjà faite
            continue
        else:
            code, corps, ctype = telecharger(url)
            time.sleep(0.15)                      # ne pas marteler un serveur de 2010
            if code == 0 and re.search(r"timed out|10060|10061|getaddrinfo|refused", corps.decode("utf-8", "replace"), re.I):
                injoignable = True
                print("  %s : %s ne répond pas, pages restantes non demandées" % (corpus, hote), flush=True)
        est_asset = bool(ASSET.search(urllib.parse.urlsplit(url).path))
        texte = corps.decode("utf-8", "replace") if corps else ""
        morte = bool(MORTE.search(texte[:4000]))

        if code == 0 or (code >= 400):
            erreurs += 1
            index[url] = {"code": code, "erreur": texte[:200]}
            continue

        nom = nom_local(url, base)
        if est_asset:
            chemin_rel = os.path.join("assets", nom)
            assets += 1
        else:
            chemin_rel = os.path.join("pages", nom + (".html" if not nom.endswith(".html") else ""))
            pages += 1
            if morte:
                mortes += 1
        absolu = os.path.join(dossier, chemin_rel)
        if not os.path.isfile(absolu):
            with open(absolu, "wb") as f:
                f.write(corps)

        p = Liens()
        titre = ""
        if not est_asset:
            try:
                p.feed(texte)
                titre = p.titre
            except Exception:
                pass
        index[url] = {"fichier": chemin_rel.replace("\\", "/"), "code": code, "octets": len(corps),
                      "titre": titre, "morte": morte, "content_type": ctype}

        if morte or est_asset:
            continue                              # une page morte n'a pas de vrais liens a suivre
        for h in p.liens:
            if h.startswith(("mailto:", "javascript:", "#", "tel:")):
                continue
            u = urllib.parse.urldefrag(urllib.parse.urljoin(url, h))[0]
            s = urllib.parse.urlsplit(u)
            if s.netloc != hote or not s.path.startswith(prefixe):
                continue
            if BINAIRE.search(s.path):
                continue
            if u not in vus:
                vus.add(u)
                a_faire.append(u)

    with open(fiche, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    with verrou:
        print("%-22s %5d pages (%d mortes), %3d assets, %2d erreurs, %d restant(s) en file, %.0f s"
              % (corpus, pages, mortes, assets, erreurs, len(a_faire), time.time() - t0))
    return {"corpus": corpus, "base": base, "pages": pages, "mortes": mortes, "assets": assets,
            "erreurs": erreurs, "file_restante": len(a_faire), "plafond_atteint": pages >= max_pages}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="", help="liste separee par des virgules (defaut : tous)")
    ap.add_argument("--max-pages", type=int, default=3000, help="plafond de pages par corpus")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    choisis = [c for c in a.corpus.split(",") if c] or sorted(SITES)
    inconnus = [c for c in choisis if c not in SITES]
    if inconnus:
        print("corpus inconnus : %s" % ", ".join(inconnus))
        print("connus : %s" % ", ".join(sorted(SITES)))
        sys.exit(2)
    os.makedirs(RACINE, exist_ok=True)
    print("Moissonnage de %d corpus vers %s\n" % (len(choisis), RACINE))
    verrou = threading.Lock()
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        bilans = list(ex.map(lambda c: moissonner(c, SITES[c], a.max_pages, verrou), choisis))
    # le bilan est FUSIONNE avec celui des passages precedents : un passage sur quelques corpus ne
    # doit pas effacer le bilan des autres (moissonner_fichiers.py le relit, corpus par corpus)
    chemin = os.path.join(RACINE, "bilan.json")
    anciens = []
    if os.path.isfile(chemin):
        try:
            anciens = json.load(open(chemin, encoding="utf-8"))
        except Exception:
            anciens = []
    faits = {b["corpus"] for b in bilans}
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump([b for b in anciens if b.get("corpus") not in faits] + bilans, f, ensure_ascii=False, indent=1)
    print("\nTOTAL %d pages, %d mortes, %d assets, %d erreurs"
          % (sum(b["pages"] for b in bilans), sum(b["mortes"] for b in bilans),
             sum(b["assets"] for b in bilans), sum(b["erreurs"] for b in bilans)))
    plafonnes = [b["corpus"] for b in bilans if b["plafond_atteint"]]
    if plafonnes:
        print("PLAFOND ATTEINT (relancer avec --max-pages plus haut) : %s" % ", ".join(plafonnes))


if __name__ == "__main__":
    main()
