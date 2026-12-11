"""
Exporta todas las canciones actualmente almacenadas en la base de datos hacia data.json.
"""

import os


def export_data_to_json(app_instance=None, json_path='data.json'):
    """
    Lee todas las canciones de la base de datos y las exporta de forma atómica a data.json,
    evitando que la importación de app.py sobrescriba previamente la base de datos.
    """
    if app_instance is None:
        os.environ["SKIP_AUTO_SYNC"] = "1"
        from app import app as app_instance

    from models import Cancion
    from services.catalog_service import write_catalog_json_atomic

    with app_instance.app_context():
        todas_las_canciones = Cancion.query.order_by(Cancion.id).all()
        if not todas_las_canciones:
            print("La base de datos está vacía. No hay nada que exportar.")
            return

        write_catalog_json_atomic(todas_las_canciones, json_path=json_path)
        print(f"¡Éxito! Se han exportado {len(todas_las_canciones)} canciones a {json_path}.")


if __name__ == '__main__':
    export_data_to_json()
