"""
Servicio generador de tarjetas gráficas OpenGraph (1200x630 PNG) para compartir por WhatsApp y redes sociales.
Renderizado con supersampling 2x (2400x1260 -> LANCZOS 1200x630) para curvas vectoriales nítidas:
- Estética editorial luminosa en pergamino cálido con logo L2 (guitarra + tetragrama gregoriano).
- Marca de agua temática flotante según los tags litúrgicos de cada obra (sin borde circular delimitador).
- Jerarquía clara: título protagonista, descripción, créditos apilados (Música / Letra / Arreglo),
  recursos con íconos vectoriales a la izquierda y lista litúrgica a la derecha.
"""

import functools
import io
import math
import os
import unicodedata
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFont


# ============================================================
# UTILIDADES DE FUENTES Y GEOMETRÍA BÉZIER
# ============================================================
_FONTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "fonts")


def _find_font_path(candidates: List[str]) -> Optional[str]:
    search_dirs = [
        _FONTS_DIR,
        r"C:\Windows\Fonts",
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/truetype/liberation",
        "/usr/share/fonts/TTF",
    ]
    for name in candidates:
        if os.path.isfile(name):
            return name
        for d in search_dirs:
            full = os.path.join(d, name)
            if os.path.isfile(full):
                return full
    return None


@functools.lru_cache(maxsize=48)
def _load_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    font_candidates = {
        "serif_bold": ["EBGaramond-700.ttf", "EBGaramond-600.ttf", "georgiab.ttf", "DejaVuSerif-Bold.ttf"],
        "serif_semibold": ["EBGaramond-600.ttf", "EBGaramond-700.ttf", "georgiab.ttf", "DejaVuSerif-Bold.ttf"],
        "serif_italic": ["EBGaramond-400-Italic.ttf", "georgiai.ttf", "DejaVuSerif-Italic.ttf"],
        "serif": ["EBGaramond-400.ttf", "georgia.ttf", "DejaVuSerif.ttf"],
        "sans_bold": ["Inter-600.ttf", "Inter-700.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
        "sans": ["Inter-400.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"],
    }
    path = _find_font_path(font_candidates.get(kind, font_candidates["sans"]))
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    steps: int = 24,
) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _draw_smooth_polyline(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    color: Tuple[int, ...],
    width: float,
    closed: bool = False,
) -> None:
    if len(pts) < 2:
        return
    w = max(1, int(round(width)))
    seq = list(pts) + ([pts[0]] if closed else [])
    draw.line(seq, fill=color, width=w, joint="curve")
    r = width / 2.0
    if not closed and r >= 1.0:
        for px, py in (pts[0], pts[-1]):
            draw.ellipse([px - r, py - r, px + r, py + r], fill=color)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 2,
) -> List[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: List[str] = []
    current = words[0]
    for w in words[1:]:
        trial = f"{current} {w}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = w
    lines.append(current)

    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while len(last) > 4:
            trial = last.rstrip(" .,;:") + "…"
            bbox = draw.textbbox((0, 0), trial, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                lines[-1] = trial
                break
            last = last[:-2]
    return lines


def _norm_str(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


# ============================================================
# LOGO L2 (SIN FONDO — GUITARRA + TETRAGRAMA GREGORIANO)
# ============================================================
def _draw_logo_l2(
    overlay: Image.Image,
    x: float,
    y: float,
    size: float,
    color_rgb: Tuple[int, int, int] = (153, 114, 18),
) -> None:
    """Dibuja el logo L2 (sin fondo): puente, boca con roseta, 4 cuerdas-tetragrama en diagonal y 3 neumas."""
    draw = ImageDraw.Draw(overlay, "RGBA")
    s = size / 40.0
    col_full = (*color_rgb, 255)
    col_rosette = (*color_rgb, 102)
    col_strings = (*color_rgb, 158)

    def px(vx: float) -> float:
        return x + vx * s

    def py(vy: float) -> float:
        return y + vy * s

    # Puente vertical a la izquierda
    draw.rounded_rectangle(
        [px(3.0), py(11.6), px(5.5), py(28.4)],
        radius=max(1.0, 1.1 * s),
        fill=col_full,
    )

    # Boca armónica exterior + roseta interior
    cx, cy = px(20.8), py(20.0)
    r_out = 11.4 * s
    r_in = 9.2 * s
    draw.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], outline=col_full, width=max(1, int(round(2.1 * s))))
    draw.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], outline=col_rosette, width=max(1, int(round(0.85 * s))))

    # 4 cuerdas horizontales en diagonal suave (L2: 37, 36, 35, 34)
    sw = max(1.0, 1.15 * s)
    for sy, ex in ((14.3, 37.0), (18.1, 36.0), (21.9, 35.0), (25.7, 34.0)):
        _draw_smooth_polyline(draw, [(px(5.4), py(sy)), (px(ex), py(sy))], col_strings, sw)

    # 3 neumas gregorianos con curvatura de pluma ancha
    for nx, ny in ((12.6, 22.4), (19.0, 18.4), (25.4, 14.4)):
        top_curve = _cubic_bezier(
            (px(nx), py(ny)),
            (px(nx + 1.2), py(ny - 0.5)),
            (px(nx + 2.4), py(ny - 0.5)),
            (px(nx + 3.6), py(ny)),
            steps=10,
        )
        bot_curve = _cubic_bezier(
            (px(nx + 3.6), py(ny + 3.1)),
            (px(nx + 2.4), py(ny + 2.6)),
            (px(nx + 1.2), py(ny + 2.6)),
            (px(nx), py(ny + 3.1)),
            steps=10,
        )
        draw.polygon(top_curve + bot_curve, fill=col_full)

    # Ligaduras verticales entre neumas
    lw = max(1.0, 1.05 * s)
    _draw_smooth_polyline(draw, [(px(15.9), py(22.8)), (px(15.9), py(19.9))], col_full, lw)
    _draw_smooth_polyline(draw, [(px(25.7), py(17.1)), (px(25.7), py(19.9))], col_full, lw)


