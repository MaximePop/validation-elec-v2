"""Quel contrôle couvre quel problème de PROBLEMES_A_DETECTER.md.

Sans cette table, chaque script dit ce qu'il a trouvé mais personne ne sait ce qui n'a jamais
été regardé. C'est elle qui permet au rapport final de montrer les 104 cases — cochées, en
défaut, ou **jamais vérifiées**.

    identifiant de contrôle  ->  numéro(s) de problème

Les identifiants viennent de :
    P.., R..   recette_corpus.py          D..   depots_migration_check.py
    A-..       controle_affichage.py      V..   verify_corpus.py (les huit compteurs)
    CSS/XSL/RNG/BASES                     valider_sources.py
    N..        crawl_complet.py — ceux-là portent déjà le numéro du problème
"""

COUVRE = {
    # --- recette_corpus.py, phase source -------------------------------
    "P01": [52], "P02": [52], "P03": [45],
    "P04": [82], "P05": [33], "P06": [27], "P07": [10], "P08": [34],
    "P09": [36], "P10": [30],
    "P11": [26], "P12": [22], "P13": [83], "P14": [24], "P15": [22],
    "P16": [84], "P17": [23],
    "P18": [90], "P19": [91], "P20": [92], "P21": [93], "P22": [94],
    "P23": [95], "P24": [96], "P25": [28], "P26": [97], "P27": [99],
    "P28": [86], "P29": [25], "P30": [87], "P31": [88], "P32": [89],
    "P33": [104], "P34": [52], "P35": [102], "P36": [101],

    # --- recette_corpus.py, phase rendu --------------------------------
    "R01": [29], "R02": [23], "R03": [24], "R04": [42], "R05": [16],
    "R06": [13], "R07": [28], "R08": [98], "R09": [31],
    "R10": [8, 9, 10, 7, 12, 11, 4],
    "R11": [38, 4], "R12": [44],
    "R13": [58], "R14": [60], "R15": [59],
    "R16": [53], "R17": [53], "R18": [53], "R19": [57], "R20": [55],
    "R21": [50], "R22": [50], "R23": [15], "R24": [42], "R25": [43],
    "R26": [44], "R27": [19],

    # --- depots_migration_check.py -------------------------------------
    "D1": [45, 52], "D2": [52], "D3": [52], "D4": [90], "D5": [52],
    "D6": [45], "D7": [45], "D8": [45],

    # --- controle_affichage.py -----------------------------------------
    "A-deborde": [38], "A-contras": [39], "A-hauteur": [40],
    "A-hors": [38], "A-spans": [19], "A-impr": [41], "A-vide": [25],
    # ce que seul le navigateur voit, collecte par la meme passe
    "A-charge": [1], "A-blanche": [2], "A-js": [4], "A-reseau": [5], "A-http": [6],

    # --- controles_manquants.py -----------------------------------------
    "M01": [77], "M02": [63], "M03": [85], "M04": [49], "M05": [51],
    "M06": [100], "M07": [70], "M08": [64], "M09": [67], "M10": [54],

    # --- controle_affichage.py, passe navigateur -------------------------
    "A-vignette": [48], "A-fantome": [73], "A-sommaires": [69],
    "A-clic": [14], "A-repli": [74], "A-lent": [75], "A-navvar": [76],
    "A-telech": [68],

    # --- valider_sources.py ---------------------------------------------
    "CSS": [37], "XSL": [37], "RNG": [35], "BASES": [35],

    # --- controle_xml.py : les XML du dépôt (bonne formation, pointeurs, texte) ----
    "XML-pointeur": [10], "XML-doublon": [27], "XML-mojibake": [66],
    "XML-entite": [18], "XML-balise": [17], "XML-structure": [35],
}

# Ce que personne ne mesure aujourd'hui, et pourquoi. Le rapport le dit plutôt que de laisser
# croire à un silence rassurant.
SANS_CONTROLE = {
    56: "le html_strip de l'indexeur : décision en attente, pas de contrôle",
    61: "relevé des interactions de l'ancien site : jugement humain",
    62: "fraîcheur du cache : aucun contrôle ne la mesure",
    65: "comparer dev.chartes au local : hors de ce poste",
    103: "page de garde à la racine : jugement éditorial",
}


def numeros_de(ident):
    """Les problèmes que couvre un identifiant de contrôle."""
    if ident in COUVRE:
        return COUVRE[ident]
    # valider_sources.py écrit son mode en minuscules (css, xsl, rng, bases)
    if ident.upper() in COUVRE:
        return COUVRE[ident.upper()]
    if ident.startswith("N") and ident[1:].isdigit():   # crawl : déjà un numéro
        return [int(ident[1:])]
    for cle, nums in COUVRE.items():                    # A-spans_vides -> A-spans
        if ident.startswith(cle):
            return nums
    return []


def tous_couverts():
    """Tous les numéros qu'au moins un contrôle sait regarder."""
    out = set()
    for nums in COUVRE.values():
        out |= set(nums)
    return out
