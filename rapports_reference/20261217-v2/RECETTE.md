# Recette consolidée ÉLEC → DoTS (v2) · passe `20261217-v2`

Verdicts 100 % automatisés (aucune réécriture manuelle). Les dérogations externes viennent de `derogations.json` et n'effacent jamais un `✗`.

## État global du portail (V9)
- Accueil `/` : ⚠️ body=5132 car., h1=0, cartes `<a href>`=0 (div/card=43), img cassées=0, netErr=0
- Recherche `/search` : ✗ route /search=capturée en HTTP 400 (id=search!) · serveur 5003=INDISPONIBLE
- Filtres accueil vs DTS : ⚠️ 14/25 collections dans les filtres d'accueil (11 absentes : actesroyauxdupoitou, arbrissel, architectes, bede, bellelay, delescluze, mai68, monumentshistoriques…)

| Corpus | Statut | V3 Img | V5 Aff | V6 HTML | V9 Port | V10 A11y | V11 Nav | Décision automatique |
|---|---|:---:|:---:|:---:|:---:|:---:|:---:|---|
| Cartulaires numérisés d'Île-de-France (`cartulaires`) | publie | ✗ | ⚠️ | ⚠️ | ✅ | ✗ | ✗ | Bloqué (V3, V10, V11) |
| Christofle (`christofle`) | publie | ✅ | ✅ | ⚠️ | ✅ | ✗ | ✗ | Bloqué (V10, V11) |
| Chroniques latines (`chroniqueslatines`) | publie | ✅ | ✅ | ⚠️ | ✅ | ✗ | — | Bloqué (V10) |
| CID (`cid`) | publie | ✗ | ⚠️ | ✗ | ✅ | ✗ | — | Bloqué (V3, V10) |
| CJC (`cjc`) | publie | ✅ | ⚠️ | ✗ | ✅ | ✗ | — | Bloqué (V6, V10) |
| Dubourg (`dubourg`) | publie | ✅ | ⚠️ | ⚠️ | ✅ | ✗ | — | Bloqué (V10) |
| Du Cange (`ducange`) | publie | ✅ | ✗ | ⚠️ | ✅ | ✗ | — | Bloqué (V5, V10) |
| Édits de pacification (`editsdepacification`) | publie | ✅ | ⚠️ | ✗ | ✅ | ✗ | ✗ | Bloqué (V6, V10, V11) |
| InterPARES 2 (`interpares2`) | publie | ✗ | ✅ | ✅ | ✅ | ✗ | ✗ | Bloqué (V3, V10, V11) |
| Montferrand (`montferrand`) | publie | ✗ | ✅ | ✗ | ✅ | ✗ | — | Bloqué (V3, V6, V10) |
| Formulaires (Morchesne) (`morchesne`) | publie | ✅ | ✅ | ⚠️ | ✅ | ✗ | — | Bloqué (V10) |
| Obituaires (Saint-Mont) (`obituairestmont`) | publie | ✗ | ✗ | ⚠️ | ✅ | ✗ | ✗ | Bloqué (V3, V5, V10, V11) |
| Saint-Germain-des-Prés (`saintgermaindespres`) | publie | ✅ | ✗ | ⚠️ | ✅ | ✗ | — | Bloqué (V5, V10) |
| Sanctoral (`sanctoral`) | publie | ✅ | ✅ | ⚠️ | ✅ | ✗ | — | Bloqué (V10) |
| Actes royaux du Poitou (`actesroyauxdupoitou`) | en-cours | ✅ | ✅ | — | ⚠️ | — | — | À relire |
| Bellelay (`bellelay`) | en-cours | ✗ | ✅ | — | ⚠️ | — | ✗ | Bloqué (V3, V11) |
| Delescluze (`delescluze`) | en-cours | ⚠️ | ✅ | — | ⚠️ | — | — | À relire |
| Monuments historiques (`monumentshistoriques`) | en-cours | ✅ | ✅ | — | ⚠️ | — | ✗ | Bloqué (V11) |
| Testaments de Charles VI (`testaments`) | en-cours | ✅ | ⚠️ | — | ⚠️ | — | — | À relire |
| Testaments de poilus (`testaments-poilus`) | en-cours | ✅ | ✅ | — | ⚠️ | — | — | À relire |
| Saint-Denis (dans Cartulaires) (`saint-denis`) | integre | — | — | — | — | — | — | Intégré (voir Cartulaires) |
| Arbrissel (`arbrissel`) | hors-perimetre | — | ✗ | — | — | — | — | Hors périmètre |
| Architectes diocésains (`architectes`) | hors-perimetre | — | ✗ | — | — | — | — | Hors périmètre |
| BÈDE (`bede`) | hors-perimetre | — | ✗ | — | — | — | — | Hors périmètre |
| Mai 68 (`mai68`) | hors-perimetre | — | ✗ | — | — | — | — | Hors périmètre |
| Thérouanne (`therouanne`) | hors-perimetre | — | ✗ | — | — | — | — | Hors périmètre |

