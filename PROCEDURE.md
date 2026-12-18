# Procédure de validation ÉLEC → DoTS / dots-vue (v2)

Cette procédure décrit l'exécution reproductible de la suite `validation-elec-v2` sur tout poste (Windows PowerShell 5.1, macOS ou Linux), sans `pwsh`, sans chemin machine codé en dur et sans réécriture manuelle des verdicts.

Pour le détail technique de chaque détecteur, consulter [`CONTROLES.md`](CONTROLES.md).

## 1. Vue d'ensemble des validations (V1 à V14 + Forensics)

| Étape | Objet | Script / Commande | Services requis |
|---|---|---|---|
| **V1** | Fichiers, XML, `tei_all`, mapping, XSL, compagnons, CSS | `valider.py` | aucun |
| **V2** | Modifications TEI (ou fidélité rétroconversion) | `modifs.py` / `fidelite.py` | aucun |
| **V3** | Images, IIIF, jonctions `public/`, `200 text/html`, hack `content:url` | `recette.py v3` (`valider_images.py`) | DoTS + `dots-vue` |
| **V4** | Liens internes/externes, ancres, notes, clics | `service/liens.py`, `service/cliquer_liens.py` | DoTS (+ `dots-vue`) |
| **V5** | Affichage multi-`citeType` + cohérence config/DTS + mobile | `recette.py rapide`, `service/controle_affichage.py` | DoTS + `dots-vue` |
| **V6** | Couverture texte TEI vs XML (`citeStructure`) **et HTML rendu (`XSL`)** (5-grammes + sac de mots) | `recette.py v6` (`service/couverture_texte.py`) | DoTS |
| **V7** | Moisson de l'ancien site et parité texte/interactions | `fidelite.py`, `service/interactions_ancien_site.py` | étalon local |
| **V8** | Synthèse 104+ problèmes, contrôle XML, tests XQUnit BaseX | `valider_service.py`, `tests_unitaires.py` | DoTS + `dots-vue` + BaseX |
| **V9** | Portail (`/`), filtres ↔ DTS, `/search`, `/about` (redirections incluses), TEI, `.tf-cadre`/`.tf-csv` | `recette.py portail` (`service/controle_portail.py`) | DoTS + `dots-vue` |
| **V10** | Accessibilité WCAG 2.1 A/AA (`axe-core` hors ligne) | `recette.py a11y` (`service/controle_accessibilite.py`) | `dots-vue` |
| **V11** | Smoke test multi-navigateurs (Chromium, Firefox, WebKit) | `recette.py navigateurs` (`service/controle_navigateurs.py`) | `dots-vue` |
| **V12** | Synchronisation locale Git ↔ BaseX ↔ XSL DoTS ↔ jonctions `public/` | `recette.py synchro` (`service/controle_synchro.py`) | aucun |
| **V13** | Audit statique `.conf.json` (crédits `schema:contributor`), CSS (`content:url`), TEI (licences CC, BCP 47, `gitpages`) | `recette.py configs-tei` (`service/controle_configs_tei.py`) | aucun |
| **V14** | API DoTS (`/cover` 404/`2026`, `/navigation` doublons/poids, doublons HTML, `href=""`, Notice `--live`) | `recette.py couvertures` (`service/controle_couvertures_api.py`) | DoTS (+ `dots-vue` si `--live`) |
| **F** | Forensics orthogonal (balises avalées XSL, domaines figés, double `#article`, print, visuel) | `recette.py forensics` (`service/forensics_donnees.py`) | DoTS + `dots-vue` |

## 2. Préparation (une seule fois par poste)

1. Installer les dépendances Python et les navigateurs Playwright :
   ```powershell
   python -m pip install -r requirements.txt
   python -m playwright install chromium firefox webkit
   ```
2. Vérifier l'installation hors ligne sur la fixture embarquée :
   ```powershell
   python recette.py auto-test
   ```
3. Cloner les dépôts corpus + `dots-vue-elec-settings` + `hteiml` et générer `.env` automatiquement :
   ```powershell
   # Si DoTS / dots-vue sont déjà installés ailleurs :
   python recette.py installer --coll actifs
   # Sur un poste vierge (installe aussi DoTS + BaseX 12.4 + dots-vue dans ./stack/) :
   python recette.py installer --coll actifs --avec-serveurs
   python recette.py charger --coll christofle,editsdepacification
   ```
   *(Ou copier manuellement `.env.example` en `.env` si les dépôts et serveurs existent déjà sur le poste.)*
4. Vérifier l'environnement complet :
   ```powershell
   python recette.py check-env
   ```
   Attendu : binaires Playwright `OK`, `API DoTS : HTTP 200`, `dots-vue : HTTP 200`, `hors corpus.json : aucune`.

## 3. Exécution d'une passe

### Contrôles pré-vol sans serveur (recommandé avant de lancer DoTS/Vite)
```powershell
python recette.py synchro --coll actifs --exclure mai68,bede,therouanne,architectes --passe 20261218-v2
python recette.py configs-tei --coll actifs --exclure mai68,bede,therouanne,architectes --passe 20261218-v2
```

### Passe rapide unifiée (après chaque lot de correctifs)
```powershell
python recette.py tout-rapide --coll publies --passe 20261218-v2
```
- Filtres de périmètre acceptés par `--coll` : `publies` (14 corpus en filtres d'accueil), `actifs` (20 corpus publiés + en cours), `tous` (25 corpus servis + intégrés), ou une liste explicite (`christofle,editsdepacification`).
- Exécute V5 multi-`citeType`, V6 XML+HTML, V9 Portail, V10 Accessibilité, V11 Multi-navigateurs, V3 Images échantillonné et la consolidation.

### Exécution modulaire
```powershell
python recette.py rapide --coll tous --passe 20261218-v2
python recette.py v3 --coll actifs --limit 0 --repartir --passe 20261218-v2   # intégral avant MEP
python recette.py v6 --coll actifs --passe 20261218-v2
python recette.py portail --coll actifs --passe 20261218-v2
python recette.py a11y --coll actifs --passe 20261218-v2
python recette.py navigateurs --passe 20261218-v2
python recette.py couvertures --coll actifs --exclure mai68,bede,therouanne,architectes --live --passe 20261218-v2
python recette.py forensics --coll actifs --passe 20261218-v2
python recette.py consolider --passe 20261218-v2
```

## 4. Règles de décision et dérogations

- Tout `✗` sur V1, V3, V4, V5, V6, V8, V9, V10 ou V11 est **bloquant** selon `service/gravite.py`.
- Les dérogations exceptionnelles sont consignées exclusivement dans [`derogations.json`](derogations.json) avec `corpus`, `validations`, `motif`, `responsable`, `date` et `expiration` (`YYYY-MM-DD`).
- `consolider.py` **n'écrase jamais** un constat automatique : le `✗` reste visible dans `RECETTE.md`, accompagné de la dérogation active. Passé la date d'expiration, la dérogation passe automatiquement en `⏰ EXPIRÉE` et le corpus redevient bloqué.
- Les rapports consolidés sont produits dans `rapports/rapide/<passe>/RECETTE.md` et `recette.json` (dossier `rapports/` ignoré par Git).
