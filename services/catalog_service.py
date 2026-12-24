"""
Servicio para búsqueda priorizada, filtrado, armado de playlists, clasificación de descargas
y persistencia atómica JSON del catálogo.
"""

import io
import json
import os
import re
from typing import List, Tuple, Optional, Dict, Any
from unidecode import unidecode
from constants import (
    CITA_REGEX,
    MAPEO_LIBROS_BIBLIA,
    ORDEN_LIBROS_BIBLIA,
    ORDENES_PERSONALIZADOS,
)
from models import db, Cancion
from services.tag_service import tag_matches


def resolve_cancion(identifier: str) -> Optional[Cancion]:
    """Resuelve una canción ya sea por su slug legible ('el-tesoro') o por su ID numérico."""
    if not identifier:
        return None
    ident = identifier.strip()
    if ident.isdigit():
        return db.session.get(Cancion, int(ident))
    target_slug = ident.lower()
    for song in Cancion.query.all():
        if song.slug == target_slug:
            return song
    return None


def parse_cita_biblica(texto: Optional[str]) -> Optional[Tuple[float, int, int]]:
    """
    Busca una cita bíblica en un texto y devuelve una tupla para ordenamiento.
    Retorna (orden_libro, capítulo, versículo) o None si no encuentra una cita válida.
    """
    if not texto:
        return None

    match = CITA_REGEX.search(texto.strip())
    if not match:
        return None

    nombre_libro_raw, capitulo_str, versiculo_str = match.groups()
    nombre_libro_limpio = " ".join(unidecode(nombre_libro_raw.strip().lower()).split())

    nombre_canonico = MAPEO_LIBROS_BIBLIA.get(nombre_libro_limpio)
    if not nombre_canonico:
        return None

    orden_libro = ORDEN_LIBROS_BIBLIA.get(nombre_canonico, 999)
    capitulo = int(capitulo_str)
    versiculo = int(versiculo_str) if versiculo_str else 0

    return (orden_libro, capitulo, versiculo)


def normalize_for_sorting(titulo: Optional[str]) -> str:
    """Normaliza el título ignorando acentos, mayúsculas y signos de puntuación."""
    if not titulo:
        return ""
    titulo_normalizado = unidecode(titulo.lower())
    return "".join(c for c in titulo_normalizado if c.isalnum() or c.isspace()).strip()


def normalize_category_name(cat_name: Optional[str]) -> str:
    """Normaliza variaciones tipográficas de categorías principales ('Composición', 'Arreglo', 'todas')."""
    if not cat_name:
        return ""
    c = unidecode(cat_name.lower().strip())
    if c in ('todas', 'all', 'todos'):
        return 'todas'
    if c.startswith('arreglo'):
        return 'Arreglo'
    if c.startswith('composic'):
        return 'Composición'
    return cat_name.strip()


def _extract_lyrics_lines(song: Cancion) -> List[str]:
    letras = song.letras
    if not letras or not isinstance(letras, dict):
        return []
    lineas = letras.get('lineas') or []
    return [(ln.get('text') or '').strip() for ln in lineas if isinstance(ln, dict) and (ln.get('text') or '').strip()]


def _build_match_hint(song: Cancion, tokens: List[str]) -> str:
    """Construye una pista breve explicando dónde coincidió una búsqueda secundaria."""
    def has_any_token(text_val: Optional[str]) -> bool:
        if not text_val:
            return False
        norm = unidecode(text_val.lower())
        return any(tok in norm for tok in tokens)

    # 1. Cita bíblica / autor de letra
    if has_any_token(song.letra):
        return f"Texto: {song.letra}"
    # 2. Verso específico de la letra
    for line in _extract_lyrics_lines(song):
        if has_any_token(line):
            snippet = line if len(line) <= 72 else line[:69] + "…"
            return f"Letra: «{snippet}»"
    # 3. Etiqueta / Lista
    for t in (song.tags or []):
        if has_any_token(t):
            return f"Lista: {t.split(':')[-1].strip()}"
    # 4. Autor / Arreglista / Intérprete
    for label, field in (("Música", song.musica), ("Arreglo", song.arreglo), ("Intérprete", song.interprete), ("Adaptación", song.adaptacion)):
        if has_any_token(field):
            return f"{label}: {field}"
    if has_any_token(song.descripcion):
        desc = song.descripcion
        return desc if len(desc) <= 72 else desc[:69] + "…"
    return "Coincidencia relacionada"