## Détails par corpus

### Cartulaires numérisés d'Île-de-France (`cartulaires` — publie)

- **V3** ✗ : absPublic=2, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 1 unités (partie) — editByLevel invalide (None) : casse les liens de recherche
- **V6** ⚠️ : 4 res., 11 lacunes HTML (110 mots, dont ~110 XSL)
- **V9** ✅ : filtres ✅, /about (4990 car.), TEI XML ✅
- **V10** ✗ : crit=3, serious=4, mod=0 — button-name(critical), html-has-lang(serious), image-alt(critical), link-name(serious)
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !
- *Dérogation active* (V1, V4, V7, exp. 2027-01-31, Maxime Popineau) : Écarts tei_all/mapping hérités et 10 notes sans appel à arbitrer avec l'éditeur

### Christofle (`christofle` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 3 unités (Section, indexLieuxPersonnes, indexTypesActes)
- **V6** ⚠️ : 1 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (1392 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### Chroniques latines (`chroniqueslatines` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 1 unités (section)
- **V6** ⚠️ : 1 res., 12 lacunes HTML (183 mots, dont ~183 XSL)
- **V9** ✅ : filtres ✅, /about (1032 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)

### CID (`cid` — publie)

- **V3** ✗ : absPublic=89, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 1 unités (article) — editByLevel invalide (0) : casse les liens de recherche
- **V6** ✗ : 4 res., 55 lacunes HTML (728 mots, dont ~561 XSL)
- **V9** ✅ : filtres ✅, /about (0 car.), TEI XML ✅
- **V10** ✗ : crit=4, serious=5, mod=0 — button-name(critical), color-contrast(serious), html-has-lang(serious), image-alt(critical), label(critical)
- *Dérogation active* (V1, V6, exp. 2027-01-31, Maxime Popineau) : Écarts tei_all/mapping hérités et front cid2012 en attente de validation éditoriale

### CJC (`cjc` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 1 unités (part) — editByLevel invalide (0) : casse les liens de recherche
- **V6** ✗ : 4 res., 6 lacunes HTML (63 mots, dont ~63 XSL)
- **V9** ✅ : filtres ✅, /about (1943 car.), TEI XML ✅
- **V10** ✗ : crit=3, serious=5, mod=0 — button-name(critical), html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious)

### Dubourg (`dubourg` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 1 unités (lettre) — editByLevel invalide (None) : casse les liens de recherche
- **V6** ⚠️ : 1 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (4227 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)

### Du Cange (`ducange` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✗ : 3 unités (partie) — désalignement editByCiteType=['vedette', 'entry'] vs DTS=['index', 'partie'] ; 12 image(s) cassée(s) ; 4 asset(s) 200 text/html
- **V6** ⚠️ : 4 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (839 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=5, mod=0 — html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious)

