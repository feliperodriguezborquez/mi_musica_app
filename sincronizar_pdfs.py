"""
Vincula automáticamente archivos PDF existentes en static/media con canciones locales
sin PDF asignado, sincronizando tanto la base de datos como data.json.
"""

import os
from unidecode import unidecode
from app import app, db, Cancion
from services.catalog_service import write_catalog_json_atomic


def sincronizar():
    with app.app_context():
        canciones = Cancion.query.filter_by(tipo='local').all()

        media_path = os.path.join('static', 'media')
        pdfs_disponibles = {
            unidecode(f.lower()): f for f in os.listdir(media_path) if f.lower().endswith('.pdf')
        }

        print("Iniciando sincronización de PDFs...")
        contador_actualizados = 0

        for cancion in canciones:
            if not cancion.letras_acordes:
                nombre_esperado = unidecode(f"{cancion.titulo}.pdf".lower())
                if nombre_esperado in pdfs_disponibles:
                    nombre_real = pdfs_disponibles[nombre_esperado]
                    cancion.letras_acordes = f"media/{nombre_real}"
                    if not cancion.tipo_pdf:
                        cancion.tipo_pdf = 'partitura' if cancion.partitura else 'letras_acordes'
                    print(f"  - ACTUALIZANDO '{cancion.titulo}': '{cancion.letras_acordes}'")
                    contador_actualizados += 1

        if contador_actualizados > 0:
            db.session.commit()
            write_catalog_json_atomic(Cancion.query.order_by(Cancion.id).all())
            print(f"\n¡Sincronización completada! Se actualizaron {contador_actualizados} canciones.")
        else:
            print("\nNo se necesitaron actualizaciones de PDF.")


if __name__ == '__main__':
    sincronizar()
