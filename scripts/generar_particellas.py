"""
Exporta particellas PDF individuales desde MusicXML/MXL usando MuseScore 4 CLI (`--score-parts-pdf`),
las guarda en `static/media/<Base>-<Parte>.pdf`, actualiza `data.json` y sincroniza la base de datos.
"""

import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

MS4 = r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe"
MEDIA_DIR = Path("static/media")
DATA_JSON = Path("data.json")

# Obras con partitura multi-parte a procesar (El Tesoro y Quédate con Nosotros ya tienen todas sus particellas)
TARGET_IDS = [5, 25, 4, 2, 35, 26, 3, 1, 34]

VOCAL_HINTS = ("soprano", "alto", "contralto", "tenor", "bajo", "solista", "mujeres", "hombres", "barítono", "baritono", "coro", "voz")
INST_OVERRIDES = ("contrabajo", "eléctrico", "electrico", "saxofón", "saxofon")


def is_vocal_part(name: str) -> bool:
    low = name.lower()
    return any(k in low for k in VOCAL_HINTS) and not any(k in low for k in INST_OVERRIDES)


def safe_part_filename(part_name: str) -> str:
    clean = re.sub(r"\s+", "_", part_name.strip())
    clean = re.sub(r'[<>:"/\\|?*]', "", clean)
    return clean


def main():
    assert os.path.isfile(MS4), f"MuseScore4.exe no encontrado en {MS4}"
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in data}

    total_written = 0
    for sid in TARGET_IDS:
        song = by_id[sid]
        score_rel = song.get("partitura")
        if not score_rel:
            continue
        score_path = (Path("static") / score_rel).resolve()
        assert score_path.is_file(), f"Falta {score_path}"

        # Base name matching existing PDF (e.g. "Señor, ten Piedad")
        main_pdf_rel = song.get("letras_acordes") or f"media/{score_path.stem}.pdf"
        base_stem = Path(main_pdf_rel).stem

        print(f"\n=== [{sid}] {song['titulo']} ({score_path.name}) ===")
        res = subprocess.run([MS4, "--score-parts-pdf", str(score_path)], capture_output=True)
        if res.returncode != 0 or not res.stdout:
            print(f"  ERROR rc={res.returncode}: {res.stderr.decode('utf-8', 'ignore')[-300:]}")
            continue

        payload = json.loads(res.stdout.decode("utf-8"))
        parts = payload.get("parts") or []
        bins = payload.get("partsBin") or []
        assert len(parts) == len(bins), f"Mismatch parts ({len(parts)}) vs bins ({len(bins)})"

        existing_descargas = list(song.get("descargas") or [])
        existing_files = {d.get("archivo") for d in existing_descargas if d.get("archivo")}
        if main_pdf_rel not in existing_files:
            existing_descargas.insert(0, {
                "nombre": "Partitura General Completa (PDF)",
                "archivo": main_pdf_rel,
            })
            existing_files.add(main_pdf_rel)

        # Ordenar nuevas particellas: voces primero (en orden original), luego instrumentos
        paired = list(zip(parts, bins))
        ordered_paired = [p for p in paired if is_vocal_part(p[0])] + [p for p in paired if not is_vocal_part(p[0])]

        added_here = 0
        for pname, b64_pdf in ordered_paired:
            fname = f"{base_stem}-{safe_part_filename(pname)}.pdf"
            rel_arch = f"media/{fname}"
            out_path = MEDIA_DIR / fname
            # Si ya existía en descargas y el archivo ya está en disco (ej. cuerdas de Virgen del Carmen), no pisar
            if rel_arch in existing_files and out_path.is_file():
                print(f"  [skip existente] {fname}")
                continue
            pdf_bytes = base64.b64decode(b64_pdf)
            out_path.write_bytes(pdf_bytes)
            if rel_arch not in existing_files:
                existing_descargas.append({
                    "nombre": f"Particella {pname} (PDF)",
                    "archivo": rel_arch,
                })
                existing_files.add(rel_arch)
            added_here += 1
            total_written += 1
            print(f"  [OK] {fname} ({len(pdf_bytes) // 1024} KB)")

        song["descargas"] = existing_descargas
        print(f"  -> {added_here} particellas exportadas (total descargas: {len(existing_descargas)})")

    # Guardar data.json de forma atómica preservando formato
    tmp_path = DATA_JSON.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
    os.replace(tmp_path, DATA_JSON)
    print(f"\nLISTO: {total_written} particellas nuevas guardadas y registradas en data.json.")


if __name__ == "__main__":
    main()
