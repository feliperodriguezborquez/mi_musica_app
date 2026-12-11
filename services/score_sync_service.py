"""
Servicio de sincronización Partitura (MusicXML/MXL) <-> Audio (MP3):
Calcula los intervalos de tiempo [t0, t1] de cada compás visual de la partitura,
calibrando automáticamente cualquier silencio inicial o factor de tempo contra las
letras sincronizadas de la obra.
"""

import functools
from pathlib import Path
from typing import List, Dict, Any, Optional
from scripts.extract_lyrics import load_root, read_tempo_map_from_root, unroll_measures, LABEL, VOCALISE


@functools.lru_cache(maxsize=32)
def _compute_raw_measure_timeline(score_abs_path: str, mtime: float) -> Dict[str, Any]:
    root = load_root(score_abs_path)
    tempo_map = read_tempo_map_from_root(root)
    parts = root.findall('part')
    if not parts:
        return {'measures': [], 'first_vocal_time': None}

    primary_measures = parts[0].findall('measure')
    parts_measures = [p.findall('measure') for p in parts]
    order = unroll_measures(primary_measures)

    divisions_by_part = [1] * len(parts)
    tempo = 120.0
    t_cursor = 0.0
    unrolled_windows = []
    first_vocal_time = None

    for m_idx, primary_m, pass_no in order:
        for p_i, p_measures in enumerate(parts_measures):
            if m_idx < len(p_measures):
                for attr in p_measures[m_idx].findall('attributes'):
                    d = attr.findtext('divisions')
                    if d and d.strip().isdigit():
                        divisions_by_part[p_i] = int(d)

        div0 = divisions_by_part[0]
        pos = 0
        max_pos = 0
        for el in primary_m:
            if el.tag == 'note' and el.find('chord') is None and el.find('grace') is None:
                pos += int(el.findtext('duration') or 0)
            elif el.tag == 'backup':
                pos -= int(el.findtext('duration') or 0)
            elif el.tag == 'forward':
                pos += int(el.findtext('duration') or 0)
            max_pos = max(max_pos, pos)

        events = sorted((int(round(b * div0)), bpm) for b, bpm in tempo_map.get(m_idx, []))

        def time_at_div(p, div_val=div0, _ev=events, _t0=t_cursor, _tempo0=tempo):
            t, cur, last = _t0, _tempo0, 0
            for ep, et in _ev:
                if ep >= p:
                    break
                t += (ep - last) / div_val * 60.0 / cur
                last, cur = ep, et
            return t + (p - last) / div_val * 60.0 / cur

        # Detectar el primer instante cantado con letra real en toda la partitura para calibrar offset con MP3
        if first_vocal_time is None:
            for p_i, p_measures in enumerate(parts_measures):
                if m_idx >= len(p_measures):
                    continue
                div_p = divisions_by_part[p_i]
                ev_p = sorted((int(round(b * div_p)), bpm) for b, bpm in tempo_map.get(m_idx, []))
                p_pos = 0
                last_on = 0
                for el in p_measures[m_idx]:
                    if el.tag == 'note':
                        dur = int(el.findtext('duration') or 0)
                        is_ch = el.find('chord') is not None
                        onset = last_on if is_ch else p_pos
                        if not is_ch:
                            last_on = p_pos
                            if el.find('grace') is None:
                                p_pos += dur
                        if el.find('rest') is None:
                            for lyr in el.findall('lyric'):
                                raw_t = ''.join((c.text or '') for c in lyr if c.tag in ('text', 'elision')).strip()
                                clean_t = LABEL.sub('', raw_t).strip()
                                if clean_t and not VOCALISE.match(clean_t):
                                    t_note = time_at_div(onset, div_val=div_p, _ev=ev_p)
                                    if first_vocal_time is None or t_note < first_vocal_time:
                                        first_vocal_time = t_note
                    elif el.tag == 'backup':
                        p_pos -= int(el.findtext('duration') or 0)
                    elif el.tag == 'forward':
                        p_pos += int(el.findtext('duration') or 0)

        t_end = time_at_div(max_pos)
        unrolled_windows.append({
            'm': m_idx,
            'pass': pass_no,
            't0': round(t_cursor, 3),
            't1': round(t_end, 3),
        })
        t_cursor = t_end
        for _, et in events:
            tempo = et

    return {
        'measures': unrolled_windows,
        'total_measures': len(primary_measures),
        'first_vocal_time': first_vocal_time,
    }


def get_calibrated_score_timeline(score_abs_path: str, letras: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Retorna la línea de tiempo calibrada de compases lista para el cliente OSMD.
    Aplica el desfase de entrada (offset) observando el primer verso sincronizado en `letras`.
    """
    p = Path(score_abs_path)
    if not p.is_file():
        return {'measures': [], 'total_measures': 0, 'offset': 0.0}

    raw = _compute_raw_measure_timeline(str(p), p.stat().st_mtime)
    offset = 0.0

    if letras and letras.get('sincronizada') and raw.get('first_vocal_time') is not None:
        lineas = letras.get('lineas') or []
        first_lyric_t = next((ln['t'] for ln in lineas if isinstance(ln, dict) and ln.get('t') is not None), None)
        if first_lyric_t is not None:
            diff = float(first_lyric_t) - float(raw['first_vocal_time'])
            # Solo aplicar calibración si la diferencia es un desfase razonable de silencio inicial (-3s .. +10s)
            if -3.0 <= diff <= 10.0:
                offset = round(diff, 3)

    calibrated = []
    for w in raw['measures']:
        t0 = max(0.0, round(w['t0'] + offset, 3))
        t1 = max(t0 + 0.05, round(w['t1'] + offset, 3))
        calibrated.append({
            'm': w['m'],
            't0': t0,
            't1': t1,
        })

    return {
        'measures': calibrated,
        'total_measures': raw.get('total_measures', 0),
        'offset': offset,
    }