### Édits de pacification (`editsdepacification` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 3 unités (edit, index, part) — overflow mobile 229px ; editByLevel invalide ('') : casse les liens de recherche
- **V6** ✗ : 1 res., 1 lacunes HTML (9 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (1196 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### InterPARES 2 (`interpares2` — publie)

- **V3** ✗ : absPublic=5, jonctions=0, cassées=0, fake200=3, cssHack=3, manKO=0
- **V5** ✅ : 1 unités (page)
- **V6** ✅ : 1 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (1090 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=5, mod=0 — html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious)
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### Montferrand (`montferrand` — publie)

- **V3** ✗ : absPublic=1, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 2 unités (index, partie)
- **V6** ✗ : 1 res., 30 lacunes HTML (15765 mots, dont ~15558 XSL)
- **V9** ✅ : filtres ✅, /about (1617 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=5, mod=0 — color-contrast(serious), html-has-lang(serious), image-alt(critical), link-name(serious)

### Formulaires (Morchesne) (`morchesne` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 1 unités (partie)
- **V6** ⚠️ : 1 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (2179 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)

### Obituaires (Saint-Mont) (`obituairestmont` — publie)

- **V3** ✗ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=1
- **V5** ✗ : 2 unités (mensis, partie) — 2 asset(s) 200 text/html ; overflow mobile 22px ; 2 img hack CSS content:url
- **V6** ⚠️ : 1 res., 4 lacunes HTML (34 mots, dont ~34 XSL)
- **V9** ✅ : filtres ✅, /about (949 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=5, mod=0 — color-contrast(serious), html-has-lang(serious), image-alt(critical), link-name(serious)
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### Saint-Germain-des-Prés (`saintgermaindespres` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✗ : 3 unités (page) — désalignement editByCiteType=['piece', 'section'] vs DTS=['groupe', 'page']
- **V6** ⚠️ : 1 res., 0 lacunes HTML (0 mots, dont ~0 XSL)
- **V9** ✅ : filtres ✅, /about (820 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)

### Sanctoral (`sanctoral` — publie)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 1 unités (section)
- **V6** ⚠️ : 1 res., 2 lacunes HTML (20 mots, dont ~20 XSL)
- **V9** ✅ : filtres ✅, /about (2154 car.), TEI XML ✅
- **V10** ✗ : crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious)

### Actes royaux du Poitou (`actesroyauxdupoitou` — en-cours)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 2 unités (acte, introduction)
- **V9** ⚠️ : hors filtres d'accueil

### Bellelay (`bellelay` — en-cours)

- **V3** ✗ : absPublic=2, jonctions=2, cassées=0, fake200=0, cssHack=0, manKO=1
- **V5** ✅ : 1 unités (page)
- **V9** ⚠️ : hors filtres d'accueil
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### Delescluze (`delescluze` — en-cours)

- **V3** ⚠️ : absPublic=0, jonctions=2, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 2 unités (groupe, page)
- **V9** ⚠️ : hors filtres d'accueil

### Monuments historiques (`monumentshistoriques` — en-cours)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 2 unités (carte, lettre)
- **V9** ⚠️ : hors filtres d'accueil
- **V11** ✗ : webkit: @scope CSS custom NON appliqué !

### Testaments de Charles VI (`testaments` — en-cours)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ⚠️ : 1 unités (rubrique) — editByLevel invalide (None) : casse les liens de recherche
- **V9** ⚠️ : hors filtres d'accueil

### Testaments de poilus (`testaments-poilus` — en-cours)

- **V3** ✅ : absPublic=0, jonctions=0, cassées=0, fake200=0, cssHack=0, manKO=0
- **V5** ✅ : 1 unités (partie)
- **V9** ⚠️ : hors filtres d'accueil
- *Dérogation active* (V1, V6, exp. 2027-01-31, Maxime Popineau) : Paragraphe sur l'index des lieux de décès et mapping à trancher

### Saint-Denis (dans Cartulaires) (`saint-denis` — integre)

- *Dérogation active* (V6, exp. 2027-01-31, Maxime Popineau) : Anciens crédits/contacts non repris sur le site moderne

### Arbrissel (`arbrissel` — hors-perimetre)

- **V5** ✗ : 1 unités (contribution) — fichier <id>.conf.json absent (repli default.conf.json)

### Architectes diocésains (`architectes` — hors-perimetre)

- **V5** ✗ : 3 unités (index, lettre, partie) — 1/3 page(s) blanche(s) (lettre-J) ; fichier <id>.conf.json absent (repli default.conf.json)

### BÈDE (`bede` — hors-perimetre)

- **V5** ✗ : 1 unités (page) — fichier <id>.conf.json absent (repli default.conf.json)

### Mai 68 (`mai68` — hors-perimetre)

- **V5** ✗ : 2 unités (page, rubrique) — fichier <id>.conf.json absent (repli default.conf.json) ; overflow mobile 61px

### Thérouanne (`therouanne` — hors-perimetre)

- **V5** ✗ : 2 unités (page, partie) — 1/2 page(s) blanche(s) (sondage-i) ; fichier <id>.conf.json absent (repli default.conf.json)

