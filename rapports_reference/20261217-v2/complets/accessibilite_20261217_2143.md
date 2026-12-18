# V10 · Audit d'accessibilité WCAG 2.1 A/AA (axe-core) — 17/12/2026 21:43

Application `http://localhost:5175` · moteur `axe-core` hors ligne (`outils/axe.min.js`).

## Violations les plus fréquentes (toutes pages confondues)

| Règle axe-core | Impact | Nœuds touchés | Description |
|---|---|---:|---|
| `image-alt` | **critical** | 29 | Images must have alternative text |
| `button-name` | **critical** | 20 | Buttons must have discernible text |
| `label` | **critical** | 3 | Form elements must have labels |
| `color-contrast` | **serious** | 125 | Elements must meet minimum color contrast ratio thresholds |
| `link-name` | **serious** | 59 | Links must have discernible text |
| `html-has-lang` | **serious** | 29 | <html> element must have a lang attribute |
| `link-in-text-block` | **serious** | 4 | Links must be distinguishable without relying on color |

## Résultats par corpus

| Corpus | Verdict | Résumé |
|---|:---:|---|
| **Accueil `/`** | ✗ | lang='', h1=0, crit=2, serious=3 |
| cartulaires | ✗ | crit=3, serious=4, mod=0 — button-name(critical), html-has-lang(serious), image-alt(critical), link-name(serious) |
| christofle | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| chroniqueslatines | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| cid | ✗ | crit=4, serious=5, mod=0 — button-name(critical), color-contrast(serious), html-has-lang(serious), image-alt(critical), label(critical) |
| cjc | ✗ | crit=3, serious=5, mod=0 — button-name(critical), html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious) |
| dubourg | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| ducange | ✗ | crit=2, serious=5, mod=0 — html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious) |
| editsdepacification | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| interpares2 | ✗ | crit=2, serious=5, mod=0 — html-has-lang(serious), image-alt(critical), link-in-text-block(serious), link-name(serious) |
| montferrand | ✗ | crit=2, serious=5, mod=0 — color-contrast(serious), html-has-lang(serious), image-alt(critical), link-name(serious) |
| morchesne | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| obituairestmont | ✗ | crit=2, serious=5, mod=0 — color-contrast(serious), html-has-lang(serious), image-alt(critical), link-name(serious) |
| saintgermaindespres | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
| sanctoral | ✗ | crit=2, serious=4, mod=0 — html-has-lang(serious), image-alt(critical), link-name(serious) |