# ============================================================
# MARCAS DE AGUA TEMÁTICAS FLOTANTES (GRABADOS PNG + FALLBACK VECTORIAL)
# ============================================================
_WATERMARKS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "og_watermarks")


@functools.lru_cache(maxsize=64)
def _load_watermark_png(kind: str) -> Optional[Image.Image]:
    """Carga un grabado transparente dorado desde static/og_watermarks/<kind>.png si existe."""
    path = os.path.join(_WATERMARKS_DIR, f"{kind}.png")
    if not os.path.isfile(path):
        return None
    try:
        return Image.open(path).convert("RGBA")
    except Exception:
        return None


def _pick_watermark_kind(tags: Sequence[str], titulo: str = "") -> str:
    t_norm = _norm_str(titulo or "")
    joined = _norm_str(" ".join(list(tags or []) + [titulo or ""]))

    # 1. Grabados propios (dueño original de cada archivo en static/og_watermarks/)
    if "virgen del carmen" in t_norm:
        return "virgen_carmen"
    if "san francisco javier" in t_norm:
        return "san_francisco_javier"
    if "al santisimo sacramento" in t_norm:
        return "al_santisimo_visita"
    if "cristo en todas las almas" in t_norm:
        return "al_santisimo"
    if "ya no temo" in t_norm:
        return "ya_no_temo"
    if "ojos muertos" in t_norm:
        return "ojos_muertos"
    if "virginal doncella" in t_norm:
        return "oh_virginal_doncella"
    if "hoy nos ha nacido" in t_norm:
        return "hoy_nos_ha_nacido"
    if "estate senor" in t_norm:
        return "estate_senor"
    if t_norm == "a maria":
        return "a_maria"
    if t_norm == "la esperanza":
        return "la_esperanza"
    if "emprenda la esperanza" in t_norm:
        return "emprenda_esperanza"
    if "virgenes santas" in t_norm:
        return "virgenes_santas"
    if "oveja perdida" in t_norm:
        return "oveja_perdida"
    if "octavas de pascua" in t_norm:
        return "octavas_pascua"
    if "ven senor jesus" in t_norm:
        return "ven_senor_jesus"
    if "secuencia de pascua" in t_norm:
        return "secuencia_pascua"
    if "esau y jacob" in t_norm:
        return "esau_y_jacob"
    if "tu me llamaste" in t_norm:
        return "senor_tu_me_llamaste"
    if t_norm == "kyrie":
        return "kyrie"
    if "miserere" in t_norm:
        return "miserere"
    if "eripe" in t_norm:
        return "eripe_me"
    if "senor, ten piedad" in t_norm or "senor ten piedad" in t_norm:
        return "senor_ten_piedad"
    if "palabra de dios crucificada" in t_norm:
        return "palabra_crucificada"
    if "quedate con nosotros" in t_norm:
        return "quedate_con_nosotros"
    if "invocacion al espiritu" in t_norm:
        return "invocacion_espiritu"
    if "luz de navidad" in t_norm:
        return "luz_de_navidad"
    if "pastores de belen" in t_norm:
        return "pastores_belen"
    if "sembrador" in t_norm:
        return "el_sembrador"
    if "trigo" in t_norm or "cizana" in t_norm:
        return "el_trigo"
    if "tesoro" in t_norm:
        return "el_tesoro"
    if t_norm == "santo" or "sanctus" in joined:
        return "santo_angeles"
    if "cordero nortino" in t_norm:
        return "cordero_nortino"
    if "profundis" in t_norm:
        return "de_profundis"
    if "rosa mistica" in t_norm:
        return "rosa_mistica"
    if "bienvenido seas" in t_norm:
        return "pentecostes_paloma"
    if "buen pastor" in t_norm:
        return "mi_buen_pastor"

    # 2. Fallback por tema litúrgico general (para futuras obras nuevas del catálogo)
    if any(k in joined for k in ("virgen", "maria", "rosa mistica", "carmen", "doncella", "salve", "magnificat")):
        return "rosa_mistica"
    if any(k in joined for k in ("espiritu santo", "pentecostes", "paraclito")):
        return "pentecostes_paloma"
    if any(k in joined for k in ("adoracion", "eucarist", "santisimo", "sagrario")):
        return "al_santisimo"
    if any(k in joined for k in ("navidad", "natividad", "belen", "adviento")):
        return "hoy_nos_ha_nacido"
    if any(k in joined for k in ("cuaresma", "semana santa", "penitencial", "pasion")):
        return "de_profundis"
    if any(k in joined for k in ("pascua", "resurreccion", "ascension", "aleluya")):
        return "ya_no_temo"
    return "gregorian_ribbon"


# Grabados ya migrados a cuadros clásicos a todo color (37/37 — se renderizan con sus colores naturales de óleo, sin filtro dorado)
FULL_COLOR_WATERMARKS = frozenset({
    "a_maria",
    "al_santisimo",
    "al_santisimo_visita",
    "cordero_nortino",
    "de_profundis",
    "el_sembrador",
    "el_tesoro",
    "el_trigo",
    "emprenda_esperanza",
    "eripe_me",
    "esau_y_jacob",
    "estate_senor",
    "hoy_nos_ha_nacido",
    "invocacion_espiritu",
    "kyrie",
    "la_esperanza",
    "luz_de_navidad",
    "mi_buen_pastor",
    "miserere",
    "octavas_pascua",
    "oh_virginal_doncella",
    "ojos_muertos",
    "oveja_perdida",
    "palabra_crucificada",
    "pastores_belen",
    "pentecostes_paloma",
    "quedate_con_nosotros",
    "rosa_mistica",
    "san_francisco_javier",
    "santo_angeles",
    "secuencia_pascua",
    "senor_ten_piedad",
    "senor_tu_me_llamaste",
    "ven_senor_jesus",
    "virgen_carmen",
    "virgenes_santas",
    "ya_no_temo",
})