def search_songs(base_songs: List[Cancion], search_query: Optional[str]) -> Tuple[List[Cancion], str]:
    """
    Filtra una lista de canciones priorizando coincidencias en el título primero y
    coincidencias secundarias (letra, cita, autor, etiquetas) después.
    """
    title_matches, related_items, clean_q = search_songs_grouped(base_songs, search_query)
    combined = list(title_matches) + [item['obra'] for item in related_items]
    return combined, clean_q


def search_songs_grouped(
    base_songs: List[Cancion],
    search_query: Optional[str],
) -> Tuple[List[Cancion], List[Dict[str, Any]], str]:
    """
    Separa los resultados de búsqueda en dos niveles:
      1. title_matches: obras cuyo título contiene todos los términos buscados (priorizando prefijos).
      2. related_matches: lista de {'obra': Cancion, 'hint': str} donde coincide en letra, cita, autor o tags.
    """
    if not search_query or not search_query.strip():
        return list(base_songs), [], ""

    clean_query = search_query.strip()
    normalized_search = unidecode(clean_query.lower())
    tokens = [tok for tok in normalized_search.split() if tok]

    title_prefix = []
    title_contains = []
    related_matches = []

    for song in base_songs:
        norm_title = unidecode((song.titulo or "").lower())
        if all(tok in norm_title for tok in tokens):
            if norm_title.startswith(normalized_search) or normalize_for_sorting(song.titulo).startswith(normalized_search):
                title_prefix.append(song)
            else:
                title_contains.append(song)
            continue

        partes = [
            song.titulo,
            song.musica,
            song.letra,
            song.descripcion,
            song.adaptacion,
            song.arreglo,
            song.interprete,
            " ".join(song.tags or []),
            " ".join(_extract_lyrics_lines(song)),
        ]
        haystack = unidecode(" ".join(filter(None, partes)).lower())
        if all(tok in haystack for tok in tokens):
            related_matches.append({
                'obra': song,
                'hint': _build_match_hint(song, tokens),
            })

    return (title_prefix + title_contains), related_matches, clean_query


def _filter_list_by_category(songs: List[Cancion], category_name: str) -> List[Cancion]:
    target_norm = unidecode(normalize_category_name(category_name).lower())
    result = []
    for song in songs:
        song_cats = [unidecode(normalize_category_name(cat).lower()) for cat in (song.categorias or [])]
        if target_norm in song_cats or any(target_norm in c for c in song_cats):
            result.append(song)
    return result


def search_by_category(category_name: str) -> List[Cancion]:
    all_songs = Cancion.query.all()
    return _filter_list_by_category(all_songs, category_name)


def sort_songs(
    songs: List[Cancion],
    sort_by: str = 'cronologico',
    main_category: Optional[str] = None,
) -> List[Cancion]:
    """
    Aplica el criterio de ordenación unificado sobre una lista de canciones:
    - 'canonico': Orden bíblico o litúrgico personalizado según main_category.
    - 'cronologico': Orden descendente por (año, mes, día), con desempate alfabético A-Z.
    - 'alfabetico': Orden alfabético estándar por título normalizado.
    """
    items = list(songs)

    if main_category == "Cantos Bíblicos" and sort_by == 'canonico':
        def get_song_order_biblico(song: Cancion):
            cita_orden = parse_cita_biblica(song.letra)
            if cita_orden:
                return cita_orden
            for tag in (song.tags or []):
                if tag.startswith(main_category + ':'):
                    parts = [p.strip() for p in tag.split(':')]
                    sub_tag = parts[1] if len(parts) > 1 else ''
                    canon_sub = MAPEO_LIBROS_BIBLIA.get(unidecode(sub_tag.lower()), sub_tag)
                    orden_libro = ORDENES_PERSONALIZADOS[main_category].get(canon_sub, 999)
                    return (orden_libro, 0, 0)
            return (999, 0, 0)

        items.sort(key=lambda s: (get_song_order_biblico(s), normalize_for_sorting(s.titulo)))

    elif main_category in ORDENES_PERSONALIZADOS and sort_by == 'canonico':
        orden_categoria = ORDENES_PERSONALIZADOS[main_category]

        def get_song_order(song: Cancion):
            min_order = 999
            for tag in (song.tags or []):
                if tag.startswith(main_category + ':'):
                    parts = [p.strip() for p in tag.split(':')]
                    sub_tag = parts[1] if len(parts) > 1 else ''
                    order = orden_categoria.get(sub_tag, 999)
                    if order < min_order:
                        min_order = order
            return min_order

        items.sort(key=lambda s: (get_song_order(s), normalize_for_sorting(s.titulo)))

    elif sort_by == 'alfabetico':
        items.sort(key=lambda s: normalize_for_sorting(s.titulo))

    else:
        def get_song_order_cronologico(song: Cancion):
            has_date = 0 if song.anio is not None else 1
            anio = -(song.anio or 0)
            mes = -(song.mes or 0)
            dia = -(song.dia or 0)
            return (has_date, anio, mes, dia, normalize_for_sorting(song.titulo))

        items.sort(key=get_song_order_cronologico)

    return items


