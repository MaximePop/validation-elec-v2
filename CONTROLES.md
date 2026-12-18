# Catalogue exhaustif des contrôles — `validation-elec-v2`

Ce document explicite **l'ensemble des contrôles automatisés** exécutés sur les dépôts TEI/XSL/CSS et sur les éditions ÉLEC servies par **DoTS (BaseX)** et **dots-vue**, ainsi que les scripts correspondants, leurs prérequis et les garde-fous de reproductibilité mis en place.

---

## 1. Périmètre contrôlé

### Dépôts éditoriaux (`corpus.json`)
- **14 corpus publiés (`statut: "publie"`)** : `cartulaires` *(incluant `saint-denis`, `statut: "integre"`)*, `christofle`, `chroniqueslatines`, `cid`, `cjc`, `dubourg`, `ducange`, `editsdepacification`, `interpares2`, `montferrand`, `morchesne`, `obituairestmont`, `saintgermaindespres`, `sanctoral`.
- **6 corpus en cours (`statut: "en-cours"`)** : `actesroyauxdupoitou`, `bellelay`, `delescluze`, `monumentshistoriques`, `testaments` *(dépôt GitHub `chartes/testaments-charlesVI`)*, `testaments-poilus`.
- **1 corpus hors filtres d'accueil audité** : `arbrissel` *(dépôt GitHub `chartes/abrissel`)*.
- **4 corpus exclus des audits d'édition** (`hors-perimetre` dans les passes ciblées via `--exclure mai68,bede,therouanne,architectes`) : `mai68`, `bede`, `therouanne`, `architectes`.

### Dépôts d'infrastructure également contrôlés
- **`chartes/dots-vue-elec-settings`** (branche `migration`) : configurations `*.conf.json`, CSS (`*.customCss.css`, `*.customFonts.css`), JS (`elec.customJs.js`), composants `/about`.
- **`dots-suite/dots`** (instance locale BaseX / RESTXQ) : bases `dots/data/*`, feuilles `dots/webapp/static/transform/*`, `routes.xqm`, `repo/resolver/utils.xqm`.
- **`dots-suite/dots-vue`** : routes globales (`/`, `/documentation`, `/termsofservice`, `/search`), composants (`Document.vue`, `DocumentPage.vue`, `ImageLightbox.vue`, `useMetadataProcessor.js`), build `vite`, dossier `public/`.
- **`chartes/hteiml`** (`dots/webapp/static/renderers/hteiml/xsl/`) : `tei2html.xsl`, `common.xsl`, `html.css`.

---

## 2. Contrôles statiques sur les dépôts (sans serveur ni navigateur)

Ces contrôles lisent les dépôts locaux ou distants en lecture seule. Ils ne nécessitent ni BaseX HTTP ni Vite.

