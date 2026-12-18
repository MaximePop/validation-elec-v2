# Les problèmes à détecter

## I — Ce que le lecteur voit

| n° | problème | ce que c'est |
|---|---|---|
| 1 | Page non chargée | le navigateur n'arrive pas à ouvrir l'URL : délai dépassé ou erreur |
| 2 | Page blanche | la page se charge mais ne rend presque aucun texte (moins de 220 caractères) |
| 3 | Contenu vide | l'unité existe dans le sommaire, son corps est vide |
| 4 | Erreur JavaScript | exception non rattrapée dans la console du navigateur |
| 5 | Erreur réseau | une requête de la page répond 4xx ou 5xx |
| 6 | Requête échouée | une ressource n'a pas pu être chargée du tout |
| 7 | Image cassée | un `<img>` présent qui ne s'affiche pas |

## II — Les liens et les notes

| n° | problème | ce que c'est |
|---|---|---|
| 8 | Appel de note orphelin | un renvoi vers une note qui n'existe pas dans la page |
| 9 | Renvoi de note cassé | la note existe, son retour vers le texte ne mène nulle part |
| 10 | Lien interne non résolu | une ancre `#…` sans destination |
| 11 | Lien vers l'accueil | un `href=""` que le routeur renvoie à la racine du site |
| 12 | Lien vers une ressource inconnue | une route que l'application ne sait pas ouvrir |
| 80 | Lien vers un `refId` inexistant | la ressource existe, la cible dans la ressource n'existe pas : le lien ouvre une page vide |
| 81 | Unité d'index jamais contrôlée | l'index est en fin de navigation et l'échantillon ne l'atteint pas : ses centaines de liens ne sont vus par personne |
| 79 | Lien externe mort | une URL hors du site ne répond plus : vérifiée en HEAD, puis en GET pour les serveurs qui refusent HEAD |
| 13 | Lien vers l'ancien site ÉLEC | un renvoi qui mourra à la fermeture des anciens serveurs |
| 14 | Unité non ouvrable par un clic | unité plus profonde que le niveau éditorial : la page reste vide |
| 15 | Fichier joint qui ne s'ouvre pas | PDF ou ZIP de même origine, avalé par le routeur |

## III — Le balisage qui fuit dans le texte

| n° | problème | ce que c'est |
|---|---|---|
| 16 | Balise en rouge | élément TEI sans modèle, imprimé tel quel sous les yeux du lecteur |
| 17 | Balise affichée en clair | du TEI qui apparaît comme du texte ordinaire |
| 18 | Entité non résolue | un `&…;` resté brut dans la page |
| 19 | Élément auto-fermant | un `<span/>` que l'analyseur HTML lit comme une balise ouvrante et qui avale la suite |
| 20 | Espace manquant | deux mots collés à une frontière de balise |
| 21 | Délimiteurs non appariés | parenthèses ou crochets d'apparat déséquilibrés |

## IV — La structure et le sommaire

| n° | problème | ce que c'est |
|---|---|---|
| 22 | Titre absent du sommaire | le type de citation s'affiche à la place du titre |
| 23 | Identifiant instable | `r` + numéro de nœud, qui change à chaque réingestion et casse les liens |
| 78 | Titre d'acte vide | le `<h1>` de l'acte est vide dans la page rendue |
| 24 | Titre trop long | plus de 110 caractères : le sommaire devient illisible |
| 25 | Page coquille | unité qui ne rend rien parce que son type n'est pas éditable |
| 26 | Ordre du sommaire faux | des `citeStructure` sœurs font perdre l'ordre du document |
| 27 | Identifiant en double | deux éléments portent le même identifiant, dans le TEI ou dans la page rendue : l'ancrage tombe toujours sur le premier |

## V — Les métadonnées

| n° | problème | ce que c'est |
|---|---|---|
| 28 | Propriété obligatoire absente | la notice servie ne porte pas ce que la spécification exige |
| 29 | Collection sans titre | elle s'affiche sous son identifiant nu |
| 30 | Autorités mal ordonnées | l'ordre Wikidata, BnF, Biblissima+, IdRef n'est pas respecté, ou un identifiant vaut `None` |
| 31 | Noms composés collés | « OlivierGuyotjeannin » au lieu de « Olivier Guyotjeannin » |
| 32 | Date incohérente | une date qui ne correspond pas à son contexte |

## VI — La source, avant ingestion

| n° | problème | ce que c'est |
|---|---|---|
| 33 | TEI mal formé | une balise non fermée : aucun outil ne peut lire le fichier |
| 34 | Ressource non résolvable | ni `xml:id` utilisable ni chemin exploitable : tous ses fragments répondraient 500 |
| 35 | TEI invalide | ne valide pas contre le schéma de l'École |
| 36 | `teiHeader` incomplet | un bloc obligatoire manque, ou la licence n'est pas déclarée |
| 37 | CSS ou XSL qui ne compile pas | erreur de syntaxe, ou erreur de compilation Saxon |

