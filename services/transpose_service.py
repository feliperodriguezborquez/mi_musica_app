"""
Servicio de transposición musical de 12 tonalidades:
1. Transposición rápida y enarmónicamente limpia de archivos MusicXML / MXL (ElementTree).
2. Extracción de hojas de Letras y Acordes desde PDF y motor de transposición / notación / cejillo en cliente y servidor.
"""

import functools
import gzip
import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Tuple, List, Optional, Any

_CACHE_DIR = Path(__file__).resolve().parent.parent / 'instance' / 'transpose_cache'

# Semitonos naturales desde Do (C=0, D=2, E=4, F=5, G=7, A=9, B=11)
STEP_TO_PC = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
STEPS = ['C', 'D', 'E', 'F', 'G', 'A', 'B']
STEP_INDEX = {s: i for i, s in enumerate(STEPS)}

# Posición en el círculo de quintas de una tonalidad mayor para cada clase de altura (0..11),
# eligiendo siempre entre -6 y +6 alteraciones.
PC_TO_FIFTHS = {
    0:  0,   # C  (0)
    1: -5,   # Db (5b) en vez de C# (7#)
    2:  2,   # D  (2#)
    3: -3,   # Eb (3b)
    4:  4,   # E  (4#)
    5: -1,   # F  (1b)
    6:  6,   # F# (6#)
    7:  1,   # G  (1#)
    8: -4,   # Ab (4b)
    9:  3,   # A  (3#)
    10: -2,  # Bb (2b)
    11:  5,  # B  (5#)
}

# Tónica mayor (step_idx 0..6, pc 0..11) asociada a cada valor de <fifths> (-7..+7)
FIFTHS_TO_TONIC: Dict[int, Tuple[int, int]] = {
    -7: (0, 11),  # Cb
    -6: (4, 6),   # Gb
    -5: (1, 1),   # Db
    -4: (5, 8),   # Ab
    -3: (2, 3),   # Eb
    -2: (6, 10),  # Bb
    -1: (3, 5),   # F
     0: (0, 0),   # C
     1: (4, 7),   # G
     2: (1, 2),   # D
     3: (5, 9),   # A
     4: (2, 4),   # E
     5: (6, 11),  # B
     6: (3, 6),   # F#
     7: (0, 1),   # C#
}

SHARP_ORDER = ['F', 'C', 'G', 'D', 'A', 'E', 'B']
FLAT_ORDER = ['B', 'E', 'A', 'D', 'G', 'C', 'F']

ALTER_TO_ACCIDENTAL = {
    -2: 'flat-flat',
    -1: 'flat',
     0: 'natural',
     1: 'sharp',
     2: 'double-sharp',
}

_AFTER_ACCIDENTAL_TAGS = {
    'time-modification', 'stem', 'notehead', 'notehead-text',
    'staff', 'beam', 'notations', 'lyric', 'play',
}


def _key_signature_alters(fifths: int) -> Dict[str, int]:
    """Mapa {step: alter} que impone la armadura activa (<fifths>)."""
    alters = {s: 0 for s in STEPS}
    if fifths > 0:
        for s in SHARP_ORDER[:min(7, fifths)]:
            alters[s] = 1
    elif fifths < 0:
        for s in FLAT_ORDER[:min(7, -fifths)]:
            alters[s] = -1
    return alters