def get_song_watermark_filename(obra) -> str:
    """Devuelve la ruta relativa en static/ del grabado PNG transparente para la obra."""
    tags = getattr(obra, "tags", None) or []
    titulo = getattr(obra, "titulo", "") or ""
    kind = _pick_watermark_kind(tags, titulo)
    if os.path.isfile(os.path.join(_WATERMARKS_DIR, f"{kind}.png")):
        return f"og_watermarks/{kind}.png"
    return "og_watermarks/gregorian_ribbon.png"


def is_song_watermark_fullcolor(obra) -> bool:
    """Indica si la ilustración actual de la obra es un cuadro clásico a todo color."""
    tags = getattr(obra, "tags", None) or []
    titulo = getattr(obra, "titulo", "") or ""
    return _pick_watermark_kind(tags, titulo) in FULL_COLOR_WATERMARKS


def _draw_thematic_watermark(
    overlay: Image.Image,
    kind: str,
    cx: float,
    cy: float,
    size: float,
    alpha_scale: float = 0.36,
) -> None:
    """Dibuja una marca de agua litúrgica suave y flotante (grabado PNG transparente si existe, o fallback vectorial)."""
    wm_img = _load_watermark_png(kind)
    if wm_img is not None:
        # Escalar conservando proporción dentro de una caja limpia de lado `size` (bien dentro de los bordes)
        max_side = int(round(size * 1.18))
        scale = min(max_side / max(1, wm_img.width), max_side / max(1, wm_img.height))
        nw = max(1, int(round(wm_img.width * scale)))
        nh = max(1, int(round(wm_img.height * scale)))
        resized = wm_img.resize((nw, nh), Image.Resampling.LANCZOS)

        if kind in FULL_COLOR_WATERMARKS:
            # Cuadros clásicos a todo color: conservar pigmentos originales de óleo sin filtro dorado
            tinted = resized
        else:
            # Realzar saturación/riqueza del dorado y presencia de línea para lucir nítido al primer golpe de vista
            rgb_part = resized.convert("RGB")
            rgb_part = ImageEnhance.Color(rgb_part).enhance(1.32)
            rgb_part = ImageEnhance.Brightness(rgb_part).enhance(0.89)
            r_ch, g_ch, b_ch = rgb_part.split()
            a_ch = resized.split()[3]
            a_soft = a_ch.point(lambda v: min(255, int(v * alpha_scale)))
            tinted = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_soft))

        px = int(round(cx - nw / 2.0))
        py = int(round(cy - nh / 2.0))
        overlay.alpha_composite(tinted, dest=(px, py))
        return

    draw = ImageDraw.Draw(overlay, "RGBA")
    # Coordenadas locales normalizadas [-1, 1] -> (cx, cy) con radio r = size / 2
    r = size * 0.5
    gold = (153, 114, 18)

    def pt(ux: float, uy: float) -> Tuple[float, float]:
        return (cx + ux * r, cy + uy * r)

    def stroke(alpha: int) -> Tuple[int, int, int, int]:
        return (*gold, alpha)

    if kind == "marian_rose":
        # Rosa Mística clásica vista desde arriba: 3 coronas concéntricas de 5 pétalos anchos y curvos
        # terminados en punta suave (perfil ojival típico de pétalo de rosa), solapados capa sobre capa
        # y 5 pequeños sépalos asomando entre los pétalos exteriores (sin círculo exterior).
        w_main = max(1.9, r * 0.022)
        w_inner = max(1.6, r * 0.019)
        # Color pergamino suave para que cada capa de pétalos solape limpiamente a la anterior
        parchment_mask = (245, 238, 222, 240)

        def make_rose_petal(scale: float, angle_deg: float, width_factor: float = 1.0) -> List[Tuple[float, float]]:
            a = math.radians(angle_deg)
            ca, sa = math.cos(a), math.sin(a)
            wf = width_factor * scale

            def rot(x: float, y: float) -> Tuple[float, float]:
                return pt(x * ca - y * sa, x * sa + y * ca)

            # Pétalo típico de rosa: base ancha, mejillas bien curvas y punta suave ojival (ogee)
            left = _cubic_bezier(
                rot(-0.22 * wf, -0.10 * scale),
                rot(-0.62 * wf, -0.36 * scale),
                rot(-0.46 * wf, -0.82 * scale),
                rot(0.0, -0.96 * scale),
                20,
            )
            right = _cubic_bezier(
                rot(0.0, -0.96 * scale),
                rot(0.46 * wf, -0.82 * scale),
                rot(0.62 * wf, -0.36 * scale),
                rot(0.22 * wf, -0.10 * scale),
                20,
            )
            return left + right[1:]

        # 5 pequeños sépalos finos asomando entre los pétalos exteriores
        for i in range(5):
            deg = i * 72 + 36
            a = math.radians(deg)
            ca, sa = math.cos(a), math.sin(a)

            def rot_s(x: float, y: float) -> Tuple[float, float]:
                return pt(x * ca - y * sa, x * sa + y * ca)

            sep_l = _cubic_bezier(rot_s(-0.12, -0.60), rot_s(-0.14, -0.82), rot_s(-0.05, -0.96), rot_s(0.0, -1.04), 12)
            sep_r = _cubic_bezier(rot_s(0.0, -1.04), rot_s(0.05, -0.96), rot_s(0.14, -0.82), rot_s(0.12, -0.60), 12)
            sep_pts = sep_l + sep_r[1:]
            draw.polygon(sep_pts, fill=stroke(14))
            _draw_smooth_polyline(draw, sep_pts, stroke(30), w_inner * 0.85)

        # Corona exterior: 5 pétalos amplios y curvos con punta suave
        for i in range(5):
            pts = make_rose_petal(scale=0.92, angle_deg=i * 72, width_factor=1.08)
            draw.polygon(pts, fill=parchment_mask)
            draw.polygon(pts, fill=stroke(14))
            _draw_smooth_polyline(draw, pts, stroke(40), w_main)

        # Corona media (rotada 36°): 5 pétalos solapándose delante de los exteriores
        for i in range(5):
            pts = make_rose_petal(scale=0.66, angle_deg=i * 72 + 36, width_factor=1.06)
            draw.polygon(pts, fill=parchment_mask)
            draw.polygon(pts, fill=stroke(18))
            _draw_smooth_polyline(draw, pts, stroke(44), w_main)

        # Corona interior (rotada 12°): 5 pétalos más recogidos abrazando el corazón
        for i in range(5):
            pts = make_rose_petal(scale=0.40, angle_deg=i * 72 + 12, width_factor=1.02)
            draw.polygon(pts, fill=parchment_mask)
            draw.polygon(pts, fill=stroke(22))
            _draw_smooth_polyline(draw, pts, stroke(48), w_inner)

        # Corazón central de la rosa (pequeño botón en espiral suave)
        cr = 0.14 * r
        draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=parchment_mask)
        draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=stroke(24), outline=stroke(48), width=int(round(w_inner)))
        bud_pts: List[Tuple[float, float]] = []
        for i in range(32):
            t = i / 31.0
            theta = t * 2.2 * math.pi
            rad = 0.02 + 0.10 * t
            bud_pts.append(pt(rad * math.cos(theta), rad * math.sin(theta)))
        _draw_smooth_polyline(draw, bud_pts, stroke(52), w_inner * 0.9)

    elif kind == "pentecost_flame":
        # Llama fluida de Pentecostés con 5 rayos suaves de luz (sin círculo exterior)
        w_main = max(2.0, r * 0.028)
        for deg in (-48, -24, 0, 24, 48):
            a = math.radians(deg - 90)
            p1 = pt(0.68 * math.cos(a), 0.14 + 0.68 * math.sin(a))
            p2 = pt(0.98 * math.cos(a), 0.14 + 0.98 * math.sin(a))
            _draw_smooth_polyline(draw, [p1, p2], stroke(28), w_main * 0.85)

        outer_r = _cubic_bezier(pt(0.0, -0.82), pt(0.42, -0.34), pt(0.60, 0.12), pt(0.46, 0.56), 20)
        outer_b = _cubic_bezier(pt(0.46, 0.56), pt(0.34, 0.86), pt(-0.34, 0.86), pt(-0.46, 0.56), 16)
        outer_l = _cubic_bezier(pt(-0.46, 0.56), pt(-0.60, 0.12), pt(-0.42, -0.34), pt(0.0, -0.82), 20)
        flame_pts = outer_r + outer_b[1:] + outer_l[1:]
        draw.polygon(flame_pts, fill=stroke(14))
        _draw_smooth_polyline(draw, flame_pts, stroke(42), w_main)

        in_r = _cubic_bezier(pt(0.0, -0.30), pt(0.24, 0.02), pt(0.30, 0.34), pt(0.20, 0.58), 16)
        in_b = _cubic_bezier(pt(0.20, 0.58), pt(0.10, 0.74), pt(-0.10, 0.74), pt(-0.20, 0.58), 12)
        in_l = _cubic_bezier(pt(-0.20, 0.58), pt(-0.30, 0.34), pt(-0.24, 0.02), pt(0.0, -0.30), 16)
        inner_pts = in_r + in_b[1:] + in_l[1:]
        draw.polygon(inner_pts, fill=stroke(20))
        _draw_smooth_polyline(draw, inner_pts, stroke(36), w_main * 0.8)

    elif kind == "eucharist_chalice":
        # Cáliz estilizado y Hostia radiante flotando (sin círculo delimitador)
        w_main = max(2.0, r * 0.026)
        # Rayos suaves desde la Hostia
        for deg in range(0, 360, 30):
            a = math.radians(deg)
            p1 = pt(0.30 * math.cos(a), -0.44 + 0.30 * math.sin(a))
            p2 = pt(0.48 * math.cos(a), -0.44 + 0.48 * math.sin(a))
            _draw_smooth_polyline(draw, [p1, p2], stroke(24), w_main * 0.7)
        # Hostia
        hr = 0.22 * r
        hx, hy = pt(0.0, -0.44)
        draw.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=stroke(16), outline=stroke(42), width=int(round(w_main)))
        # Copa del Cáliz
        cup_l = _cubic_bezier(pt(-0.46, -0.06), pt(-0.44, 0.26), pt(-0.22, 0.42), pt(0.0, 0.44), 16)
        cup_r = _cubic_bezier(pt(0.0, 0.44), pt(0.22, 0.42), pt(0.44, 0.26), pt(0.46, -0.06), 16)
        cup_pts = [pt(-0.46, -0.06)] + cup_l[1:] + cup_r[1:] + [pt(-0.46, -0.06)]
        draw.polygon(cup_pts, fill=stroke(14))
        _draw_smooth_polyline(draw, cup_pts, stroke(42), w_main)
        # Tallo, nudo y pie
        _draw_smooth_polyline(draw, [pt(0.0, 0.44), pt(0.0, 0.86)], stroke(42), w_main * 1.2)
        knop = [pt(0.0, 0.56), pt(0.10, 0.65), pt(0.0, 0.74), pt(-0.10, 0.65)]
        draw.polygon(knop, fill=stroke(36))
        foot = _cubic_bezier(pt(-0.36, 0.90), pt(-0.18, 0.80), pt(0.18, 0.80), pt(0.36, 0.90), 14)
        _draw_smooth_polyline(draw, foot, stroke(42), w_main * 1.1)

    elif kind == "bethlehem_star":
        # Estrella de Belén de 8 puntas afiladas flotando suavemente
        w_main = max(1.8, r * 0.022)
        pts_star: List[Tuple[float, float]] = []
        for i in range(16):
            a = math.radians(i * 22.5 - 90)
            if i % 4 == 0:
                rad = 0.94 if i == 8 else 0.78  # cola inferior ligeramente más larga
            elif i % 2 == 0:
                rad = 0.48
            else:
                rad = 0.14
            pts_star.append(pt(rad * math.cos(a), rad * math.sin(a)))
        draw.polygon(pts_star, fill=stroke(16))
        _draw_smooth_polyline(draw, pts_star, stroke(42), w_main, closed=True)

    elif kind == "lenten_cross":
        # Cruz litúrgica estilizada de brazos suavemente acampanados (sin círculo exterior)
        w_main = max(2.2, r * 0.028)
        cross_poly = [
            pt(-0.08, -0.88), pt(0.08, -0.88),
            pt(0.06, -0.26), pt(0.58, -0.28),
            pt(0.58, -0.12), pt(0.06, -0.14),
            pt(0.09, 0.90), pt(-0.09, 0.90),
            pt(-0.06, -0.14), pt(-0.58, -0.12),
            pt(-0.58, -0.28), pt(-0.06, -0.26),
        ]
        draw.polygon(cross_poly, fill=stroke(14))
        _draw_smooth_polyline(draw, cross_poly, stroke(42), w_main, closed=True)

    elif kind == "paschal_radiance":
        # Cruz pascual con rayos suaves de resurrección (sin círculo exterior)
        w_main = max(2.0, r * 0.026)
        for deg in (25, 45, 65, 115, 135, 155, 205, 225, 245, 295, 315, 335):
            a = math.radians(deg)
            p1 = pt(0.24 * math.cos(a), -0.14 + 0.24 * math.sin(a))
            p2 = pt(0.68 * math.cos(a), -0.14 + 0.68 * math.sin(a))
            _draw_smooth_polyline(draw, [p1, p2], stroke(24), w_main * 0.7)
        _draw_smooth_polyline(draw, [pt(0.0, -0.86), pt(0.0, 0.88)], stroke(44), w_main * 1.5)
        _draw_smooth_polyline(draw, [pt(-0.52, -0.18), pt(0.52, -0.18)], stroke(44), w_main * 1.5)

    else:
        # Tetragrama gregoriano ondulante con 3 neumas flotando suavemente
        w_line = max(1.6, r * 0.02)
        for idx, y_off in enumerate((-0.36, -0.12, 0.12, 0.36)):
            curve = _cubic_bezier(
                pt(-0.92, y_off + 0.08),
                pt(-0.32, y_off - 0.18),
                pt(0.32, y_off + 0.18),
                pt(0.92, y_off - 0.08),
                24,
            )
            _draw_smooth_polyline(draw, curve, stroke(30), w_line)
        for ux, uy in ((-0.46, 0.10), (-0.04, -0.06), (0.38, -0.26)):
            x0, y0 = pt(ux, uy)
            nw, nh = 0.16 * r, 0.13 * r
            draw.rounded_rectangle([x0 - nw / 2, y0 - nh / 2, x0 + nw / 2, y0 + nh / 2], radius=2, fill=stroke(44))