| Code | Script(s) | Ce qui est contrôlé sur les dépôts | Prérequis |
|---|---|---|---|
| **V1 · XML & schémas** | `valider.py` (`--controles xml,rng,tei_all`), `service/controle_xml.py`, `service/valider_sources.py` | Bonne formation XML, espaces de noms TEI, `xml:id` dupliqués, pointeurs `@target`/`@ref`/`@corresp`/`@lemmaRef` sans cible, notes non appelées, mojibake, entités doublement échappées, balises en clair ; validation RelaxNG contre les schémas de l'École (`outils/schema-ecole/*.rng`) et `outils/tei_all.rng` via `outils/jing-20241231.jar`. | Python (`lxml`), Java |
| **V1 · Mapping & XSL & CSS** | `valider.py` (`--controles mapping,depot,xsl,compagnons,css`), `builder/dots_metadata_mapping_elec_builder.xq` | Présence de `data/`, `metadata/collection.tsv`, `metadata/dots_metadata_mapping.xml` (namespace `dots-suite`, XPath valides, concordance avec la régénération BaseX via `builder/`), `transform/` (feuille corpus + `teiHeader2html.xsl`), compilation XSLT avec `outils/Saxon-HE-10.9.jar` (incluant `hteiml`), présence des fichiers compagnons appelés par `document()`, validité CSS (`tinycss2`). | Python (`lxml`, `tinycss2`), Java, `outils/basex/BaseX.jar` |
| **V2 · Diff TEI & fidélité** | `modifs.py`, `fidelite.py`, `fidelite.json` | Inventaire structuré des modifications apportées aux TEI entre la branche d'origine et `migration` ; pour les éditions rétroconverties depuis l'ancien HTML (`bellelay`, `delescluze`, `monumentshistoriques`, `saint-denis`), vérification que le texte de l'ancien site n'a pas été perdu dans le TEI. | Python (`lxml`), étalon local (pour `fidelite.py`) |
| **D · Dépôts GitHub distants** | `service/depots_migration_check.py` | Vérifie par `git ls-remote` et clone d'arborescence (`--filter=blob:none --no-checkout`) que chaque dépôt `chartes/<github>` existe, possède la branche attendue (`migration` / `master`), respecte le paquet d'import (`data/`, `metadata/`, `transform/`) et n'a pas de fichiers locaux non poussés. | Git, accès réseau GitHub |
| **V12 · Synchro locale Git ↔ BaseX ↔ XSL ↔ `public/`** | `service/controle_synchro.py` (`recette.py synchro`) | 1. État Git de chaque dépôt local (`HEAD`, fichiers modifiés ou non suivis, ex. images oubliées dans `_ref/cid/data/img/`).<br>2. Horodatage des bases BaseX (`dots/data/<db>`) comparé au dernier commit Git.<br>3. Feuilles XSL dans `dots/webapp/static/transform/<db>/` : détection des **anciennes XSL masquantes** (`edits.xsl` vs `editsdepacification.xsl`, `obituaires.xsl` vs `obituairestmont.xsl`, `sanctoral_elec.xsl` vs `sanctoral.xsl`), divergences avec `_ref/*/transform/`, liens inversés `../../edits/document/editsdepacification`, préfixes `/elec` en dur, appels `generate-id()`, `indent="yes"` sur `teiHeader2html.xsl`, absence de `teiHeader2html.xsl`.<br>4. Détection des **jonctions NTFS / symlinks** dans `dots-vue/public/` (ex. `public/iiif-test → public/images` qui double la taille du dossier à 10,15 Go). | Python, Git, `.env` (`VCE_DEPOTS`, `VCE_DOTS`, `VCE_TRANSFORM`, `VCE_PUBLIC`) |
| **V13 · Configs, CSS & TEI avancés** | `service/controle_configs_tei.py` (`recette.py configs-tei`) | 1. **`.conf.json`** : détecte si `schema:contributor` est absent de `metadataDisplayOrder` alors que `excludeMetadata.onlyDeclared` vaut `true` (crédits silencieusement masqués dans la Notice) ; détecte les clés mal formées (ex. `dct:creator:author`), la dérive des libellés `metadataRename`, la présence de `customRoutes.search` et les CSS distants dans `elec.conf.json`.<br>2. **CSS** : inventaire exhaustif des règles `content: url(...)` dans `*.customFonts.css`, détection des accolades `{`/`}` non équilibrées (`ducange.customCss.css`), URLs Wayback Machine (`/web/...`) et `url()` relatifs cassés dans les CSS chargés en `?raw`.<br>3. **TEI** : détection des **licences Creative Commons contradictoires** dans un même `<availability>` (ex. `CC BY-NC-SA 4.0` + `CC BY-NC-ND 2.0`), comptage des attributs `xml:lang` non BCP 47 (`lat`, `fre`, `fra`, `ita`, `spa`, `eng`), inventaire des manifestes IIIF hébergés sur `*.gitpages.huma-num.fr`, dates impossibles (`0000-*`) et caractères de contrôle invisibles. | Python, `.env` (`VCE_DEPOTS`, `VCE_SETTINGS`) |

---

## 3. Contrôles API DoTS et rendu HTML serveur (BaseX HTTP requis)

Ces contrôles interrogent `VCE_API` (`http://localhost:8081/api/dts` par défaut) sans ouvrir de navigateur.

