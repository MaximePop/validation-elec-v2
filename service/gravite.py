"""Gravité des problèmes détectés : ce qui fait échouer une validation, et ce qui ne fait que la nuancer.

Trois niveaux :
  bloquant   → la validation est ko (code de sortie 1) : le lecteur voit une erreur, une page blanche ou perd du contenu ;
  a_corriger → la validation passe avec réserves (code de sortie 3) : défaut réel mais non bloquant ;
  info       → listé dans le rapport, sans effet sur le verdict.

Mise à jour v2 (17/12/2026) :
  - Promotion en BLOQUANT de #1 (page non chargée), #2 (page blanche), #5 (erreur 4xx/5xx),
    #6 (requête échouée), #16 (balise en rouge), #33 (TEI mal formé), #42 (ressource 500),
    #58 (texte perdu), #66 (mojibake), ainsi que #105 (recherche /search 400),
    #106 (désalignement editByCiteType / citeType), #109 (perte de texte XSL XML→HTML).
  - Promotion de #72 (<script> dans HTML XSL) de INFO à A_CORRIGER.
"""

BLOQUANT = "bloquant"
A_CORRIGER = "a_corriger"
INFO = "info"

CODE = {None: 0, INFO: 0, A_CORRIGER: 3, BLOQUANT: 1}

PROBLEMES_BLOQUANTS = {
    1,    # page non chargée
    2,    # page blanche
    3,    # contenu vide
    4,    # erreur JavaScript
    5,    # erreur réseau 4xx/5xx
    6,    # requête échouée
    7,    # image cassée
    8,    # appel de note orphelin
    9,    # renvoi de note cassé
    10,   # lien interne non résolu
    12,   # lien vers une ressource inconnue
    14,   # unité non ouvrable par un clic
    15,   # fichier joint qui ne s'ouvre pas (200 text/html)
    16,   # balise en rouge (élément TEI non géré)
    17,   # balise affichée en clair
    18,   # entité non résolue
    27,   # identifiant en double
    33,   # TEI mal formé
    40,   # texte à hauteur nulle
    42,   # ressource morte (API 500)
    44,   # base ≠ disque
    48,   # vignette cassée
    49,   # compte des fac-similés faux
    50,   # image locale manquante
    58,   # texte publié perdu
    64,   # registre de fragments désaligné
    66,   # mojibake
    80,   # lien vers un refId inexistant
    105,  # recherche /search cassée (HTTP 400 ou serveur indisponible)
    106,  # désalignement editByCiteType / citeType DTS (unités inouvrables)
    109,  # perte de texte entre TEI XML et HTML rendu par la XSL
}

PROBLEMES_INFO = {
    11,   # lien vers l'accueil (hors bookmark masqué, vérifié par liens.py)
    35,   # TEI invalide contre le schéma de l'École (tei_all reste bloquant en V1)
    70,   # temps de réponse
    94,   # @id JSON-LD sur la chaîne entière
    104,  # indent="yes" dans la XSL
}

# Nouveaux problèmes (105..110) — les absents de BLOQUANTS et INFO valent A_CORRIGER :
# 107 : collection servie par DoTS mais absente des filtres d'accueil (A_CORRIGER)
# 108 : hack CSS content: url() sur <img> / 200 text/html masqué (A_CORRIGER)
# 110 : divergence visuelle ou fonctionnelle multi-navigateurs Firefox/WebKit (A_CORRIGER)

CONTROLES_V1 = {
    "xml": BLOQUANT, "tei_all": BLOQUANT, "mapping": BLOQUANT, "xsl": BLOQUANT,
    "depot": A_CORRIGER, "compagnons": A_CORRIGER, "css": A_CORRIGER,
    "rng": INFO,
}

LIBELLE = {BLOQUANT: "bloquant", A_CORRIGER: "à corriger", INFO: "info"}
ORDRE = {BLOQUANT: 2, A_CORRIGER: 1, INFO: 0, None: -1}


def gravite_probleme(num):
    num = int(num)
    if num in PROBLEMES_BLOQUANTS:
        return BLOQUANT
    if num in PROBLEMES_INFO:
        return INFO
    return A_CORRIGER


def pire(gravites):
    g = None
    for x in gravites:
        if ORDRE[x] > ORDRE[g]:
            g = x
    return g


def code_sortie(gravites):
    return CODE[pire(gravites)]
