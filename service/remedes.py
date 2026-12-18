"""Pour chaque contrôle de la recette : le problème en français, où le voir, comment le régler.

Utilisé par recette.py pour écrire le bilan comme une liste de problèmes lisibles, et non comme
un tableau d'identifiants. Chaque entrée dit trois choses :

    probleme  ce qui ne va pas, en une phrase, pour quelqu'un qui n'a pas écrit le script
    voir      où le constater soi-même — une URL, un fichier, une commande
    regler    ce qu'il faut faire, concrètement

Les gabarits acceptent {coll}, {res}, {ref}, {paquet}, {repo}, {conf}, {css}, {app}, {api}.
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import API, APP, SETTINGS, ES, SEARCH                     # noqa: E402

REMEDES = {

    # ------------------------------------------------------------ paquet et dépôt
    "P00": dict(
        probleme="Aucun paquet d'import n'a été trouvé pour ce corpus : rien de sa source n'a pu être contrôlé.",
        voir="{paquet}",
        regler="Créer le dossier _publish-{coll} avec data/, metadata/, transform/, schema/ et README.md (vademecum §1.1), ou passer --paquet vers le dossier qui contient les TEI.",
        manque="Passer --paquet vers le dossier des TEI, ou créer _publish-{coll}. Sans lui, 37 contrôles de source ne sont jamais joués."),
    "P01": dict(
        probleme="Le paquet d'import n'a pas la forme attendue : un des dossiers data/, metadata/, transform/ ou schema/ manque ou est vide.",
        voir="{paquet}",
        regler="Compléter le paquet. transform/ doit contenir la XSL du corpus et ses fichiers compagnons ; schema/ peut n'avoir qu'un .gitkeep."),
    "P02": dict(
        probleme="Le paquet n'a pas de README.md.",
        voir="{paquet}",
        regler="Écrire un README.md qui dit ce qu'est le corpus, d'où viennent les TEI et comment on l'ingère."),
    "P03": dict(
        probleme="Le dépôt GitHub chartes/{coll} ne répond pas : le travail sur ce corpus n'est sauvegardé nulle part hors de cette machine.",
        voir="https://github.com/chartes/{repo}",
        regler="Créer le dépôt dans l'organisation chartes et y pousser le paquet d'import sur une branche migration. gh n'est pas installé ici : passer par l'interface GitHub."),

    # ------------------------------------------------------------ sources TEI
    "P04": dict(
        probleme="Un ou plusieurs TEI ne se décodent pas en UTF-8.",
        voir="{paquet}\\data",
        regler="Réenregistrer le fichier en UTF-8 sans BOM. Vérifier d'abord qu'il n'est pas en latin-1 : le mojibake se voit sur les accents."),
    "P05": dict(
        probleme="Un TEI n'est pas bien formé : une balise mal fermée, et aucun outil ne pourra le lire.",
        voir="{paquet}\\data",
        regler="Ouvrir le fichier à la ligne indiquée dans le détail et fermer la balise fautive. C'est à corriger dans la source, avant tout le reste."),
    "P06": dict(
        probleme="Un même xml:id est porté par deux éléments : les liens qui le visent tombent sur le premier, jamais sur le second.",
        voir="{paquet}\\data",
        regler="Renommer l'un des deux identifiants dans le TEI, puis mettre à jour les @target, @ref et @corresp qui le visaient."),
    "P07": dict(
        probleme="Des renvois internes (#…) pointent vers des identifiants qui n'existent pas dans le TEI.",
        voir="{paquet}\\data",
        regler="Rien à corriger d'office : compter et expliquer ces cibles AVANT l'ingestion, pour ne pas les imputer ensuite à la migration. Les corpus à index en ont légitimement."),
    "P08": dict(
        probleme="La ressource n'est résolvable ni par son xml:id, ni par son nom de fichier : tous ses fragments répondraient HTTP 500.",
        voir="{paquet}\\data",
        regler="Donner un xml:id à <TEI> qui soit un NCName (une lettre en tête, jamais un chiffre : tome1, pas 1848). Si les identifiants sont des années, stocker le document dans la base SANS extension (vademecum §1.3)."),
    "P09": dict(
        probleme="Le teiHeader est incomplet : il manque un bloc obligatoire ou la mention de licence.",
        voir="{paquet}\\data",
        regler="Compléter titleStmt, publicationStmt, sourceDesc, encodingDesc, profileDesc et revisionDesc, et poser une <availability> avec la licence (vademecum §1.6)."),
    "P10": dict(
        probleme="Les identifiants d'autorité (@ref) ne sont pas dans l'ordre convenu, ou l'un d'eux vaut « None ».",
        voir="{paquet}\\data",
        regler="Ordre imposé : Wikidata, puis BnF, puis Biblissima+, puis IdRef — le premier URI devient l'@id servi par l'API. Un « None » est un identifiant jamais trouvé : le chercher à la source, jamais l'écrire de mémoire."),

    # ------------------------------------------------------------ citation
    "P11": dict(
        probleme="Les citeStructure du refsDecl sont des sœurs, et l'ordre de navigation ne suit plus l'ordre du document : le sommaire range toutes les pages avant toutes les parties.",
        voir="{api}/navigation?resource={res}&down=-1",
        regler="Réécrire le refsDecl en UN arbre de citeStructure imbriquées, une par niveau (vademecum §2.1)."),
    "P12": dict(
        probleme="Un niveau de citation n'a pas de citeData property=\"dct:title\" : le sommaire y affiche le type (« acte », « page ») au lieu du titre.",
        voir="{app}/{coll}/document/{res}",
        regler="Ajouter à ce niveau <citeData property=\"dct:title\" use=\"normalize-space(head[1])\"/>, puis réingérer : le titre vient du registre de fragments, pas du TEI (vademecum §2.2)."),
    "P13": dict(
        probleme="Un niveau de citation n'a pas de schema:name, alors que la convention du chantier le demande.",
        voir="{paquet}\\data",
        regler="Doubler chaque citeData dct:title d'un citeData property=\"schema:name\" avec la même expression."),
    "P14": dict(
        probleme="Des titres de sommaire dépasseront 110 caractères après réingestion : le sommaire devient illisible.",
        voir="{paquet}\\data",
        regler="Raccourcir l'expression du citeData : prendre le head seul, ou un titre court, plutôt que le résumé entier."),
    "P15": dict(
        probleme="Le titre calculé d'une unité est identique à son type de citation.",
        voir="{app}/{coll}/document/{res}",
        regler="Vérifier que c'est voulu (un head qui dit vraiment « Introduction ») ; sinon corriger l'expression du citeData."),
    "P16": dict(
        probleme="Le titre d'une unité inclut le texte de ses notes de bas de page.",
        voir="{app}/{coll}/document/{res}",
        regler="Exclure les notes dans le citeData : use=\"normalize-space(string-join(head[1]//text()[not(ancestor::note)], ''))\"."),
    "P17": dict(
        probleme="Un niveau de citation est en use=\"default\" : ses identifiants sont des numéros de nœud BaseX, qui changent à chaque réingestion et cassent tous les liens.",
        voir="{api}/navigation?resource={res}&down=-1",
        regler="Donner un xml:id aux éléments de ce niveau et passer la citeStructure en use=\"@xml:id\". Poser l'xml:id seul ne suffit pas (vademecum §2.2)."),

    # ------------------------------------------------------------ métadonnées
    "P18": dict(
        probleme="Le mapping de métadonnées manque, ou son @source nomme un fichier absent de metadata/ : aucune valeur de collection n'est lue, et la collection s'affiche sous son identifiant nu.",
        voir="{paquet}\\metadata",
        regler="Le @source du mapping doit nommer exactement le fichier présent (collection.tsv, pas collections.tsv). Engendrer le mapping avec mapping_builder_ext.xq plutôt que l'écrire à la main."),
    "P19": dict(
        probleme="Le TSV de métadonnées a des cellules vides ou des colonnes manquantes pour des règles qui les lisent.",
        voir="{paquet}\\metadata\\collection.tsv",
        regler="Remplir chaque cellule lue par le mapping, et mettre UNE ligne par collection ET par sous-collection — sinon un rechargement efface les titres écrits à la main."),
    "P20": dict(
        probleme="Une règle du mapping ne rend jamais rien sur aucun TEI : sa XPath vise un élément absent.",
        voir="{paquet}\\metadata\\dots_metadata_mapping.xml",
        regler="Corriger la XPath ou retirer la règle. Une règle vide n'est pas inoffensive : elle fait croire qu'une métadonnée est déclarée."),
    "P21": dict(
        probleme="Le mapping s'appuie sur /TEI/@xml:id alors que le TEI n'en a pas : ces règles ne rendront jamais rien.",
        voir="{paquet}\\metadata\\dots_metadata_mapping.xml",
        regler="Soit donner un xml:id au <TEI>, soit réécrire ces règles sans lui."),
    "P22": dict(
        probleme="L'@id JSON-LD prend toute la chaîne @ref (quatre URI collés) au lieu du premier : la décision « Wikidata en tête » reste sans effet.",
        voir="{api}/collection?id={res}",
        regler="Dans le mapping, utiliser tokenize(@ref)[1] pour l'@id et le reste pour sameAs, comme le fait le corpus modèle."),
    "P23": dict(
        probleme="Rien n'atteste que le mapping vient du générateur : il a probablement été écrit ou recopié à la main.",
        voir="{paquet}\\metadata\\dots_metadata_mapping.xml",
        regler="Le regénérer : basex -b dirPath=<paquet> -b projectId={coll} scripts/mapping_builder_ext.xq, et comparer."),
    "P24": dict(
        probleme="Le paquet nomme son TSV de documents documents_metadata.tsv alors que le générateur lit document.tsv.",
        voir="{paquet}\\metadata",
        regler="Avant de regénérer le mapping, renommer (ou dupliquer) en document.tsv ; sinon le mapping sort amputé de ses règles de document."),
    "P25": dict(
        probleme="Des propriétés que la spécification rend obligatoires ne sont pas déclarées en portée document dans le mapping.",
        voir="https://hackmd.io/ekxPGUMBS_yqMFDdfuKgWQ",
        regler="Ajouter au mapping, en scope=\"document\", les six requises : dct:identifier, dct:title, dct:creator, dct:publisher, dct:bibliographicCitation, dct:description. Une règle en scope=\"collection\" ne compte pas pour la notice de document."),
    "P26": dict(
        probleme="Des métadonnées recommandées par la spécification ne sont couvertes ni en Dublin Core ni en schema.org.",
        voir="https://hackmd.io/ekxPGUMBS_yqMFDdfuKgWQ",
        regler="Les ajouter au mapping si la source les porte. Recommandé n'est pas obligatoire : consigner celles qu'on laisse."),
    "P27": dict(
        probleme="Le liage de l'œuvre éditée (§4 de la spécification) n'est pas fait : ni titleStmt/title/@ref, ni colonnes work_* dans le TSV.",
        voir="https://hackmd.io/ekxPGUMBS_yqMFDdfuKgWQ#4-Identification-et-liage-de-l%E2%80%99%C5%93uvre-%C3%A9dit%C3%A9e",
        regler="Décision en attente : quelle autorité d'œuvre viser (Wikidata, BnF, Biblissima). Aucun corpus ne le fait aujourd'hui ; Koha n'est pas une autorité."),

    # ------------------------------------------------------------ configuration
    "P28": dict(
        probleme="editByCiteType déclare un type de citation qui n'existe pas dans le refsDecl : la configuration parle d'une unité que le corpus n'a pas.",
        voir="{conf}",
        regler="Retirer le type inconnu, ou corriger le refsDecl. Les types doivent correspondre exactement (casse comprise)."),
    "P29": dict(
        probleme="Des unités ne sont pas dans editByCiteType : elles n'ont pas de page propre, leurs enfants sont repliés vers elles, et si l'unité est une coquille, la page est blanche.",
        voir="{app}/{coll}/document/{res}",
        regler="Vérifier que c'est voulu. Sinon, ajouter le type à editByCiteType dans la conf."),
    "P30": dict(
        probleme="editByLevel est absent ou vaut 0 : aucun lien de résultat de recherche ne sera construit.",
        voir="{conf}",
        regler="Mettre editByLevel à 1 au moins dans tableOfContentsSettings."),
    "P31": dict(
        probleme="tableOfContentDepth peut être insuffisant : le sommaire masquerait les unités les plus profondes.",
        voir="{conf}",
        regler="Le porter au moins à la profondeur du refsDecl."),
    "P32": dict(
        probleme="displayLeftToc n'est pas activé : le sommaire de gauche n'affiche pas les unités.",
        voir="{conf}",
        regler="Mettre displayLeftToc à true. Les lettres et unités d'index vont dans ce sommaire, jamais dans la page."),

    # ------------------------------------------------------------ XSL et CSS
    "P33": dict(
        probleme="La XSL du corpus contient un défaut de forme : indent=\"yes\" (Vue soude les mots), un <script> (jamais exécuté) ou un href=\"\" (renvoie à l'accueil).",
        voir="{paquet}\\transform",
        regler="Mettre <xsl:output indent=\"no\"/>, retirer tout <script>, et ne jamais émettre href=\"\"."),
    "P34": dict(
        probleme="La XSL appelle document('…') sur un fichier qui n'est pas dans transform/ : la feuille échouera au déploiement.",
        voir="{paquet}\\transform",
        regler="Copier le fichier compagnon à côté de la XSL et le commiter avec elle. C'est une dépendance de déploiement."),
    "P35": dict(
        probleme="La CSS du corpus a des accolades ou des commentaires déséquilibrés, ou n'est pas branchée sur les mécanismes communs (.dots-target, .bottom-toc).",
        voir="{css}",
        regler="Équilibrer la feuille. Reprendre le bloc .dots-target et le bloc D11 depuis une autre feuille de corpus qui les a (douze les ont)."),
    "P36": dict(
        probleme="La CSS n'est pas scopée : injectée globalement avec la précédence maximale, elle s'applique à toute l'application.",
        voir="{css}",
        regler="Préfixer les règles par #main #article (la page contient deux id=\"article\")."),

    # ------------------------------------------------------------ rendu
    "R01": dict(
        probleme="La collection ou une sous-collection s'affiche sous son identifiant nu au lieu de son titre.",
        voir="{api}/collection?id={coll}",
        regler="Ajouter une ligne pour chaque sous-collection dans metadata/collection.tsv, puis recharger le registre des ressources (d78) — pas seulement le TEI.",
        manque="Démarrer BaseX sur 8080 (scripts/start-basex-local.bat), puis relancer."),
    "R02": dict(
        probleme="La navigation contient des identifiants techniques (r + numéro de nœud) : ils changent à chaque réingestion et cassent les liens qui les visent.",
        voir="{api}/navigation?resource={res}&down=-1",
        regler="Poser un xml:id sur ces unités dans le TEI et passer leur citeStructure en use=\"@xml:id\", puis reconstruire le registre de fragments.",
        manque="Démarrer BaseX sur 8080, puis relancer."),
    "R03": dict(
        probleme="Des titres du sommaire sont vides ou dépassent 110 caractères.",
        voir="{app}/{coll}/document/{res}",
        regler="Corriger le citeData du niveau concerné, puis reconstruire le registre de fragments."),
    "R04": dict(
        probleme="Un fragment de niveau 2 ou 3 ne répond pas 200 : les pages profondes du corpus sont inaccessibles, même si la ressource entière répond.",
        voir="{api}/document?resource={res}&ref={ref}&mediaType=html",
        regler="Voir la cause dans la réponse : le plus souvent un identifiant non résolvable (§1.3) ou un registre de fragments périmé à reconstruire (d44).",
        manque="Le corpus n'a pas d'unité à ce niveau : il n'y a rien à mesurer et rien à corriger. Ne s'en inquiéter que si on attendait une hiérarchie plus profonde — vérifier alors le refsDecl."),
    "R05": dict(
        probleme="Des balises TEI s'affichent en rouge dans la page : la feuille générique n'a pas de modèle pour ces éléments et les imprime tels quels.",
        voir="{app}/{coll}/document/{res}",
        regler="Ajouter dans la XSL du corpus un template pour chaque élément listé. Ne pas toucher à hteiml : la surcharge se fait dans la feuille du corpus."),
    "R06": dict(
        probleme="Le HTML servi contient encore des liens vers l'ancien site ÉLEC, qui va fermer.",
        voir="{api}/document?resource={res}&ref={ref}&mediaType=html",
        regler="Rendre ces liens locaux : scripts/d5_legacy_links_fix.py les réécrit sans toucher au texte affiché. Ceux qui doivent rester le sont nominativement."),
    "R07": dict(
        probleme="La notice servie par l'API ne porte pas toutes les propriétés que la spécification rend obligatoires.",
        voir="{api}/collection?id={res}",
        regler="Déclarer les manquantes en scope=\"document\" dans le mapping, puis recharger les métadonnées (d78) : elles sont résolues à l'ingestion, corriger le mapping seul ne change rien à ce qui est servi."),
    "R08": dict(
        probleme="Une propriété qui doit avoir une seule valeur en a plusieurs.",
        voir="{api}/collection?id={res}",
        regler="Corriger la règle du mapping qui la produit pour qu'elle ne rende qu'une valeur."),
    "R09": dict(
        probleme="Des noms composés sortent collés (« OlivierGuyotjeannin ») dans les métadonnées servies.",
        voir="{api}/collection?id={res}",
        regler="Le TEI est correct ; c'est le mapping qui prend la valeur brute. Utiliser string-join(.//text(), ' ') dans la règle."),
    "R10": dict(
        probleme="Les compteurs de vérification au navigateur ne sont pas tous à zéro : notes sans cible, ancres mortes, images cassées, liens vers l'accueil ou redirections.",
        voir="{app}/{coll}/document/{res}",
        regler="Ouvrir logs/verify_{coll}.json : il liste les fragments fautifs avec des exemples. Chaque compteur renvoie à un défaut précis du HTML servi (vademecum §9.2).",
        manque="Démarrer l'application (npm run serve dans dots-vue) : sans elle, les huit compteurs ne sont pas mesurés."),
    "R11": dict(
        probleme="La page déborde horizontalement à une largeur d'écran, ou lève des erreurs JavaScript.",
        voir="{app}/{coll}/document/{res}",
        regler="Réduire la fenêtre à la largeur indiquée et repérer l'élément qui déborde ; souvent un tableau ou un mot étranger insécable. Corriger dans la CSS du corpus.",
        manque="Démarrer l'application, ou installer Playwright (pip install playwright && playwright install chromium)."),
    "R12": dict(
        probleme="Les titres que sert la base ne sont pas ceux que produit le TEI du disque : la base et le dépôt ne sont pas au même état.",
        voir="{api}/navigation?resource={res}&down=-1",
        regler="NE PAS réingérer avant d'avoir tranché lequel des deux fait foi : la base peut porter du travail absent du disque. export_tei_sources.xq exporte ce que la base sert."),
    "R13": dict(
        probleme="Du texte publié sur l'ancien site ne se retrouve pas dans ce qui est servi.",
        voir="{app}/{coll}/document/{res}",
        regler="Ouvrir les pages listées dans le détail et chercher leurs mots dans la version servie. Si les mots sont ailleurs, c'est la découpe qui ment ; sinon c'est une perte à combler dans le TEI.",
        manque="Moissonner l'étalon de l'ancien site : python service/moissonner_elec.py --corpus {coll}. Sans lui, on ne peut rien dire de la couverture du texte."),
    "R14": dict(
        probleme="Écart de volumétrie entre l'ancien site et ce qui est servi.",
        voir="{api}/navigation?resource={res}&down=-1",
        regler="À lire : l'ancien site avait des pages mortes que le local rend, et DoTS découpe plus fin. Un écart n'est un défaut que si du texte manque (R13)."),
    "R15": dict(
        probleme="Des pages de paratexte de l'ancien site (crédits, licence, mentions) n'ont pas d'équivalent servi.",
        voir="{app}/{coll}",
        regler="Les reprendre dans le TEI comme unités citables (le modèle est christofle : ?refId=credits), ou consigner qu'elles sont absentes de la source."),
    "R16": dict(
        probleme="Les services de recherche ne répondent pas : rien de la recherche n'a pu être vérifié.",
        voir="%s et %s" % (ES, SEARCH),
        regler="Lancer Elasticsearch (tas fixé à 2 Go) puis l'API dots-cli-es sur la branche dev (scripts/dotscli_dev_api.ps1) — pas master, qui casse l'affichage des résultats.",
        manque="Lancer Elasticsearch (9200) puis l'API dots-cli-es branche dev (scripts/dotscli_dev_api.ps1). Tant qu'ils sont éteints, rien de la recherche n'est vérifié."),
    "R17": dict(
        probleme="Volumétrie indexée à confronter au nombre de fragments du registre.",
        voir=SEARCH + "/search?query=*&index=dots_document",
        regler="Si les nombres divergent, réindexer le corpus avec manage.py (pas cli.py).",
        manque="Mêmes services que R16."),
    "R18": dict(
        probleme="La recherche ne trouve pas un mot présent dans le corpus, ou trouve un mot inventé.",
        voir="{app}/{coll}/search",
        regler="Le corpus n'est pas indexé, ou l'index n'est pas celui que l'application interroge. Réindexer, puis vérifier les deux témoins.",
        manque="Mêmes services que R16."),
    "R19": dict(
        probleme="La page /search n'est pas déclarée dans customRoutes : la recherche n'a pas de page dans l'application.",
        voir="{conf}",
        regler="Ajouter {{\"name\": \"Search\", \"path\": \"search\", \"compName\": \"SearchPage\"}} à customRoutes. searchConfig ne crée pas la page."),
    "R20": dict(
        probleme="Des résultats de recherche renvoient vers d'autres corpus.",
        voir="{app}/{coll}/search",
        regler="Le filtre de corpus n'est pas appliqué : vérifier que l'application passe filter[resource_id] à l'API."),
    "R21": dict(
        probleme="Des images sont référencées par une URL absolue (hôte en dur) : elles marchent sur un serveur et cassent sur l'autre.",
        voir="{api}/document?resource={res}&ref={ref}&mediaType=html",
        regler="Émettre des chemins relatifs /images/{coll}/… depuis la XSL, et déposer les fichiers dans dots-vue/public/images/{coll}/."),
    "R22": dict(
        probleme="Une source d'image ne rend pas une image : le serveur renvoie la page d'accueil de l'application à sa place (404 déguisé en 200).",
        voir="{app}/{coll}/document/{res}",
        regler="Le fichier n'est pas dans dots-vue/public/ au chemin attendu. Le copier, ou corriger le chemin dans la XSL.",
        manque="Démarrer l'application : les images sont servies par elle, pas par l'API."),
    "R23": dict(
        probleme="Un fichier joint (PDF, ZIP) est lié depuis la même origine que l'application : le routeur avale le lien, le fichier ne s'ouvre jamais.",
        voir="{api}/document?resource={res}&ref={ref}&mediaType=html",
        regler="Le servir depuis une autre origine (le serveur de fichiers local 8081, scripts/fichiers_locaux_8081.ps1) et lier vers celle-ci."),
    "R24": dict(
        probleme="Une ou plusieurs ressources de la collection ne répondent pas : des parties entières du corpus sont inaccessibles.",
        voir="{api}/collection?id={coll}",
        regler="Demander la navigation de chaque ressource listée et lire l'erreur : registre de fragments absent (reconstruire avec d44), ou ressource jamais inscrite dans le switcher.",
        manque="Démarrer BaseX sur 8080, puis relancer."),
    "R25": dict(
        probleme="La citation d'intervalle (start/end) ne rend pas exactement les unités demandées : un client DTS tiers obtiendrait un extrait faux.",
        voir="{api}/navigation?resource={res}&start=…&end=…",
        regler="Comparer navigation et document sur le même intervalle ; le défaut est dans routes.xqm ou le registre. C'est un fichier partagé : à signaler, pas à corriger seul.",
        manque="Le corpus n'a pas quatre unités consécutives à un même niveau : la citation d'intervalle n'a pas de matière à tester ici. Rien à corriger."),
    "R26": dict(
        probleme="La remontée vers la collection parente (nav=parents) ne rend pas ce que totalParents annonce.",
        voir="{api}/collection?id={res}&nav=parents",
        regler="Vérifier l'inscription de la ressource dans le registre des ressources et dans l'arbre des collections.",
        manque="Démarrer BaseX sur 8080, puis relancer."),
    "R27": dict(
        probleme="Le HTML servi contient des éléments auto-fermants (<span/>, <div/>) : l'analyseur HTML les lit comme des balises ouvrantes, et ils avalent tout ce qui suit.",
        voir="{api}/document?resource={res}&ref={ref}&mediaType=html",
        regler="Dans la XSL, ne jamais émettre d'élément vide : lui donner un contenu, ne serait-ce qu'un espace, ou ne pas l'émettre."),

    # ------------------------------------------------------------ dépôts
    "D1": dict(
        probleme="Le dépôt GitHub n'existe pas, ou n'a pas de branche « migration » : le travail de migration n'est pas versionné là où les autres corpus le sont.",
        voir="https://github.com/chartes/{repo}",
        regler="Créer le dépôt s'il manque ; sinon créer la branche migration à partir de l'état courant et y pousser le paquet d'import."),
    "D2": dict(
        probleme="La branche migration n'a pas la forme d'un paquet d'import : il y manque data/, metadata/, transform/, schema/ ou README.md.",
        voir="https://github.com/chartes/{repo}/tree/migration",
        regler="Y pousser les dossiers manquants. Un dépôt qui ne contient que l'ancien site n'est pas un paquet.",
        manque="Le dépôt ou sa branche migration est illisible : vérifier l'accès au dépôt."),
    "D3": dict(
        probleme="metadata/ du dépôt n'a pas collection.tsv ou dots_metadata_mapping.xml.",
        voir="https://github.com/chartes/{repo}/tree/migration/metadata",
        regler="Pousser les deux fichiers ; sans eux la collection s'affiche sous son identifiant nu."),
    "D4": dict(
        probleme="collection.tsv et collections.tsv coexistent dans le dépôt : on ne sait plus lequel est lu.",
        voir="https://github.com/chartes/{repo}/tree/migration/metadata",
        regler="N'en garder qu'un, celui que le @source du mapping nomme, et supprimer l'autre."),
    "D5": dict(
        probleme="La XSL servie, ou un de ses fichiers compagnons, n'est pas dans le dépôt : elle n'existe que sur cette machine, dans un dossier gitignoré.",
        voir="https://github.com/chartes/{repo}/tree/migration/transform",
        regler="Copier la XSL depuis dots-clean/webapp/static/transform/{coll}/ vers transform/ du paquet, avec tout fichier lu par document(), et pousser."),
    "D6": dict(
        probleme="La configuration {coll}.conf.json n'est pas dans dots-vue-elec-settings sur la branche migration.",
        voir="https://github.com/chartes/dots-vue-elec-settings/tree/migration",
        regler="git add {coll}.conf.json dans dots-vue-elec-settings, commit, push sur migration. Vérifier le périmètre du push avant : ne pousser que ce corpus."),
    "D7": dict(
        probleme="La CSS que la configuration désigne n'est pas dans le dépôt.",
        voir="https://github.com/chartes/dots-vue-elec-settings/tree/migration",
        regler="Pousser <css>/assets/css/<css>.customCss.css. Le dossier porte le nom de la CSS, pas celui du corpus."),
    "D8": dict(
        probleme="Des fichiers modifiés dans dots-vue-elec-settings ne sont pas commités : ce travail est sur cette machine seulement.",
        voir=SETTINGS,
        regler="git status, relire la liste, commiter ce qui relève de ce corpus et pousser sur migration. Les .bak_* ne se poussent pas."),

    # ------------------------------------------------------------ affichage
    "A-deborde": dict(
        probleme="Des blocs débordent de leur conteneur : du texte passe sous la marge ou sort de la colonne.",
        voir="{app}/{coll}/document/{res}",
        regler="Repérer l'élément dans logs/affichage_{coll}.json (sélecteur et texte), et poser overflow-wrap ou une largeur dans la CSS du corpus."),
    "A-contras": dict(
        probleme="Du texte est quasi invisible : sa couleur est trop proche de celle du fond.",
        voir="{app}/{coll}/document/{res}",
        regler="Corriger la couleur dans la CSS du corpus. Le détail donne le sélecteur et le rapport de contraste mesuré."),
    "A-hauteur": dict(
        probleme="Des éléments contenant du texte sont rendus à hauteur nulle : ils existent, le lecteur ne les voit pas.",
        voir="{app}/{coll}/document/{res}",
        regler="Presque toujours details > * {{ display: none }} de l'application : rétablir summary en list-item et le contenu en block dans la CSS du corpus."),
    "A-hors": dict(
        probleme="Des éléments sortent de la fenêtre.",
        voir="{app}/{coll}/document/{res}",
        regler="Voir le sélecteur dans le détail ; souvent un tableau large ou un mot insécable. Poser overflow-x: auto sur son conteneur."),
    "A-spans": dict(
        probleme="Des spans vides sont présents dans le DOM.",
        voir="{app}/{coll}/document/{res}",
        regler="Sans effet s'ils viennent de l'application. Le vrai contrôle est R27, sur le HTML servi."),
    "A-impr": dict(
        probleme="À l'impression, du texte de l'article disparaît, ou les bandeaux d'interface s'impriment avec lui.",
        voir="{app}/{coll}/document/{res}",
        regler="Ajouter un bloc @media print à la CSS du corpus qui masque la barre, le fil d'Ariane et le pied. monumentshistoriques en a un, documenté, à reprendre."),
    "A-vide": dict(
        probleme="Des unités ne rendent aucun texte : ce sont des pages coquilles.",
        voir="{app}/{coll}/document/{res}",
        regler="Leur type n'est pas dans editByCiteType, ou l'unité est un simple conteneur. Ajouter le type à la conf si une page est voulue."),

    # ------------------------------------------------------------ sources
    "CSS": dict(
        probleme="La CSS du corpus contient une erreur de syntaxe : le navigateur jette la déclaration fautive en silence.",
        voir="{css}",
        regler="Corriger à la ligne indiquée. Une erreur fréquente : un « ; » avant !important.",
        manque="Aucune feuille CSS déclarée ou trouvée pour ce corpus : vérifier collectionCustomCss dans la conf."),
    "XSL": dict(
        probleme="Une XSL du corpus ne compile pas avec le Saxon de BaseX.",
        voir="{paquet}\\transform",
        regler="Lire l'erreur XTSE dans le détail. Si la feuille est un module inclus par une autre, la compiler seule est normalement impossible : vérifier qu'elle est bien listée comme module.",
        manque="Aucune XSL trouvée pour ce corpus, ou Saxon introuvable."),
    "RNG": dict(
        probleme="Le TEI ne valide pas contre son schéma. Les familles d'erreurs sont dans le détail.",
        voir="{paquet}\\schema",
        regler="Deux cas : un écart réel à corriger dans le TEI (élément mal placé, attribut interdit), ou un usage propre au corpus que le schéma doit autoriser — dans ce cas l'ajouter par <rng:define combine=\"choice\"> dans schema/{coll}.rng, jamais dans les modules de l'École.",
        manque="Aucun paquet d'import pour ce corpus : il n'y a pas de TEI source à valider. Créer le paquet (voir P00) pour que ce contrôle ait lieu."),
    "BASES": dict(
        probleme="Le TEI que la base sert ne valide pas contre le schéma de l'École.",
        voir="{api}/document?resource={res}",
        regler="Si le TEI du disque valide et pas celui de la base, la base n'a pas été réingérée après correction. Sinon, corriger la source (voir RNG) puis réingérer.",
        manque="Démarrer BaseX sur 8080 : ce contrôle porte sur ce que la base sert."),
}


# Ce que seul le navigateur voit : ajoute avec la passe navigateur de controle_affichage.py.
REMEDES.update({
 "A-js": dict(
     probleme="Une erreur JavaScript est levee pendant l'affichage de l'unite.",
     voir="La console du navigateur sur l'unite citee, et logs/tout_<corpus>.txt.",
     regler="Lire le message : une erreur levee par l'application arrete le rendu de tout ce "
            "qui suit. Si elle vient d'un <script> emis par la XSL, c'est le probleme n°72.",
     manque="Aucune unite n'a pu etre ouverte : rien n'a ete mesure."),
 "A-reseau": dict(
     probleme="Une requete de la page n'aboutit pas (fichier absent, hote injoignable, "
              "requete bloquee).",
     voir="L'URL citee : elle dit tout de suite si c'est une image, une CSS ou un appel d'API.",
     regler="Deployer le fichier manquant, ou corriger l'URL emise par la XSL ou la "
            "configuration. Un hote en dur ne survit pas au changement de serveur.",
     manque="Aucune unite n'a pu etre ouverte : rien n'a ete mesure."),
 "A-http": dict(
     probleme="Une requete de la page recoit une reponse en erreur (400 et au-dela).",
     voir="Le code et l'URL cites. Un 500 sur /api/dts vient de la base, pas du front.",
     regler="Si c'est l'API : rejouer la requete a la main pour lire l'erreur de BaseX. "
            "Si c'est un fichier : le deployer ou corriger le chemin.",
     manque="Aucune unite n'a pu etre ouverte : rien n'a ete mesure."),
 "A-charge": dict(
     probleme="L'unite n'a jamais affiche #article : la page ne s'est pas chargee.",
     voir="Ouvrir l'URL a la main. Le fragment repond-il sur l'API ?",
     regler="Verifier que la ressource et le refId existent, puis que le registre de "
            "fragments est a jour. Une unite qui ne charge pas n'a ete mesuree par aucun "
            "des controles d'affichage.",
     manque=""),
 "A-blanche": dict(
     probleme="La page rend moins de 200 signes : elle est vide sous les yeux du lecteur.",
     voir="L'unite citee dans l'application, puis le meme fragment sur /api/dts/document.",
     regler="Si l'API sert du texte et que la page est vide, le defaut est dans la XSL ou "
            "dans la CSS du corpus (un display:none trop large, un template sans sortie).",
     manque=""),
})


def fiche(ident):
    """La fiche d'un contrôle, ou une fiche générique s'il n'en a pas."""
    for cle in (ident, ident.split("b")[0]):
        if cle in REMEDES:
            return REMEDES[cle]
    for cle in REMEDES:
        if ident.startswith(cle):
            return REMEDES[cle]
    return dict(probleme="Ce contrôle a rendu un écart.",
                voir="", regler="Voir le détail ci-dessous et RECETTE_MIGRATION.md.",
                manque="")


