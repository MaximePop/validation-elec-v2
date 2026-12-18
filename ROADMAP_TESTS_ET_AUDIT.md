# Audit ÉLEC → DoTS / dots-vue & Catalogue exhaustif des tests à mener

Date : **17 décembre 2026** · Instance auditée en direct : `http://localhost:5175/` (`dots-vue`) + `http://localhost:8081/api/dts` (DoTS / BaseX 12.4, 25 collections servies).

---

## 1. Synthèse de l'état actuel (au 17/12/2026)

- **Note globale : 61 / 100** sur les 25 collections servies (**68 / 100** sur les 14 corpus filtrés en page d'accueil).
- **Preuves de la passe automatisée `20261217-v2`** :
  - Consolidation : `rapports/rapide/20261217-v2/RECETTE.md`
  - V3 Images & portabilité : `rapports/rapide/20261217-v2/complets/images_20261217_2146.md`
  - V5 Affichage multi-`citeType` : `rapports/rapide/20261217-v2/BILAN.md`
  - V6 Couverture XML + HTML rendu : `rapports/rapide/20261217-v2/complets/v6/couverture_texte_20261217-2200.md`
  - V9 Portail & parcours : `rapports/rapide/20261217-v2/complets/portail_20261217_2142.md`
  - V10 Accessibilité WCAG (`axe-core`) : `rapports/rapide/20261217-v2/complets/accessibilite_20261217_2143.md`
  - V11 Multi-navigateurs : `rapports/rapide/20261217-v2/complets/navigateurs_20261217_2145.md`
  - Forensics orthogonal : `rapports/rapide/20261217-v2/complets/forensics_20261217_2147.md`

### Principaux bugs majeurs confirmés en direct
1. **Recherche HS** : `/search?q=...` capturé par la route `/:collId?` → HTTP 400 (`id=search`), serveur 5003 inactif, `editByLevel` absent/`0`/`""` sur 6 corpus (`cartulaires`, `cid`, `cjc`, `dubourg`, `editsdepacification`, `testaments`).
2. **Liens inter-édits cassés dans `editsdepacification`** : la XSL émet encore `../../edits/document/editsdepacification?refId=...` (collection et ressource inversées/périmées).
3. **Perte massive XSL sur `cartulaires` (`INDEX-LIEUX?refId=r242899`)** : 3,47 Mo XML → 647 octets HTML (153 `<note>` géographiques disparues).
4. **Images & IIIF** : 12/12 images cassées sur le diaporama `ducange` (`200 text/html`), 89 images locales TEI absentes de `public/` sur `cid`, 9 jonctions NTFS locales dans `public/`, hack CSS `content: url()` générant des `200 text/html` (`interpares2`, `obituairestmont`), IIIF Gallica bloqué CORS (`cartulaires`, `cjc`), IRHT timeout (`obituairestmont`), e-codices reset (`bellelay`).
5. **Désalignements `editByCiteType` / pages blanches** : `saintgermaindespres` (`piece`/`section` vs `groupe`/`page`), `ducange` (`vedette`/`entry` vs `index`/`partie`), `cjc` (`liber`/`notice`), 5 corpus sans `.conf.json` (`arbrissel`, `architectes`, `bede`, `mai68`, `therouanne`) dont pages blanches sur `architectes` et `therouanne`.
6. **Safari / WebKit 26.5 : 100 % page blanche en HTTP local** : `<meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests">` dans `dots-vue/index.html:10` force `https://localhost:5175/src/main.js`.
7. **Pertes texte en XSL (V6 HTML)** : `chroniqueslatines` (183 mots), `cid` (`cid1983` 277 m., `cid1993` 131 m., `cid1998` 153 m.), `cjc` (`justinien_authenticum_notice` 63 m.), `cartulaires` (`CGPA-RE` 54 m., `SGPA-AB` 45 m.), + pertes `citeStructure` connues (`cid2012` 12 636 car., `saint-denis-site` 9 296 car., `testaments-poilus` 1 260 car.).
8. **Qualité texte / HTML / mobile / impression** : mots soudés XSL (`interpares2?refId=glossaire` : `authentiquendt`, `bénéficiairendt`, `sincériténdt`), IDs dupliqués massifs (`chroniqueslatines_refs` 212× `augustin`, `cjc`, `editsdepacification`), `rNNN` instables dans 6 corpus, mojibake (`mai68`), overflow mobile (+229 px sur `editsdepacification`, +61 px `mai68`, +22 px `obituairestmont`), interface imprimée sur 24/25 corpus (jusqu'à 5 000 car.), titres dupliqués consécutivement sur 18/25 corpus.
9. **Accessibilité WCAG 2.1 A/AA en échec sur 14/14 corpus publiés** : `<html lang="">` vide partout, 0 `<h1>` en accueil, cartes sans `<a href>`, 125 nœuds `color-contrast`, 59 `link-name`, 29 `image-alt`, 20 `button-name`, 3 `label` (`cid`).
10. **Métadonnées & Git** : dates `dct:issued = 2026` encore servies sur 6 collections, `dct:license`/`identifier`/`bibliographicCitation` absents au niveau collection, 11/25 corpus hors filtres d'accueil, conflits `migration` ↔ `master` sur 6 dépôts et base `ducange` désynchronisée.

---

## 2. Ce qui est déjà couvert dans `validation-elec-v2`

- **Reproductibilité** : `.env`, `corpus.json` 25 corpus, `derogations.json` externe à expiration, `recette.py` + `recette.ps1` (PS 5.1, sans `pwsh`).
- **V1 à V8** : fichiers, XML, `tei_all`, mapping, XSL, compagnons, CSS, modifs TEI, V3 images/jonctions/`200 text/html`/`content:url`, V4 liens/clics, V5 multi-`citeType` + cohérence config + mobile, V6 XML + HTML rendu en n-grammes, V7 moisson/parité, V8 104+ problèmes + XQUnit.
- **V9, V10, V11 & Forensics** : portail/filtres/`/search`/`/about`/TEI/`.tf-cadre`, `axe-core` WCAG hors ligne, multi-navigateurs Chromium/Firefox/WebKit, diff XML→HTML par balise TEI, mots soudés, anciens IDs, titres dupliqués, géométrie DOM, occlusion barre collante, impression `media="print"`, poids DOM.

---

## 3. Catalogue complet des autres tests & contrôles à ajouter

### A. Déploiement, build de production & parité Windows ↔ Linux

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P0** | **Sensibilité à la casse & Unicode (Windows local ↔ Linux prod)** | Vérifier la correspondance **exacte à l'octet** (majuscules/minuscules + normalisation **NFC vs NFD**) de chaque chemin d'image, `url()` CSS, `xsl:import`, `document()` XSL et `.conf.json`. Un décalage passe sur Windows et fait 404 immédiat en prod Linux. |
| **P0** | **Test sur `vite build` + `vite preview` (sans jonctions)** | Rejouer V3/V5/V9 sur un vrai build bundlé avec `base=/elec/` et un dossier `public/` propre sans jonctions NTFS : piège les assets perdus au build, les imports dynamiques cassés et la minification CSS (`@scope`, `customFonts`). |
| **P0** | **Diff local ↔ staging ↔ prod** | Comparer automatiquement un échantillon d'URLs entre `localhost`, `dev.chartes.psl.eu` et `elec.chartes.psl.eu` (versions ingérées, dates `2026`, assets `200 text/html`, en-têtes HTTP). |
| **P1** | **Exécution en conteneur Linux (Docker)** | Faire tourner la suite sur une image Linux vierge : preuve absolue de reproductibilité, détection native de casse, disparition de l'artefact Windows `checkNumberColls`. |

### B. Parcours utilisateur SPA, interactions riches & Mirador

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P0** | **Parcours SPA bout-en-bout & étanchéité inter-corpus** | Naviguer par clics réels (Accueil → filtre → carte → document → sommaire → Suivant/Précédent → Retour navigateur → 2ᵉ corpus) : détecte les fuites CSS du corpus A sur le corpus B, `document.title` ou `--fill-color` non mis à jour, et `F5` sur ancre profonde (`?refId=...#note12`). |
| **P0** | **Recherche plein texte réelle (`dots-cli-es` + ES 5003/9200)** | Tester par corpus : mot rare, ligatures/diacritiques (`œ`, `æ`, `é`), chevrons philologiques `<...>` (problème #56 `html_strip`), ouverture effective de chaque résultat cliqué (`editByLevel`), et isolation du filtre par corpus. |
| **P1** | **Visionneuse Mirador / IIIF interactive** | Ouvrir la visionneuse, changer de folio (`next canvas`), vérifier le chargement réel d'une tuile image (`/full/.../default.jpg`) et la synchro texte ↔ folio (`bellelay`, `christofle`, `delescluze`, `testaments-poilus`, `cartulaires`). |
| **P1** | **Widgets éditoriaux & export CSV** | Tester la bascule diplomatique/normalisée (`orig`/`reg`, `del`/`add` sur `delescluze`), les cartes cliquables (`mh-cartes`), les infobulles de notes (survol + clic + `Échap`), et l'export CSV `.tf-cadre` (encodage UTF-8 BOM, colonnes, zéro `undefined`). |
| **P1** | **Gestion d'erreurs & états de chargement** | Tester `/corpus-inexistant`, `?refId=inexistant`, et réseau bridé 3G : vérifier l'affichage d'un vrai message d'erreur (pas de page blanche ni boucle) et d'un indicateur de chargement (le bloc `Chargement…` est actuellement commenté dans `App.vue:3-16`). |
| **P2** | **Fuites mémoire sur session longue** | Ouvrir 30 unités d'affilée dans un même onglet (avec `MutationObserver` dans `utils.js` et `elec.customJs.js` + Mirador) et mesurer la dérive RAM JS et les nœuds DOM détachés. |
| **P2** | **Caractères spéciaux dans les URLs / `refId`** | Tester espaces (`pbf. 23d` dans `cjc`), accents, `+`, `%2528` (`bellelay`) et le copier-coller d'URL depuis la barre d'adresse. |

### C. Fidélité éditoriale TEI → HTML & contrôles métier philologiques

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P0** | **Sémantique visuelle du balisage critique** | Vérifier que `<del>` s'affiche barré (`line-through`), `<hi rend="sup">` en exposant, `<hi rend="italic">` en italique, `<lg>/<l>` garde ses retours à la ligne, `<supplied>` ses crochets, et que les `<table>` (`colspan`/`rowspan`) ne décalent pas leurs colonnes. |
| **P0** | **Stabilité des ancres (`generate-id()`) & idempotence BaseX** | Vérifier qu'aucune XSL n'émet d'ancres éphémères (`#d1e...`) issues de `generate-id()`, et qu'une double ingestion BaseX produit exactement les mêmes `refId` (pérennité des permaliens). |
| **P1** | **Ruptures de séquences & ponctuation aux frontières XSL** | Détecter trous/doublons de numéros d'actes, folios et notes (`1, 2, 4`), ainsi que la ponctuation cassée aux bords de balises (`.,`, `..`, espace avant virgule, espace insécable manquante avant `: ; ? !`, guillemets/apostrophes incohérents). |
| **P1** | **Cohérence dates & calendrier julien/grégorien** | Automatiser sur tous les TEI : `notBefore <= notAfter`, concordance `@when` ↔ date écrite, et concordance jour de semaine ↔ date (en calendrier julien avant 1582). |
| **P1** | **Réciprocité des index & détection de doublons** | Vérifier que chaque renvoi d'index vers un acte y retrouve bien l'entité mentionnée ; détecter les notices/actes quasi-dupliqués (SimHash/MinHash), les actes anormalement vides et les caractères invisibles (`\u200b`, `\u00ad`, CRLF dans attributs). |
| **P2** | **Tests de « torture TEI » pour les XSL** | Vérifier les imbrications rares (`<note>` dans `<note>`, `<app>` dans `<note>`, `<choice>` dans `<hi>`, `<table>` dans `<note>`) sans plantage Saxon ni perte silencieuse. |

### D. Ergonomie chercheur, accessibilité avancée & typographie

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P1** | **Qualité du Copier-Coller (`user-select`)** | Sélectionner/copier un paragraphe rendu et vérifier que le texte collé n'est pas pollué par les numéros de ligne/folio, les boutons `§` ou les infobulles (poser `user-select: none` sur les repères). |
| **P1** | **Zoom 200 % / 400 % (WCAG Reflow) & clavier intégral** | Tester le reflow sans chevauchement à zoom 200 % et 400 %, parcourir toute une page au clavier (`Tab` / `Shift+Tab` / `Entrée` / `Échap`) pour détecter les *keyboard traps* (Mirador, tiroirs) et l'absence de `:focus-visible`. |
| **P1** | **Glyphes médiévaux / polices spéciales** | Vérifier l'absence de tofu (`□`) / `` sur les caractères MUFI, abréviations médiévales, grec polytonique et diacritiques combinants (`ducange`, `cjc`, `cartulaires`, `sanctoral`). |
| **P2** | **Contraste élevé Windows (`forced-colors`)** | Vérifier que les icônes SVG, bordures et états actifs restent lisibles en mode contraste élevé. |
| **P2** | **Régression visuelle (captures de référence)** | Diff perceptuel sur ~10 pages types (accueil, acte, édit, glossaire, index, tableau `.tf-cadre`, folio+IIIF) avant/après toute évolution de `hteiml` ou `dots-vue`. |

### E. FAIR, citations scientifiques, juridique & RGPD

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P0** | **Conformité RGPD & mentions légales** | Remplacer Google Fonts externe (`fonts.googleapis.com` dans `dots-vue/index.html:13`) par des polices auto-hébergées ; vérifier le contenu de `/termsofservice` et l'absence de traceurs tiers. |
| **P0** | **Alignement strict des licences & auto-portance du TEI exporté** | Vérifier que la licence est identique dans `teiHeader`, `collection.tsv`, JSON-LD DTS, pied de page et Nakala (sans lien 403/HTTP) ; vérifier que le TEI téléchargé est complet et sans chemins `../../images/` cassés. |
| **P1** | **Permaliens, Zotero & redirections de l'ancien site ÉLEC** | Tester que « Citer / Permalien » rouvre bien le bon fragment (sans `localhost` ni ancien ID), vérifier `<title>` unique + balises `citation_*` (Zotero), et tester les redirections 301 depuis les anciennes URLs `elec.enc.sorbonne.fr` archivées dans `etalon-elec/`. |
| **P1** | **Indexation moteurs scientifiques (Google Scholar / Isidore)** | Vérifier ce que reçoit un robot sur cette SPA CSR (pré-rendu / meta dynamiques / `sitemap.xml` / `robots.txt` / JSON-LD `ScholarlyArticle`). |
| **P1** | **Contrat DTS 1.0, SHACL & résolution des autorités / Nakala** | Valider `/api/dts/*` contre le schéma DTS 1.0 (dont `start`/`end`, `Content-Type: application/ld+json`, CORS), valider les métadonnées contre SHACL, vérifier que les DOI Nakala pointent en prod (`nakala.fr`, jamais `test.nakala.fr`) et que les URI Wikidata/IdRef/BnF/Biblissima+ répondent 200. |
| **P2** | **Audit de dérive des 25 `.conf.json`** | Comparer transversalement `dots-vue-elec-settings` : cohérence `metadataDisplayOrder`, `metadataRename`, `excludeMetadata`, libellés d'interface, et contraste WCAG de `--fill-color` par corpus. |

### F. Performance, sécurité, charge & exploitation continue

| Priorité | Contrôle | Ce qu'il attrape concrètement |
|---|---|---|
| **P1** | **Performance mobile bridée (CPU ×4) & taille du bundle** | Mesurer FCP, Long Tasks (> 50 ms) et RAM sur les pages géantes (`architectes` 728 000 car., `interpares2` 520 Ko, `obituaires` 147 000 car.) ; vérifier que Mirador est bien chargé en lazy (pas sur les pages texte seul). |
| **P1** | **Test de charge / concurrence BaseX & cache (#62)** | Simuler 10–20 requêtes parallèles sur DoTS (détecter HTTP 500 / locks / RAM JVM) et vérifier l'invalidation du cache après réingestion ou modification XSL. |
| **P1** | **Sécurité, en-têtes HTTP & compression prod** | Vérifier Brotli/Gzip (indispensable sur fragments > 500 Ko), `Cache-Control`/`ETag`, CSP en en-tête HTTP (sans casser Safari), absence de XSS dans `v-html` et `yarn audit`. |
| **P1** | **CI GitHub Actions (pré-fusion)** | Lancer automatiquement `valider.py` + `controle_xml.py` + cohérence `editByCiteType`/`editByLevel` + casse chemins sur chaque PR des dépôts `chartes/*` et `dots-vue-elec-settings`. |
| **P2** | **Monitoring synthétique post-MEP + suivi link rot** | Sonde quotidienne/hebdo sur la prod (1 page + 1 manifeste IIIF + 1 recherche par corpus) + suivi historique des liens externes (distinguer panne temporaire et URL morte). |

---

## 4. Ordre d'exécution recommandé

1. **Avant mise en production (P0)** : corriger les bugs critiques actuels (`editsdepacification` liens, `INDEX-LIEUX`, `ducange` images/base, `index.html` CSP/lang/Google Fonts, `cid` images, `/search` & `editByLevel`), puis ajouter **casse Windows↔Linux**, **test `vite build` sans jonctions**, **parcours SPA**, **recherche ES**, **sémantique TEI→HTML** et **cohérence licences**.
2. **Court terme (P1)** : **dates/calendrier julien**, **copier-coller**, **Mirador interactif**, **permaliens/Zotero/redirections**, **stress test BaseX**, **CI GitHub Actions**.
3. **Continu post-MEP (P2)** : **monitoring nocturne prod**, **régression visuelle**, **link rot**, **fuites mémoire longue session**.
