"""
Servicio generador de tarjetas gráficas OpenGraph (1200x630 PNG) para compartir por WhatsApp y redes sociales.
Utiliza una retícula editorial balanceada en 3 franjas (cabecera, bloque central centrado ópticamente y colofón inferior)
con estética de edición musical sacra (pergamino cálido, doble filete dorado con esquineros y pentagrama sutil).
"""

import functools
import io
import os
from typing import List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont


def _find_font_path(candidates: List[str]) -> Optional[str]:
    search_dirs = [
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


@functools.lru_cache(maxsize=32)
def _load_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    font_candidates = {
        "serif_bold": ["georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf"],
        "serif_italic": ["georgiai.ttf", "timesi.ttf", "DejaVuSerif-Italic.ttf", "LiberationSerif-Italic.ttf"],
        "serif": ["georgia.ttf", "times.ttf", "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf"],
        "sans_bold": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
        "sans": ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
    }
    path = _find_font_path(font_candidates.get(kind, font_candidates["sans"]))
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int, max_lines: int = 3) -> List[str]:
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


def _draw_musical_emblem(draw: ImageDraw.ImageDraw, x: int, y: int, size: int = 50) -> None:
    """Dibuja el emblema cuadrado dorado con doble corchea de Mis Canciones."""
    draw.rounded_rectangle([x, y, x + size, y + size], radius=12, fill=(184, 144, 32))
    ivory = (253, 251, 247)
    s = size / 58.0
    draw.ellipse([x + int(12 * s), y + int(35 * s), x + int(25 * s), y + int(46 * s)], fill=ivory)
    draw.ellipse([x + int(32 * s), y + int(31 * s), x + int(45 * s), y + int(42 * s)], fill=ivory)
    draw.rectangle([x + int(22 * s), y + int(16 * s), x + int(25 * s), y + int(40 * s)], fill=ivory)
    draw.rectangle([x + int(42 * s), y + int(12 * s), x + int(45 * s), y + int(36 * s)], fill=ivory)
    draw.polygon([
        (x + int(22 * s), y + int(15 * s)),
        (x + int(45 * s), y + int(11 * s)),
        (x + int(45 * s), y + int(18 * s)),
        (x + int(22 * s), y + int(22 * s)),
    ], fill=ivory)


def _draw_corner_ornaments(draw: ImageDraw.ImageDraw, W: int, H: int, inset: int = 48) -> None:
    """Pequeños rombos y escuadras editoriales en las cuatro esquinas del marco interior."""
    gold_soft = (206, 180, 108)
    arm = 18
    corners = [
        (inset, inset, 1, 1),
        (W - inset, inset, -1, 1),
        (inset, H - inset, 1, -1),
        (W - inset, H - inset, -1, -1),
    ]
    for cx, cy, dx, dy in corners:
        draw.line([(cx, cy), (cx + dx * arm, cy)], fill=gold_soft, width=2)
        draw.line([(cx, cy), (cx, cy + dy * arm)], fill=gold_soft, width=2)
        r = 3
        draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=(184, 144, 32))


def _draw_right_motif(draw: ImageDraw.ImageDraw, W: int, peaks: Optional[Tuple[float, ...]] = None) -> None:
    """Dibuja a la derecha una silueta acústica dorada real de la obra (o pentagrama sutil si no tiene audio)."""
    x0 = 900
    x1 = W - 82
    cy = 314

    # 5 líneas de pentagrama muy tenues como lecho armónico
    line_col = (242, 236, 222)
    for i in range(-2, 3):
        yy = cy + i * 16
        draw.line([(x0, yy), (x1, yy)], fill=line_col, width=1)

    if peaks and len(peaks) >= 16:
        # Tomar ~34 barras representativas
        step = max(1, len(peaks) // 34)
        sampled = peaks[::step][:34]
        n = len(sampled)
        span_w = x1 - x0
        bar_gap = span_w / n
        bar_w = max(3, int(bar_gap * 0.54))
        max_half_h = 68
        bar_col = (218, 194, 132)
        cap_col = (196, 162, 74)
        for idx, val in enumerate(sampled):
            bx = int(x0 + idx * bar_gap)
            hh = max(5, int(val * max_half_h))
            draw.rounded_rectangle([bx, cy - hh, bx + bar_w, cy + hh], radius=2, fill=bar_col)
            if hh > 24:
                draw.rounded_rectangle([bx, cy - int(hh * 0.45), bx + bar_w, cy + int(hh * 0.45)], radius=2, fill=cap_col)
    else:
        note_col = (225, 211, 176)
        notes = [(x0 + 38, cy + 16), (x0 + 96, cy), (x0 + 154, cy - 12)]
        for nx, ny in notes:
            draw.ellipse([nx - 8, ny - 6, nx + 8, ny + 6], fill=note_col)
            draw.line([(nx + 7, ny), (nx + 7, ny - 34)], fill=note_col, width=2)


def _draw_background_card(W: int = 1200, H: int = 630, peaks: Optional[Tuple[float, ...]] = None) -> Tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), (243, 236, 220))
    draw = ImageDraw.Draw(img)

    # Tarjeta interior marfil + doble filete dorado
    draw.rounded_rectangle([22, 22, W - 22, H - 22], radius=18, fill=(253, 251, 247), outline=(218, 204, 170), width=2)
    draw.rounded_rectangle([36, 36, W - 36, H - 36], radius=12, outline=(184, 144, 32), width=2)
    _draw_corner_ornaments(draw, W, H, inset=48)
    _draw_right_motif(draw, W, peaks=peaks)

    return img, draw