| Code | Script(s) | Ce qui est contrôlé sur l'API DoTS | Prérequis |
|---|---|---|---|
| **V4 · Liens & ancres** | `service/liens.py`, `service/cliquer_liens.py` | Liens internes entre fragments et ressources, ancres `#id` et notes, liens inertes, unités non ouvrables, renvois vers les anciens sites `elec.enc.sorbonne.fr`, vérification par clic réel dans `dots-vue` (`cliquer_liens.py`). | DoTS (+ `dots-vue` pour `cliquer_liens.py`) |
| **V6 · Couverture texte XML + HTML** | `service/couverture_texte.py` (`recette.py v6`) | Compare le TEI complet (`mediaType=xml`) :<br>1. à l'union des fragments XML de niveau 1 (`citeStructure`) ;<br>2. à l'union du **HTML réellement rendu** (`mediaType=html`) sur les unités ouvrables par `dots-vue` (`editByCiteType` / `editByLevel`).<br>Double mesure : **n-grammes exacts de 5 mots** (détecte les trous continus ≥ 8 mots) + **taux par sac de mots** (`taux_sac_de_mots`, distingue une vraie perte de contenu d'un réordonnancement XSL en tableau comme le glossaire de `montferrand` ou l'index de `testaments-poilus`). | DoTS, `lxml`, `.conf.json` |
| **V8 · Synthèse 104+ problèmes & XQUnit** | `valider_service.py`, `service/tout_verifier.py`, `service/recette_corpus.py`, `service/crawl_complet.py`, `service/detecteurs.py`, `service/controles_manquants.py`, `service/mots_soudes.py`, `tests_unitaires.py` | Confronte chaque corpus aux 104+ défauts catalogués dans [`service/PROBLEMES_A_DETECTER.md`](service/PROBLEMES_A_DETECTER.md) (voir aussi [`service/VALIDATION_8.md`](service/VALIDATION_8.md) et `service/couverture.py` / `service/remedes.py`). Exécute également les **18 tests unitaires XQUnit de DoTS** sur chaque base BaseX (`tests_unitaires.py`) et distingue les mots soudés d'origine TEI des mots soudés créés par la XSL (`mots_soudes.py`). | DoTS, BaseX CLI (pour `tests_unitaires.py`) |
| **V14 · Couvertures `/cover`, navigation & fragments HTML** | `service/controle_couvertures_api.py` (`recette.py couvertures`) | 1. `/api/dts/cover?id=<res>` : détecte les `HTTP 404` (ex. 12/12 sur `monumentshistoriques`) et la présence indue de `2026` sur les pages de titre.<br>2. `/api/dts/navigation?resource=<res>&down=-1` : détecte les doublons de `refId` (source du crash DoTS `HTTP 500 [XPTY0004]` dans `utils.xqm:359`), les arbres surdimensionnés (> 1 Mo, ex. `mh-pv` à 3,5 Mo) ou lents (> 2 s), et les `refId` instables `rNNN`.<br>3. Fragments HTML échantillonnés : IDs HTML dupliqués (`div1`, `appa_`), liens vides `href=""` (`hteiml`), ancres notes cassées (`#noteN_`), fragments géants (> 300 Ko) ou lents (> 2,5 s).<br>4. Option `--live` : contrôle du panneau **Notice** dans Playwright (visibilité de `schema:contributor` et présence de `2026`). | DoTS (+ `dots-vue` & Playwright si `--live`) |

---

## 4. Contrôles navigateur, accessibilité et interface (`dots-vue` + Playwright)

Ces contrôles pilotent de vrais navigateurs headless (Chromium, Firefox, WebKit) sur `VCE_APP` (`http://localhost:5175` par défaut).

