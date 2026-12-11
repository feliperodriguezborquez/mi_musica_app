"""
Genera archivos MIDI a partir de las partituras MusicXML que aún no tengan MIDI asociado,
actualizando tanto la base de datos como data.json.
"""

import os
import music21
from app import app, db, Cancion
from services.catalog_service import write_catalog_json_atomic


def sincronizar_archivos_midi():
    with app.app_context():
        canciones = Cancion.query.filter(Cancion.partitura.isnot(None), Cancion.partitura != '').all()

        media_path = os.path.join('static', 'media')
        os.makedirs(media_path, exist_ok=True)

        print("Iniciando sincronización de archivos MIDI...")
        contador_actualizados = 0

        for cancion in canciones:
            if cancion.partitura and not cancion.midi:
                nombre_base, _ = os.path.splitext(os.path.basename(cancion.partitura))
                ruta_musicxml = os.path.join('static', cancion.partitura)

                nombre_midi = f"{nombre_base}.mid"
                ruta_midi_salida = os.path.join(media_path, nombre_midi)
                ruta_midi_db = f"media/{nombre_midi}"

                if not os.path.exists(ruta_musicxml):
                    print(f"  - ADVERTENCIA: No existe '{ruta_musicxml}' para '{cancion.titulo}'. Saltando.")
                    continue

                try:
                    print(f"  - Convirtiendo '{ruta_musicxml}' a MIDI...")
                    score = music21.converter.parse(ruta_musicxml)
                    score.write('midi', fp=ruta_midi_salida)
                    cancion.midi = ruta_midi_db
                    print(f"  - ÉXITO: Se creó '{ruta_midi_salida}' para '{cancion.titulo}'.")
                    contador_actualizados += 1
                except Exception as exc:
                    print(f"  - ERROR al procesar '{cancion.titulo}': {exc}")

        if contador_actualizados > 0:
            db.session.commit()
            write_catalog_json_atomic(Cancion.query.order_by(Cancion.id).all())
            print(f"\n¡Sincronización MIDI completada! Se vincularon {contador_actualizados} archivos MIDI.")
        else:
            print("\nNo se necesitaron actualizaciones de MIDI.")


if __name__ == '__main__':
    sincronizar_archivos_midi()