def _resolve_base_and_sorted(
    context: str,
    tag_name: Optional[str] = None,
    sort_by: Optional[str] = None,
    categoria: Optional[str] = None,
) -> List[Cancion]:
    norm_cat = normalize_category_name(categoria) if categoria else None
    all_songs = Cancion.query.all()

    if context == 'tag' and tag_name:
        base_songs = [s for s in all_songs if tag_matches(tag_name, s.tags)]
        if norm_cat in ('Composición', 'Arreglo'):
            base_songs = _filter_list_by_category(base_songs, norm_cat)
    elif norm_cat in ('Composición', 'Arreglo'):
        base_songs = _filter_list_by_category(all_songs, norm_cat)
    elif norm_cat == 'todas':
        base_songs = all_songs
    elif context == 'composiciones':
        base_songs = _filter_list_by_category(all_songs, 'Composición')
    elif context == 'arreglos':
        base_songs = _filter_list_by_category(all_songs, 'Arreglo')
    elif context in ('todos', 'index'):
        base_songs = all_songs
    else:
        base_songs = all_songs

    main_category = tag_name.split(':')[0].strip() if (context == 'tag' and tag_name) else None
    effective_sort = sort_by
    if not effective_sort or effective_sort not in ('canonico', 'cronologico', 'alfabetico'):
        if context == 'tag' and main_category in ORDENES_PERSONALIZADOS:
            effective_sort = 'canonico'
        else:
            effective_sort = 'cronologico'

    return sort_songs(base_songs, sort_by=effective_sort, main_category=main_category)


def get_playlist_songs(
    context: str,
    tag_name: Optional[str] = None,
    search_query: Optional[str] = None,
    sort_by: Optional[str] = None,
    categoria: Optional[str] = None,
) -> List[Cancion]:
    """Reconstruye la lista plana de canciones (priorizando títulos si hay búsqueda)."""
    ordered = _resolve_base_and_sorted(context, tag_name=tag_name, sort_by=sort_by, categoria=categoria)
    if search_query and search_query.strip():
        matched, _ = search_songs(ordered, search_query)
        return matched
    return ordered


def get_playlist_songs_grouped(
    context: str,
    tag_name: Optional[str] = None,
    search_query: Optional[str] = None,
    sort_by: Optional[str] = None,
    categoria: Optional[str] = None,
) -> Tuple[List[Cancion], List[Dict[str, Any]]]:
    """
    Igual que get_playlist_songs, pero cuando hay búsqueda activa retorna por separado
    (coincidencias_en_titulo, coincidencias_relacionadas_con_snippet).
    """
    ordered = _resolve_base_and_sorted(context, tag_name=tag_name, sort_by=sort_by, categoria=categoria)
    if search_query and search_query.strip():
        title_matches, related_matches, _ = search_songs_grouped(ordered, search_query)
        return title_matches, related_matches
    return ordered, []


_VOCAL_KEYWORDS = ('soprano', 'alto', 'contralto', 'tenor', 'bajo', 'solista', 'trío', 'trio', 'coro', 'voz', 'voces', 'mujeres', 'hombres', 'barítono', 'baritono')
_INSTRUMENT_OVERRIDE_KEYWORDS = ('eléctrico', 'electrico', 'contrabajo', 'saxofón', 'saxofon', 'flauta', 'clarinete', 'trombón', 'trombon', 'trompeta')