# ======================================================================
# Les numéros de PROBLEMES_A_DETECTER.md, pour les détecteurs du crawl.
# Une entrée par problème que crawl_complet.py sait émettre.
# ======================================================================

NUMEROS = {
 3: ("L'unité existe dans le sommaire mais son corps ne rend rien.",
     "Vérifier que le citeType de l'unité est dans editByCiteType : une unité qui n'y est pas "
     "est servie avec excludeFragments et ne reçoit que son <head>. Sinon, vérifier que la XSL "
     "traverse bien le dts:wrapper."),
 7: ("Une image référencée ne s'affiche pas.",
     "Vérifier que le fichier existe sous dots-vue/public/ au chemin émis, et que la XSL émet "
     "un chemin relatif."),
 8: ("Un appel de note ne mène à aucune note.",
     "La note et son appel doivent être rendus dans le MÊME fragment : un fragment sans tei:text "
     "perd toutes ses notes par le template dts:wrapper. Surcharger ce template dans la feuille "
     "du corpus, jamais dans hteiml."),
 9: ("Un retour de note ne mène nulle part.",
     "Appel et retour doivent partager la même clé. Ne pas émettre de lien de retour quand "
     "l'appel est hors du fragment : laisser le texte lisible sans lien mort."),
 10: ("Un renvoi interne vise une ancre absente de la page.",
      "Si la cible est dans un autre fragment, émettre un lien absolu "
      "/<coll>/document/<res>?refId=<ancêtre>#<ancre> plutôt qu'une ancre locale morte."),
 11: ("Un lien a un href vide : le routeur le renvoie à l'accueil.",
      "Dans la XSL, ne jamais émettre href=\"\" : tester la cible et ne poser l'attribut que "
      "si elle existe."),
 13: ("Un renvoi pointe vers l'ancien site ÉLEC, qui va fermer.",
      "Rendre le lien local. scripts/d5_legacy_links_fix.py fait la réécriture sans toucher au "
      "texte affiché — l'identifiant de publication d'origine, lui, se garde."),
 15: ("Un fichier joint est lié depuis la même origine : le routeur l'avale et il ne s'ouvre pas.",
      "Le servir depuis une autre origine — le serveur de fichiers local 8081 "
      "(scripts/fichiers_locaux_8081.ps1) — et lier vers celle-ci."),
 16: ("Des éléments TEI s'affichent en rouge : la feuille générique n'a pas de modèle pour eux.",
      "Ajouter un template pour chacun dans la XSL du corpus. Ne pas corriger hteiml : le "
      "correctif toucherait les 27 corpus et le dossier est gitignoré."),
 17: ("Du balisage apparaît comme du texte ordinaire.",
      "Cherche l'origine dans la source : le plus souvent du TEI échappé à l'encodage, ou une "
      "chaîne recopiée depuis un autre format."),
 18: ("Une entité XML est restée brute dans le texte.",
      "Double échappement quelque part dans la chaîne : vérifier la XSL et l'encodage du TEI."),
 19: ("Un élément vide est auto-fermé : l'analyseur HTML le lit comme une balise ouvrante et il "
      "avale tout ce qui suit.",
      "Les XSL de projet sont en method=\"xml\" : ne jamais émettre d'élément vide, lui donner "
      "un contenu — ne serait-ce qu'un espace — ou ne pas l'émettre."),
 20: ("Deux mots sont collés dans le texte rendu.",
      "Distinguer la source de la transformation : un mot déjà collé dans le TEI ne se corrige "
      "pas en XSL. Si c'est la transformation, c'est un blanc avec saut de ligne supprimé par "
      "l'application — mettre indent=\"no\" dans la feuille."),
 21: ("Des parenthèses, crochets ou guillemets sont déséquilibrés dans le texte visible.",
      "À lire, pas à corriger d'office : une unité n'est qu'un segment, un délimiteur peut "
      "s'ouvrir dans l'une et se fermer dans la suivante."),
 27: ("Deux éléments de la page portent le même identifiant : une ancre tombe toujours sur le "
      "premier.",
      "Renommer dans le TEI, ou corriger la XSL si elle fabrique l'identifiant."),
 32: ("Une fourchette de dates est inversée : notBefore est postérieur à notAfter.",
      "À corriger dans le TEI après arbitrage éditorial : aucune feuille ne doit deviner quelle "
      "borne est la bonne."),
 42: ("Une unité ne répond pas.",
      "Lire le code : 500 vient le plus souvent d'un registre de fragments périmé "
      "(reconstruire avec d44) ou d'un identifiant non résolvable."),
 46: ("Des manifestes IIIF sont déclarés mais aucun composant de fac-similé n'est rendu.",
      "Vérifier que la XSL du corpus émet bien le composant attendu pour tei:pb[@facs] et "
      "tei:witness[@facs]."),
 47: ("Un manifeste IIIF ne répond pas, ou ne rend pas du JSON.",
      "Distinguer la panne du serveur distant — rien à corriger chez nous, mais à consigner — "
      "d'une URL fausse dans le TEI."),
 50: ("Une image n'est pas servie : le serveur rend la page d'accueil à sa place, ou l'URL "
      "porte un hôte en dur.",
      "Déposer le fichier sous dots-vue/public/images/<corpus>/ et n'émettre depuis la XSL que "
      "des chemins relatifs."),
 71: ("Accessibilité : image sans alternative, ou saut dans la hiérarchie des titres.",
      "Ajouter un @alt sur les images porteuses de sens dans la XSL ; ne pas sauter de niveau "
      "de titre."),
 72: ("Un <script> est émis dans le HTML servi : l'application compile le fragment comme un "
      "gabarit Vue et ne l'exécutera jamais.",
      "Si la fonction est nécessaire, la refaire sans script — en CSS pure, ou par un "
      "gestionnaire en ATTRIBUT (oninput, onreset), qui lui traverse la compilation."),
 78: ("Le titre de l'acte est vide dans la page.",
      "Le <head> manque ou est vide dans le TEI : à compléter dans la source."),
 79: ("Un lien externe ne répond plus.",
      "Vérifier l'URL à la main : serveur déplacé, notice supprimée, ou adresse fautive dans "
      "le TEI. Une panne passagère se reteste avant d'être consignée."),
 80: ("Un lien vise une unité qui n'existe pas dans la navigation : il ouvre une page vide.",
      "Soit la cible a changé d'identifiant à une réingestion (use=\"default\", voir n° 23), "
      "soit le renvoi est faux dans le TEI."),
}


def fiche_numero(num):
    """La fiche d'un problème de PROBLEMES_A_DETECTER.md, par son numéro."""
    t = NUMEROS.get(num)
    return {"probleme": t[0], "regler": t[1], "voir": ""} if t else {}
