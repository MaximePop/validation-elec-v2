# V5 · Affichage multi-citeType & cohérence config · passe 20261217-v2

API `http://localhost:8081/api/dts` · App `http://localhost:5175` · 25 corpus testés.

| Corpus | Statut | Verdict | Constat |
|---|---|:---:|---|
| cartulaires | publie | ⚠️ | 1 unités (partie) — editByLevel invalide (None) : casse les liens de recherche |
| christofle | publie | ✅ | 3 unités (Section, indexLieuxPersonnes, indexTypesActes) |
| chroniqueslatines | publie | ✅ | 1 unités (section) |
| cid | publie | ⚠️ | 1 unités (article) — editByLevel invalide (0) : casse les liens de recherche |
| cjc | publie | ⚠️ | 1 unités (part) — editByLevel invalide (0) : casse les liens de recherche |
| dubourg | publie | ⚠️ | 1 unités (lettre) — editByLevel invalide (None) : casse les liens de recherche |
| ducange | publie | ✗ | 3 unités (partie) — désalignement editByCiteType=['vedette', 'entry'] vs DTS=['index', 'partie'] ; 12 image(s) cassée(s) ; 4 asset(s) 200 text/html |
| editsdepacification | publie | ⚠️ | 3 unités (edit, index, part) — overflow mobile 229px ; editByLevel invalide ('') : casse les liens de recherche |
| interpares2 | publie | ✅ | 1 unités (page) |
| montferrand | publie | ✅ | 2 unités (index, partie) |
| morchesne | publie | ✅ | 1 unités (partie) |
| obituairestmont | publie | ✗ | 2 unités (mensis, partie) — 2 asset(s) 200 text/html ; overflow mobile 22px ; 2 img hack CSS content:url |
| saintgermaindespres | publie | ✗ | 3 unités (page) — désalignement editByCiteType=['piece', 'section'] vs DTS=['groupe', 'page'] |
| sanctoral | publie | ✅ | 1 unités (section) |
| actesroyauxdupoitou | en-cours | ✅ | 2 unités (acte, introduction) |
| bellelay | en-cours | ✅ | 1 unités (page) |
| delescluze | en-cours | ✅ | 2 unités (groupe, page) |
| monumentshistoriques | en-cours | ✅ | 2 unités (carte, lettre) |
| testaments | en-cours | ⚠️ | 1 unités (rubrique) — editByLevel invalide (None) : casse les liens de recherche |
| testaments-poilus | en-cours | ✅ | 1 unités (partie) |
| arbrissel | hors-perimetre | ✗ | 1 unités (contribution) — fichier <id>.conf.json absent (repli default.conf.json) |
| architectes | hors-perimetre | ✗ | 3 unités (index, lettre, partie) — 1/3 page(s) blanche(s) (lettre-J) ; fichier <id>.conf.json absent (repli default.conf.json) |
| bede | hors-perimetre | ✗ | 1 unités (page) — fichier <id>.conf.json absent (repli default.conf.json) |
| mai68 | hors-perimetre | ✗ | 2 unités (page, rubrique) — fichier <id>.conf.json absent (repli default.conf.json) ; overflow mobile 61px |
| therouanne | hors-perimetre | ✗ | 2 unités (page, partie) — 1/2 page(s) blanche(s) (sondage-i) ; fichier <id>.conf.json absent (repli default.conf.json) |
