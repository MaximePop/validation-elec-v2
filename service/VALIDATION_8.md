# Validation 8 — synthèse du corpus servi

On confronte le corpus servi au catalogue de 104 problèmes (`service/PROBLEMES_A_DETECTER.md`).

Le point d'entrée est `valider_service.py`, qui lance `service/tout_verifier.py` corpus par corpus.
`tout_verifier.py` joue les outils, relit leurs rapports et rattache chaque résultat à son numéro
de problème (`service/couverture.py`).

## Ce qui est branché aujourd'hui

| outil | ce qu'il contrôle | joué par `tout_verifier` | prérequis |
|---|---|---|---|
| `controle_xml.py` | bonne formation, espace de noms, xml:id en double, pointeurs sans cible (sur tout le corpus), mojibake, balises en clair, entités échappées deux fois, notes non appelées | oui (ajouté) | aucun |
| `recette_corpus.py` | source (phase P), rendu (phase R), citation, métadonnées, configuration, API | oui | DoTS pour la phase R |
| `controles_manquants.py` | navigation, fac-similés, dépôt contre base, permaliens, lenteur, registre (M) | oui | DoTS |
| `depots_migration_check.py` | dépôt GitHub et branche migration (D) | oui | aucun |
| `valider_sources.py` | CSS, XSL, RNG, bases (`--css --xsl --rng --bases`) | oui | aucun |
| `crawl_complet.py` | détecteurs sur le HTML servi, unité par unité | oui | DoTS |
| `controle_affichage.py` | écran aux 4 largeurs, impression, ce que seul le navigateur voit (A-) | oui | DoTS + dots-vue |

## Ce qui existe mais n'est pas branché

| outil | ce qu'il contrôle | numéros | action |
|---|---|---|---|
| `liens.py` | liens inertes, liens internes, unités non ouvrables, anciens sites | 8–15, 80, 81 | à brancher (DoTS) |
| `verify_corpus.py` | huit compteurs dans dots-vue, unité par unité | à relier au catalogue | à brancher (DoTS + dots-vue) |
| `mots_soudes.py` | mots collés : source ou XSL | 20 | à brancher (DoTS) |
| `valider_images.py` | images attendues, cassées, manifestes IIIF, vues à l'écran | 7, 46, 47, 48 | à brancher (DoTS + dots-vue) |
| `couverture_texte.py` | tout le TEI est-il servi par un fragment | 58 (texte publié) | à brancher (DoTS) |
| `interactions_ancien_site.py` | interactions de l'ancien site à retrouver | 61 | à brancher (moisson) |
| `tests_unitaires.py` | 18 tests de DoTS, base par base | à relier au catalogue | à brancher (DoTS) |
| `fidelite.py` | texte de l'ancien site dans le TEI | 58 | à brancher (aucun DoTS) |
| `avant_apres.py` | HTML avant/après un changement de XSL ou CSS | 37, 38, 39 | procédure manuelle |

## Trous connus (aucun contrôle ne les mesure)

- **Pointeurs TEI au-delà de `@target`, `@ref`, `@corresp`** : `@lemmaRef` est lu par `controle_xml.py`
  depuis aujourd'hui (il était ignoré avant). Montferrand : 157 renvois vers 13 cibles absentes ont
  été repérés à la main ; le contrôle ne les a pas encore confirmés.
- **Notes du TEI sans appel** (`fn71`, `smpc`, `smpo`…) : `controle_xml.py` les signale en
  avertissement, sans distinguer une note orpheline d'une note appelée par un mécanisme non reconnu.
- **n°81, index jamais contrôlé** : aucun détecteur.
- **n°46, 47 (manifestes IIIF)** : seulement dans `valider_images.py`, qui n'est pas branché.
- **n°79 (liens externes)** : `crawl_complet.py --tous-liens-externes` n'est pas passé par `tout_verifier`.
- **n°103 (page de garde)** : la présence de `teiHeader2html.xsl` est testable par script, non fait.
- **n°56, 62, 65** : jugement ou hors poste, toujours non vérifiés.

## Ce qui a changé

- Un statut `INFO` ne vaut plus « bon » : c'est une remarque, donc « non vérifié ».
- P33 ne rattache plus que le n°104 : il ne mesure que `indent="yes"`.
- Un « bon » issu d'un contrôle de **source** (XML, TEI) n'est pas un « bon » de rendu. Le rapport
  l'indique dans la colonne « vus » ; il reste à le dire dans le titre du tableau.

## Comment lire le rapport

- ✅ : mesuré et bon, par un outil qui a tourné.
- ✗ : au moins un défaut mesuré.
- ⚠️ : rien de cassé, mais une case non vérifiée.
- — : rien n'a pu être mesuré.

Une case jugée bon par un contrôle de source seulement est signalée comme telle dans
`rapports/service/tout_<corpus>.md`.
