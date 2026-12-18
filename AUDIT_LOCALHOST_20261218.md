# Audit ÉLEC en localhost — Relecture critique du 17/12 et nouveaux problèmes détectés (18/12/2026)

> [!NOTE]
> **Périmètre audité** : les **21 éditions ÉLEC** (14 `publie` + 6 `en-cours` + `arbrissel`, avec `saint-denis` intégré dans `cartulaires`), en excluant explicitement `mai68`, `bede`, `therouanne` et `architectes`.
> **Environnement vérifié en direct** : `http://localhost:5175/` (`dots-vue` + `dots-vue-elec-settings`) et `http://localhost:8081/api/dts` (DoTS / BaseX 12.4).
> **Couverture des sondes** : 204 ressources, 204 couvertures (`/api/dts/cover`), 204 arbres de navigation, 1 622 fragments XML+HTML, 21 configurations `.conf.json` + CSS/JS, tests navigateur Playwright (Chromium + Firefox), `axe-core` WCAG et couverture texte V6 sur les 7 corpus non testés hier. **Aucun dépôt utilisateur n'a été modifié.**

---

## 1. Bilan du 17/12/2026 et relecture critique des Markdown

### Ce qui a été fait hier (17/12)
- **Crédits `schema:contributor`** : 17 corpus du périmètre ont reçu les commits *« Crédits comme les Cartulaires : intervenants des respStmt dans les métadonnées »* (cf. `audit/credits-20261217/README.md`).
- **Fusions `master` → `migration`** et comparaisons (cf. `audit/diff-master-20261217/README.md`).
- **Passe de validation `20261217-v2`** consignée dans [ROADMAP_TESTS_ET_AUDIT.md](ROADMAP_TESTS_ET_AUDIT.md), [RECETTE.md](rapports/rapide/20261217-v2/RECETTE.md) et [BILAN.md](rapports/rapide/20261217-v2/BILAN.md).

### Faux positifs dans les rapports d'hier (à retirer de la roadmap)

