"""Les détecteurs qui s'appliquent au HTML servi par l'API, unité par unité.

Portage des détecteurs de `audit-site/detect_light.js` (crawl 2026-07), complétés par ce que la
campagne de septembre a fait apparaître. Chaque fonction rend une liste de constats ; le numéro
renvoie à `PROBLEMES_A_DETECTER.md`.

On travaille sur le HTML SERVI, pas sur le DOM : c'est là que se lisent les défauts d'émission
(un `<span/>` a déjà avalé ses frères une fois la page analysée par le navigateur). Ce qui ne se
voit qu'à l'exécution — erreurs JavaScript, requêtes en échec, mise en page — est dans
`detecteurs_navigateur.py`.
"""
import html as _html
import re
import unicodedata
import urllib.parse

# --- outillage commun ---------------------------------------------------

BALISE = re.compile(r"<[^>]+>")
VIDES = ("br", "hr", "img", "input", "meta", "link", "area", "col", "source", "wbr")


def texte_visible(h):
    """Le texte tel que le lecteur le voit, entités résolues."""
    h = re.sub(r'<b style="color:red">.*?</b>', " ", h, flags=re.S)
    return re.sub(r"\s+", " ", _html.unescape(BALISE.sub(" ", h))).strip()


def noeuds_texte(h):
    """Les nœuds de texte un par un — pour ne pas fabriquer de faux mots collés
    aux frontières de balises."""
    return [_html.unescape(x) for x in re.findall(r">([^<]+)<", h) if x.strip()]


def constat(num, titre, detail, extrait=""):
    return {"num": num, "titre": titre, "detail": detail, "extrait": extrait[:160]}


# --- 16, 17 : le balisage qui fuit --------------------------------------

def balises_rouges(h):
    """16 — le repli de common.xsl imprime en rouge tout élément sans modèle."""
    tags = re.findall(r'<b style="color:red">&lt;/?([a-zA-Z][\w:.-]*)[^&]*&gt;</b>', h)
    mauvais = sorted({t for t in tags if t != "dts:wrapper"})
    if mauvais:
        return [constat(16, "Balise en rouge",
                        "Élément TEI sans modèle, imprimé tel quel : "
                        + ", ".join("<%s>" % t for t in mauvais))]
    return []


def balisage_en_clair(h):
    """17 — du TEI qui apparaît comme du texte ordinaire, hors des blocs rouges."""
    suspects = set()
    for n in noeuds_texte(h):
        for m in re.findall(r"</?(?:tei:)?([a-zA-Z][\w:.-]{2,20})\s*/?>", n):
            suspects.add(m)
    if suspects:
        return [constat(17, "Balise affichée en clair",
                        "Du balisage apparaît comme du texte : "
                        + ", ".join(sorted(suspects)[:6]))]
    return []


# --- 8, 9, 10, 27, 78 : les liens et les ancres -------------------------

def _ids(h):
    return set(re.findall(r'id="([^"]+)"', h)) | set(re.findall(r'name="([^"]+)"', h))


def notes_et_ancres(h):
    """8, 9, 10 — appels de note, retours, et ancres internes sans destination."""
    out, ids = [], _ids(h)
    appels = {m for m in re.findall(r'<a class="noteref"[^>]*href="#([^"]+)"', h)}
    retours = {m for m in re.findall(r'<a class="noteback"[^>]*href="#([^"]+)"', h)}
    # le navigateur décode la cible : « #fran%C3%A7aises » trouve id="françaises"
    absent = lambda x: x not in ids and urllib.parse.unquote(x) not in ids    # noqa: E731
    orphelins = sorted(x for x in appels if absent(x))
    casses = sorted(x for x in retours if absent(x))
    if orphelins:
        out.append(constat(8, "Appel de note orphelin",
                           "Appel sans note correspondante : "
                           + ", ".join("#" + x for x in orphelins[:8])))
    if casses:
        out.append(constat(9, "Renvoi de note cassé",
                           "Retour de note vers une ancre absente : "
                           + ", ".join("#" + x for x in casses[:8])))
    autres = []
    for a in re.findall(r"<a\b[^>]*>", h):
        m = re.search(r'href="#([^"]+)"', a)
        if not m:
            continue
        cls = (re.search(r'class="([^"]*)"', a) or [None, ""])[1]
        if re.search(r"note(ref|back)|bookmark|app(-ref|back)", cls):
            continue
        if absent(m.group(1)):
            autres.append("#" + m.group(1))
    autres = sorted(set(autres))
    if autres:
        out.append(constat(10, "Lien interne non résolu",
                           "Renvoi vers une ancre absente de la page : "
                           + ", ".join(autres[:8])))
    return out