## VII — L'affichage et l'impression

| n° | problème | ce que c'est |
|---|---|---|
| 38 | Débordement horizontal | la page déborde à une des largeurs d'écran mesurées |
| 39 | Texte invisible | couleur du texte trop proche de celle du fond |
| 40 | Texte à hauteur nulle | présent dans le DOM, invisible à l'écran |
| 41 | Impression fautive | du texte de l'article disparaît, ou les bandeaux d'interface s'impriment |

## VIII — L'API

| n° | problème | ce que c'est |
|---|---|---|
| 42 | Ressource morte | une ressource de la collection répond 500 |
| 43 | Citation d'intervalle fausse | `start` et `end` ne rendent pas exactement les unités demandées |
| 44 | Base ≠ disque | ce que sert la base n'est pas ce que produit le TEI du dépôt |

## IX — Le dépôt GitHub

| n° | problème | ce que c'est |
|---|---|---|
| 45 | Travail non versionné | pas de dépôt, ou des fichiers modifiés jamais poussés |
| 51 | Dépôt en retard sur la base | le TEI du dépôt diffère de celui que sert l'API, document par document |
| 52 | Arborescence non conforme | branche `migration` absente, ou `data/`, `metadata/`, `transform/` avec ses side-cars, `schema/`, `README.md` incomplets |

## X — Les images et les fac-similés

| n° | problème | ce que c'est |
|---|---|---|
| 46 | Manifeste annoncé mais pas rendu | un `@facs` du TEI sans composant correspondant dans la page |
| 47 | Manifeste injoignable | le `data-manifest-url` ne répond pas, ou ne rend pas du JSON IIIF |
| 48 | Vignette cassée | l'image existe mais ne se charge pas — distinguer panne du serveur distant et mauvaise URL |
| 49 | Compte des fac-similés faux | moins de vignettes rendues que de `pb[@facs]` dans le TEI |
| 50 | Image locale manquante | un `/images/<corpus>/…` émis par la XSL dont le fichier n'est pas déployé |

## XI — La recherche

| n° | problème | ce que c'est |
|---|---|---|
| 53 | Corpus non indexé | un mot présent dans le texte ne rend aucun résultat |
| 54 | Résultat qui ne mène nulle part | le lien d'un résultat n'ouvre aucune page |
| 55 | Résultat d'un autre corpus | le filtre de corpus ne s'applique pas |
| 56 | Texte introuvable à la recherche | présent dans la base, avalé à l'indexation par le `html_strip` dès le premier `<` philologique |
| 57 | Pas de page de recherche | `/search` absente de `customRoutes` |

## XII — La parité avec l'ancien site

| n° | problème | ce que c'est |
|---|---|---|
| 58 | Texte publié qui ne se retrouve pas | comparaison mot à mot avec l'étalon moissonné de l'ancien site |
| 59 | Paratexte sans équivalent | crédits, licence, mentions légales que l'ancien site publiait |
| 60 | Arborescence différente | un nœud absent, en trop, ou rattaché à un autre parent |
| 61 | Interaction perdue | un formulaire, un filtre ou un menu de saut que l'ancien site avait |

## XIII — L'état de la base et du déploiement

| n° | problème | ce que c'est |
|---|---|---|
| 62 | Page servie périmée | le cache HTML n'expire jamais : une correction reste invisible tant que les clés ne sont pas purgées |
| 63 | Doublons dans le switcher | la même ressource inscrite deux fois |
| 64 | Registre de fragments désaligné | les `node-id` ne désignent plus le bon nœud |
| 65 | Déployé ≠ local | ce que sert `dev.chartes` n'est pas ce qui a été corrigé, et le 404 déguisé en 200 le masque |

## XIV — Petites choses

| n° | problème | ce que c'est |
|---|---|---|
| 66 | Mojibake | « Cartulaires dâ€™ÃŽle-de-France » dans le HTML servi ou dans une configuration |
| 67 | Permalien fautif | l'URL affichée dans la page ne pointe pas chez nous |
| 68 | Téléchargement cassé | le lien « télécharger le TEI » de la notice ne fonctionne pas |
| 69 | Deux sommaires à l'écran | menus redondants, mesurés dans le DOM |
| 70 | Temps de réponse | une unité au-delà du seuil est inutilisable, même si elle finit par répondre |
| 71 | Accessibilité minimale | `alt` sur les images, hiérarchie des titres sans saut, attribut de langue |

## XV — Ce que le front impose, et qui se voit à l'usage