def classify_song_downloads(obra: Cancion) -> Dict[str, Any]:
    """
    Organiza todos los archivos de una obra en grupos semánticos claros y sin colisiones:
      - esenciales: Audio Master MP3 + PDF Principal (Partitura General o Letras y Acordes)
      - guiones: Reducciones / Arreglos generales (Coral, Vocal, Instrumental, Órgano y Coro...)
      - particellas_voces: Particellas individuales vocales (Soprano, Alto, Tenor, Bajo, Solistas...)
      - particellas_instrumentos: Particellas individuales instrumentales (Violín, Clarinete, Guitarra...)
      - digitales: Archivos técnicos de ensayo o edición (MIDI, MusicXML/MXL)
    """
    esenciales = []
    guiones = []
    particellas_voces = []
    particellas_instrumentos = []
    digitales = []
    allowed_paths = set()

    if obra.audio:
        allowed_paths.add(obra.audio)
        esenciales.append({
            'nombre': 'Grabación de Audio (MP3)',
            'subtitulo': 'Audio principal',
            'archivo': obra.audio,
            'icono': '🎵',
            'shareable': True,
        })

    # Identificar PDF general principal (evitando duplicarlo si ya viene primero en descargas)
    main_pdf = obra.letras_acordes
    if main_pdf:
        allowed_paths.add(main_pdf)
        es_partitura = (obra.tipo_pdf == 'partitura')
        esenciales.append({
            'nombre': 'Partitura General Completa (PDF)' if es_partitura else 'Letras y Acordes (PDF)',
            'subtitulo': 'Partitura lista para imprimir' if es_partitura else 'Hoja de canto y guitarra',
            'archivo': main_pdf,
            'icono': '🎼' if es_partitura else '📄',
            'shareable': True,
        })

    for doc in (obra.descargas or []):
        arch = doc.get('archivo')
        nombre = (doc.get('nombre') or '').strip()
        if not arch:
            continue
        allowed_paths.add(arch)
        if main_pdf and arch == main_pdf:
            continue

        norm_lower = nombre.lower()
        if arch.lower().endswith(('.mxl', '.musicxml', '.xml')):
            digitales.append({
                'nombre': nombre,
                'archivo': arch,
                'icono': '🎼',
                'shareable': False,
            })
            continue

        if norm_lower.startswith('particella'):
            short_label = re.sub(r'^particella\s+', '', nombre, flags=re.IGNORECASE)
            short_label = re.sub(r'\s*\(pdf\)\s*$', '', short_label, flags=re.IGNORECASE).strip()
            # 'Bajo Eléctrico', 'Contrabajos' y 'Saxofón Alto/Tenor' son instrumentos aunque contengan palabras vocales
            lbl_low = short_label.lower()
            is_vocal = any(k in lbl_low for k in _VOCAL_KEYWORDS) and not any(k in lbl_low for k in _INSTRUMENT_OVERRIDE_KEYWORDS)
            item = {
                'nombre': short_label,
                'nombre_completo': nombre,
                'archivo': arch,
                'icono': '🎤' if is_vocal else '🎻',
                'shareable': True,
            }
            if is_vocal:
                particellas_voces.append(item)
            else:
                particellas_instrumentos.append(item)
        else:
            # Si no había main_pdf y este es 'Partitura General Completa (PDF)', subirlo a esenciales
            if not main_pdf and 'general completa' in norm_lower:
                main_pdf = arch
                esenciales.append({
                    'nombre': nombre,
                    'subtitulo': 'Partitura lista para imprimir',
                    'archivo': arch,
                    'icono': '🎼',
                    'shareable': True,
                })
            else:
                guiones.append({
                    'nombre': nombre,
                    'archivo': arch,
                    'icono': '📑',
                    'shareable': True,
                })

    if obra.midi:
        allowed_paths.add(obra.midi)
        digitales.append({
            'nombre': 'Pista MIDI (.mid)',
            'subtitulo': 'Secuencia digital de notas',
            'archivo': obra.midi,
            'icono': '🎹',
            'shareable': False,
        })

    if obra.partitura:
        allowed_paths.add(obra.partitura)
        ext_label = 'MXL' if obra.partitura.lower().endswith('.mxl') else 'MusicXML'
        digitales.append({
            'nombre': f'Partitura Editable ({ext_label})',
            'subtitulo': 'Para MuseScore / Finale / Dorico',
            'archivo': obra.partitura,
            'icono': '💻',
            'shareable': False,
        })

    has_any = bool(esenciales or guiones or particellas_voces or particellas_instrumentos or digitales)
    return {
        'has_any': has_any,
        'esenciales': esenciales,
        'guiones': guiones,
        'particellas_voces': particellas_voces,
        'particellas_instrumentos': particellas_instrumentos,
        'has_particellas': bool(particellas_voces or particellas_instrumentos),
        'digitales': digitales,
        'allowed_paths': allowed_paths,
    }


def write_catalog_json_atomic(canciones: List[Cancion], json_path: str = 'data.json') -> None:
    """Escribe el catálogo completo en data.json de manera atómica."""
    ordered = sorted(canciones, key=lambda c: c.id)
    payload = [c.to_catalog_dict() for c in ordered]
    tmp_path = f"{json_path}.tmp"
    content = json.dumps(payload, ensure_ascii=False, indent=4) + "\n"
    with io.open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    os.replace(tmp_path, json_path)