def identifiants_en_double(h):
    """27 — deux éléments de la page rendue portent le même id : l'ancrage tombe
    toujours sur le premier."""
    vus, doubles = set(), set()
    for i in re.findall(r'id="([^"]+)"', h):
        if i in vus:
            doubles.add(i)
        vus.add(i)
    if doubles:
        return [constat(27, "Identifiant en double",
                        "Plusieurs éléments partagent le même id : "
                        + ", ".join(sorted(doubles)[:6]))]
    return []


def titre_acte_vide(h):
    """78 — le titre de l'acte est vide dans la page rendue."""
    heads = [re.sub(r"[§\s]", "", _html.unescape(BALISE.sub("", x)))
             for x in re.findall(r'<h1[^>]*class="[^"]*head[^"]*"[^>]*>([\s\S]*?)</h1>', h)]
    if heads and all(len(x) == 0 for x in heads) and re.search(
            r'class="text"|class="front"|subtype="article"', h):
        return [constat(78, "Titre d'acte vide", "Le titre (head) de l'acte est vide.")]
    return []


# --- 3, 18, 19, 20, 21, 66 : la matière du texte -------------------------

def contenu_vide(h, seuil=15):
    """3 — l'unité existe, son corps ne rend rien."""
    t = texte_visible(h)
    if len(t) < seuil:
        return [constat(3, "Contenu vide", "Corps vide ou non rendu (%d car.)." % len(t), t)]
    return []


def entites_et_mojibake(h):
    """18, 66 — une entité restée brute, ou un caractère de remplacement."""
    out, ent, moj = [], set(), False
    for n in noeuds_texte(h):
        if "�" in n:
            moj = True
        m = re.search(r"&(amp|lt|gt|quot|#\d+|[a-z]{2,6});", n)
        if m:
            ent.add(m.group(0))
    if ent:
        out.append(constat(18, "Entité non résolue",
                           "Entité visible dans le texte : " + " ".join(sorted(ent)[:6])))
    if moj:
        out.append(constat(66, "Mojibake",
                           "Caractère de remplacement « � » dans le texte servi."))
    return out


def element_auto_fermant(h):
    """19 — un <span/> que l'analyseur HTML lit comme une balise ouvrante."""
    mauvais = {}
    for t in re.findall(r"<([a-zA-Z][\w:-]*)[^>]*/>", h):
        if t.lower() not in VIDES:
            mauvais[t] = mauvais.get(t, 0) + 1
    if mauvais:
        return [constat(19, "Élément auto-fermant",
                        "Élément vide auto-fermé, il avale ses frères : "
                        + ", ".join("<%s/> x%d" % kv for kv in
                                    sorted(mauvais.items(), key=lambda x: -x[1])[:5]))]
    return []


def mots_colles(h):
    """20 — deux mots collés, cherchés sur les nœuds de texte pour ne pas
    fabriquer de faux positifs aux frontières de balises."""
    trouves = []
    for n in noeuds_texte(h):
        trouves += re.findall(r"[a-zà-ÿ]{2}[.;:!?][A-ZÀ-Þ][a-zà-ÿ]{2}", n)
        trouves += re.findall(r"[a-zà-ÿ]{2}\)[A-ZÀ-Þa-zà-ÿ]", n)
    trouves = sorted(set(trouves))
    if trouves:
        return [constat(20, "Espace manquant",
                        "Suites sans espace : " + " | ".join(trouves[:6]))]
    return []


def delimiteurs(h):
    """21 — ouvrants et fermants déséquilibrés. Bruyant par nature : une unité
    n'est qu'un segment, un délimiteur peut s'ouvrir dans l'une et se fermer
    dans la suivante. Classé comme bruit par défaut."""
    t = texte_visible(h)
    ecarts = []
    for ouvrant, fermant, nom in (("(", ")", "parenthèses"), ("[", "]", "crochets"),
                                  ("«", "»", "guillemets")):
        a, b = t.count(ouvrant), t.count(fermant)
        if a != b:
            ecarts.append("%s %d/%d" % (nom, a, b))
    if ecarts:
        return [constat(21, "Délimiteurs non appariés", ", ".join(ecarts))]
    return []


