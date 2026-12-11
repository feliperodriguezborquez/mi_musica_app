"""
Servicio para la gestión y navegación de etiquetas jerárquicas multinivel.
"""

from collections import defaultdict
from typing import List, Dict, Tuple, Any, Set, Optional
from unidecode import unidecode
from constants import ORDENES_PERSONALIZADOS, MAPEO_LIBROS_BIBLIA


def _norm_tag(value: str) -> str:
    """Normaliza una etiqueta ignorando espacios y mayúsculas/tildes para comparación robusta."""
    return unidecode((value or "").replace(" ", "").lower())


def tag_matches(tag_pattern: str, song_tags: List[str]) -> bool:
    """
    Determina si una canción coincide con una etiqueta o categoría padre.

    Soporta coincidencia exacta (ej: 'Cantos Bíblicos: Salmos') o por prefijo jerárquico
    (ej: una canción con 'Cantos Bíblicos: Salmos: Salmos Penitenciales' coincide tanto
    con 'Cantos Bíblicos' como con 'Cantos Bíblicos: Salmos').
    """
    if not tag_pattern or not song_tags:
        return False

    normalized_pattern = _norm_tag(tag_pattern)
    prefix_pattern = normalized_pattern + ":"

    for t in song_tags:
        if not t:
            continue
        norm_t = _norm_tag(t)
        if norm_t == normalized_pattern or norm_t.startswith(prefix_pattern):
            return True

    return False


def _subtag_sort_key(main_category: str, sub_name: str):
    """Clave de ordenación para una subetiqueta dentro de una categoría principal."""
    norm_alpha = unidecode(sub_name.lower())
    if main_category in ORDENES_PERSONALIZADOS:
        orden = ORDENES_PERSONALIZADOS[main_category]
        if main_category == "Cantos Bíblicos":
            canon_name = MAPEO_LIBROS_BIBLIA.get(unidecode(sub_name.lower()), sub_name)
            return (orden.get(canon_name, 999), norm_alpha)
        return (orden.get(sub_name, 999), norm_alpha)
    return (0, norm_alpha)


def build_hierarchical_tags(
    tags_set: Set[str],
    all_songs: Optional[list] = None,
) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]]]:
    """
    Construye la estructura de etiquetas para la página /listas.

    Retorna:
      - simple_tags: Lista ordenada de etiquetas planas (sin ':' en su nombre).
      - hierarchical_tags: Diccionario de categorías principales hacia una lista de subcategorías
        ordenadas, donde cada subcategoría puede contener hijos (sub-subcategorías) y conteos.
    """
    simple_tags = sorted([t for t in tags_set if ':' not in t], key=lambda x: unidecode(x.lower()))

    def count_for(tag_str: str) -> int:
        if not all_songs:
            return 0
        return sum(1 for s in all_songs if tag_matches(tag_str, s.tags))

    cat_tree = defaultdict(dict)
    for tag in tags_set:
        if ':' not in tag:
            continue
        parts = [p.strip() for p in tag.split(':')]
        cat = parts[0]
        if len(parts) > 1:
            sub = parts[1]
            sub_full = f"{cat}: {sub}"
            if sub not in cat_tree[cat]:
                cat_tree[cat][sub] = {
                    'name': sub,
                    'full_tag': sub_full,
                    'count': count_for(sub_full),
                    'children': {},
                }
            if len(parts) > 2:
                subsub = parts[2]
                subsub_full = f"{cat}: {sub}: {subsub}"
                if subsub not in cat_tree[cat][sub]['children']:
                    cat_tree[cat][sub]['children'][subsub] = {
                        'name': subsub,
                        'full_tag': subsub_full,
                        'count': count_for(subsub_full),
                    }

    hierarchical_tags = {}
    for cat in sorted(cat_tree.keys(), key=lambda x: unidecode(x.lower())):
        subs_dict = cat_tree[cat]
        sorted_subs = sorted(subs_dict.values(), key=lambda item: _subtag_sort_key(cat, item['name']))
        for sub_item in sorted_subs:
            sub_item['children'] = sorted(
                sub_item['children'].values(),
                key=lambda c: unidecode(c['name'].lower()),
            )
        hierarchical_tags[cat] = sorted_subs

    return simple_tags, hierarchical_tags


def build_tag_counts(tags_list: List[str], all_songs: list) -> Dict[str, int]:
    """Calcula el número de obras asociadas a cada etiqueta o categoría raíz dada."""
    return {t: sum(1 for s in all_songs if tag_matches(t, s.tags)) for t in tags_list}


def build_breadcrumbs(tag_name: str) -> List[Dict[str, str]]:
    """
    Genera la secuencia de migas de pan para una etiqueta jerárquica.
    """
    if not tag_name:
        return []

    breadcrumbs = []
    crumbs_accum = []
    for part in [p.strip() for p in tag_name.split(':')]:
        crumbs_accum.append(part)
        breadcrumbs.append({
            'name': part,
            'tag_name': ": ".join(crumbs_accum),
        })

    return breadcrumbs


def get_child_tags(tag_name: str, all_songs: list) -> List[Dict[str, Any]]:
    """
    Obtiene las subetiquetas hijas inmediatas de la etiqueta actual ordenadas canónica o
    alfabéticamente para mostrarlas como filtros directos en la cabecera de la vista de tag.
    """
    if not tag_name:
        return []

    child_tags = []
    seen_child_tags = set()
    normalized_tag_name = _norm_tag(tag_name)
    norm_prefix = normalized_tag_name + ":"
    tag_parts = [p.strip() for p in tag_name.split(':')]
    cur_parts_count = len(tag_parts)
    main_category = tag_parts[0]

    for song in all_songs:
        for t in (song.tags or []):
            if not t:
                continue
            norm_t = _norm_tag(t)
            if norm_t.startswith(norm_prefix):
                t_parts = [p.strip() for p in t.split(':')]
                if len(t_parts) > cur_parts_count:
                    child_full_tag = ": ".join(t_parts[:cur_parts_count + 1])
                    child_name = t_parts[cur_parts_count]
                    norm_child_key = _norm_tag(child_full_tag)
                    if norm_child_key not in seen_child_tags:
                        seen_child_tags.add(norm_child_key)
                        child_tags.append({
                            'name': child_name,
                            'full_tag': child_full_tag,
                            'count': sum(1 for s in all_songs if tag_matches(child_full_tag, s.tags)),
                        })

    if cur_parts_count == 1:
        child_tags.sort(key=lambda item: _subtag_sort_key(main_category, item['name']))
    else:
        child_tags.sort(key=lambda item: unidecode(item['name'].lower()))

    return child_tags


def process_song_tags(tags: List[str]) -> List[Dict[str, Any]]:
    """
    Desglosa las etiquetas de una canción para generar los botones de navegación
    en la ficha de la obra, evitando duplicar categorías padres.
    """
    if not tags:
        return []

    processed_tags = []
    seen_tags = set()

    for tag in tags:
        if not tag or not tag.strip():
            continue
        parts = [p.strip() for p in tag.split(':')]
        accum = []
        for idx, p in enumerate(parts):
            accum.append(p)
            tag_path = ": ".join(accum)
            norm_key = _norm_tag(tag_path)
            if norm_key not in seen_tags:
                seen_tags.add(norm_key)
                processed_tags.append({
                    'tag_name': tag_path,
                    'label': p,
                    'is_root': (idx == 0 and len(parts) > 1),
                })

    return processed_tags