| Signalement d'hier | Verdict après vérification | Cause réelle dans les scripts de test |
|---|---|---|
| **Titres dupliqués consécutivement (`dupConsec`)** sur 18/25 corpus ([forensics_20261217_2147.md](rapports/rapide/20261217-v2/complets/forensics_20261217_2147.md)) | **Faux positif** | [forensics_donnees.py](service/forensics_donnees.py#L178-L182) lit `document.body.innerText` et confond le lien actif du fil d'Ariane (`LI.is-current > A`, visible) avec l'entrée du sommaire replié (`.toc-title.is-current`, `visible: false`), tous deux hors `#article`. |
| **Perte de 93,9 % à 99,9 % du texte en `@media print`** (`montferrand`, `cartulaires`, etc.) | **Faux positif sur la perte** (mais **vrai bug sur le chrome**) | [forensics_donnees.py](service/forensics_donnees.py#L411) appelle `document.querySelector('#article')` qui attrape le mauvais nœud à cause du **double `id="article"`** de `dots-vue/src/components/Document.vue#L18-L46`. En réalité, **0 % du texte** n'est masqué en `print` (`montferrand` : 95 905 car. écran = 95 905 car. print), mais **100 % du chrome `.dots-ui`** s'imprime (voir P1 #7). |
| **`localhost` dans les métadonnées** sur 25/25 corpus | **Faux positif** | Correspond aux URLs DTS d'API générées dynamiquement par DoTS pour l'hôte local. Les **vrais** domaines figés en dur sont `dev.chartes.psl.eu` (`ducange`, `cjc`) et `elec.enc.sorbonne.fr` (6 corpus). |
| **V6 `montferrand` : 15 558 mots perdus (`HTML=36 %`)** ([couverture_texte_20261217-2200.md](rapports/rapide/20261217-v2/complets/v6/couverture_texte_20261217-2200.md)) | **Faux positif** | En comparaison par sac de mots sur `glossaire` : **23 243 mots XML → 496 816 mots HTML (100,0 % présents, 1 seul token `z` manquant)**. `montferrand.xsl` réordonne les entrées en tableau 4 colonnes et développe `<listRef>`, ce qui casse les 5-grammes séquentiels de V6. *(Même biais V6 constaté aujourd'hui sur `mh-index-merimee` et `testaments-poilus?refId=index-testateurs` à 99,5 % présent.)* |
| **`mh-cartes` : 17 caractères seulement** | **Faux positif** | La page `france_1790` est une **page carte** affichant l'image `france_1790.png` (435×477, bien chargée) avec son titre *« La France en 1790 »* (17 car.). |
| **`cid /about (0 car.)`** ([portail_20261217_2142.md](rapports/rapide/20261217-v2/complets/portail_20261217_2142.md)) | **Faux positif de mesure** | En direct sur `http://localhost:5175/cid/about`, la page rend **2 624 caractères** et 2 onglets fonctionnels (*Le projet*, *Liste des réunions publiées*). |
| **`editsdepacification` : `hasExport: false`** dans V9 | **Faux négatif** | [controle_portail.py](service/controle_portail.py) cherchait `.tf-exporter` alors que le bouton réel porte la classe `.tf-csv` (présent et fonctionnel sur `edits?refId=lieux`, filtrage vérifié : 251 → 1 ligne pour *« Nantes »*). |

### Faux négatifs et angles morts de la passe d'hier
1. **V3 (Images)** a tamponné `✅` à tort sur :
   - **`testaments`** : [corpus.json](corpus.json) indiquait `"depot": "testaments-charlesVI"` au lieu de `"testaments"` → V3 a logué *« dépôt absent »*, vérifié 0 image et mis `✅`.
   - **`monumentshistoriques`** : 0 image mesurée sur l'échantillon → `✅`.
   - **`ducange`** : échantillon différent de V5 → `✅` alors que **12 images du diaporama** sont en 404.
   - **Hack CSS `content: url()`** : seuls `interpares2` et `obituairestmont` étaient cités alors que **7 corpus (197 règles)** l'utilisent.
2. **V9 (Portail)** a marqué `✅ /about` sur **11 corpus** qui ont `"aboutPageSettings": []` et redirigent silencieusement vers l'accueil (`christofle`, `chroniqueslatines`, `cjc`, `ducange`, `editsdepacification`, `interpares2`, `obituairestmont`, `saintgermaindespres`, `actesroyauxdupoitou`, `testaments`, `arbrissel`).
3. **V6 (Couverture texte) et V10 (Accessibilité)** n'avaient **pas été lancés** sur les 6 corpus `en-cours` ni `arbrissel` (et V6 tronquait 9/14 corpus `publie` à 400 fragments). Les lancer aujourd'hui a immédiatement révélé **43 857 mots inaccessibles** dans `mh-autorites` et de nouvelles violations WCAG.
4. **Endpoints jamais testés hier** : `/api/dts/cover` (12/12 HTTP 404 sur `monumentshistoriques`, `2026` sur 40 couvertures), V4 (liens/notes), interactions `ImageLightbox`, panneau **Notice** (qui a révélé l'invisibilité des crédits d'hier).

---

## 2. Nouveaux problèmes trouvés en localhost (priorisés)

### P0 — Bloquants (contenu manquant, synchro locale, crashs JS/API)

#### P0.1 · Les crédits d'hier (`schema:contributor`) sont invisibles dans `dots-vue` sur 15 des 17 corpus mis à jour
- **Cause racine** : `dots-vue/src/composables/useMetadataProcessor.js#L449-L539` masque toute métadonnée absente de `metadataDisplayOrder` dès que `excludeMetadata.onlyDeclared` vaut `true`. Or **17 des 20 fichiers `.conf.json`** (plus `arbrissel` sans config) omettent `"schema:contributor"` dans `metadataDisplayOrder`.
- **Constat vérifié en direct dans le panneau Notice** :
  - **Affiché (3/21)** : `cartulaires` (`NDPA-EG`, *Collaborateurs*), `editsdepacification`, `testaments` (*Contributeurs*).
  - **Silencieusement masqué malgré le commit du 17/12 (15 corpus)** : `christofle`, `chroniqueslatines`, `cid`, `cjc`, `interpares2`, `montferrand`, `morchesne`, `obituairestmont`, `saintgermaindespres`, `sanctoral`, `actesroyauxdupoitou`, `delescluze`, `monumentshistoriques`, `testaments-poilus`, `arbrissel` *(ainsi que `dubourg`, `ducange`, `bellelay`)*.

#### P0.2 · Désynchronisations XSL et BaseX en localhost (cause racine des 4 072 liens morts d'`editsdepacification`)
Dans `dots/webapp/restxq/routes.xqm#L299-L305`, DoTS résout `transform/<dbName>/<resource>.xsl` puis `transform/<dbName>/<dbName>.xsl` :
1. **`editsdepacification`** (`dbName = edits`, `resource = edits`) — **deux forks divergents de la XSL** :
   - La feuille **active** `dots/webapp/static/transform/edits/edits.xsl#L222-L245` (419 L, avec `tableau-filtrable.xsl`, `indent="no"`, `dts:wrapper`) **inverse collection et ressource** sur 8 lignes : `href="../../edits/document/editsdepacification?refId=..."` au lieu de `href="edits?refId=..."` (la route réelle est `/editsdepacification/document/edits?refId=...`). **C'est la cause unique des 4 072 liens cassés** signalés en Bug #2 hier (511 rien que sur `edits?refId=lieux`).
   - La feuille `dots/webapp/static/transform/edits/editsdepacification.xsl#L44-L97` (233 L, copiée depuis `_ref/editsdepacification`) corrige les liens (`edits?refId=...`), mais elle **n'est pas appelée** par DoTS et ne possède ni `tableau-filtrable.xsl`, ni `indent="no"`, ni la gestion `dts:wrapper`.
2. **`obituairestmont`** (`dbName = obituaires`) : l'ancienne `dots/webapp/static/transform/obituaires/obituaires.xsl` (15/12) **masque totalement** la nouvelle `dots/webapp/static/transform/obituaires/obituairestmont.xsl` (17/12, qui ajoute la résolution d'ancre `#note41` et `<xsl:include href="bibliographie.xsl"/>` local).
3. **`sanctoral`** (`dbName = sanctoral_elec`) : l'ancienne `dots/webapp/static/transform/sanctoral_elec/sanctoral_elec.xsl` (15/12) **masque** la nouvelle `dots/webapp/static/transform/sanctoral_elec/sanctoral.xsl` (17/12).
4. **`ducange`** : sens inverse — la nouvelle XSLT 3.0 dans `dots/webapp/static/transform/ducange/ducange.xsl` (274 L) n'a pas été reportée dans `_ref/ducange/transform/ducange.xsl` (548 L, ancienne XSLT 1.1), et 3 feuilles par ressource (`ducange_auctorum.xsl`, `ducange_presentation.xsl`, `ducange_rerum.xsl`) sont absentes de `dots`.
5. **Bases BaseX en retard sur `_ref`** : `morchesne` (base `formulaires` du 17/12 17:04 < commit `338e97d` 17:20), `monumentshistoriques` (base 14/12 < commits 17/12 `cbff12f`/`a0865b0`), `bellelay` (base 15/12 14:40 < commit `081d04f` 14:59 + 7 images non suivies dans `_ref/bellelay/assets/`), `ducange` (base 01/12 < commit 11/12 `6b33d59` + 63 CSV non suivis), **`cid`** (2 XML modifiés `cid1993.xml`/`cid2009.xml` + **88 images non suivies** dans `_ref/cid/data/img/` expliquant les 89 images absentes de `dots-vue/public/images/cid/`).
6. **Cache XSLT incomplet dans DoTS** : `dots/webapp/restxq/routes.xqm#L318` ne calcule la clé de cache que sur la date de modification de la feuille principale, ignorant les feuilles importées (`hteiml/xsl/tei2html.xsl`, `bibliographie.xsl`, `tableau-filtrable.xsl`).

#### P0.3 · `monumentshistoriques` : 2 638 notices biographiques (43 857 mots, 50 % de `mh-autorites`) totalement inaccessibles + 12/12 couvertures en HTTP 404
- **Perte de 50 % de `mh-autorites`** : dans `_ref/monumentshistoriques/data/mh-autorites.xml#L29-L60`, le `<refsDecl>` ne déclare que `match="/TEI[1]/standOff[1]/listPlace[@xml:id]"` et **omet complètement `<listPerson xml:id="mh-autorites-personnes">`** (2 638 notices de personnes A–Z = **43 857 mots**, couverture XML V6 = **49,75 %**). Ces notices n'existent ni dans l'API DTS Navigation ni dans le sommaire de `dots-vue`.
- **12/12 couvertures en HTTP 404** : `/api/dts/cover?id=mh-*` renvoie systématiquement `404` (aucun `teiHeader2html.xsl` déployé pour `monumentshistoriques`).
- **Liens vers le corpus exclu `architectes`** : `mh-autorites.xml` comporte **142 `<idno type="enc-architectes-diocesains">`** et `mh-index-nominum` rend **19 liens** vers `https://elec.chartes.psl.eu/architectes/document/architectes-repertoire` (qui pointeront en 404 si `architectes` n'est pas publié).

#### P0.4 · Crashs non gérés dans `dots-vue` et DoTS (pages blanches et HTTP 500)
1. **`refId` inexistant → page blanche + `TypeError`** : `dots-vue/src/views/DocumentPage.vue#L1329` et `dots-vue/src/views/DocumentPage.vue#L2162` font `.filter(...)[0].level` / `.find(...).level` sans vérifier si le nœud existe → `Cannot read properties of undefined (reading 'level')` (reproduit sur `/christofle/document/christofle_1437?refId=ref-inexistant-xyz`).
2. **Ressource inexistante → `SyntaxError` JSON** : sur `/christofle/document/ressource-inexistante-xyz`, DoTS renvoie un HTTP 400 en texte brut (`Error 400: resource ID '...' not found`), mais `App.vue` appelle `.json()` sans tester `res.ok` → `App.vue route watcher failed SyntaxError: Unexpected token 'E'`,/ laissant une page à moitié rendue titrée `DoTS-vue`.
3. **Bug XQuery DoTS HTTP 500 `[XPTY0004]`** : dans `dots/repo/resolver/utils.xqm#L359`, `xs:integer($fragment/@level[1])` évalue `@level[1]` sur *chaque* nœud de `$fragment` (et non `($fragment)[1]/@level`). Dès qu'un `ref` est dupliqué dans un registre BaseX (observé en direct dans le log `2026-12-18.log` à `08:38:26` sur `SMCP-PR&ref=SMCP-PR_group-3-2` avant rechargement de `cartulaires`), DoTS plante avec `500 [XPTY0004] At most one item expected (xs:integer?), 2 found: ("3", "3")`.

---

### P1 — Majeurs (front `dots-vue`, HTML/XSL, images, licences, accessibilité, perfs)

#### P1.5 · Routes globales cassées ou obsolètes dans `dots-vue`
- **`/documentation`** (`dots-vue/src/views/DocumentationPage.vue`) : route active affichant un vieux texte codé en dur des *Cartulaires d'Île-de-France* (6 634 car.) avec un lien mort vers `http://elec.enc.sorbonne.fr/cartulaireblanc/`.
- **`/termsofservice`** (`dots-vue/src/views/TermsOfService.vue`) : entièrement en anglais sur une plateforme francophone, date formatée en `fr-FR` dans une phrase anglaise, **deux `<h1>`** (*Terms of service* et *Liability clause*), et mention d'une licence par défaut `CC BY-NC-SA 4.0` en contradiction avec plusieurs éditions.
- **`/search` (racine)** : non configuré (`elec.conf.json` n'a pas de `customRoutes.search`) → déclenche 2 requêtes `HTTP 400 /api/dts/collection?id=search` avant de rediriger vers `/`. Seuls 4/21 corpus ont une route `search` (`cartulaires`, `cid`, `ducange`, `monumentshistoriques`), et `/monumentshistoriques/search` affiche un en-tête de colonne en anglais (`Title`).

#### P1.6 · 62 fichiers TEI portent des licences Creative Commons contradictoires dans le même `<availability>`
Dans **62 fichiers TEI** sur **7 corpus** (`cartulaires` 23, `cjc` 21, `cid` 14, `interpares2` 1, `montferrand` 1, `saintgermaindespres` 1, `sanctoral` 1), la balise `<licence>` déclare `CC BY-NC-SA 4.0` (ou `CC BY-NC`) tandis que le paragraphe `<p>` juste en dessous dans le même `<availability>` impose `CC BY-NC-ND 2.0 France` (interdisant toute modification — ex. `_ref/cartulaires/data/diocese-paris/SMCP-PR.xml#L67-L71`). Comme le panneau Notice affiche à la fois `Licence` et `Mentions de droits`, les deux régimes contradictoires apparaissent côte à côte à l'écran.

#### P1.7 · Double `id="article"` dans `Document.vue` et absence totale de CSS `@media print`
- `dots-vue/src/components/Document.vue#L18-L46` rend un `<div id="article" class="dots-ui row bottom-toc">` en plus du `<div id="article">` produit par DoTS → DOM invalide (ID dupliqué sur toutes les pages documentaires).
- `dots-vue/src/` ne contient **aucune règle `@media print`**. Pire, `dots-vue/src/composables/utils.js#L99` encapsule les CSS de corpus dans `@scope (:root) to (.dots-ui, .mirador-view)`, empêchant les feuilles corpus de masquer la barre de navigation, le sommaire bas et le pied de page à l'impression (4 à 5 blocs `.dots-ui` imprimés sur chaque page).

#### P1.8 · Bugs transversaux de `hteiml` (`href=""` et IDs HTML dupliqués)
- **Liens vides `href=""`** : sur plus de 1 300 occurrences dans notre échantillon (quasi tous les corpus), `hteiml` émet `<a class="bookmark" href=""> §</a>` sur `<h1>` (cliquer sur `§` recharge la page au lieu d'ancrer) ainsi qu'un `<aside><nav><header><a href="">[1]</a>` vide.
- **IDs HTML dupliqués (`div1×2`, `appa_×2`, `app1_×2`)** : présents sur **8 corpus** (`cartulaires` 64 frags, `chroniqueslatines` 85, `cjc` 117 dont des IDs invalides avec espace `pbf. 156a`, `editsdepacification` 66, `actesroyauxdupoitou` 109, `testaments` 114, `testaments-poilus` 61, plus 2 `pb` dupliqués dans `cid1986`).

#### P1.9 · Le hack CSS `content: url()` (197 règles sur 7 corpus) casse `ImageLightbox` + nouvelles images et CSS cassés
- **197 règles `content: url(...)`** dans `*.customFonts.css` sur **7 corpus** : `monumentshistoriques` (109), `cartulaires` (65), `testaments-poilus` (8), `christofle` (6), `obituairestmont` (4), `interpares2` (3), `cjc` (2).
- **Impact vérifié en direct sur `ImageLightbox.vue`** (`interpares2?refId=annexe2`) : au clic sur une figure, la visionneuse lit `img.src` (`http://localhost:5175/images/interpares2/img/figure1.png`, qui renvoie `200 text/html` au lieu d'une image) → `naturalWidth = 0`, `@load` ne se déclenche jamais, `fitWidth` reste à `0` et les boutons **`−` et `100 %` restent désactivés**.
- **Nouvelles erreurs CSS et chemins d'images cassés** :
  - `dots-vue-elec-settings/ducange/assets/css/ducange.customCss.css#L59` : **accolade `{` manquante** après `blockquote p` (78 `{` vs 79 `}`), **3 URLs Wayback Machine** (`/web/20250702222909im_/http://ducange.enc.sorbonne.fr/img/...`) et `.title { font-size: 11px; }` non scopé.
  - `dots-vue-elec-settings/elec/assets/css/elec.customCss.css#L28` (`url('../images/piece_fond.jpg')`) et `testaments.customCss.css` (`url('img/puce_rouge.png')`) : chemins relatifs non résolus dans des CSS chargés via `?raw`.
  - `cid1985?refId=art_07` : double chemin cassé `../../images/cid//images/cid1985_art7_1.jpg`.
  - `obituairestmont?refId=manuscrit` : préfixe figé `/elec/images/obituairestmont/salisadetail.jpg` et `salisbdetail.jpg` (cassé sur localhost `/`).
  - `dots/webapp/static/transform/monumentshistoriques/monumentshistoriques.xsl#L15` et `dots/webapp/static/transform/testaments-poilus/testaments-poilus.xsl#L16` : `$elec-base` codé en dur à `'/elec'` (casse les liens `/pdf/` en localhost).

#### P1.10 · Mirador IIIF : bouton bloqué en chargement, requêtes avides et URLs GitLab Pages fragiles
- **`obituairestmont`** (`folio01`) : le bouton `.images-btn` reste bloqué en `disabled / is-loading` (*« Images en cours de chargement »*) sans qu'aucune requête IIIF ne soit émise (manifeste déclaré sur `api.irht.cnrs.fr`). Sur `cartulaires` (`NDPA-EG`), le bouton reste également en `is-loading` après 3,5 s.
- **Chargement avide (*eager*) de manifestes** : sur `delescluze` (`lettre01`), `testaments-poilus` (`introduction-partie-1`) et `cartulaires` (`NDPA-EG`), `dots-vue` télécharge en arrière-plan des manifestes d'autres unités dès l'ouverture d'une page textuelle.
- **Dépendance à des URLs GitLab Pages à hash aléatoire** : **8 corpus** (`cartulaires`, `christofle`, `cid`, `ducange`, `saintgermaindespres`, `bellelay`, `delescluze`, `testaments-poilus`) hébergent leurs manifestes sur `https://<projet>-<6hex>.gitpages.huma-num.fr/manifests/...` (à stabiliser avant MEP pérenne).
- **`testaments-poilus`** : 2 images distantes Nakala IIIF (`.../full/max/0/default.jpg`) non peintes (`rw=0, rh=0`) dans le test Firefox sur l'introduction.

#### P1.11 · Accessibilité WCAG (y compris sur les 7 corpus non testés hier)
- **`<html lang="">` vide sur 100 % des pages** (`dots-vue/index.html#L2`) → violation sérieuse `html-has-lang` sur les 21 corpus.
- **Logo d'en-tête sans `alt` ni nom accessible** → violations critique `image-alt` et sérieuse `link-name` sur les 21 corpus.
- **156 000+ attributs `xml:lang` non conformes BCP 47** (`lat` au lieu de `la`, `fre`/`fra` → `fr`, `ita` → `it`, `spa` → `es`, `eng` → `en`) sur **10 corpus** (`ducange` 135 350, `cartulaires` 16 549, `cjc` 4 153, `actesroyauxdupoitou` 443, `morchesne` 148, `obituairestmont` 102, `cid` 18, `testaments` 18, `testaments-poilus` 9, `christofle` 2), recopiés tels quels dans `lang="..."` par `dots/webapp/static/renderers/hteiml/xsl/common.xsl#L294` → violation sérieuse `valid-lang` confirmée par `axe-core` sur `actesroyauxdupoitou`.
- **Nouvelles violations de contraste détectées par `axe-core`** :
  - `testaments` : 9 nœuds `<span class="bibl-annee">` (module partagé `bibliographie.xsl` !).
  - `actesroyauxdupoitou` : 2 nœuds `<a class="pb">{p. 196}</a>`.
- **Zoom 200 % (640 px) et mobile (390 px)** : débordement horizontal de **22 px** sur `obituairestmont?refId=folio22v`.
*(Note : la piste `<sup>` avec `vertical-align: baseline` a été vérifiée visuellement : `position: relative; top: -0.45em` élève bien l'exposant, ce n'est pas un bug.)*

#### P1.12 · Performance, bundle de production et `dots-vue/public/` à 10,15 Go
- **Jonction circulaire/dupliquée dans `dots-vue/public/` = 10,15 Go** : `public/iiif-test` est une jonction NTFS pointant vers `public/images` (4,93 Go × 2, incluant 4,44 Go pour `saint-denis`, plus 293,5 Mo `elec/`). Un `vite build` recopie les **10,15 Go** dans `dist/` (>2 min de build).
- **Bundle JS de production : 3,40 Mo non gzippé** (`index-*.js` = **1,46 Mo** / 443 Ko gzip + `DocumentPage-*.js` = **1,94 Mo** / 582 Ko gzip) car Mirador 4 + React + MUI sont chargés de façon synchrone dans `DocumentPage`, même sur les éditions sans fac-similés.
- **Goulots d'étranglement API DoTS** :
  - `mh-pv` : `/api/dts/navigation?resource=mh-pv&down=-1` renvoie **3,50 Mo de JSON** en **4,73 s**.
  - `cartulaires` : `INDEX-PERSONNES?refId=index_personne_liste_M` = **19,95 s** (904 Ko), `liste_A` = **17,87 s** (767 Ko).
  - `cjc` : `justinien_institutes_BNF_fr-1064` = **5,1–5,6 s** pour des fragments de 2–10 Ko ; `justinien_codex_notice?refId=française_4_manuscrits` = **6,43 s** (953 Ko).
  - `montferrand` : `glossaire` = **5,09 Mo HTML** (2,84 s).
  - `ducange` : entrées individuelles de `ducange_A` (1–2 Ko) en **2,7–2,94 s** ; `ducange_rerum-indices` = **1,68 Mo**.
  - `bellelay` : `legacy-indexmanuscrit` = **903 Ko** ; `mh-index-communes?refId=mer-com-C` = **739 Ko** (2,12 s).

---

### P2 — Qualité éditoriale, liens, métadonnées et portabilité

- **Liens / ancres cassés et anomalies TEI/XSL par édition** :
  - `cid2012?refId=conclusion` : lien mort vers l'ancien ID `../../formulaires/document/morchesne` (et 2 `#note5` cassés dans `cid2012.xml`, 2 CRLF dans des attributs).
  - `interpares2?refId=glossaire` : 3 ancres notes cassées (`#note7_`, `#note9_`, `#note13_`) + 3 mots soudés (`authentiquendt`, `bénéficiairendt`, `sincériténdt`).
  - `delescluze-edition?refId=lettre01` : 1 ancre note cassée (`#note1_`).
  - `obituairestmont` : 3 `<head>` perdus (`folio06v`, `folio16`, `folio25`), mots soudés (`iiiisols`, `sirejoffroi`), 15/485 titres vides au sommaire, clé typo `dct:creator:author` dans `obituairestmont.conf.json`.
  - `morchesne` : mots soudés (`mettonspar`, `suppliantavons`).
  - `cjc` : mots soudés (`humainnez`, `touteslour`), 744 `refId` instables `rNNN` dans `anonyme_LJP_l01..05`, URL `elec.enc.sorbonne.fr` dans `justinien_digestus-vetus_notice`, `dev.chartes.psl.eu` dans `metadata/fragment.tsv`, `#ménage` et `#lat_1927` cassés en XML.
  - `cartulaires` : dates impossibles `@when="0000-01-02"` dans `NDPA-EG.xml` ; 338 `note/@target` cassés dans 6 cartulaires (`NDVC-AB` 264, `SCOR-EG` 44, `NDPR-AB` 14, `NDMT-AB` 10, `SLES-PR` 4, `NDCH-EG` 2).
  - `ducange` : `dcat:accessURL` pointe vers `dev.chartes.psl.eu` sur toute la collection (51 ressources) ; `editByCiteType` (`entry`, `vedette`) ne correspond pas à `ducange_presentation`/`rerum`/`auctorum` (`partie`, `index`).
  - `testaments-poilus` : **1 666 mots** dans le XML (`Accueil`, `Crédits`, `Mentions légales`) hors couverture `citeStructure` DTS (même si `Accueil` et `Crédits` sont listés dans `editByCiteType`).
  - `bellelay` : vérifier `dots/webapp/static/transform/bellelay/bellelay.xsl#L175`, qui supprime des listes de liens internes (notamment 47 mots du plan liturgique *Proprium de tempore* / *Commune sanctorum*).
- **Métadonnées, dates `2026` et anciens domaines** :
  - **40 couvertures affichent encore `2026`** : `cartulaires` (17/51), `cjc` (22/49), `bellelay` (1/1) ; `2026` apparaît aussi dans la Notice de `cjc`, `bellelay`, `monumentshistoriques`.
  - **`elec.enc.sorbonne.fr`** subsiste dans les métadonnées (`identifier`/`bibliographicCitation`/`creditText`) de **6 corpus** (`dubourg`, `actesroyauxdupoitou` 12 tomes, `delescluze`, `testaments`, `testaments-poilus`, `arbrissel`) et dans 7 XSL actives.
  - **Codes langues bruts et dérive `metadataRename`** : la Notice affiche des codes ISO bruts (`fre`, `frm`, `fro`, `fra`, `lat`, `la`, `fr`, `de`) ; `dct:issued` a 4 libellés français différents selon les configs, `schema:editor` en a 3, `schema:contributor` 2 (*Collaborateurs* vs *Contributeurs*).
- **Portabilité & hygiène front** :
  - `dots-vue-elec-settings/elec.conf.json#L5` charge `https://dots.chartes.psl.eu/assets/html.css` depuis internet même en localhost ; ligne 57 coquille *« Édition en ligne de l'école des chartes »* (singulier, minuscule).
  - `arbrissel` n'a pas de `.conf.json` → affiche le logo DoTS générique et le bouton **« ABOUT »** en anglais (`App.vue:532-537` mute par ailleurs `rootCollConfig` sur place).
  - `generate-id()` encore utilisé pour des ancres dans 5 XSL (`cartulaires.xsl` ×11, `cartulaires-saint-denis.xsl` ×4, `actesroyauxdupoitou.xsl` ×2, `morchesne.xsl` ×2, `montferrand.xsl` ×2).
  - Marqueurs `.pb`/`.noteref` sélectionnables au copier-coller sur 5 corpus (`interpares2` 99/100, `cid` 57/76, `arbrissel` 51/51, `editsdepacification` 32/32, `obituairestmont` 4/6).
  - `elec.customJs.js` (`poserCollid`) ne nettoie jamais l'attribut `collid` sur `<html>` lorsqu'on quitte un corpus vers un corpus sans règle `[collid]`.

---

## 3. Synthèse par édition (21 corpus)

| Édition | Statut | Principaux nouveaux problèmes détectés aujourd'hui (hors bugs déjà connus hier) |
|---|---|---|
| **cartulaires** *(+ saint-denis)* | `publie` | 17/51 couvertures `2026` ; 23 XML licences CC contradictoires ; 65 `content:url()` ; `INDEX-PERSONNES` 18–20 s ; 64 frags `div1(×2)` ; 338 `note/@target` cassés ; `NDPA-EG` dates `0000-01-02` ; Mirador `is-loading` lent ; `gitpages.huma-num.fr`. |
| **christofle** | `publie` | Crédits `schema:contributor` masqués ; `/about` absent (redirige) ; 6 `content:url()` ; `gitpages.huma-num.fr` ; `lang="lat"`/`eng`. |
| **chroniqueslatines** | `publie` | Crédits masqués ; `/about` absent ; 85 frags `appa_(×2)` ; pas de licence TEI (`availability` absent/vide en vérif globale). |
| **cid** | `publie` | Crédits masqués ; 88 images non suivies dans `_ref/cid/data/img/` (cause des 89 manquantes en V3) ; `cid1985?refId=art_07` double chemin `//images/` ; `cid2012` lien mort `formulaires/document/morchesne` ; 14 XML licences CC contradictoires ; `gitpages.huma-num.fr`. *(Note : `/cid/about` fonctionne bien.)* |
| **cjc** | `publie` | Crédits masqués ; 22/49 couvertures + Notice `2026` ; 21 XML licences CC contradictoires ; 117 frags IDs dupliqués (`pbf. 156a` avec espace) ; 744 `refId` `rNNN` (`anonyme_LJP`) ; `justinien_institutes` 5,1–5,6 s/frag ; `dev.chartes.psl.eu` dans `fragment.tsv` ; mots soudés ; 2 `content:url()`. |
| **dubourg** | `publie` | `elec.enc.sorbonne.fr` dans métadonnées ; `href=""` `hteiml` ; `schema:contributor` absent de la conf. |
| **ducange** | `publie` | `ducange.customCss.css:59` accolade `{` manquante + 3 URLs Wayback Machine ; `dcat:accessURL` sur `dev.chartes.psl.eu` (51 res.) ; XSL 3.0 `dots` non reportée dans `_ref` + base BaseX du 01/12 ; 135 350 `xml:lang` non BCP 47 ; `ducange_A` 2,7–2,9 s/entrée ; `editByCiteType` incomplet ; `gitpages.huma-num.fr`. |
| **editsdepacification** | `publie` | **Cause racine des 4 072 liens morts** : `edits.xsl:222-245` inverse `edits`/`editsdepacification` (fork divergent d'`editsdepacification.xsl`) ; 66 frags `appa_(×2)` ; `/about` absent. *(Tableau `.tf-cadre` + `.tf-csv` OK.)* |
| **interpares2** | `publie` | Crédits masqués ; `ImageLightbox` zoom cassé sur les 3 figures `content:url()` ; 3 ancres notes cassées + 3 mots soudés sur `glossaire` ; licence CC contradictoire ; 99/100 marqueurs sélectionnables. |
| **montferrand** | `publie` | Crédits masqués ; `glossaire` = **5,09 Mo HTML** (2,84 s) ; licence CC contradictoire ; `generate-id()` ×2. *(V6 15 558 mots = faux positif : 100 % présents en sac de mots.)* |
| **morchesne** | `publie` | Crédits masqués ; base BaseX `formulaires` en retard sur commit `338e97d` ; mots soudés (`mettonspar`, `suppliantavons`) ; 148 `xml:lang="lat"` ; `generate-id()` ×2. |
| **obituairestmont** | `publie` | Crédits masqués ; **`obituaires.xsl` masque `obituairestmont.xsl` du 17/12** ; Mirador `.images-btn` bloqué `is-loading` ; `/elec/images/.../salisadetail.jpg` cassé en localhost ; 3 `<head>` perdus ; mots soudés ; débordement **22 px** à 640 px & 390 px ; 15/485 titres vides ; clé typo `dct:creator:author` ; 4 `content:url()`. |
| **saintgermaindespres** | `publie` | Crédits masqués ; licence CC contradictoire ; `gitpages.huma-num.fr` ; `/about` absent ; 54 titres sommaire >130 car. |
| **sanctoral** | `publie` | Crédits masqués ; **`sanctoral_elec.xsl` masque `sanctoral.xsl` du 17/12** ; licence CC contradictoire ; `2026` dans métadonnées collection. |
| **actesroyauxdupoitou** | `en-cours` | Crédits masqués ; V6 12/12 tomes ✅ (99,8–99,94 %) ; WCAG `valid-lang` (`lang="lat"`, 443 occ.) + contraste `.pb` ; 12 tomes `elec.enc.sorbonne.fr` en métadonnées ; 109 frags `div1(×2)` ; `generate-id()` ×2. |
| **bellelay** | `en-cours` | Couverture + Notice `2026` ; base BaseX du 15/12 14:40 en retard + 7 images non suivies ; `legacy-indexmanuscrit` 903 Ko ; vérifier filtre `bellelay.xsl:175` sur *Proprium de tempore* (47 mots) ; `gitpages.huma-num.fr`. |
| **delescluze** | `en-cours` | Crédits masqués ; ancre `#note1_` cassée (`lettre01`) ; `elec.enc.sorbonne.fr` en métadonnées ; chargement avide de manifestes `gitpages.huma-num.fr` ; V6 XML 98,06 %. |
| **monumentshistoriques** | `en-cours` | **P0 : 2 638 personnes (43 857 mots) absentes du `citeStructure` de `mh-autorites.xml`** ; **12/12 couvertures HTTP 404** ; crédits masqués ; base BaseX du 14/12 en retard ; 109 `content:url()` ; `mh-pv` navigation **3,50 Mo (4,73 s)** ; 142 `<idno>` + 19 liens vers corpus exclu `architectes` ; `$elec-base = '/elec'` ; Notice `2026` ; colonne `Title` en anglais sur `/search`. |
| **testaments** | `en-cours` | V6 ✅ (99,84 %) ; `corpus.json` pointait sur le mauvais dépôt (`testaments-charlesVI`) ; contraste WCAG sur `.bibl-annee` (9 nœuds) ; `testaments.customCss.css` `url('img/puce_rouge.png')` cassé ; 114 frags `div1(×2)`/`app1_(×2)` ; `elec.enc.sorbonne.fr` en métadonnées. |
| **testaments-poilus** | `en-cours` | Crédits masqués ; 1 666 mots XML (`Accueil`/`Crédits`/`Mentions légales`) hors `citeStructure` ; `$elec-base = '/elec'` ; 8 `content:url()` ; 61 frags `div1(×2)`/`app1_(×2)` ; 2 images Nakala IIIF non peintes (Firefox) ; chargement avide `gitpages.huma-num.fr` ; `elec.enc.sorbonne.fr` en métadonnées. |
| **arbrissel** | `hors-pér.` | Pas de `.conf.json` (logo DoTS générique, bouton `ABOUT` en anglais, crédits masqués) ; V6 ✅ (99,71 %) ; `elec.enc.sorbonne.fr` en métadonnées ; 51/51 marqueurs sélectionnables. |

---

## 4. Plan d'action priorisé (gains rapides)

1. **Afficher les crédits d'hier (5 min)** : ajouter `"schema:contributor"` (et harmoniser `metadataRename`) dans les 17 `.conf.json` manquants de `dots-vue-elec-settings`.
2. **Corriger la synchro XSL / BaseX locale (15 min)** :
   - Corriger les 8 lignes `../../edits/document/editsdepacification` → `edits` dans `dots/webapp/static/transform/edits/edits.xsl#L222-L245` (supprime **4 072 liens morts** d'un coup) et réconcilier avec `_ref/editsdepacification`.
   - Supprimer/remplacer les doublons masquants `obituaires.xsl` et `sanctoral_elec.xsl` dans `dots/webapp/static/transform/` ; synchroniser `ducange.xsl` vers `_ref` ; recharger BaseX sur `morchesne`, `monumentshistoriques`, `bellelay`, `ducange`, `cid` (et copier les 88 images de `_ref/cid/data/img/`).
3. **Débloquer `monumentshistoriques` (15 min)** : ajouter `<listPerson[@xml:id]>` au `<refsDecl>` de `_ref/monumentshistoriques/data/mh-autorites.xml#L30` (restaure les 2 638 notices / 43 857 mots), fournir un `teiHeader2html.xsl` (corrige les 12/12 couvertures 404) et décider du sort des liens vers `architectes`.
4. **Durcir DoTS & `dots-vue` (1 h)** :
   - `dots/repo/resolver/utils.xqm#L359` : `xs:integer(($fragment)[1]/@level)`.
   - `dots-vue/src/views/DocumentPage.vue#L1329` : garde `?.level` sur `refId` absent ; garde `res.ok` dans `App.vue`.
   - `dots-vue/src/components/Document.vue#L18-L46` : supprimer le second `id="article"` + ajouter un vrai `@media print` masquant `.dots-ui` et `.footer`.
   - `dots-vue/index.html#L2` : `<html lang="fr">` + `alt` sur le logo d'en-tête ; désactiver ou remplacer `/documentation` et traduire `/termsofservice`.
   - Supprimer la jonction `dots-vue/public/iiif-test` (divise `public/` par 2 : 10,15 Go → ~5 Go) et passer Mirador en import dynamique (`defineAsyncComponent` / `import()`).
5. **Corriger les scripts de validation `validation-elec-v2`** : `testaments-charlesVI` → `testaments` dans `corpus.json` ; restreindre `dupConsec` à `#article` dans `forensics_donnees.py` ; détecter les redirections `/about` dans `controle_portail.py` et remplacer `.tf-exporter` par `.tf-csv` ; ajouter `/api/dts/cover` à la batterie.
6. **Nettoyage éditorial avant MEP**  : corriger les 62 contradictions de licences CC dans les `<availability>`, normaliser les codes `xml:lang` en BCP 47 dans `hteiml/xsl/common.xsl`, fixer `ducange.customCss.css:59` (accolade + Wayback) et remplacer les 197 règles `content: url()` par de vraies `src` d'images.