@functools.lru_cache(maxsize=96)
def render_song_og_png(
    titulo: str,
    kicker: str,
    autor_linea: str,
    descripcion: str,
    badges_tuple: Tuple[str, ...],
    cta_right: str = "Escuchar obra  →",
    peaks_tuple: Optional[Tuple[float, ...]] = None,
) -> bytes:
    """Renderiza en memoria la tarjeta PNG 1200x630 con centrado óptico vertical y motivo acústico lateral."""
    W, H = 1200, 630
    img, draw = _draw_background_card(W, H, peaks=peaks_tuple)

    pad_x = 82
    text_col_w = 785  # Columna izquierda amplia y despejada de la silueta acústica derecha
    divider_col = (234, 225, 205)

    # ====== 1. FRANJA SUPERIOR (CABECERA EDITORIAL, y = 68..134) ======
    _draw_musical_emblem(draw, pad_x, 68, size=48)
    font_brand_top = _load_font("sans_bold", 19)
    font_kicker = _load_font("sans_bold", 17)
    draw.text((pad_x + 64, 70), "MIS CANCIONES", font=font_brand_top, fill=(142, 108, 19))
    draw.text((pad_x + 64, 95), kicker.upper(), font=font_kicker, fill=(124, 115, 100))

    font_sig = _load_font("serif_italic", 22)
    sig_txt = "Felipe Rodríguez"
    sb = draw.textbbox((0, 0), sig_txt, font=font_sig)
    draw.text((W - pad_x - (sb[2] - sb[0]), 80), sig_txt, font=font_sig, fill=(118, 106, 86))

    header_div_y = 136
    draw.line([(pad_x, header_div_y), (W - pad_x, header_div_y)], fill=divider_col, width=2)

    # ====== 2. FRANJA CENTRAL (HERO CENTRADO VERTICALMENTE, y = 144..486) ======
    title_size = 62 if len(titulo) <= 24 else (52 if len(titulo) <= 42 else 44)
    font_title = _load_font("serif_bold", title_size)
    title_lines = _wrap_text(draw, titulo, font_title, text_col_w, max_lines=2)
    title_line_h = int(title_size * 1.18)

    font_author = _load_font("sans_bold", 22)
    author_lines = _wrap_text(draw, autor_linea, font_author, text_col_w, max_lines=2) if autor_linea else []
    author_line_h = 31

    font_desc = _load_font("serif_italic", 22)
    desc_lines = _wrap_text(draw, descripcion, font_desc, text_col_w, max_lines=2) if descripcion else []
    desc_line_h = 30

    # Calcular altura total del bloque central para centrarlo ópticamente entre las dos líneas divisoras
    total_h = len(title_lines) * title_line_h + 18 + 4  # título + margen + filete dorado
    if author_lines:
        total_h += 20 + len(author_lines) * author_line_h
    if desc_lines:
        total_h += 12 + len(desc_lines) * desc_line_h

    footer_div_y = 492
    avail_top = header_div_y + 12
    avail_bot = footer_div_y - 12
    y_cursor = max(avail_top, avail_top + ((avail_bot - avail_top) - total_h) // 2 - 4)

    for ln in title_lines:
        draw.text((pad_x, y_cursor), ln, font=font_title, fill=(38, 35, 32))
        y_cursor += title_line_h

    y_cursor += 14
    draw.rounded_rectangle([pad_x, y_cursor, pad_x + 96, y_cursor + 4], radius=2, fill=(184, 144, 32))
    y_cursor += 24

    for ln in author_lines:
        draw.text((pad_x, y_cursor), ln, font=font_author, fill=(92, 75, 36))
        y_cursor += author_line_h

    if desc_lines:
        y_cursor += 8
        for ln in desc_lines:
            draw.text((pad_x, y_cursor), ln, font=font_desc, fill=(104, 97, 88))
            y_cursor += desc_line_h

    # ====== 3. FRANJA INFERIOR (INSIGNIAS + LLAMADO A LA ACCIÓN EQUILIBRADO, y = 492..566) ======
    draw.line([(pad_x, footer_div_y), (W - pad_x, footer_div_y)], fill=divider_col, width=2)

    font_cta = _load_font("sans_bold", 20)
    cb = draw.textbbox((0, 0), cta_right, font=font_cta)
    cta_w = (cb[2] - cb[0]) + 36
    cta_x0 = W - pad_x - cta_w
    badge_y = 514
    bh = 40

    # Píldora dorada sólida a la derecha para anclar visualmente la esquina inferior derecha
    draw.rounded_rectangle([cta_x0, badge_y, W - pad_x, badge_y + bh], radius=20, fill=(184, 144, 32))
    draw.text((cta_x0 + 18, badge_y + 8), cta_right, font=font_cta, fill=(253, 251, 247))

    # Insignias de recursos disponibles a la izquierda sin chocar con la píldora derecha
    bx = pad_x
    font_badge = _load_font("sans_bold", 18)
    max_badges_x = cta_x0 - 18
    for badge in badges_tuple[:5]:
        bb = draw.textbbox((0, 0), badge, font=font_badge)
        bw = (bb[2] - bb[0]) + 28
        if bx + bw > max_badges_x:
            break
        draw.rounded_rectangle(
            [bx, badge_y, bx + bw, badge_y + bh],
            radius=20,
            fill=(246, 239, 223),
            outline=(208, 187, 128),
            width=2,
        )
        draw.text((bx + 14, badge_y + 9), badge, font=font_badge, fill=(116, 88, 16))
        bx += bw + 10

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


@functools.lru_cache(maxsize=4)
def render_catalog_og_png(total_obras: int = 37) -> bytes:
    """Tarjeta OpenGraph general para la portada o el calendario."""
    return render_song_og_png(
        titulo="Mis Canciones — Felipe Rodríguez",
        kicker=f"Catálogo Musical Litúrgico · {total_obras} Obras",
        autor_linea="Composiciones originales y arreglos corales e instrumentales",
        descripcion="Grabaciones de audio, partituras interactivas en 12 tonalidades, acordes para guitarra y calendario litúrgico chileno.",
        badges_tuple=("Audio MP3", "Partituras 12 Tonos", "Guitarra y Cejillo", "Calendario Chileno"),
        cta_right="Explorar catálogo  →",
    )


def build_song_og_png(obra) -> bytes:
    """Construye los argumentos limpios a partir de una instancia `Cancion` y retorna los bytes PNG."""
    cats = list(obra.categorias or [])
    cat_str = " · ".join(cats) if cats else "Obra Litúrgica"
    if obra.anio:
        cat_str = f"{cat_str} · {obra.anio}"

    partes_autor = []
    if obra.musica:
        partes_autor.append(f"Música: {obra.musica}")
    if obra.arreglo and obra.arreglo != obra.musica:
        partes_autor.append(f"Arreglo: {obra.arreglo}")
    if obra.letra:
        partes_autor.append(f"Texto: {obra.letra}")
    autor_linea = "  ·  ".join(partes_autor[:3])

    badges = []
    if obra.audio:
        dur = getattr(obra, "duracion", None)
        badges.append(f"Audio {dur}" if dur else "Audio MP3")
    if obra.partitura:
        badges.append("Partitura Interactiva")
    if obra.letras_acordes:
        badges.append("Partitura PDF" if obra.tipo_pdf == "partitura" else "Letras y Acordes")
    if obra.youtube_video_embed or obra.youtube_audio_embed:
        badges.append("Video YouTube")
    if obra.letras and obra.letras.get("sincronizada"):
        badges.append("Letra Sincronizada")

    wf = getattr(obra, "waveform", None)
    peaks_tuple = tuple(wf) if wf else None

    return render_song_og_png(
        titulo=obra.titulo,
        kicker=cat_str,
        autor_linea=autor_linea,
        descripcion=(obra.descripcion or "").strip(),
        badges_tuple=tuple(badges),
        cta_right="Escuchar obra  →",
        peaks_tuple=peaks_tuple,
    )