| Code | Script(s) | Ce qui est contrôlé dans le navigateur | Prérequis |
|---|---|---|---|
| **V3 · Images, IIIF & assets** | `valider_images.py` (`recette.py v3`) | Inventaire croisé TEI ↔ `public/` ↔ rendu réel : détecte les images cassées (`naturalWidth == 0`), les 404 déguisés en `200 text/html` (images, PDF, ZIP), les jonctions NTFS locales dans `public/`, le hack CSS `content: url()`, et vérifie les manifestes IIIF (en contournant les hôtes anti-robot listés dans `HOTES_SANS_ROBOT`). | DoTS, `dots-vue`, Playwright |
| **V5 · Rendu multi-`citeType` & mise en page** | `rapide.py` (`recette.py rapide`), `service/controle_affichage.py`, `service/verify_corpus.py`, `service/avant_apres.py` | Échantillonne **chaque `citeType` éditable**, vérifie `editByCiteType ∩ citeTypes DTS ≠ ∅` et `editByLevel`, contrôle les erreurs JS/réseau, les images, les débordements horizontaux sur 4 largeurs (desktop, tablette, zoom 200 %, mobile 390 px), l'impression, et permet un banc de non-régression avant/après changement XSL/CSS (`avant_apres.py`). | DoTS, `dots-vue`, Playwright |
| **V7 · Moisson & parité ancien site** | `service/moissonner_elec.py`, `service/moissonner_fichiers.py`, `service/interactions_ancien_site.py` | Archive les pages et pièces jointes de l'ancien site ÉLEC (`elec.enc.sorbonne.fr`) tant qu'il répond et inventorie les interactions (filtres, index, cartes, diaporamas) à préserver. | Accès réseau (moisson initiale) puis étalon local |
| **V9 · Portail & parcours transversaux** | `service/controle_portail.py` (`recette.py portail`) | 1. Accueil `/` : cartes affichées, liens `<a>`, comparaison des filtres `elec.conf.json` avec le catalogue DTS réel.<br>2. `/search` et disponibilité du service de recherche (port 5003 / ES 9200).<br>3. Pages `/<coll>/about` : distingue explicitement une vraie page À propos d'une **redirection silencieuse vers l'accueil** (`aboutPageSettings: []`).<br>4. Téléchargement TEI XML (`mediaType=xml` bien formé).<br>5. Interactions `elec.customJs.js` : tableaux filtrables `.tf-cadre` (filtre, tri, export `.tf-csv`) et `<details>`. | DoTS, `dots-vue`, Playwright |
| **V10 · Accessibilité WCAG 2.1 A/AA** | `service/controle_accessibilite.py` (`recette.py a11y`) | Exécute **axe-core** hors ligne (`outils/axe.min.js`) sur les éditions (accueil + unités) : détecte `html-has-lang`, `image-alt`, `link-name`, `color-contrast`, `valid-lang`, hiérarchie des titres, etc. | `dots-vue`, Playwright, `outils/axe.min.js` |
| **V11 · Multi-navigateurs** | `service/controle_navigateurs.py` (`recette.py navigateurs`) | Smoke test simultané sur **Chromium, Firefox et WebKit** (détecte les divergences de rendu, CSP `upgrade-insecure-requests` bloquant WebKit en HTTP local, images non peintes). | `dots-vue`, Playwright (`chromium`, `firefox`, `webkit`) |
| **Forensics · Audit orthogonal** | `service/forensics_donnees.py` (`recette.py forensics`) | 7 sondes complémentaires : balises TEI avalées par la XSL (diff mot à mot par balise), mots soudés XSL, anciens IDs et domaines (`dev.chartes.psl.eu`, `elec.enc.sorbonne.fr`) dans les vraies métadonnées, détection du **double `id="article"`**, titres visibles dupliqués dans `#article`, texte tronqué (`overflow:hidden`), tableaux débordants, chevauchements géométriques, occlusion d'ancre par la barre collante, audit `@media print` (texte conservé + blocs `.dots-ui` imprimés), poids DOM et latence API. | DoTS, `dots-vue`, Playwright |

---

## 5. Consolidation, gravité et dérogations

- **`service/gravite.py`** : définit les critères bloquants (`✗`) vs informatifs (`⚠️`).
- **`derogations.json`** : fichier versionné recensant les dérogations motivées, responsables et datées avec **date d'expiration automatique** (`YYYY-MM-DD`).
- **`consolider.py`** (`recette.py consolider`) : assemble les résultats JSON d'une passe dans `rapports/rapide/<passe>/RECETTE.md` et `recette.json` **sans jamais masquer un `✗` automatique** (la dérogation apparaît à côté du constat et bascule en `⏰ EXPIRÉE` après échéance).
- **`grille.py`** & **`suivi.py`** : vue tabulaire V1–V8 à partir des rapports existants (`grille.py`) et interface web locale de suivi de passe (`suivi.py`, port 8765).

---

## 6. Inventaire complet des fichiers du dépôt