| n° | problème | ce que c'est |
|---|---|---|
| 72 | `<script>` dans le HTML servi | la XSL en émet un : l'application ne l'exécutera jamais, la fonction annoncée est morte |
| 73 | Panneau masqué qui occupe la place | la visionneuse cachée en mode texte reste dans la mise en page et fausse le défilement |
| 74 | Menu qui ne se replie pas | une règle de `display` sur le contenu d'un `<details>` le laisse ouvert en permanence |
| 75 | Interaction lente | un filtre ou un changement de page qui met plusieurs secondes : la page est inutilisable |
| 76 | Navigation rendue différemment selon la page | le même élément écrit dans plusieurs templates, dont un seul a été corrigé |
| 77 | Unités en double dans la navigation | le registre de fragments a été empilé au lieu d'être remplacé |

## XVI — Ce que la configuration et le mapping déclarent

Ces problèmes ne se voient pas en ouvrant une page : ils se lisent dans les fichiers de réglage.

| n° | problème | ce que c'est |
|---|---|---|
| 82 | TEI non UTF-8 | le fichier ne se décode pas : mojibake garanti à l'ingestion |
| 83 | `schema:name` absent | un niveau de citation n'a que `dct:title`, la convention du chantier veut les deux |
| 84 | Notes incluses dans le titre | le `citeData` ne les exclut pas : le sommaire affiche le texte des notes |
| 85 | `@maxCiteDepth` non accordé | la profondeur déclarée ne correspond plus au `refsDecl` |
| 86 | `editByCiteType` inconnu | la configuration déclare un type de citation que le `refsDecl` n'a pas |
| 87 | `editByLevel` absent ou nul | aucun lien de résultat de recherche ne peut être construit |
| 88 | `tableOfContentDepth` insuffisant | le sommaire masque les unités les plus profondes |
| 89 | `displayLeftToc` désactivé | les unités d'index n'ont nulle part où aller, sinon la page |
| 90 | `@source` du mapping fautif | il nomme un fichier absent de `metadata/` : aucune valeur n'est lue |
| 91 | Cellule vide dans le TSV | une colonne que le mapping lit n'a pas de valeur |
| 92 | Règle de mapping toujours vide | sa XPath ne rend rien sur aucune ressource |
| 93 | Règle sur un `xml:id` inexistant | le mapping s'appuie sur `/TEI/@xml:id` que le TEI n'a pas |
| 94 | `@id` JSON-LD sur la chaîne entière | les quatre URI collés en un seul identifiant : la règle « Wikidata en tête » perd son effet |
| 95 | Mapping écrit à la main | il ne vient pas du générateur, donc personne ne sait s'il est complet |
| 96 | TSV de documents mal nommé | le générateur lit `document.tsv`, le paquet porte `documents_metadata.tsv` : les règles de document sautent |
| 97 | Propriété recommandée non couverte | ni en Dublin Core ni en schema.org |
| 98 | Valeur multiple là où la spec en veut une | `title`, `identifier`, `bibliographicCitation`, `license`, `rights` |
| 99 | Liage de l'œuvre absent | ni `titleStmt/title/@ref`, ni colonnes `work_*` : la §4 de la spécification n'est pas satisfaite |
| 100 | Titre écrit à la main dans le registre | il ne survivra pas au prochain rechargement |
| 101 | CSS non scopée | injectée globalement avec la précédence maximale, elle déborde sur toute l'application |
| 102 | Mécanismes transverses non branchés | la feuille ignore `.dots-target` ou le bloc qui ramène le sommaire à gauche |
| 103 | Page de garde absente | la racine de la ressource ne rend qu'un sommaire nu |
| 104 | `indent="yes"` dans la XSL | l'application supprime les blancs à saut de ligne et colle les mots |

## XVII — Comment ces cases sont contrôlées

    cd "$HOME/validation-elec-v2"
    python scripts\tout_verifier.py --coll arbrissel --limit 0

Un seul script joue les six outils, rattache chaque résultat au numéro de problème
correspondant, et écrit `logs/tout_<corpus>.md` : les défauts d'abord, puis les cases que
personne n'a regardées — avec, pour chacune, la raison.

| ce qui tourne | ce qu'il regarde |
|---|---|
| `crawl_complet.py` | les détecteurs sur le HTML servi, unité par unité |
| `recette_corpus.py` | la source, la citation, les métadonnées, la configuration, l'API |
| `depots_migration_check.py` | le dépôt GitHub et sa branche `migration` |
| `controle_affichage.py` | l'écran aux quatre largeurs, l'impression, et ce que seul le navigateur voit |
| `valider_sources.py` | les CSS, les XSL, les schémas, et ce que sert la base |
| `controles_manquants.py` | navigation, fac-similés, dépôt contre base, permaliens, lenteur, registre |
| `couverture.py` | la table qui relie un contrôle à son numéro de problème |

Un contrôle qui n'a pas tourné n'est jamais compté comme réussi : il apparaît en
« non vérifié », avec le motif.
