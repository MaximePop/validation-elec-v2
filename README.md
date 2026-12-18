# validation-elec-v2 — Suite unifiée et reproductible de validation ÉLEC → DoTS / dots-vue

Suite autonome et reproductible de contrôle qualité pour la migration des éditions **ÉLEC** (École nationale des chartes – PSL) vers **DoTS (BaseX)** et **dots-vue**.

Elle regroupe **45 scripts Python**, les outils hors ligne (`Saxon-HE`, `Jing`, `BaseX.jar`, `tei_all.rng`, schémas RelaxNG de l'École, `axe-core`), un **jeu de démonstration embarqué** (`fixtures/` + `recette.py auto-test`), un **installeur clé en main** (`bootstrap.py` / `recette.py installer` & `charger`), le générateur de mapping (`builder/`), la source de vérité [`corpus.json`](corpus.json), le registre de dérogations [`derogations.json`](derogations.json) et les rapports de référence des passes du 17–18/12/2026.

> **Documentation détaillée**
> - Catalogue complet de tous les contrôles exécutés sur les dépôts et les éditions : **[`CONTROLES.md`](CONTROLES.md)**
> - Procédure pas à pas d'exécution d'une passe : **[`PROCEDURE.md`](PROCEDURE.md)**
> - Catalogue des 104+ défauts couverts par V8 : **[`service/PROBLEMES_A_DETECTER.md`](service/PROBLEMES_A_DETECTER.md)**
> - Rapports de référence : **[`AUDIT_LOCALHOST_20261218.md`](AUDIT_LOCALHOST_20261218.md)**, **[`ROADMAP_TESTS_ET_AUDIT.md`](ROADMAP_TESTS_ET_AUDIT.md)** et [`rapports_reference/20261217-v2/`](rapports_reference/20261217-v2/RECETTE.md)

---

## Vue d'ensemble des contrôles (V1 à V14 + Forensics)

| Famille | Commande / Script | Périmètre vérifié | Services requis |
|---|---|---|---|
| **V1 · Sources** | `python valider.py` | XML bien formé, `tei_all.rng`, schémas École, `mapping`, compilation XSL (`Saxon-HE`), compagnons `document()`, CSS (`tinycss2`) | Aucun |
| **V2 · Diff / Fidélité** | `python modifs.py` / `python fidelite.py` | Modifications TEI depuis l'origine ; fidélité texte des corpus rétroconvertis HTML → TEI | Aucun |
| **V3 · Images & IIIF** | `python recette.py v3` | Images cassées, faux `200 text/html` (images/ZIP/PDF), jonctions `public/`, hack CSS `content: url()`, manifestes IIIF | DoTS + `dots-vue` |
| **V4 · Liens & notes** | `python service/liens.py` / `cliquer_liens.py` | Liens internes/externes, ancres, notes, clics réels dans le navigateur | DoTS (+ `dots-vue`) |
| **V5 · Rendu multi-`citeType`** | `python recette.py rapide` | Affichage par `citeType`, concordance `editByCiteType`/`editByLevel` ↔ DTS, débordements desktop/mobile | DoTS + `dots-vue` |
| **V6 · Couverture texte** | `python recette.py v6` | Texte TEI vs XML (`citeStructure`) et HTML rendu (`XSL`), par 5-grammes **et sac de mots** | DoTS |
| **V7 · Ancien site** | `service/moissonner_elec.py`, `interactions_ancien_site.py` | Archivage étalon de l'ancien site ÉLEC et inventaire d'interactions | Étalon local |
| **V8 · Synthèse 104+ & XQUnit** | `python valider_service.py`, `python tests_unitaires.py` | Grille des 104+ problèmes (`PROBLEMES_A_DETECTER.md`) + 18 tests XQUnit DoTS/BaseX | DoTS + BaseX |
| **V9 · Portail & widgets** | `python recette.py portail` | Accueil `/`, filtres ↔ DTS, `/search`, `/about` (dont détection redirections), export TEI XML, `.tf-cadre` / `.tf-csv` | DoTS + `dots-vue` |
| **V10 · Accessibilité** | `python recette.py a11y` | Audit WCAG 2.1 A/AA hors ligne via `axe-core` (`outils/axe.min.js`) | `dots-vue` |
| **V11 · Multi-navigateurs** | `python recette.py navigateurs` | Smoke test simultané Chromium, Firefox et WebKit | `dots-vue` |
| **V12 · Synchro locale** | `python recette.py synchro` | Git `_ref` ↔ bases BaseX ↔ XSL `dots/transform/` (XSL masquantes, `generate-id()`, `/elec`) ↔ jonctions `public/` | Aucun |
| **V13 · Configs, CSS & TEI** | `python recette.py configs-tei` | Crédits `schema:contributor` vs `onlyDeclared`, dérive `metadataRename`, `content: url()`, CSS cassé, licences CC contradictoires, `xml:lang` BCP 47, `gitpages.huma-num.fr` | Aucun |
| **V14 · Couvertures & API** | `python recette.py couvertures` (`--live`) | `/api/dts/cover` (404, `2026`), `/api/dts/navigation` (doublons `refId`, poids/latence), doublons HTML `div1`/`appa_`, `href=""`, panneau Notice (`--live`) | DoTS (+ `dots-vue` si `--live`) |
| **Forensics** | `python recette.py forensics` | Balises avalées XSL, mots soudés XSL, domaines figés en métadonnées, double `id="article"`, `@media print`, occlusion barre collante, poids DOM | DoTS + `dots-vue` |

---

## Installation reproductible (Windows PowerShell 5.1, Linux ou macOS)

### Prérequis
- **Python 3.10+** (testé avec Python 3.14)
- **Git**
- **Java 17+** (requis pour V1 `Jing`, `Saxon-HE`, `BaseX.jar` et les tests XQUnit)
- **Node.js 18+** (uniquement si vous lancez `dots-vue` via `recette.py vue`)

### Mise en place clé en main après `git clone`

> Les corpus ÉLEC (~1 Go de sources XML/images + ~11 Go de bases BaseX) ne sont pas copiés dans ce dépôt : ils vivent déjà dans leurs dépôts GitHub (`chartes/*`, `dots-suite/*`). La commande `recette.py installer` les récupère et configure automatiquement votre poste.

```powershell
# 1. Cloner ce dépôt et installer les dépendances Python + Playwright
git clone https://github.com/MaximePop/validation-elec-v2.git
Set-Location validation-elec-v2
python -m pip install -r requirements.txt
python -m playwright install chromium firefox webkit

# 2. Vérifier immédiatement la chaîne hors ligne (sans rien télécharger d'autre)
python recette.py auto-test

# 3. Récupérer automatiquement les dépôts corpus + settings + hteiml + générer .env
#    Option A (contrôles statiques V1/V12/V13 ou si DoTS/dots-vue tournent déjà) :
python recette.py installer --coll actifs

#    Option B (poste vierge : installe AUSSI DoTS + BaseX 12.4 + dots-vue dans ./stack/) :
python recette.py installer --coll actifs --avec-serveurs

# 4. Si Option B : charger un ou plusieurs corpus dans BaseX (sans Git Bash ni WSL)
python recette.py charger --coll christofle,editsdepacification

# 5. Vérifier l'environnement complet (outils, Playwright, serveurs, corpus.json ↔ DTS)
python recette.py check-env
```

*(Sous Linux/macOS, remplacer `Set-Location` par `cd`. Ajouter `--dry-run` à `installer` ou `charger` pour prévisualiser les actions sans rien modifier.)*

---

## Utilisation courante

### Contrôles sans serveur (dépôts, configs, synchro)
```powershell
python recette.py synchro --coll actifs --exclure mai68,bede,therouanne,architectes
python recette.py configs-tei --coll actifs --exclure mai68,bede,therouanne,architectes
python valider.py --coll christofle,editsdepacification
```

### Passe complète sur les serveurs locaux (DoTS + `dots-vue`)
```powershell
# Démarrer DoTS et dots-vue (dans deux terminaux distincts, ports lus depuis .env)
python recette.py api
python recette.py vue

# Passe rapide consolidée (V3 + V5 + V6 + V9 + V10 + V11 + consolidation RECETTE.md)
python recette.py tout-rapide --coll publies --passe 20261218-v2

# Contrôles approfondis complémentaires
python recette.py couvertures --coll actifs --exclure mai68,bede,therouanne,architectes --live --passe 20261218-v2
python recette.py forensics --coll actifs --passe 20261218-v2
```

Wrapper Windows PowerShell 5.1 équivalent (sans `pwsh`) :
```powershell
powershell -ExecutionPolicy Bypass -File .\recette.ps1 check-env
powershell -ExecutionPolicy Bypass -File .\recette.ps1 tout-rapide --coll publies --passe 20261218-v2
```

---

## Structure du dépôt et règles de versionnement

- Les sorties générées par vos passes locales (`rapports/`, `depots/`, `etalon-elec/`, `.env`) sont **ignorées par `.gitignore`** afin de garder le dépôt propre.
- Les synthèses de référence validées sont conservées en Markdown uniquement dans `AUDIT_LOCALHOST_20261218.md`, `ROADMAP_TESTS_ET_AUDIT.md` et `rapports_reference/20261217-v2/`.
- Les outils binaires hors ligne (`outils/*.jar`, `outils/*.rng`, `outils/axe.min.js`, ~13 Mo au total) sont inclus pour garantir une exécution reproductible même sans accès réseau ; `valider.py --installer` sait aussi les retélécharger depuis leurs sources officielles.