### Racine (lanceurs, configuration, bootstrap, rapports de référence)
- `recette.py` / `recette.ps1` — Lanceur unifié portable (Python + wrapper PowerShell 5.1).
- `bootstrap.py` (`recette.py installer` / `recette.py charger`) — Clonage automatique des corpus (`chartes/<github>`), `dots-vue-elec-settings`, `hteiml`, installation optionnelle de la pile complète (`dots` + `dots-vue` + BaseX 12.4 + `Saxon-HE`), génération de `.env` et ingestion BaseX portable sans Git Bash ni WSL.
- `auto_test.py` (`recette.py auto-test`) + `fixtures/` — Auto-test hors ligne exécutable dès le `git clone` (TEI P5 Jing, Saxon-HE, `tinycss2`, `controle_configs_tei`, syntaxe de tous les scripts).
- `corpus.json` — Source de vérité des 26 corpus (IDs DTS, statuts, dépôts locaux, noms GitHub, branches, settings, anciens IDs).
- `derogations.json` — Registre versionné des dérogations temporaires.
- `.env.example` — Modèle de configuration locale (aucun chemin machine figé).
- `requirements.txt` — Dépendances Python minimales (`lxml`, `tinycss2`, `playwright`).
- `valider.py`, `valider_images.py`, `valider_service.py`, `rapide.py`, `consolider.py`, `lancer_validations.py`, `modifs.py`, `fidelite.py`, `fidelite.json`, `tests_unitaires.py`, `grille.py`, `suivi.py`.
- `archiver_essai_elec.ps1` — Utilitaire d'archivage de l'ancienne copie `essai-elec`.
- `README.md`, `PROCEDURE.md`, `CONTROLES.md` — Documentation complète.
- `ROADMAP_TESTS_ET_AUDIT.md`, `AUDIT_LOCALHOST_20261218.md`, `rapports_reference/20261217-v2/` — Rapports de référence de la passe du 17/12/2026 et de l'audit approfondi du 18/12/2026.

### Sous-dossiers
- `service/` — 33 modules et détecteurs (dont les 3 nouveaux contrôles `controle_synchro.py`, `controle_configs_tei.py`, `controle_couvertures_api.py`), plus `PROBLEMES_A_DETECTER.md` et `VALIDATION_8.md`.
- `builder/` — `dots_metadata_mapping_elec_builder.xq` (générateur XQuery de référence pour `dots_metadata_mapping.xml`).
- `outils/` — Outils hors ligne pour reproductibilité totale : `axe.min.js`, `jing-20241231.jar`, `Saxon-HE-10.9.jar`, `tei_all.rng`, `basex/BaseX.jar`, `schema-ecole/*.rng`.

---

## 7. Vérification de reproductibilité (audit du 18/12/2026)

Avant la publication de ce dépôt, l'ensemble de la suite a été audité pour garantir qu'un autre poste (Windows, Linux ou macOS) puisse la rejouer sans dépendance cachée :

1. **Zéro chemin machine codé en dur** : toutes les variables passent par `.env` (chargé par `service/env_loader.py` avec expansion portable de `${HOME}` / `~`). L'ancienne mention machine dans la docstring de `service/depots_migration_check.py` a été retirée.
2. **Ports dynamiques** : `recette.py api` et `recette.py vue` lisent désormais les ports directement depuis `VCE_API` et `VCE_APP` au lieu de figer `8081` et `5175`.
3. **Concordance `corpus.json` ↔ dépôts locaux / GitHub** : correction de `testaments` (`"depot": "testaments"`, `"github": "testaments-charlesVI"`) et ajout de `cfg.chemin_depot()` pour résoudre aussi `dubourg` lorsque `VCE_DEPOTS` pointe vers `_ref/`.
4. **Fiabilisation des détecteurs** :
   - `service/forensics_donnees.py` : suppression des faux positifs `localhost` (URLs DTS dynamiques), `dupConsec` (limité aux blocs visibles de `#article`) et perte `@media print` (sélection du vrai `#article` malgré le double `id="article"` de `Document.vue`, tout en comptant les blocs `.dots-ui` imprimés).
   - `service/controle_portail.py` : détection des redirections silencieuses sur `/<coll>/about` et prise en charge de `.tf-csv` (export CSV des tableaux filtrables).
   - `service/couverture_texte.py` : ajout du contrôle complémentaire **sac de mots** (`taux_sac_de_mots`) pour distinguer une perte réelle d'un réordonnancement XSL en tableau.
5. **Diagnostic complet dans `recette.py check-env`** : vérifie Python, Git, Java, Node.js, modules Python (`lxml`, `tinycss2`, `playwright`), présence des binaires Playwright (`chromium`, `firefox`, `webkit`), chemins `.env`, disponibilité DoTS/`dots-vue` et concordance `corpus.json` ↔ catalogue DTS.
6. **Exécution vérifiée** : les **45 scripts Python** passent la vérification syntaxique, d'import et `--help` sans erreur, et `python recette.py auto-test` valide hors ligne toute la chaîne Python + Java (Jing, Saxon-HE, `tei_all.rng`, `tinycss2`) sur `fixtures/demo_corpus/`.