def date_incoherente(h):
    """32 — fourchette inversée : notBefore postérieur à notAfter."""
    for d in re.findall(r'datetime="([^"]+)"', h):
        m = re.match(r"^(-?\d{1,4})[^/]*/(-?\d{1,4})", d)
        if m and int(m.group(1)) > int(m.group(2)):
            return [constat(32, "Date incohérente",
                            "Fourchette inversée (notBefore > notAfter) : " + d)]
    return []


# --- 7, 71, 72 : images, accessibilité, scripts -------------------------

def images(h):
    """7, 71 — images sans alternative. L'image cassée se mesure au navigateur."""
    imgs = re.findall(r"<img\b[^>]*>", h)
    sans_alt = [i for i in imgs if not re.search(r'\balt="', i)]
    if sans_alt:
        return [constat(71, "Image sans alternative",
                        "%d image(s) sur %d sans attribut alt." % (len(sans_alt), len(imgs)))]
    return []


def script_emis(h):
    """72 — un <script> dans un fragment ne sera jamais exécuté par l'application."""
    n = len(re.findall(r"<script\b", h))
    if n:
        return [constat(72, "<script> dans le HTML servi",
                        "%d <script> émis : l'application compile le fragment comme un gabarit, "
                        "leur contenu ne s'exécutera pas." % n)]
    return []


def titres_sautes(h):
    """71 — hiérarchie des titres : un saut de niveau gêne la lecture assistée."""
    niveaux = [int(x) for x in re.findall(r"<h([1-6])\b", h)]
    sauts = [(a, b) for a, b in zip(niveaux, niveaux[1:]) if b > a + 1]
    if sauts:
        return [constat(71, "Hiérarchie des titres",
                        "%d saut(s) de niveau, ex. h%d → h%d" % (len(sauts), *sauts[0]))]
    return []


# --- 13, 15, 79, 80 : les liens sortants ---------------------------------

def liens_sortants(h):
    """Relève les liens à vérifier ailleurs : externes (79), anciens sites (13),
    fichiers joints (15), et cibles d'unité (80)."""
    externes = sorted(set(re.findall(r'href="(https?://[^"]+)"', h)))
    legacy = [u for u in externes if "enc.sorbonne.fr" in u]
    joints = sorted(set(re.findall(r'href="([^"]+\.(?:pdf|zip|docx?|xlsx?))"', h, re.I)))
    unites = []
    for u in re.findall(r'href="([^"]*[?&]refId=[^"&#]+)[^"]*"', h):
        m = re.search(r"refId=([^&#\"]+)", u)
        if m:
            unites.append(urllib.parse.unquote(m.group(1)))   # « fran%C3%A7aises » = « françaises »
    # sans le sommaire vide que hteiml pose dans chaque fragment (<aside id="aside">…<a href="">),
    # que dots-vue n'affiche pas : il donnerait un « href vide » par unité
    vides = len(re.findall(r'href=""', re.sub(r'<aside id="aside">.*?</aside>', "", h, flags=re.S)))
    return {"externes": [u for u in externes if u not in legacy],
            "legacy": legacy, "joints": joints,
            "unites": sorted(set(unites)), "href_vides": vides}


# --- 46 à 50 : les images et les fac-similés -----------------------------

def facsimiles(h):
    """Relève ce qui touche au fac-similé : manifestes annoncés et vignettes."""
    return {"manifestes": sorted(set(re.findall(r'data-manifest-url="([^"]+)"', h))),
            "composants": len(re.findall(r"pb-component", h)),
            "vignettes": sorted(set(re.findall(r'<img[^>]+class="[^"]*pb-thumbnail[^"]*"[^>]*src="([^"]+)"', h))),
            "images": sorted(set(re.findall(r'<img[^>]+src="([^"]+)"', h)))}


# --- l'assemblage --------------------------------------------------------

SUR_HTML = (balises_rouges, balisage_en_clair, notes_et_ancres, identifiants_en_double,
            titre_acte_vide, contenu_vide, entites_et_mojibake, element_auto_fermant,
            mots_colles, delimiteurs, date_incoherente, images, script_emis, titres_sautes)


def analyser(h):
    """Tous les détecteurs qui n'ont besoin que du HTML servi."""
    out = []
    for f in SUR_HTML:
        try:
            out += f(h)
        except Exception as e:
            out.append(constat(0, "Détecteur en erreur",
                               "%s : %s" % (f.__name__, type(e).__name__)))
    return out