def _compute_diatonic_shift(orig_fifths: int, semitones: int) -> Tuple[int, int, int]:
    """
    Dado el <fifths> escrito original de una parte y un desplazamiento en semitonos (-12..+12),
    calcula (new_fifths, delta_diatonic_steps, semitones) garantizando que la nueva
    armadura quede limpia dentro de [-6, +6] alteraciones.
    """
    orig_fifths_clamped = max(-7, min(7, orig_fifths))
    orig_step_idx, orig_pc = FIFTHS_TO_TONIC[orig_fifths_clamped]
    target_pc = (orig_pc + semitones) % 12
    new_fifths = PC_TO_FIFTHS[target_pc]
    new_step_idx, _ = FIFTHS_TO_TONIC[new_fifths]

    if semitones >= 0:
        raw_step_diff = (new_step_idx - orig_step_idx) % 7
        up_nat_semi = (STEP_TO_PC[STEPS[new_step_idx]] - STEP_TO_PC[STEPS[orig_step_idx]]) % 12
        target_mod = semitones % 12
        diff = target_mod - up_nat_semi
        if diff > 6:
            raw_step_diff += 7
        elif diff < -6 and raw_step_diff >= 7:
            raw_step_diff -= 7
        delta_steps = raw_step_diff + (semitones // 12) * 7
    else:
        neg_semi = -semitones
        target_mod = neg_semi % 12
        down_step_diff = (orig_step_idx - new_step_idx) % 7
        down_nat_semi = (STEP_TO_PC[STEPS[orig_step_idx]] - STEP_TO_PC[STEPS[new_step_idx]]) % 12
        diff = target_mod - down_nat_semi
        if diff > 6:
            down_step_diff += 7
        delta_steps = -(down_step_diff + (neg_semi // 12) * 7)

    return new_fifths, delta_steps, semitones


def _transpose_step_alter_octave(step: str, alter: float, octave: int, delta_steps: int, semitones: int) -> Tuple[str, int, int]:
    """Transpone una nota (step, alter, octave) conservando exactitud interválica y enarmónica."""
    int_alter = int(round(alter))
    orig_midi = (octave + 1) * 12 + STEP_TO_PC[step] + int_alter
    target_midi = orig_midi + semitones

    orig_abs_diatonic = octave * 7 + STEP_INDEX[step]
    new_abs_diatonic = orig_abs_diatonic + delta_steps
    new_octave, new_step_idx = divmod(new_abs_diatonic, 7)
    new_step = STEPS[new_step_idx]

    natural_midi = (new_octave + 1) * 12 + STEP_TO_PC[new_step]
    new_alter = target_midi - natural_midi

    # Si una nota cromática extrema excediera doble sostenido/bemol (|alter| > 2), re-deletrear limpiamente
    if new_alter > 2 or new_alter < -2:
        pc = target_midi % 12
        new_octave = (target_midi // 12) - 1
        clean_map = {
            0: ('C', 0), 1: ('D', -1), 2: ('D', 0), 3: ('E', -1),
            4: ('E', 0), 5: ('F', 0),  6: ('F', 1), 7: ('G', 0),
            8: ('A', -1), 9: ('A', 0), 10: ('B', -1), 11: ('B', 0),
        }
        new_step, new_alter = clean_map[pc]

    return new_step, new_alter, new_octave


def _insert_accidental_element(note_el: ET.Element, acc_str: str) -> None:
    """Inserta <accidental> respetando el orden del esquema MusicXML (después de type/dot)."""
    acc_el = ET.Element('accidental')
    acc_el.text = acc_str
    children = list(note_el)
    last_type_or_dot = -1
    first_after = None
    for idx, ch in enumerate(children):
        if ch.tag in ('type', 'dot'):
            last_type_or_dot = idx
        elif ch.tag in _AFTER_ACCIDENTAL_TAGS and first_after is None:
            first_after = idx
    if last_type_or_dot >= 0:
        note_el.insert(last_type_or_dot + 1, acc_el)
    elif first_after is not None:
        note_el.insert(first_after, acc_el)
    else:
        note_el.append(acc_el)


def _load_musicxml_bytes(score_path: Path) -> bytes:
    if score_path.suffix.lower() == '.mxl':
        with zipfile.ZipFile(score_path, 'r') as zf:
            candidates = [
                n for n in zf.namelist()
                if (n.endswith('.xml') or n.endswith('.musicxml')) and not n.startswith('META-INF')
            ]
            if not candidates:
                raise ValueError(f"MXL vacío: {score_path}")
            return zf.read(candidates[0])
    return score_path.read_bytes()


@functools.lru_cache(maxsize=140)
def get_transposed_musicxml_gzip(score_abs_path: str, mtime: float, semitones: int) -> bytes:
    """
    Retorna el MusicXML transpuesto comprimido con gzip, usando caché persistente en disco
    (`instance/transpose_cache/`) para respuestas < 2 ms en las 12 tonalidades.
    """
    key_raw = f"v2|{Path(score_abs_path).name}|{mtime:.3f}|{semitones}"
    digest = hashlib.sha1(key_raw.encode('utf-8')).hexdigest()[:20]
    cache_file = _CACHE_DIR / f"{digest}_{semitones:+d}.xml.gz"

    if cache_file.is_file():
        return cache_file.read_bytes()

    xml_bytes = _compute_transposed_musicxml_raw(score_abs_path, semitones)
    gz_bytes = gzip.compress(xml_bytes, compresslevel=6)
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp_file = cache_file.with_suffix('.tmp')
        tmp_file.write_bytes(gz_bytes)
        tmp_file.replace(cache_file)
    except OSError:
        pass
    return gz_bytes


@functools.lru_cache(maxsize=64)
def get_transposed_musicxml(score_abs_path: str, mtime: float, semitones: int) -> bytes:
    """Retorna los bytes UTF-8 descomprimidos del MusicXML transpuesto `semitones` semitonos."""
    return gzip.decompress(get_transposed_musicxml_gzip(score_abs_path, mtime, semitones))


def _compute_transposed_musicxml_raw(score_abs_path: str, semitones: int) -> bytes:
    """Cálculo XML interno de transposición enarmónicamente limpia."""
    raw_bytes = _load_musicxml_bytes(Path(score_abs_path))
    if semitones == 0:
        return raw_bytes

    root = ET.fromstring(raw_bytes)

    for part in root.findall('part'):
        current_fifths = 0
        _, delta_steps, _ = _compute_diatonic_shift(0, semitones)
        key_alters = _key_signature_alters(0)

        for measure in part.findall('measure'):
            # Estado de alteraciones activas dentro del compás {(staff, step, octave): alter}
            measure_alters: Dict[Tuple[str, str, int], int] = {}

            for el in measure:
                if el.tag == 'attributes':
                    for key_el in el.findall('key'):
                        fifths_el = key_el.find('fifths')
                        if fifths_el is not None and (fifths_el.text or '').strip().lstrip('-').isdigit():
                            orig_f = int(fifths_el.text.strip())
                            new_f, delta_steps, _ = _compute_diatonic_shift(orig_f, semitones)
                            fifths_el.text = str(new_f)
                            current_fifths = new_f
                            key_alters = _key_signature_alters(current_fifths)
                            measure_alters.clear()

                elif el.tag == 'harmony':
                    for tag_prefix in ('root', 'bass'):
                        parent_h = el.find(tag_prefix)
                        if parent_h is not None:
                            st_el = parent_h.find(f'{tag_prefix}-step')
                            al_el = parent_h.find(f'{tag_prefix}-alter')
                            if st_el is not None and st_el.text in STEP_TO_PC:
                                cur_alt = float(al_el.text) if (al_el is not None and al_el.text) else 0.0
                                n_step, n_alt, _ = _transpose_step_alter_octave(
                                    st_el.text.strip(), cur_alt, 4, delta_steps, semitones
                                )
                                st_el.text = n_step
                                if n_alt == 0:
                                    if al_el is not None:
                                        parent_h.remove(al_el)
                                else:
                                    if al_el is None:
                                        al_el = ET.SubElement(parent_h, f'{tag_prefix}-alter')
                                    al_el.text = str(n_alt)

                elif el.tag == 'note':
                    pitch_el = el.find('pitch')
                    if pitch_el is None:
                        continue
                    step_el = pitch_el.find('step')
                    oct_el = pitch_el.find('octave')
                    if step_el is None or oct_el is None or step_el.text not in STEP_TO_PC:
                        continue

                    alter_el = pitch_el.find('alter')
                    orig_alter = float(alter_el.text) if (alter_el is not None and alter_el.text) else 0.0
                    orig_oct = int(oct_el.text.strip())
                    staff_num = (el.findtext('staff') or '1').strip()

                    new_step, new_alter, new_oct = _transpose_step_alter_octave(
                        step_el.text.strip(), orig_alter, orig_oct, delta_steps, semitones
                    )
                    step_el.text = new_step
                    oct_el.text = str(new_oct)

                    if new_alter == 0:
                        if alter_el is not None:
                            pitch_el.remove(alter_el)
                    else:
                        if alter_el is None:
                            alter_el = ET.Element('alter')
                            pitch_el.insert(1, alter_el)
                        alter_el.text = str(new_alter)

                    # Actualizar <accidental> visual coherentemente con la nueva armadura y el compás
                    m_key = (staff_num, new_step, new_oct)
                    expected_alter = measure_alters.get(m_key, key_alters.get(new_step, 0))
                    acc_el = el.find('accidental')
                    is_tied_stop = any(t.get('type') == 'stop' for t in el.findall('tie'))

                    if new_alter != expected_alter and not is_tied_stop:
                        acc_str = ALTER_TO_ACCIDENTAL.get(new_alter)
                        if acc_str:
                            if acc_el is not None:
                                acc_el.text = acc_str
                            else:
                                _insert_accidental_element(el, acc_str)
                        measure_alters[m_key] = new_alter
                    else:
                        if acc_el is not None:
                            el.remove(acc_el)

    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


# ============================================================
# EXTRACCIÓN DE HOJAS DE LETRAS Y ACORDES DESDE PDF (GUITARRA)
# ============================================================
_CHORD_TOKEN_RE = re.compile(
    r'^(?:'
    r'[xX]\d{1,2}'  # Multiplicadores de repetición como x2, x3
    r'|'
    r'(?:Do|Re|Mi|Fa|Sol|La|Si|do|re|mi|fa|sol|la|si|[A-G])'
    r'(?:#|b|♯|♭)?'
    r'(?:m|maj|min|dim|aug|sus|add|M|\+|°|ø)?'
    r'(?:\d{0,2})'
    r'(?:(?:#|b|add|sus|no|maj|dim)\d{0,2})*'
    r'(?:/(?:Do|Re|Mi|Fa|Sol|La|Si|do|re|mi|fa|sol|la|si|[A-G])(?:#|b|♯|♭)?)?'
    r')$'
)

_SECTION_LABEL_RE = re.compile(
    r'^(?:Intro|Introducci[óo]n|Estrofa(?:\s*\d+)?|Coro|Estribillo|Post\s*coro|Pre\s*coro|Puente|Final|Coda|Interludio)\s*:?\s*$',
    re.IGNORECASE,
)


def _is_chord_token(tok: str) -> bool:
    cleaned = tok.strip('()[]{}|,;—–-')
    if not cleaned:
        return False
    return bool(_CHORD_TOKEN_RE.match(cleaned))


def is_chord_line(line: str, is_smaller_font: bool = False) -> bool:
    """Detecta si una línea de texto extraída de un PDF corresponde a acordes."""
    stripped = line.strip()
    if not stripped:
        return False
    cleaned = re.sub(
        r'^(?:Intro|Introducci[óo]n|Estrofa(?:\s*\d+)?|Coro|Estribillo|Post\s*coro|Pre\s*coro|Puente|Final|Coda|Interludio)\s*:\s*',
        '',
        stripped,
        flags=re.IGNORECASE,
    )
    tokens = [t.strip('()[]{}|,;') for t in cleaned.split() if t.strip('()[]{}|,;')]
    if not tokens:
        return False
    chord_matches = sum(1 for tok in tokens if _is_chord_token(tok))
    ratio = chord_matches / len(tokens)

    # Si viene en tipografía más pequeña (10.7pt / 12pt frente a 13.3pt / 14.7pt de la letra), basta >= 65%
    if is_smaller_font and ratio >= 0.65:
        return True
    if len(tokens) >= 4:
        return ratio >= 0.75
    return chord_matches == len(tokens) and not stripped.endswith(('.', ',', ';', '?', '!'))


@functools.lru_cache(maxsize=48)
def extract_chord_sheet_from_pdf(pdf_abs_path: str, mtime: float) -> Optional[Dict[str, Any]]:
    """
    Extrae la hoja de Letras y Acordes respetando coordenadas reales (x, y) del PDF:
    - Separa limpiamente hojas diagramadas a 2 columnas sin entrelazar estrofas con el coro.
    - Distingue líneas de acordes por tamaño tipográfico + gramática musical.
    - Detecta saltos de estrofa por distancia vertical (Δy), indicación de cejillo original y reflexión final.
    """
    from pypdf import PdfReader

    path = Path(pdf_abs_path)
    if not path.is_file():
        return None

    reader = PdfReader(str(path))
    raw_fragments: List[Tuple[int, float, float, float, str]] = []

    for pno, page in enumerate(reader.pages):
        def _visitor(text, cm, tm, _fd, fs, _p=pno):
            raw_t = (text or '').strip('\r\n')
            if not raw_t.strip():
                return
            xp = round(float(cm[0] * tm[4] + cm[2] * tm[5] + cm[4]), 1)
            yp = round(float(cm[1] * tm[4] + cm[3] * tm[5] + cm[5]), 1)
            raw_fragments.append((_p, xp, yp, round(float(fs), 1), raw_t.strip()))

        page.extract_text(visitor_text=_visitor)

    if not raw_fragments:
        return None

    # Determinar tamaños de fuente predominantes (letra vs acordes)
    all_sizes = sorted({fs for _, _, _, fs, _ in raw_fragments if fs > 6})
    lyric_body_size = max(all_sizes) if len(all_sizes) <= 2 else sorted(
        all_sizes,
        key=lambda s: sum(1 for _, _, _, fs, _ in raw_fragments if abs(fs - s) < 0.4),
        reverse=True,
    )[0]

    # Segmentar el flujo en columnas lógicas: cada vez que en la misma página `y` salta hacia arriba (> 60pt)
    # y `x` pasa a la mitad derecha (> 260pt), comienza la columna derecha.
    raw_columns: List[List[Tuple[int, float, float, float, str]]] = [[]]
    has_two_columns = False

    for idx, frag in enumerate(raw_fragments):
        pno, xp, yp, fs, txt = frag
        if idx > 0:
            prev_pno, _prev_x, prev_y, _prev_fs, _prev_t = raw_fragments[idx - 1]
            if pno == prev_pno and (yp - prev_y) > 60 and xp > 260:
                has_two_columns = True
                raw_columns.append([])
            elif pno != prev_pno:
                # Nueva página: mantener flujo secuencial en nueva columna lógica
                raw_columns.append([])
        raw_columns[-1].append(frag)

    columns_out: List[List[Dict[str, Any]]] = []
    flat_lines: List[Dict[str, Any]] = []
    reflexion_lines: List[str] = []
    in_reflexion = False
    has_any_chords = False
    orig_capo: Optional[int] = None
    first_title_skipped = False

    for col_idx, col_frags in enumerate(raw_columns):
        if not col_frags:
            continue

        # Agrupar fragmentos en líneas visuales por coordenada Y dentro de esta columna
        visual_rows: List[Dict[str, Any]] = []
        for pno, xp, yp, fs, txt in col_frags:
            if visual_rows and abs(yp - visual_rows[-1]['y']) <= 3.6 and pno == visual_rows[-1]['pno']:
                visual_rows[-1]['items'].append((xp, fs, txt))
            else:
                visual_rows.append({'pno': pno, 'y': yp, 'items': [(xp, fs, txt)]})

        col_lines: List[Dict[str, Any]] = []
        prev_content_y: Optional[float] = None

        for row in visual_rows:
            items_sorted = sorted(row['items'], key=lambda it: it[0])
            line_text = ' '.join(it[2] for it in items_sorted).strip()
            line_text = re.sub(r'\s+([,.;:?!])', r'\1', line_text)
            if not line_text:
                continue

            avg_fs = sum(it[1] for it in items_sorted) / len(items_sorted)
            min_x = items_sorted[0][0]
            is_smaller = avg_fs < (lyric_body_size - 1.0)

            # Saltar título centrado inicial en la primera columna
            if col_idx == 0 and not first_title_skipped:
                first_title_skipped = True
                if min_x > 140 and not is_chord_line(line_text, is_smaller):
                    continue

            # Detectar encabezado "Letra ... y acordes (cejillo N):"
            if re.match(r'^letra\b.*acordes', line_text, flags=re.IGNORECASE):
                m_capo = re.search(r'cejillo\s*(\d+)', line_text, flags=re.IGNORECASE)
                if m_capo:
                    orig_capo = int(m_capo.group(1))
                continue

            # Detectar bloque "Reflexión:"
            if re.match(r'^reflexi[óo]n\s*:', line_text, flags=re.IGNORECASE):
                in_reflexion = True
                cleaned_ref = re.sub(r'^reflexi[óo]n\s*:\s*', '', line_text, flags=re.IGNORECASE).strip()
                if cleaned_ref:
                    reflexion_lines.append(cleaned_ref)
                continue

            if in_reflexion:
                reflexion_lines.append(line_text)
                continue

            # Insertar salto de estrofa si hay separación vertical amplia respecto de la línea previa
            if prev_content_y is not None and (prev_content_y - row['y']) > 21.5:
                if col_lines and col_lines[-1]['type'] != 'blank':
                    col_lines.append({'type': 'blank', 'text': ''})
            prev_content_y = row['y']

            # Caso especial (ej. Cristo en Todas las Almas): letra a la izquierda (x < 280) y acordes a la derecha (x >= 280) en la misma fila Y
            if not has_two_columns:
                left_tokens = [it[2] for it in items_sorted if it[0] < 285]
                right_tokens = [it[2] for it in items_sorted if it[0] >= 285]
                if left_tokens and right_tokens:
                    left_str = ' '.join(left_tokens).strip()
                    right_str = ' '.join(right_tokens).strip()
                    if not is_chord_line(left_str, False) and is_chord_line(right_str, True):
                        has_any_chords = True
                        col_lines.append({'type': 'chords', 'text': right_str})
                        col_lines.append({'type': 'lyric', 'text': left_str})
                        continue

            if _SECTION_LABEL_RE.match(line_text):
                col_lines.append({'type': 'section', 'text': line_text})
            elif is_chord_line(line_text, is_smaller):
                has_any_chords = True
                # Separar acordes con doble espacio limpio para lectura clara
                clean_chords = '  '.join(it[2] for it in items_sorted)
                col_lines.append({'type': 'chords', 'text': clean_chords})
            else:
                col_lines.append({'type': 'lyric', 'text': line_text})

        while col_lines and col_lines[-1]['type'] == 'blank':
            col_lines.pop()

        if col_lines:
            columns_out.append(col_lines)
            if flat_lines:
                flat_lines.append({'type': 'blank', 'text': ''})
            flat_lines.extend(col_lines)

    if not flat_lines:
        return None

    # Si hay más de 2 bloques por páginas múltiples, consolidar en 2 columnas visuales equilibradas o lista secuencial
    display_columns: List[List[Dict[str, Any]]] = []
    if has_two_columns and len(columns_out) >= 2:
        col_left = columns_out[0]
        col_right: List[Dict[str, Any]] = []
        for extra_col in columns_out[1:]:
            if col_right and col_right[-1]['type'] != 'blank':
                col_right.append({'type': 'blank', 'text': ''})
            col_right.extend(extra_col)
        display_columns = [col_left, col_right]
    else:
        display_columns = [flat_lines]

    return {
        'has_chords': has_any_chords,
        'two_columns': len(display_columns) == 2,
        'orig_capo': orig_capo,
        'columns': display_columns,
        'lines': flat_lines,
        'reflexion': ' '.join(reflexion_lines).strip() if reflexion_lines else None,
    }
