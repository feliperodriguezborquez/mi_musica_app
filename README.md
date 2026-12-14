# 🎶 Catálogo Musical Personal — Felipe Rodríguez

Un portafolio musical completo y extensible creado con Python y Flask para catalogar, reproducir y visualizar composiciones y arreglos musicales.

### ➡️ [Ver Catálogo en Vivo](https://mis-canciones.onrender.com/)

---

## ✨ Características Principales

- **Catálogo Unificado, Buscador Integral y Filtros en Vivo:**
  - Navegación instantánea (SPA/PJAX) sin interrumpir la reproducción de audio.
  - Búsqueda en tiempo real por título, compositor, cita bíblica, intérprete, etiquetas y versos de la letra.
  - Filtrado combinable por tipo de obra (`Todas`, `Composiciones`, `Arreglos`) tanto en el catálogo general como dentro de cada lista/etiqueta.
- **Reproductor Flotante con Letras Sincronizadas y Cola:**
  - Audio MP3 local de alta fidelidad (320 kbps) con integración `MediaSession` (controles en pantalla de bloqueo y teclas multimedia).
  - Cajón redimensionable de letras sincronizadas (formato LRC) con salto directo al verso al hacer clic.
  - Cola de reproducción arrastrable (drag & drop), botones *Reproducir lista* y *Aleatorio*.
- **Visualizador Interactivo de Partituras (MusicXML y PDF):**
  - Renderizado dinámico en navegador con **OpenSheetMusicDisplay (OSMD)**: zoom, vista paginada u horizontal continua, pantalla completa y transposición por semitonos.
  - Selector de familias instrumentales/vocales y presets de ensamble (*Tutti*, *Órgano y Coro*, *Cuerdas y Coro*, etc.).
  - Visor integrado en alta resolución con **PDF.js** para partituras generales y hojas de letras y acordes, más descarga directa de particellas PDF, MP3, MIDI y MusicXML.
- **Ordenamiento Inteligente y Canónico:**
  - **Canónico Bíblico:** Secuencia canónica de los 73 libros de la Biblia (Génesis a Apocalipsis) por libro, capítulo y versículo.
  - **Canónico Litúrgico:** Tiempos del Año Litúrgico (Adviento a Tiempo Ordinario) y momentos del rito de la Santa Misa.
  - **Cronológico y Alfabético:** Orden descendente por fecha completa con desempate alfabético.
- **Administración y Pipeline Coral (*Cantāmus Studio*):**
  - Creación y edición web de obras sincronizada atómicamente con `data.json`.
  - Editor LRC integrado para letras sincronizadas.
  - Tablero Kanban de ideas y proyectos musicales (`/admin/ideas`).
  - Preprocesador y mezclador web/CLI para síntesis coral con IA en *Cantāmus* + *MuseSounds* (`/cantamus`).

---

## 🏗️ Arquitectura del Proyecto

```
mi_musica_app/
├── app.py                     # Controlador Flask principal (rutas, API, seguridad y ciclo de vida)
├── models.py                  # Modelos SQLAlchemy (Cancion, Comentario, IdeaCancion)
├── constants.py               # Feature flags (FEATURES), canon bíblico y órdenes litúrgicos
├── services/                  # Capa desacoplada de lógica de negocio
│   ├── catalog_service.py     # Búsqueda, intersección de filtros, orden canónico y escritura atómica JSON
│   ├── tag_service.py         # Jerarquía multinivel (:), conteos y breadcrumbs de etiquetas
│   ├── lyrics_service.py      # Conversión bidireccional entre formato LRC y JSON interno
│   └── liturgy_service.py     # Base documental y repertorio para Formación Litúrgica
├── data.json                  # Catálogo canónico serializado (fuente de verdad portable)
├── sincronizar_canciones.py   # Sincronización data.json -> Base de datos
├── export_to_json.py          # Exportación segura Base de datos -> data.json
├── scripts/                   # Pipelines de producción musical y utilidades
│   ├── cantamus_pipeline.py   # Preprocesamiento de MusicXML/MSCZ para Cantāmus
│   ├── mezclar_audio.py       # Mezcla y masterización Voces Cantāmus + MuseSounds
│   └── extract_lyrics.py      # Extracción de tiempos LRC desde partituras MusicXML
├── static/                    # Hoja de estilos (Claro/Oscuro) y medios (MP3, PDF, MusicXML, MIDI)
├── templates/                 # Plantillas Jinja2 y componentes parciales
├── tests/                     # Suite de pruebas automatizadas
└── docs/                      # Documentación complementaria
```

---

## ⚙️ Feature Flags (`constants.py`)

En `constants.py` puedes activar o desactivar funcionalidades de interfaz en cualquier momento cambiando su valor booleano en `FEATURES`:

| Flag | Por defecto | Descripción |
| :--- | :---: | :--- |
| `floating_player` | `True` | Reproductor inferior persistente con letras y cola |
| `category_pills` | `True` | Selector segmentado `Todas / Composiciones / Arreglos` |
| `ideas_admin` | `True` | Tablero Kanban administrativo en `/admin/ideas` |
| `cantamus` | `False` | Panel *Cantāmus Studio* en `/cantamus` (solo local con `ENABLE_CANTAMUS=1`) |
| `formacion_liturgica` | `False` | Portal de estudio litúrgico en `/formacion` |
| `resource_badges_in_cards` | `True` | Íconos discretos de recursos (`🎼`, `📄`, `🎬`) y año en tarjetas |
| `inline_lyrics_detail` | `True` | Acordeón desplegable para leer la letra completa en cada obra |
| `playlist_play_all` | `True` | Botones `▶ Reproducir` y `🔀` en listas |
| `keyboard_shortcuts` | `True` | Atajos rápidos (`/` buscar, `Espacio` play/pausa, `L` letra) |

---

## 🚀 Instalación y Ejecución Local

1. **Crear y activar el entorno virtual:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Configurar variables de entorno (`.env`):**
   ```ini
   SECRET_KEY=clave_secreta_para_sesiones
   ADMIN_PASSWORD=contraseña_admin
   ```

3. **Iniciar la aplicación:**
   ```powershell
   python app.py
   ```
   Abre **`http://127.0.0.1:5000`**.

4. **Ejecutar pruebas automatizadas:**
   ```powershell
   python -m unittest discover -s tests -v
   ```