# ============================================================
# ÍCONOS VECTORIALES LIMPIOS PARA METADATA (AUDIO / DESCARGA / PLAYLIST)
# ============================================================
def _draw_chip_icon(draw: ImageDraw.ImageDraw, kind: str, x: float, y: float, size: float, color: Tuple[int, int, int]) -> None:
    s = size / 20.0
    lw = max(1.5, 1.85 * s)

    if kind == "audio":
        # Parlante + ondas de audio
        draw.polygon([
            (x + 2.5 * s, y + 7.2 * s),
            (x + 7.0 * s, y + 7.2 * s),
            (x + 11.5 * s, y + 3.4 * s),
            (x + 11.5 * s, y + 16.6 * s),
            (x + 7.0 * s, y + 12.8 * s),
            (x + 2.5 * s, y + 12.8 * s),
        ], fill=color)
        arc1 = _cubic_bezier(
            (x + 14.2 * s, y + 6.5 * s),
            (x + 16.2 * s, y + 8.3 * s),
            (x + 16.2 * s, y + 11.7 * s),
            (x + 14.2 * s, y + 13.5 * s),
            12,
        )
        arc2 = _cubic_bezier(
            (x + 16.6 * s, y + 4.0 * s),
            (x + 19.6 * s, y + 7.2 * s),
            (x + 19.6 * s, y + 12.8 * s),
            (x + 16.6 * s, y + 16.0 * s),
            14,
        )
        _draw_smooth_polyline(draw, arc1, color, lw)
        _draw_smooth_polyline(draw, arc2, color, lw)

    elif kind == "download":
        # Flecha de descarga sobre bandeja
        _draw_smooth_polyline(draw, [(x + 10 * s, y + 2.8 * s), (x + 10 * s, y + 13.0 * s)], color, lw)
        _draw_smooth_polyline(
            draw,
            [(x + 5.8 * s, y + 9.2 * s), (x + 10 * s, y + 13.4 * s), (x + 14.2 * s, y + 9.2 * s)],
            color,
            lw,
        )
        _draw_smooth_polyline(draw, [(x + 3.6 * s, y + 16.6 * s), (x + 16.4 * s, y + 16.6 * s)], color, lw)

    elif kind == "score":
        # Hoja de partitura / documento musical
        draw.rounded_rectangle(
            [x + 3.5 * s, y + 2.4 * s, x + 16.5 * s, y + 17.6 * s],
            radius=max(1.5, 2.0 * s),
            outline=color,
            width=max(1, int(round(lw))),
        )
        for ly, rx in ((6.8, 13.5), (10.2, 13.5), (13.6, 11.2)):
            _draw_smooth_polyline(draw, [(x + 6.5 * s, y + ly * s), (x + rx * s, y + ly * s)], color, lw * 0.85)

    elif kind == "video":
        # Triángulo de reproducción dentro de marco
        draw.rounded_rectangle(
            [x + 2.4 * s, y + 4.0 * s, x + 17.6 * s, y + 16.0 * s],
            radius=max(1.5, 2.4 * s),
            outline=color,
            width=max(1, int(round(lw))),
        )
        draw.polygon([
            (x + 8.3 * s, y + 7.2 * s),
            (x + 13.6 * s, y + 10.0 * s),
            (x + 8.3 * s, y + 12.8 * s),
        ], fill=color)

    elif kind == "playlist":
        # Lista de reproducción (3 líneas + nota)
        for ly, rx in ((4.8, 14.2), (9.6, 14.2), (14.4, 9.6)):
            _draw_smooth_polyline(draw, [(x + 2.2 * s, y + ly * s), (x + rx * s, y + ly * s)], color, lw * 0.9)
        cx, cy = x + 14.8 * s, y + 14.8 * s
        nr = 2.3 * s
        draw.ellipse([cx - nr, cy - nr * 0.85, cx + nr, cy + nr * 0.85], fill=color)
        _draw_smooth_polyline(draw, [(x + 16.8 * s, y + 14.5 * s), (x + 16.8 * s, y + 8.2 * s)], color, lw * 0.9)


