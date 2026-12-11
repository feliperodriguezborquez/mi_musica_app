"""
Sincronización canónica desde data.json hacia la base de datos SQLAlchemy.
"""

import os
import json
from models import db, Cancion, Comentario, IdeaCancion


def sincronizar_canciones_desde_json(app_instance=None, json_path='data.json', prune_removed=True, quiet=False):
    """
    Sincroniza la base de datos con data.json:
    - Agrega canciones nuevas que no existen en la base de datos.
    - Actualiza las canciones existentes si sus datos en el JSON han cambiado.
    - Elimina (opcionalmente) canciones que ya no existen en data.json.
    """
    if app_instance is None:
        os.environ.setdefault("SKIP_AUTO_SYNC", "1")
        from app import app as app_instance

    with app_instance.app_context():
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                canciones_json = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as exc:
            print(f"Error: No se pudo encontrar o leer el archivo '{json_path}': {exc}")
            return

        canciones_en_db = {cancion.id: cancion for cancion in Cancion.query.all()}
        ids_en_json = set()

        canciones_agregadas = 0
        canciones_actualizadas = 0
        canciones_eliminadas = 0

        for cancion_data in canciones_json:
            cancion_id = cancion_data.get('id')
            if cancion_id is None:
                print(f"ADVERTENCIA: Omitiendo registro sin ID: {cancion_data.get('titulo', '(sin título)')}")
                continue

            ids_en_json.add(cancion_id)

            dia = cancion_data.get('dia')
            mes = cancion_data.get('mes')
            anio = cancion_data.get('anio')

            datos_a_sincronizar = {
                'titulo': cancion_data.get('titulo'),
                'musica': cancion_data.get('musica'),
                'letra': cancion_data.get('letra'),
                'adaptacion': cancion_data.get('adaptacion'),
                'arreglo': cancion_data.get('arreglo'),
                'idioma': cancion_data.get('idioma'),
                'dia': int(dia) if dia else None,
                'mes': int(mes) if mes else None,
                'anio': int(anio) if anio else None,
                'descripcion': cancion_data.get('descripcion'),
                'audio': cancion_data.get('audio'),
                'letras_acordes': cancion_data.get('letras_acordes'),
                'partitura': cancion_data.get('partitura'),
                'midi': cancion_data.get('midi'),
                'tags_json': json.dumps(cancion_data.get('tags', []), ensure_ascii=False),
                'tipo': cancion_data.get('tipo', 'local'),
                'categorias_json': json.dumps(cancion_data.get('categorias', []), ensure_ascii=False),
                'youtube_video_embed': cancion_data.get('youtube_video_embed'),
                'youtube_audio_embed': cancion_data.get('youtube_audio_embed'),
                'interprete': cancion_data.get('interprete'),
                'ensambles_json': json.dumps(cancion_data.get('ensambles', []), ensure_ascii=False) if cancion_data.get('ensambles') else None,
                'descargas_json': json.dumps(cancion_data.get('descargas', []), ensure_ascii=False) if cancion_data.get('descargas') else None,
                'audios_json': json.dumps(cancion_data.get('audios', []), ensure_ascii=False) if cancion_data.get('audios') else None,
                'tipo_pdf': cancion_data.get('tipo_pdf'),
                'letras_json': json.dumps(cancion_data.get('letras'), ensure_ascii=False) if cancion_data.get('letras') else None,
            }

            cancion_existente = canciones_en_db.get(cancion_id)

            if not cancion_existente:
                nueva_cancion = Cancion(id=cancion_id, **datos_a_sincronizar)
                db.session.add(nueva_cancion)
                if not quiet:
                    print(f"Agregando nueva canción: '{cancion_data.get('titulo')}' (ID: {cancion_id})")
                canciones_agregadas += 1
            else:
                ha_cambiado = False
                for campo, valor_json in datos_a_sincronizar.items():
                    valor_db = getattr(cancion_existente, campo)
                    if valor_db != valor_json:
                        setattr(cancion_existente, campo, valor_json)
                        ha_cambiado = True

                if ha_cambiado:
                    if not quiet:
                        print(f"Actualizando canción existente: '{cancion_data.get('titulo')}' (ID: {cancion_id})")
                    canciones_actualizadas += 1

        if prune_removed and ids_en_json:
            for db_id, db_cancion in list(canciones_en_db.items()):
                if db_id not in ids_en_json:
                    IdeaCancion.query.filter_by(cancion_id=db_id).update({'cancion_id': None})
                    Comentario.query.filter_by(obra_id=db_id).delete()
                    db.session.delete(db_cancion)
                    if not quiet:
                        print(f"Eliminando canción obsoleta de la BD: '{db_cancion.titulo}' (ID: {db_id})")
                    canciones_eliminadas += 1

        if canciones_agregadas > 0 or canciones_actualizadas > 0 or canciones_eliminadas > 0:
            db.session.commit()
            if not quiet:
                print(
                    f"¡Sincronización completada! "
                    f"Agregadas: {canciones_agregadas}, Actualizadas: {canciones_actualizadas}, Eliminadas: {canciones_eliminadas}."
                )
        elif not quiet:
            print("La base de datos ya está sincronizada con data.json.")


if __name__ == '__main__':
    os.environ["SKIP_AUTO_SYNC"] = "1"
    sincronizar_canciones_desde_json()
