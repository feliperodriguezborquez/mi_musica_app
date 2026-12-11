"""
Verificador e instalador ligero de columnas incrementales en la tabla 'cancion'.
Compatible tanto con SQLite local como con PostgreSQL en Render.
"""

import os
from sqlalchemy import text, inspect


EXPECTED_COLUMNS = [
    ("midi", "VARCHAR(255)"),
    ("arreglo", "VARCHAR(150)"),
    ("interprete", "VARCHAR(255)"),
    ("tipo_pdf", "VARCHAR(50)"),
    ("ensambles_json", "TEXT"),
    ("descargas_json", "TEXT"),
    ("audios_json", "TEXT"),
    ("letras_json", "TEXT"),
]


def add_midi_column_to_db(app_instance=None):
    """
    Añade columnas faltantes en la tabla 'cancion' si no existen y amplía columnas JSON en PostgreSQL.
    """
    if app_instance is None:
        os.environ.setdefault("SKIP_AUTO_SYNC", "1")
        from app import app as app_instance

    with app_instance.app_context():
        engine = app_instance.extensions['sqlalchemy'].engine

        with engine.connect() as connection:
            inspector = inspect(engine)
            if not inspector.has_table('cancion'):
                return

            cols_info = {c['name']: c for c in inspector.get_columns('cancion')}

            for col_name, col_type in EXPECTED_COLUMNS:
                if col_name not in cols_info:
                    try:
                        print(f"Añadiendo columna '{col_name}' a la tabla 'cancion'...")
                        connection.execute(text(f"ALTER TABLE cancion ADD COLUMN {col_name} {col_type}"))
                        connection.commit()
                    except Exception as exc:
                        print(f"Nota columna {col_name}: {exc}")

            # En PostgreSQL, asegurar que tags_json y categorias_json sean TEXT sin truncamiento VARCHAR
            if engine.dialect.name == 'postgresql':
                for json_col in ('tags_json', 'categorias_json'):
                    col_meta = cols_info.get(json_col)
                    if col_meta and 'VARCHAR' in str(col_meta.get('type', '')).upper():
                        try:
                            connection.execute(text(f"ALTER TABLE cancion ALTER COLUMN {json_col} TYPE TEXT"))
                            connection.commit()
                        except Exception as exc:
                            print(f"Nota ampliación {json_col}: {exc}")


if __name__ == '__main__':
    add_midi_column_to_db()