def _draw_pill_chip(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    icon_kind: str,
    label: str,
    font: ImageFont.ImageFont,
    scale: float,
    fill_bg: Tuple[int, int, int],
    outline_col: Tuple[int, int, int],
    icon_col: Tuple[int, int, int],
    text_col: Tuple[int, int, int],
) -> float:
    """Dibuja una píldora limpia con ícono vectorial y retorna su ancho total."""
    h = 44 * scale
    pad_l = 16 * scale
    pad_r = 20 * scale
    icon_sz = 20 * scale
    gap = 10 * scale
    tb = draw.textbbox((0, 0), label, font=font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    w = pad_l + icon_sz + gap + tw + pad_r

    draw.rounded_rectangle(
        [x, y, x + w, y + h],
        radius=h / 2.0,
        fill=fill_bg,
        outline=outline_col,
        width=max(1, int(round(1.5 * scale))),
    )
    _draw_chip_icon(draw, icon_kind, x + pad_l, y + (h - icon_sz) / 2.0, icon_sz, icon_col)
    tx = x + pad_l + icon_sz + gap
    ty = y + (h - th) / 2.0 - tb[1]
    draw.text((tx, ty), label, font=font, fill=text_col)
    return w


def _measure_pill_width(draw: ImageDraw.ImageDraw, label: str, font: ImageFont.ImageFont, scale: float) -> float:
    tb = draw.textbbox((0, 0), label, font=font)
    return (16 + 20 + 10 + 20) * scale + (tb[2] - tb[0])


# ============================================================
# FONDO DE PERGAMINO CON GRADIENTE SUAVE
# ============================================================
def _make_parchment_canvas(W: int, H: int) -> Image.Image:
    # Gradiente diagonal suave #fdfbf5 -> #efe5cf en baja resolución y reescalado bicúbico
    gw, gh = 120, 63
    grad = Image.new("RGB", (gw, gh))
    px = grad.load()
    c0 = (253, 251, 245)
    c1 = (239, 229, 207)
    for y in range(gh):
        fy = y / (gh - 1)
        for x in range(gw):
            fx = x / (gw - 1)
            t = 0.55 * fx + 0.45 * fy
            r = int(c0[0] + (c1[0] - c0[0]) * t)
            g = int(c0[1] + (c1[1] - c0[1]) * t)
            b = int(c0[2] + (c1[2] - c0[2]) * t)
            px[x, y] = (r, g, b)
    return grad.resize((W, H), Image.Resampling.BICUBIC)


def _format_playlist_label(tags: Sequence[str]) -> str:
    """Resume los tags litúrgicos priorizando los temas más específicos (ej. Virgen María, Pentecostés, Cuaresma)."""
    broad = {"liturgia de las horas", "tiempo ordinario", "evangelios", "salmos"}
    specific: List[str] = []
    general: List[str] = []
    seen = set()
    for raw in (tags or []):
        parts = [p.strip() for p in str(raw).split(":") if p.strip()]
        if not parts:
            continue
        label = parts[-1]
        key = _norm_str(label)
        if key in seen:
            continue
        seen.add(key)
        if key in broad:
            general.append(label)
        else:
            specific.append(label)
    ordered = specific + general
    if not ordered:
        return ""
    if len(ordered) >= 2 and len(f"{ordered[0]} · {ordered[1]}") <= 32:
        return f"{ordered[0]} · {ordered[1]}"
    return ordered[0]


# ============================================================
# RENDER PRINCIPAL (SUPERSAMPLED 2X -> 800x800 PNG 1:1 PARA WHATSAPP)
# ============================================================
@functools.lru_cache(maxsize=96)
def render_song_og_png(
    titulo: str,
    kicker: str = "",
    autor_linea: str = "",
    descripcion: str = "",
    badges_tuple: Tuple[str, ...] = (),
    cta_right: str = "",
    peaks_tuple: Optional[Tuple[float, ...]] = None,
    *,
    credits_tuple: Tuple[Tuple[str, str], ...] = (),
    resources_tuple: Tuple[Tuple[str, str], ...] = (),
    playlist_label: str = "",
    watermark_kind: str = "gregorian_ribbon",
) -> bytes:
    """
    Renderiza en memoria la tarjeta PNG cuadrada 800x800 (supersampled 2x) optimizada para WhatsApp (1:1):
    - Estética editorial cálida en pergamino con esquinas suaves (menos puntiaguda).
    - Tipografía idéntica al sitio: EB Garamond (título y descripción cursiva) + Inter (créditos y píldoras).
    - Cabecera: Logo L2 (Pan de Oro) + 'MIS CANCIONES'.
    - Bloque superior: Título protagonista a todo ancho + descripción cursiva (sin rayita bajo el título).
    - Bloque medio: Créditos apilados (etiquetas en Olivo cálido) a la izquierda + grabado flotante dorado a la derecha.
    - Franja inferior: filete sutil Olivo, recursos a la izquierda y lista litúrgica en Olivo cálido a la derecha.
    """
    S = 2  # Supersampling 2x (1600x1600 -> 800x800 LANCZOS)
    W, H = 800 * S, 800 * S
    base = _make_parchment_canvas(W, H).convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")

    # Paleta armonizada con la web: Pan de Oro Vivo + Olivo cálido (cero tinte azulado)
    GOLD_BRAND = (164, 124, 28)
    GOLD_BORDER = (204, 178, 118)
    OLIVE = (60, 89, 51)          # #3c5933 — verde hoja de olivo cálido
    OLIVE_BG = (236, 241, 232)    # fondo suave cálido
    OLIVE_BORDER = (166, 184, 155)
    INK = (30, 28, 25)
    MUTED = (88, 82, 73)

    # 1. Marco editorial muy suave con esquinas amplias redondeadas (menos rígido/puntiagudo)
    draw.rounded_rectangle(
        [24 * S, 24 * S, (800 - 24) * S, (800 - 24) * S],
        radius=36 * S,
        outline=(*GOLD_BORDER, 120),
        width=int(round(1.6 * S)),
    )

    pad_x = 60 * S
    right_x = (800 - 60) * S
    full_w = right_x - pad_x

    # 2. Cabecera minimal: Logo L2 + 'MIS CANCIONES'
    _draw_logo_l2(overlay, x=pad_x, y=52 * S, size=54 * S, color_rgb=GOLD_BRAND)
    font_brand = _load_font("sans_bold", 19 * S)
    tx = pad_x + 66 * S
    ty_brand = 67 * S
    for ch in "MIS CANCIONES":
        draw.text((tx, ty_brand), ch, font=font_brand, fill=(*GOLD_BRAND, 255))
        tb = draw.textbbox((0, 0), ch, font=font_brand)
        tx += (tb[2] - tb[0]) + (3.2 * S if ch != " " else 6.0 * S)

    # 3. Bloque superior a todo ancho: Título (EB Garamond Bold) + Descripción (EB Garamond Italic)
    title_sz = 78 if len(titulo) <= 15 else (66 if len(titulo) <= 24 else (56 if len(titulo) <= 36 else 48))
    font_title = _load_font("serif_bold", title_sz * S)
    title_lines = _wrap_text(draw, titulo, font_title, full_w, max_lines=2)
    if len(title_lines) == 2 and "(" in titulo and not title_lines[1].startswith("("):
        pre, paren = titulo.split("(", 1)
        pre, post = pre.strip(), "(" + paren.strip()
        if pre and draw.textbbox((0, 0), pre, font=font_title)[2] <= full_w and draw.textbbox((0, 0), post, font=font_title)[2] <= full_w:
            title_lines = [pre, post]
    title_line_h = int(title_sz * 1.08 * S)

    y_cur = 142 * S
    for ln in title_lines:
        draw.text((pad_x, y_cur), ln, font=font_title, fill=(*INK, 255))
        y_cur += title_line_h

    # Sin rayita bajo el título: respiración editorial directa hacia la descripción cursiva
    font_desc = _load_font("serif_italic", 27 * S)
    desc_lines = _wrap_text(draw, descripcion, font_desc, full_w, max_lines=3) if descripcion else []
    desc_line_h = 35 * S
    if desc_lines:
        y_cur += 14 * S
        for ln in desc_lines:
            draw.text((pad_x, y_cur), ln, font=font_desc, fill=(*MUTED, 255))
            y_cur += desc_line_h

    # 4. Bloque medio-inferior: Créditos apilados a la izquierda + Grabado dorado grande a la derecha
    div_y = 640 * S
    zone_top = max(y_cur + 24 * S, 332 * S)
    zone_bot = div_y - 20 * S
    zone_mid_y = (zone_top + zone_bot) / 2.0

    # Grabado flotante a la derecha (nítido incluso al reducirse en burbuja de WhatsApp)
    wm_size = min(286 * S, max(210 * S, (zone_bot - zone_top) * 0.96))
    _draw_thematic_watermark(
        overlay,
        watermark_kind,
        cx=572 * S,
        cy=zone_mid_y,
        size=wm_size,
        alpha_scale=0.92,
    )

    # Créditos a la izquierda (etiquetas en Olivo cálido, valores en carbón)
    credit_rows: List[Tuple[str, str]] = list(credits_tuple)
    if not credit_rows and autor_linea:
        for seg in autor_linea.split("·"):
            seg = seg.strip()
            if not seg:
                continue
            if ":" in seg:
                k, v = seg.split(":", 1)
                credit_rows.append((k.strip(), v.strip()))
            else:
                credit_rows.append(("", seg))
    credit_rows = credit_rows[:3]

    font_cred_k = _load_font("sans_bold", 19 * S)
    font_cred_v = _load_font("sans", 21 * S)
    left_col_w = 335 * S

    if credit_rows:
        block_h = len(credit_rows) * 62 * S - 14 * S
        cy = max(zone_top + 6 * S, zone_mid_y - block_h / 2.0)
        for k, v in credit_rows:
            if k:
                draw.text((pad_x, cy), f"{k}:", font=font_cred_k, fill=(*OLIVE, 245))
                cy += 25 * S
            val_wrapped = _wrap_text(draw, v, font_cred_v, left_col_w, max_lines=1)
            draw.text((pad_x, cy), val_wrapped[0] if val_wrapped else v, font=font_cred_v, fill=(*INK, 235))
            cy += 37 * S

    # 5. Franja inferior: filete sutil Olivo desvanecido + recursos (izq.) + playlist en Olivo cálido (der.)
    # Dibujar filete Olivo fino con desvanecido elegante a los extremos
    line_steps = 40
    seg_w = (right_x - pad_x) / line_steps
    for i in range(line_steps):
        t = (i + 0.5) / line_steps
        fade = 1.0 - max(0.0, (t - 0.65) / 0.35)
        a_ln = int(135 * fade)
        if a_ln > 4:
            x0 = pad_x + i * seg_w
            draw.line([(x0, div_y), (x0 + seg_w + 1, div_y)], fill=(*OLIVE, a_ln), width=int(round(1.6 * S)))

    chip_scale = S * 0.90
    chip_h = 44 * chip_scale
    chip_y = div_y + ((H - 24 * S - div_y) - chip_h) / 2.0 - 2 * S
    font_chip = _load_font("sans_bold", int(17 * S))
    chip_left_x = pad_x + 4 * S
    chip_right_x = right_x - 4 * S

    # Derecha: píldora de lista litúrgica en Olivo cálido
    right_limit = chip_right_x
    if playlist_label:
        pl_text = playlist_label
        # En cuadrado 1:1 priorizar una etiqueta concisa si tiene "·"
        pl_w = _measure_pill_width(draw, pl_text, font_chip, chip_scale)
        if pl_w > 275 * S and "·" in pl_text:
            pl_text = pl_text.split("·", 1)[0].strip()
            pl_w = _measure_pill_width(draw, pl_text, font_chip, chip_scale)
        if pl_w > 290 * S:
            pl_text = _wrap_text(draw, pl_text, font_chip, int(235 * S), max_lines=1)[0]
            pl_w = _measure_pill_width(draw, pl_text, font_chip, chip_scale)
        pl_x = chip_right_x - pl_w
        _draw_pill_chip(
            draw,
            pl_x,
            chip_y,
            "playlist",
            pl_text,
            font_chip,
            chip_scale,
            fill_bg=OLIVE_BG,
            outline_col=OLIVE_BORDER,
            icon_col=OLIVE,
            text_col=OLIVE,
        )
        right_limit = pl_x - 12 * S

    # Izquierda: recursos disponibles (audio / partitura / descarga / video)
    res_list: List[Tuple[str, str]] = list(resources_tuple)
    if not res_list and badges_tuple:
        for b in badges_tuple:
            bn = _norm_str(b)
            ik = "audio" if "audio" in bn else ("score" if "partitura" in bn else ("video" if "video" in bn else "download"))
            res_list.append((ik, b))

    bx = chip_left_x
    for ik, lbl in res_list[:3]:
        cw = _measure_pill_width(draw, lbl, font_chip, chip_scale)
        if bx + cw > right_limit:
            break
        w_drawn = _draw_pill_chip(
            draw,
            bx,
            chip_y,
            ik,
            lbl,
            font_chip,
            chip_scale,
            fill_bg=(248, 243, 232),
            outline_col=(208, 186, 132),
            icon_col=GOLD_BRAND,
            text_col=(96, 70, 14),
        )
        bx += w_drawn + 10 * S

    # Componer y reducir con LANCZOS a 800x800
    composed = Image.alpha_composite(base, overlay).convert("RGB")
    final_img = composed.resize((800, 800), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    final_img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


@functools.lru_cache(maxsize=4)
def render_catalog_og_png(total_obras: int = 37) -> bytes:
    """Tarjeta OpenGraph general para la portada o el calendario."""
    return render_song_og_png(
        titulo="Mis Canciones",
        descripcion="Composiciones y arreglos litúrgicos con grabaciones, partituras interactivas y letras sincronizadas.",
        credits_tuple=(
            ("Autor", "Felipe Rodríguez"),
            ("Repertorio", f"{total_obras} obras para Misa y Liturgia"),
        ),
        resources_tuple=(
            ("audio", "Audio MP3"),
            ("score", "Partituras 12 Tonos"),
            ("download", "Acordes PDF"),
        ),
        playlist_label="Catálogo Litúrgico",
        watermark_kind="gregorian_ribbon",
    )


def build_song_og_png(obra) -> bytes:
    """Construye los argumentos limpios a partir de una instancia `Cancion` y retorna los bytes PNG."""
    credits: List[Tuple[str, str]] = []
    if obra.musica:
        credits.append(("Música", obra.musica.strip()))
    if obra.letra:
        credits.append(("Letra", obra.letra.strip()))
    if obra.arreglo and obra.arreglo.strip() != (obra.musica or "").strip():
        credits.append(("Arreglo", obra.arreglo.strip()))

    resources: List[Tuple[str, str]] = []
    if obra.audio:
        dur = getattr(obra, "duracion", None)
        resources.append(("audio", f"Audio · {dur}" if dur else "Audio MP3"))
    if obra.partitura:
        resources.append(("score", "Partitura"))
    if obra.letras_acordes:
        if obra.tipo_pdf == "partitura":
            resources.append(("download", "PDF" if obra.partitura else "Partitura PDF"))
        else:
            resources.append(("download", "Letras y Acordes"))
    if not obra.audio and (obra.youtube_video_embed or obra.youtube_audio_embed):
        resources.append(("video", "YouTube"))

    tags = list(obra.tags or [])
    playlist_lbl = _format_playlist_label(tags)
    wm_kind = _pick_watermark_kind(tags, titulo=obra.titulo or "")

    return render_song_og_png(
        titulo=obra.titulo,
        descripcion=(obra.descripcion or "").strip(),
        credits_tuple=tuple(credits),
        resources_tuple=tuple(resources),
        playlist_label=playlist_lbl,
        watermark_kind=wm_kind,
    )
