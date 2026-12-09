"""Génère les cartes SVG (clair + sombre) et le README du profil GitHub.

Données : donnees/profil.json, donnees/icones.json, donnees/contributions.json
Sortie  : cartes/*.svg et README.md

Le texte est converti en tracés vectoriels : une image SVG affichée par GitHub
ne peut pas charger de police, le rendu est donc identique partout.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

RACINE = Path(__file__).resolve().parent.parent
DONNEES = RACINE / "donnees"
CARTES = RACINE / "cartes"
POLICES = RACINE / "polices"

LARGEUR = 880

# ---------------------------------------------------------------- palettes
THEMES = {
    "sombre": {
        "fond": "#0c0613", "carte": "#120a1c", "bord": "#2b1a3f", "texte": "#f6efff",
        "doux": "#b3a3cc", "pale": "#6f5d8a", "a1": "#8b5cf6", "a2": "#e879f9",
        "vide": "#22162f", "niveaux": ["#3b1d63", "#6127a8", "#9333ea", "#d946ef"],
        "lueur": 0.55,
    },
    "clair": {
        "fond": "#fcf9ff", "carte": "#ffffff", "bord": "#e8ddf6", "texte": "#1b0f2c",
        "doux": "#5f4f79", "pale": "#9a8bb3", "a1": "#7c3aed", "a2": "#c026d3",
        "vide": "#f1eaf9", "niveaux": ["#e2cffb", "#c19bf5", "#9b5ce9", "#c026d3"],
        "lueur": 0.28,
    },
}

POLICE = {
    "titre": "Unbounded-ExtraBold.ttf",
    "texte": "SpaceGrotesk-Regular.ttf",
    "fort": "SpaceGrotesk-SemiBold.ttf",
    "mono": "JetBrainsMono-Regular.ttf",
}


# ---------------------------------------------------------------- texte -> tracés
@lru_cache(None)
def _police(cle: str):
    chemin = str(POLICES / POLICE[cle])
    tt = TTFont(chemin)
    face = hb.Face(Path(chemin).read_bytes())
    return tt, hb.Font(face), tt["head"].unitsPerEm


def _formes(texte: str, cle: str, espacement: float = 0):
    tt, font, upm = _police(cle)
    tampon = hb.Buffer()
    tampon.add_str(texte)
    tampon.guess_segment_properties()
    hb.shape(font, tampon, {"kern": True, "liga": True})
    noms = tt.getGlyphOrder()
    x, sortie = 0.0, []
    for info, pos in zip(tampon.glyph_infos, tampon.glyph_positions):
        sortie.append((noms[info.codepoint], x + pos.x_offset, pos.y_offset))
        x += pos.x_advance + espacement * upm
    return sortie, x - (espacement * upm if sortie else 0), upm


def largeur(texte: str, cle: str, taille: float, espacement: float = 0) -> float:
    _, l, upm = _formes(texte, cle, espacement)
    return l * taille / upm


def texte(t: str, cle: str, taille: float, x: float, y: float, couleur: str,
          ancre: str = "start", espacement: float = 0, extra: str = "") -> str:
    """Renvoie un <path> du texte, ligne de base en y."""
    if not t:
        return ""
    tt, _, _ = _police(cle)
    formes, l, upm = _formes(t, cle, espacement)
    k = taille / upm
    if ancre == "end":
        x -= l * k
    elif ancre == "middle":
        x -= l * k / 2
    glyphes = tt.getGlyphSet()
    stylo = SVGPathPen(glyphes)
    for nom, gx, gy in formes:
        pen = TransformPen(stylo, (k, 0, 0, -k, x + gx * k, y - gy * k))
        glyphes[nom].draw(pen)
    d = stylo.getCommands()
    return f'<path d="{d}" fill="{couleur}"{extra}/>'


def couper(t: str, cle: str, taille: float, maxi: float) -> list[str]:
    lignes, courante = [], ""
    for mot in t.split():
        essai = f"{courante} {mot}".strip()
        if courante and largeur(essai, cle, taille) > maxi:
            lignes.append(courante)
            courante = mot
        else:
            courante = essai
    if courante:
        lignes.append(courante)
    return lignes


# ---------------------------------------------------------------- briques
def svg(l: int, h: int, label: str, corps: str) -> str:
    style = ("<style>.e{animation:e 1s cubic-bezier(.2,.9,.25,1) both}"
             "@keyframes e{from{opacity:0;transform:translateY(8px)}}"
             "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>")
    label = label.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{l}" height="{h}" '
            f'viewBox="0 0 {l} {h}" role="img" aria-label="{label}"><title>{label}</title>'
            f"{style}{corps}</svg>")


def degrade(id_: str, c: dict, x1=0, y1=0, x2=LARGEUR, y2=0, anime=False) -> str:
    anim = ""
    if anime:
        anim = ('<animateTransform attributeName="gradientTransform" type="translate" '
                'values="-200 0;200 0;-200 0" dur="9s" repeatCount="indefinite"/>')
    return (f'<linearGradient id="{id_}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" '
            f'x2="{x2}" y2="{y2}" spreadMethod="reflect"><stop offset="0" stop-color="{c["a1"]}"/>'
            f'<stop offset="1" stop-color="{c["a2"]}"/>{anim}</linearGradient>')


def cadre(l: float, h: float, c: dict, x: float = 0, y: float = 0, r: float = 18) -> str:
    return (f'<rect x="{x + .5}" y="{y + .5}" width="{l - 1}" height="{h - 1}" rx="{r}" '
            f'fill="{c["carte"]}" stroke="{c["bord"]}"/>')


def fleche(x: float, y: float, couleur: str) -> str:
    return (f'<path d="M{x} {y + 12}L{x + 12} {y}M{x + 3} {y}H{x + 12}V{y + 9}" '
            f'stroke="{couleur}" stroke-width="1.6" fill="none" stroke-linecap="round"/>')


# ---------------------------------------------------------------- cartes
def hero(p: dict, c: dict) -> str:
    l, h = LARGEUR, 300
    defs = (f"<defs>{degrade('g', c, 40, 0, 520, 0, anime=True)}"
            f'<radialGradient id="h1"><stop offset="0" stop-color="{c["a1"]}" stop-opacity="{c["lueur"]}"/>'
            f'<stop offset="1" stop-color="{c["a1"]}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="h2"><stop offset="0" stop-color="{c["a2"]}" stop-opacity="{c["lueur"] * .8}"/>'
            f'<stop offset="1" stop-color="{c["a2"]}" stop-opacity="0"/></radialGradient>'
            f'{degrade("s", c, 600, 40, 840, 260)}'
            f'<clipPath id="k"><rect width="{l}" height="{h}" rx="20"/></clipPath></defs>')
    # halos qui dérivent lentement
    halos = (
        '<circle cx="700" cy="120" r="230" fill="url(#h1)"><animate attributeName="cx" '
        'values="700;610;700" dur="14s" repeatCount="indefinite"/><animate attributeName="cy" '
        'values="120;190;120" dur="11s" repeatCount="indefinite"/></circle>'
        '<circle cx="820" cy="260" r="200" fill="url(#h2)"><animate attributeName="cx" '
        'values="820;740;820" dur="12s" repeatCount="indefinite"/><animate attributeName="cy" '
        'values="260;170;260" dur="15s" repeatCount="indefinite"/></circle>')
    # sphère en fil de fer qui tourne (méridiens animés + parallèles fixes)
    cx, cy, R, n, duree = 720, 150, 104, 9, 12
    fil = []
    for i in range(n):
        phase = i * math.pi / n
        valeurs = ";".join(f"{abs(R * math.cos(phase + 2 * math.pi * j / 24)):.1f}" for j in range(25))
        fil.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{R}" ry="{R}" fill="none" stroke="url(#s)" '
                   f'stroke-width="1" opacity=".55"><animate attributeName="rx" values="{valeurs}" '
                   f'dur="{duree * 2}s" repeatCount="indefinite"/></ellipse>')
    for lat in (-60, -30, 0, 30, 60):
        a = math.radians(lat)
        fil.append(f'<ellipse cx="{cx}" cy="{cy - R * math.sin(a):.1f}" rx="{R * math.cos(a):.1f}" '
                   f'ry="{R * math.cos(a) * .16:.1f}" fill="none" stroke="url(#s)" stroke-width="1" opacity=".4"/>')
    # petite orbite + satellite
    orbite = (f'<g transform="rotate(-18 {cx} {cy})"><ellipse cx="{cx}" cy="{cy}" rx="150" ry="34" '
              f'fill="none" stroke="{c["a2"]}" stroke-opacity=".35" stroke-dasharray="2 5"/>'
              f'<circle r="4" fill="{c["a2"]}"><animateMotion dur="7s" repeatCount="indefinite" '
              f'path="M{cx - 150} {cy}a150 34 0 1 0 300 0a150 34 0 1 0 -300 0"/></circle></g>')
    t = [texte(p["site"].replace("https://", "").upper(), "mono", 11, 44, 50, c["pale"], espacement=.12)]
    for i, ligne in enumerate(p["nom"]):
        t.append(f'<g class="e" style="animation-delay:{i * .12}s">'
                 + texte(ligne, "titre", 60, 40, 132 + i * 66, "url(#g)") + "</g>")
    t.append(f'<rect x="44" y="222" width="36" height="3" rx="1.5" fill="url(#g)"/>')
    t.append(texte(p["metier"], "fort", 19, 92, 230, c["texte"]))
    t.append(texte(p["situation"], "texte", 14.5, 44, 258, c["doux"]))
    corps = (defs + f'<g clip-path="url(#k)">{cadre(l, h, c, r=20)}{halos}{"".join(fil)}{orbite}</g>'
             f'<rect x=".5" y=".5" width="{l - 1}" height="{h - 1}" rx="20" fill="none" stroke="{c["bord"]}"/>'
             + "".join(t))
    return svg(l, h, f'{" ".join(p["nom"]).title()}. {p["metier"]}, {p["situation"]}.', corps)


MOIS = ["Janv", "Févr", "Mars", "Avr", "Mai", "Juin", "Juil", "Août", "Sept", "Oct", "Nov", "Déc"]


def contributions(contrib: dict, c: dict) -> str:
    l, h = LARGEUR, 252
    semaines = contrib.get("semaines", [])
    total = contrib.get("total", 0)
    pas = (l - 80 + 3) / max(len(semaines), 1)
    cote = pas - 3.2
    x0, y0 = 40, 78
    maxi = max((j["n"] for s in semaines for j in s), default=0) or 1
    cases, mois_vus = [], set()
    for si, sem in enumerate(semaines):
        for j in sem:
            jour = dt.date.fromisoformat(j["date"])
            ji = (jour.weekday() + 1) % 7  # dimanche en haut, comme GitHub
            x, y = x0 + si * pas, y0 + ji * pas
            if j["n"] == 0:
                coul, niv = c["vide"], -1
            else:
                niv = min(3, int(4 * j["n"] / (maxi + 1)))
                coul = c["niveaux"][niv]
            delai = f' style="animation-delay:{si * .012:.2f}s"' if j["n"] else ""
            cases.append(f'<rect class="e"{delai} x="{x:.1f}" y="{y:.1f}" width="{cote:.1f}" height="{cote:.1f}" '
                         f'rx="{cote * .27:.1f}" fill="{coul}"/>')
            if niv == 3:
                cases.append(f'<rect x="{x - 2:.1f}" y="{y - 2:.1f}" width="{cote + 4:.1f}" height="{cote + 4:.1f}" '
                             f'rx="5" fill="{coul}" opacity=".25"/>')
            if jour.day <= 7 and ji == 0 and (jour.year, jour.month) not in mois_vus and si > 0:
                mois_vus.add((jour.year, jour.month))
                cases.append(texte(MOIS[jour.month - 1], "mono", 10, x, y0 + 7 * pas + 14, c["pale"]))
    legende_x = l - 40
    leg = [texte("plus", "mono", 10, legende_x, h - 24, c["pale"], "end")]
    lx = legende_x - largeur("plus", "mono", 10) - 8 - 4 * 14
    leg.append(texte("moins", "mono", 10, lx - 8, h - 24, c["pale"], "end"))
    for i, coul in enumerate(c["niveaux"]):
        leg.append(f'<rect x="{lx + i * 14}" y="{h - 33}" width="10" height="10" rx="2.5" fill="{coul}"/>')
    stat = f"{total:,}".replace(",", " ") + " SUR 12 MOIS · ACTUALISÉ CHAQUE JOUR"
    corps = (f"<defs>{degrade('g', c, 40, 0, 300, 0)}</defs>" + cadre(l, h, c)
             + texte("CONTRIBUTIONS", "titre", 20, 40, 50, "url(#g)")
             + texte(stat, "mono", 10.5, l - 40, 49, c["pale"], "end", .06)
             + "".join(cases) + "".join(leg))
    return svg(l, h, f"{total} contributions sur les 12 derniers mois", corps)


def tuile(t: dict, c: dict, vals: dict) -> str:
    l, h = 290, 156
    val = t["valeur"].format(**vals)
    lignes = [x.format(**vals) for x in t["texte"]]
    deco = "".join(
        f'<circle cx="{l - 18}" cy="{h - 18}" r="{r}" fill="none" stroke="url(#g)" '
        f'stroke-opacity="{.5 - i * .12:.2f}"/>' for i, r in enumerate((22, 40, 58)))
    corps = (f"<defs>{degrade('g', c, 0, 0, l, h)}"
             f'<clipPath id="k"><rect width="{l}" height="{h}" rx="16"/></clipPath></defs>'
             + cadre(l - 8, h, c, 4, 0, 16)
             + f'<g clip-path="url(#k)">{deco}</g>'
             + texte(t["etiquette"], "mono", 10, 26, 32, c["pale"], espacement=.1)
             + fleche(l - 40, 22, c["pale"])
             + f'<g class="e">{texte(val, "titre", 34, 25, 84, "url(#g)")}</g>'
             + texte(lignes[0], "texte", 13, 26, 113, c["doux"])
             + texte(lignes[1] if len(lignes) > 1 else "", "texte", 13, 26, 131, c["doux"]))
    return svg(l, h, f'{t["etiquette"]} : {val}', corps)


def titre_section(t: str, c: dict) -> str:
    l, h = LARGEUR, 74
    corps = (f"<defs>{degrade('g', c, 0, 0, LARGEUR, 0)}</defs>"
             + texte(t.upper(), "titre", 20, 4, 48, c["texte"])
             + f'<rect x="{largeur(t.upper(), "titre", 20) + 22:.0f}" y="40" '
               f'width="{LARGEUR - largeur(t.upper(), "titre", 20) - 26:.0f}" height="1.5" rx=".75" '
               f'fill="url(#g)" opacity=".7"/>')
    return svg(l, h, t, corps)


def projet(p: dict, c: dict) -> str:
    l, h = 290, 236
    resume = couper(p["resume"], "texte", 13.5, l - 56)[:3]
    rangees, x = [[]], 26
    for s_ in p["stack"]:
        w = largeur(s_, "mono", 10) + 16
        if x + w > l - 30 and rangees[-1]:
            rangees.append([])
            x = 26
        rangees[-1].append((s_, x, w))
        x += w + 6
    pills = []
    for ri, rangee in enumerate(rangees):
        y = h - 34 - (len(rangees) - 1 - ri) * 26
        for s_, x, w in rangee:
            pills.append(f'<rect x="{x}" y="{y - 13}" width="{w:.1f}" height="20" rx="10" fill="none" '
                         f'stroke="{c["bord"]}"/>' + texte(s_, "mono", 10, x + 8, y + 1, c["doux"]))
    titre_l = couper(p["titre"].upper(), "titre", 17, l - 56)[:2]
    ty = 78
    corps = (f"<defs>{degrade('g', c, 0, 0, l, 0)}</defs>" + cadre(l - 8, h, c, 4, 0, 16)
             + f'<rect x="24" y="1" width="{l - 56}" height="2" rx="1" fill="url(#g)"/>'
             + texte(f'{p["annee"]} · {p["etiquette"]}', "mono", 10, 26, 36, c["pale"], espacement=.08)
             + fleche(l - 40, 26, c["pale"]))
    for i, ligne in enumerate(titre_l):
        corps += texte(ligne, "titre", 17, 26, ty + i * 24, c["texte"])
    ry = ty + 24 * len(titre_l) + 4
    for i, ligne in enumerate(resume):
        corps += texte(ligne, "texte", 13.5, 26, ry + i * 19, c["doux"])
    corps += "".join(pills)
    return svg(l, h, f'{p["titre"]} : {p["resume"]}', corps)


def competences(p: dict, icones: dict, c: dict) -> tuple[str, str]:
    l = LARGEUR
    col, x_max, ligne_h = 200, l - 40, 30
    y, morceaux, noms = 44, [], []
    for gi, g in enumerate(p["competences"]):
        if gi:
            morceaux.append(f'<rect x="40" y="{y - 22}" width="{l - 80}" height="1" fill="{c["bord"]}"/>')
        morceaux.append(texte(g["groupe"], "mono", 10, 40, y + 4, c["pale"], espacement=.1))
        x = col
        for cle in g["items"]:
            ic = icones[cle]
            nom = {"openjdk": "Java", "threedotjs": "Three.js", "scikitlearn": "scikit-learn",
                   "css": "CSS"}.get(cle, ic["titre"])
            noms.append(nom)
            w = 16 + 8 + largeur(nom, "fort", 13.5) + 22
            if x + w > x_max:
                x, y = col, y + ligne_h
            s = 16 / 24
            morceaux.append(f'<path transform="translate({x} {y - 8}) scale({s})" d="{ic["path"]}" '
                            f'fill="url(#g)"/>')
            morceaux.append(texte(nom, "fort", 13.5, x + 24, y + 5, c["texte"]))
            x += w
        y += ligne_h + 30
    h = y - 30 + 14
    corps = (f"<defs>{degrade('g', c, col, 0, l - 40, 0)}</defs>" + cadre(l, h, c) + "".join(morceaux))
    return svg(l, int(h), "Compétences : " + ", ".join(noms), corps), ", ".join(noms)


# ---------------------------------------------------------------- séries
def series(contrib: dict) -> tuple[int, int]:
    jours = sorted((j["date"], j["n"]) for s in contrib.get("semaines", []) for j in s)
    if not jours:
        return 0, 0
    record = courant = 0
    for _, n in jours:
        courant = courant + 1 if n else 0
        record = max(record, courant)
    serie = 0
    liste = list(jours)
    if liste and liste[-1][1] == 0:  # la journée n'est pas finie : on part d'hier
        liste = liste[:-1]
    for _, n in reversed(liste):
        if not n:
            break
        serie += 1
    return serie, record


# ---------------------------------------------------------------- assemblage
def ecrire(nom: str, contenu: str) -> str:
    (CARTES / nom).write_text(contenu, encoding="utf-8")
    return hashlib.sha1(contenu.encode()).hexdigest()[:8]


def image(nom: str, alt: str, largeur_pct: str, v: dict, lien: str = "") -> str:
    alt = alt.replace('"', "&quot;")
    img = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="./cartes/{nom}-sombre.svg?v={v[nom + "-sombre"]}" />'
           f'<img src="./cartes/{nom}-clair.svg?v={v[nom + "-clair"]}" width="{largeur_pct}" alt="{alt}" /></picture>')
    return f'<a href="{lien}">{img}</a>' if lien else img


def main() -> None:
    p = json.loads((DONNEES / "profil.json").read_text(encoding="utf-8"))
    icones = json.loads((DONNEES / "icones.json").read_text(encoding="utf-8"))
    fichier_c = DONNEES / "contributions.json"
    contrib = json.loads(fichier_c.read_text(encoding="utf-8")) if fichier_c.exists() else {}
    serie, record = series(contrib)
    vals = {"serie": serie, "record": record, "s_serie": "s" if serie > 1 else "",
            "s_record": "s" if record > 1 else "", "total": f'{contrib.get("total", 0):,}'.replace(",", " ")}

    CARTES.mkdir(exist_ok=True)
    v, alts = {}, {}
    for theme, c in THEMES.items():
        v[f"hero-{theme}"] = ecrire(f"hero-{theme}.svg", hero(p, c))
        v[f"contributions-{theme}"] = ecrire(f"contributions-{theme}.svg", contributions(contrib, c))
        for i, t in enumerate(p["tuiles"], 1):
            v[f"tuile-{i}-{theme}"] = ecrire(f"tuile-{i}-{theme}.svg", tuile(t, c, vals))
        for sec in ("Projets", "Compétences"):
            cle = "titre-" + sec.lower().replace("é", "e")
            v[f"{cle}-{theme}"] = ecrire(f"{cle}-{theme}.svg", titre_section(sec, c))
        for i, pr in enumerate(p["projets"], 1):
            v[f"projet-{i}-{theme}"] = ecrire(f"projet-{i}-{theme}.svg", projet(pr, c))
        s, alts["competences"] = competences(p, icones, c)
        v[f"competences-{theme}"] = ecrire(f"competences-{theme}.svg", s)

    site, u = p["site"], f'https://github.com/{p["utilisateur"]}'
    tiers = "33.333%"
    lignes = [
        "<!-- Généré par scripts/cartes.py à partir de donnees/profil.json : modifier ce fichier-là, pas celui-ci.",
        "     Les cartes sont redessinées chaque jour par .github/workflows/cartes.yml. -->",
        '<div align="center">',
        image("hero", f'{" ".join(p["nom"]).title()}. {p["metier"]}, {p["situation"]}.', "100%", v, site) + "<br>",
        image("contributions", f'{vals["total"]} contributions sur les 12 derniers mois', "100%", v) + "<br>",
        "".join(image(f"tuile-{i}", f'{t["etiquette"]} : {t["valeur"].format(**vals)}', tiers, v, t["lien"])
                for i, t in enumerate(p["tuiles"], 1)) + "<br>",
        image("titre-projets", "Projets", "100%", v) + "<br>",
        "".join(image(f"projet-{i}", f'{pr["titre"]} : {pr["resume"]}', tiers, v, pr["lien"])
                for i, pr in enumerate(p["projets"], 1)) + "<br>",
        image("titre-competences", "Compétences", "100%", v) + "<br>",
        image("competences", "Compétences : " + alts["competences"], "100%", v),
        "</div>",
        "",
    ]
    liens = [f'<a href="{site}">{site.replace("https://", "")}</a>']
    if p.get("linkedin"):
        liens.append(f'<a href="{p["linkedin"]}">LinkedIn</a>')
    if p.get("email"):
        liens.append(f'<a href="mailto:{p["email"]}">{p["email"]}</a>')
    liens.append(f'<a href="{u}?tab=repositories">Dépôts</a>')
    lignes += ['<p align="center">', " &nbsp;·&nbsp; ".join(liens), "</p>", ""]
    (RACINE / "README.md").write_text("\n".join(lignes), encoding="utf-8")
    print(f"{len(v)} cartes, série {serie} j, record {record} j, total {vals['total']}")


if __name__ == "__main__":
    main()
