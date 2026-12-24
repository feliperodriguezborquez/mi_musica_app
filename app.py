"""
Aplicación Web: Catálogo Musical de Felipe Rodríguez.
Módulo principal de Flask con configuración, rutas HTTP y ciclo de vida de la aplicación.
"""

import gzip
import hmac
import html
import io
import os
import re
import json
import secrets
import threading
import time
import zipfile
import datetime
from collections import deque
from functools import wraps
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

from flask import (
    Flask, render_template, abort, request, redirect,
    url_for, session, flash, send_file, jsonify, make_response
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.utils import secure_filename
from sqlalchemy import text

# Cargar variables de entorno locales desde .env si existe
load_dotenv()

# ============================================================
# INICIALIZACIÓN Y CONFIGURACIÓN DE LA APLICACIÓN
# ============================================================
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

_IS_PRODUCTION = bool(os.environ.get('RENDER') or os.environ.get('FLASK_ENV') == 'production')
_INSECURE_SECRET_DEFAULTS = {'', 'dev_secret_key_default', 'dev_secret_key', 'dev_secret_key_change_me'}

_raw_secret = os.environ.get('SECRET_KEY', '').strip()
if _raw_secret in _INSECURE_SECRET_DEFAULTS:
    if _IS_PRODUCTION:
        app.logger.warning("SECRET_KEY ausente o por defecto en producción; generando clave efímera aleatoria.")
        _raw_secret = secrets.token_hex(32)
    else:
        _raw_secret = _raw_secret or 'dev_secret_key_default'

app.config['SECRET_KEY'] = _raw_secret
app.config['ADMIN_PASSWORD'] = os.environ.get('ADMIN_PASSWORD', 'admin')

# Blindaje de cookies de sesión y límite de tamaño de peticiones POST (mitigación DoS)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = _IS_PRODUCTION or (os.environ.get('SESSION_COOKIE_SECURE', '0') == '1')
app.config['PERMANENT_SESSION_LIFETIME'] = datetime.timedelta(hours=12)
app.config['MAX_CONTENT_LENGTH'] = (
    64 * 1024 * 1024 if os.environ.get('ENABLE_CANTAMUS') == '1' else 2 * 1024 * 1024
)

# Normalizar URL de PostgreSQL para compatibilidad con SQLAlchemy 2.0 en Render
db_url = os.environ.get('DATABASE_URL', 'sqlite:///comentarios.db')
if db_url and db_url.startswith('postgres://'):
    db_url = db_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# ============================================================
# MODELOS Y CONSTANTES (IMPORTADOS Y RE-EXPORTADOS PARA COMPATIBILIDAD)
# ============================================================
from models import db, Cancion, Comentario, IdeaCancion, _load_audio_metrics_map
from constants import (
    FEATURES,
    ORDEN_LIBROS_BIBLIA,
    MAPEO_LIBROS_BIBLIA,
    CITA_REGEX,
    ORDEN_TIEMPOS_LITURGICOS,
    ORDEN_SANTA_MISA,
    ORDENES_PERSONALIZADOS,
)
from services.tag_service import (
    tag_matches,
    build_hierarchical_tags,
    build_tag_counts,
    build_breadcrumbs,
    get_child_tags,
    process_song_tags,
)
from services.catalog_service import (
    resolve_cancion,
    parse_cita_biblica,
    normalize_for_sorting,
    normalize_category_name,
    search_songs,
    search_songs_grouped,
    search_by_category,
    sort_songs,
    get_playlist_songs,
    get_playlist_songs_grouped,
    classify_song_downloads,
    write_catalog_json_atomic,
)
from services.lyrics_service import lrc_to_letras, letras_to_lrc
from services.calendar_service import (
    compute_easter,
    get_chile_today,
    get_liturgical_day,
    match_songs_for_day,
    get_upcoming_highlights,
    get_seasonal_theme,
    get_featured_playlist_for_day,
)
from services.transpose_service import (
    get_transposed_musicxml,
    get_transposed_musicxml_gzip,
    extract_chord_sheet_from_pdf,
)
from services.score_sync_service import get_calibrated_score_timeline
from services.og_image_service import (
    build_song_og_png,
    render_catalog_og_png,
    get_song_watermark_filename,
    is_song_watermark_fullcolor,
)
from services.liturgy_service import (
    get_all_areas,
    get_subvistas_momento,
    get_documentos_magisteriales,
    get_documento_by_id,
    get_partes_misa,
    get_momentos_misa,
    get_momento_by_slug,
    get_detalle_momento,
    get_datos_areas_extra,
    get_repertorio_for_momento,
    get_citas_popover_dictionary,
    get_buscador_estudio_index,
    TIEMPOS_LITURGICOS_RESUMEN,
    GRADOS_PARTICIPACION_MS,
)

# Inicializar SQLAlchemy con la app Flask
db.init_app(app)


# ============================================================
# FILTROS Y PROCESADORES DE CONTEXTO JINJA
# ============================================================
@app.template_filter('sort_categories_for_page')
def sort_categories_for_page(categories, page_context='default'):
    """Filtro de Jinja para ordenar las categorías de las obras según la página activa."""
    sorted_cats = list(categories or [])
    if page_context == 'arreglos':
        sorted_cats.sort(key=lambda x: (x != 'Composición', x != 'Arreglo'))
    else:
        sorted_cats.sort(key=lambda x: (x != 'Arreglo', x != 'Composición'))
    return sorted_cats


_YOUTUBE_ID_RE = re.compile(
    r'(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})'
)
_YOUTUBE_BARE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
_IFRAME_TITLE_RE = re.compile(r'title=["\']([^"\']{1,160})["\']', re.IGNORECASE)
_YOUTUBE_START_RE = re.compile(r'[?&]start=(\d{1,5})\b')


def sanitize_youtube_embed(raw_val: Optional[str]) -> Optional[str]:
    """
    Valida y normaliza cualquier iframe o enlace de YouTube a un <iframe> canónico
    sin cookies de rastreo (youtube-nocookie.com) y libre de XSS.
    Rechaza cualquier HTML arbitrario o dominio ajeno a YouTube.
    """
    if not raw_val:
        return None
    cleaned = raw_val.strip()
    if not cleaned:
        return None

    m_id = _YOUTUBE_ID_RE.search(cleaned)
    if m_id:
        video_id = m_id.group(1)
    elif _YOUTUBE_BARE_ID_RE.match(cleaned):
        video_id = cleaned
    else:
        return None

    m_title = _IFRAME_TITLE_RE.search(cleaned)
    raw_title = html.unescape(m_title.group(1)).strip() if m_title else 'YouTube video player'
    safe_title = html.escape(raw_title or 'YouTube video player', quote=True)

    m_start = _YOUTUBE_START_RE.search(cleaned)
    query = f"?start={m_start.group(1)}" if m_start else ""

    return (
        f'<iframe width="560" height="315" '
        f'src="https://www.youtube-nocookie.com/embed/{video_id}{query}" '
        f'title="{safe_title}" frameborder="0" '
        f'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
        f'referrerpolicy="strict-origin-when-cross-origin" loading="lazy" allowfullscreen></iframe>'
    )


@app.template_filter('safe_youtube_embed')
def safe_youtube_embed_filter(raw_val):
    """Filtro de salida defensivo para garantizar que solo se rendericen iframes limpios de YouTube."""
    return sanitize_youtube_embed(raw_val) or ''


@app.template_filter('song_watermark_path')
def song_watermark_path_filter(obra):
    """Filtro de Jinja para obtener la ruta en static/ de la marca de agua de una obra."""
    return get_song_watermark_filename(obra)


@app.template_filter('song_watermark_is_fullcolor')
def song_watermark_is_fullcolor_filter(obra):
    """Indica si la obra usa ya un cuadro clásico a todo color (sin filtro dorado CSS)."""
    return is_song_watermark_fullcolor(obra)


def generate_csrf_token() -> str:
    """Obtiene o genera un token CSRF criptográficamente aleatorio vinculado a la sesión actual."""
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_hex(32)
        session['_csrf_token'] = token
    return token


_BUILD_DATE_CACHE = None
_CSS_VERSION_CACHE = None


@app.context_processor
def inject_globals():
    """Inyecta la fecha de compilación (cacheada en RAM), versión de CSS, día litúrgico de hoy, CSRF y feature flags."""
    global _BUILD_DATE_CACHE, _CSS_VERSION_CACHE
    if _BUILD_DATE_CACHE is None:
        try:
            build_path = Path(__file__).resolve().parent / 'build_date.txt'
            _BUILD_DATE_CACHE = build_path.read_text(encoding='utf-8').strip()
        except Exception:
            _BUILD_DATE_CACHE = "Desconocida"
    if _CSS_VERSION_CACHE is None:
        try:
            css_stat = (Path(__file__).resolve().parent / 'static' / 'style.css').stat()
            _CSS_VERSION_CACHE = f"{int(css_stat.st_mtime)}-{css_stat.st_size}"
        except Exception:
            _CSS_VERSION_CACHE = "1"
    liturgia_hoy = get_liturgical_day() if FEATURES.get('calendario_liturgico', True) else None
    tema_estacional = get_seasonal_theme() if FEATURES.get('calendario_liturgico', True) else None
    return dict(
        last_update=_BUILD_DATE_CACHE,
        css_version=_CSS_VERSION_CACHE,
        FEATURES=FEATURES,
        liturgia_hoy=liturgia_hoy,
        tema_estacional=tema_estacional,
        csrf_token=generate_csrf_token,
    )


_DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "worker-src 'self' blob: https://cdnjs.cloudflare.com; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https://i.ytimg.com; "
    "font-src 'self' data:; "
    "media-src 'self' blob:; "
    "connect-src 'self' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "frame-src 'self' https://www.youtube-nocookie.com https://www.youtube.com; "
    "frame-ancestors 'self'; "
    "object-src 'none'; "
    "base-uri 'self';"
)


@app.after_request
def apply_security_headers(response):
    """Aplica cabeceras HTTP defensivas estándar (CSP, HSTS, anti-clickjacking y anti-MIME-sniffing)."""
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    if request.is_secure or _IS_PRODUCTION:
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    if 'Content-Security-Policy' not in response.headers:
        response.headers['Content-Security-Policy'] = _DEFAULT_CSP
    return response


@app.after_request
def compress_text_responses(response):
    """Comprime HTML, JSON, CSS y JS con gzip (~88% menos peso en red) si el cliente lo soporta."""
    if (
        response.status_code < 200
        or response.status_code >= 300
        or response.direct_passthrough
        or 'Content-Encoding' in response.headers
        or 'gzip' not in (request.headers.get('Accept-Encoding') or '').lower()
    ):
        return response

    ctype = (response.content_type or '').lower()
    if not any(t in ctype for t in ('text/html', 'application/json', 'text/css', 'javascript', 'xml')):
        return response

    data = response.get_data()
    if len(data) < 1024:
        return response

    gz_data = gzip.compress(data, compresslevel=5)
    response.set_data(gz_data)
    response.headers['Content-Encoding'] = 'gzip'
    response.headers['Content-Length'] = str(len(gz_data))
    vary = response.headers.get('Vary', '')
    if 'Accept-Encoding' not in vary:
        response.headers['Vary'] = f"{vary}, Accept-Encoding".strip(', ')
    return response


# ============================================================
# DECORADORES, RATE LIMITING Y HOOKS DE SEGURIDAD
# ============================================================
_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS = {}


def _is_rate_limited(bucket: str, key: str, max_hits: int, window_seconds: int, record_hit: bool = True) -> bool:
    """Controlador ligero y thread-safe de frecuencia por IP con ventana deslizante en memoria."""
    if app.config.get('TESTING') and not app.config.get('RATE_LIMIT_ENABLED_IN_TESTS'):
        return False
    now = time.monotonic()
    cutoff = now - window_seconds
    bkey = (bucket, key or 'unknown')
    with _RATE_LIMIT_LOCK:
        if len(_RATE_LIMIT_BUCKETS) > 2048:
            stale_keys = [k for k, dq in _RATE_LIMIT_BUCKETS.items() if not dq or dq[-1] <= cutoff]
            for k in stale_keys:
                _RATE_LIMIT_BUCKETS.pop(k, None)
        dq = _RATE_LIMIT_BUCKETS.get(bkey)
        if dq is None:
            dq = deque()
            _RATE_LIMIT_BUCKETS[bkey] = dq
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= max_hits:
            return True
        if record_hit:
            dq.append(now)
        return False


def _reset_rate_limit(bucket: str, key: str) -> None:
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_BUCKETS.pop((bucket, key or 'unknown'), None)


def _safe_next_url(target: str) -> str:
    """Valida que una URL de redirección post-login sea estrictamente relativa e interna."""
    if target and target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return url_for('index')


def _is_within_directory(target_path: Path, base_dir: Path) -> bool:
    """Comprueba de forma segura que target_path resuelve dentro de base_dir."""
    try:
        target_path.resolve().relative_to(base_dir.resolve())
        return True
    except ValueError:
        return False


def login_required(f):
    """Decorador para proteger rutas exclusivas de administración."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login', next=request.full_path.rstrip('?')))
        return f(*args, **kwargs)
    return decorated_function


@app.before_request
def check_feature_gates_and_csrf():
    if request.path.startswith('/formacion') and not FEATURES.get('formacion_liturgica', False):
        abort(404)
    if request.path.startswith('/cantamus') and not FEATURES.get('cantamus', False):
        abort(404)
    if request.path.startswith('/calendario') and not FEATURES.get('calendario_liturgico', True):
        abort(404)

    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        if not (app.config.get('TESTING') and not app.config.get('CSRF_ENABLED_IN_TESTS')):
            expected_token = session.get('_csrf_token')
            submitted_token = (
                request.form.get('csrf_token')
                or request.headers.get('X-CSRF-Token')
                or ''
            )
            if not expected_token or not submitted_token or not hmac.compare_digest(str(expected_token), str(submitted_token)):
                abort(400)


@app.errorhandler(404)
def page_not_found(_e):
    return render_template('404.html'), 404


# ============================================================
# RUTAS DE MONITOREO Y SALUD (UPTIMEROBOT / CLOUD)
# ============================================================
@app.route('/health', methods=['GET', 'HEAD'])
@app.route('/healthz', methods=['GET', 'HEAD'])
def health_check():
    """Endpoint de monitoreo de disponibilidad para UptimeRobot y servicios cloud."""
    health_data = {
        'status': 'healthy',
        'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'database': 'connected',
    }

    try:
        build_path = Path(__file__).resolve().parent / 'build_date.txt'
        health_data['build_date'] = build_path.read_text(encoding='utf-8').strip()
    except Exception:
        pass

    try:
        db.session.execute(text('SELECT 1')).scalar()
        return jsonify(health_data), 200
    except Exception as e:
        app.logger.error("Health check DB error: %s", e)
        health_data['status'] = 'unhealthy'
        health_data['database'] = 'disconnected'
        return jsonify(health_data), 503


# ============================================================
# RUTAS PÚBLICAS: CATÁLOGO DE OBRAS
# ============================================================
@app.route('/')
def index():
    """Página de inicio: Catálogo con buscador en vivo y opciones de orden (por defecto Todas las obras)."""
    raw_cat = request.args.get('categoria')
    categoria = normalize_category_name(raw_cat) if raw_cat is not None else 'todas'
    if not categoria:
        categoria = 'todas'

    search_query = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', 'cronologico')
    if sort_by not in ('cronologico', 'alfabetico'):
        sort_by = 'cronologico'

    sorted_songs, related_songs = get_playlist_songs_grouped(
        'index',
        search_query=search_query,
        sort_by=sort_by,
        categoria=categoria,
    )
    destacado_liturgico = None
    if FEATURES.get('calendario_liturgico', True) and not search_query and categoria == 'todas':
        destacado_liturgico = get_featured_playlist_for_day(get_liturgical_day(), sorted_songs)

    return render_template(
        'index.html',
        composiciones=sorted_songs,
        related_composiciones=related_songs,
        total_resultados=len(sorted_songs) + len(related_songs),
        search_query=search_query,
        page_context='index',
        sort_by=sort_by,
        categoria=categoria,
        destacado_liturgico=destacado_liturgico,
    )


@app.route('/composiciones')
def ver_composiciones():
    """Vista dedicada a canciones con categoría 'Composición'."""
    search_query = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', 'cronologico')
    sorted_songs, related_songs = get_playlist_songs_grouped('composiciones', search_query=search_query, sort_by=sort_by, categoria='Composición')
    return render_template(
        'composiciones.html',
        composiciones=sorted_songs,
        related_composiciones=related_songs,
        total_resultados=len(sorted_songs) + len(related_songs),
        search_query=search_query,
        page_context='composiciones',
        sort_by=sort_by,
        categoria='Composición',
    )


@app.route('/arreglos')
def ver_arreglos():
    """Vista dedicada a canciones con categoría 'Arreglo'."""
    search_query = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', 'cronologico')
    sorted_songs, related_songs = get_playlist_songs_grouped('arreglos', search_query=search_query, sort_by=sort_by, categoria='Arreglo')
    return render_template(
        'arreglos.html',
        composiciones=sorted_songs,
        related_composiciones=related_songs,
        total_resultados=len(sorted_songs) + len(related_songs),
        search_query=search_query,
        page_context='arreglos',
        sort_by=sort_by,
        categoria='Arreglo',
    )


@app.route('/todos')
def ver_todos():
    """Vista completa de todas las obras del catálogo."""
    search_query = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', 'cronologico')
    sorted_songs, related_songs = get_playlist_songs_grouped('todos', search_query=search_query, sort_by=sort_by, categoria='todas')
    return render_template(
        'todos.html',
        composiciones=sorted_songs,
        related_composiciones=related_songs,
        total_resultados=len(sorted_songs) + len(related_songs),
        search_query=search_query,
        page_context='todos',
        sort_by=sort_by,
        categoria='todas',
    )


@app.route('/tag/<path:tag_name>')
def ver_tag(tag_name):
    """Vista de obras filtradas por etiqueta o subetiqueta jerárquica."""
    all_songs = Cancion.query.all()
    search_query = request.args.get('search', '').strip()
    raw_cat = request.args.get('categoria')
    categoria = normalize_category_name(raw_cat) if raw_cat else 'todas'

    main_category = tag_name.split(':')[0].strip()
    default_sort = 'canonico' if main_category in ORDENES_PERSONALIZADOS else 'cronologico'
    sort_by = request.args.get('sort_by', default_sort)

    sorted_songs, related_songs = get_playlist_songs_grouped(
        'tag',
        tag_name=tag_name,
        search_query=search_query,
        sort_by=sort_by,
        categoria=categoria,
    )

    breadcrumbs = build_breadcrumbs(tag_name)
    child_tags = get_child_tags(tag_name, all_songs)
    all_matched_songs = list(sorted_songs) + [item['obra'] for item in related_songs]
    playlist_stats = _compute_playlist_audio_stats(all_matched_songs)

    return render_template(
        'vista_tag.html',
        composiciones=sorted_songs,
        related_composiciones=related_songs,
        total_resultados=len(sorted_songs) + len(related_songs),
        tag_nombre=tag_name,
        search_query=search_query,
        page_context='tag',
        sort_by=sort_by,
        categoria=categoria,
        ordenes_personalizados=ORDENES_PERSONALIZADOS.keys(),
        main_category=main_category,
        breadcrumbs=breadcrumbs,
        child_tags=child_tags,
        playlist_stats=playlist_stats,
    )


@app.route('/listas')
def ver_listas():
    """Directorio de listas de reproducción y taxonomía jerárquica de etiquetas con conteo y reproducción directa."""
    todas_las_canciones = Cancion.query.all()
    set_de_tags = {tag.strip() for c in todas_las_canciones for tag in c.tags if tag and tag.strip()}
    simple_tags, hierarchical_tags = build_hierarchical_tags(set_de_tags, all_songs=todas_las_canciones)
    root_and_simple = list(hierarchical_tags.keys()) + simple_tags
    tag_counts = build_tag_counts(root_and_simple, todas_las_canciones)

    playable_songs = [c for c in todas_las_canciones if c.audio]
    all_known_tags = set(root_and_simple)
    for sub_items in hierarchical_tags.values():
        for item in sub_items:
            all_known_tags.add(item['full_tag'])
            for ch in item.get('children', []):
                all_known_tags.add(ch['full_tag'])
    tag_playable_counts = build_tag_counts(list(all_known_tags), playable_songs)
    catalog_stats = _compute_playlist_audio_stats(todas_las_canciones)

    return render_template(
        'listas.html',
        simple_tags=simple_tags,
        hierarchical_tags=hierarchical_tags,
        tag_counts=tag_counts,
        tag_playable_counts=tag_playable_counts,
        catalog_stats=catalog_stats,
        total_obras=len(todas_las_canciones),
        page_context='listas',
    )


@app.route('/calendario')
def ver_calendario():
    """Calendario Litúrgico y Santoral (Propio de Chile + Universal) con sugerencias automáticas de repertorio."""
    hoy = get_chile_today()
    raw_fecha = (request.args.get('fecha') or '').strip()
    selected_date = hoy
    if raw_fecha:
        try:
            selected_date = datetime.date.fromisoformat(raw_fecha)
        except ValueError:
            selected_date = hoy

    day_info = get_liturgical_day(selected_date)
    all_songs = sort_songs(Cancion.query.all(), 'cronologico')
    sugerencias = match_songs_for_day(day_info, all_songs)

    prev_date = selected_date - datetime.timedelta(days=1)
    next_date = selected_date + datetime.timedelta(days=1)
    days_to_sunday = (6 - selected_date.weekday()) % 7
    next_sunday = selected_date if days_to_sunday == 0 else (selected_date + datetime.timedelta(days=days_to_sunday))

    yr = selected_date.year
    easter_yr = compute_easter(yr)
    quick_dates = [
        {"label": "Hoy", "fecha": hoy.isoformat()},
        {"label": "Próximo Domingo", "fecha": next_sunday.isoformat()},
        {"label": "Pascua", "fecha": easter_yr.isoformat()},
        {"label": "Pentecostés", "fecha": (easter_yr + datetime.timedelta(days=49)).isoformat()},
        {"label": "Sta. Teresa de los Andes (13 jul)", "fecha": datetime.date(yr, 7, 13).isoformat()},
        {"label": "Virgen del Carmen (16 jul)", "fecha": datetime.date(yr, 7, 16).isoformat()},
        {"label": "S. Alberto Hurtado (18 ago)", "fecha": datetime.date(yr, 8, 18).isoformat()},
        {"label": "Mes de María (8 nov)", "fecha": datetime.date(yr, 11, 8).isoformat()},
        {"label": "S. Francisco Javier (3 dic)", "fecha": datetime.date(yr, 12, 3).isoformat()},
        {"label": "Inmaculada (8 dic)", "fecha": datetime.date(yr, 12, 8).isoformat()},
        {"label": "Navidad (25 dic)", "fecha": datetime.date(yr, 12, 25).isoformat()},
    ]

    upcoming = get_upcoming_highlights(hoy, days_ahead=365, limit=10)

    return render_template(
        'calendario.html',
        dia=day_info,
        sugerencias=sugerencias,
        prev_fecha=prev_date.isoformat(),
        next_fecha=next_date.isoformat(),
        hoy_fecha=hoy.isoformat(),
        quick_dates=quick_dates,
        upcoming=upcoming,
        page_context='calendario',
    )


# ============================================================
# FORMACIÓN LITÚRGICA (DETRÁS DE FEATURE FLAG)
# ============================================================
@app.route('/formacion')
def ver_formacion():
    return render_template(
        'formacion.html',
        active_area='santa-misa',
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momentos_misa=get_momentos_misa(),
        documentos=get_documentos_magisteriales(),
        tiempos_resumen=TIEMPOS_LITURGICOS_RESUMEN,
        grados_ms=GRADOS_PARTICIPACION_MS,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
        **get_datos_areas_extra(),
    )


@app.route('/formacion/tiempos')
def ver_formacion_tiempos():
    return render_template(
        'formacion.html',
        active_area='ano-liturgico',
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momentos_misa=get_momentos_misa(),
        documentos=get_documentos_magisteriales(),
        tiempos_resumen=TIEMPOS_LITURGICOS_RESUMEN,
        grados_ms=GRADOS_PARTICIPACION_MS,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
        **get_datos_areas_extra(),
    )


@app.route('/formacion/documentos')
@app.route('/formacion/documentos/<doc_id>')
def ver_formacion_documentos(doc_id=None):
    docs = get_documentos_magisteriales()
    doc_activo = get_documento_by_id(doc_id) if doc_id else docs[0]
    if doc_id and not doc_activo:
        abort(404)
    return render_template(
        'formacion.html',
        active_area='fundamentos-magisterio',
        doc_activo=doc_activo,
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momentos_misa=get_momentos_misa(),
        documentos=docs,
        tiempos_resumen=TIEMPOS_LITURGICOS_RESUMEN,
        grados_ms=GRADOS_PARTICIPACION_MS,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
        **get_datos_areas_extra(),
    )


@app.route('/formacion/musico')
def ver_formacion_musico():
    return render_template(
        'formacion.html',
        active_area='guia-musico',
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momentos_misa=get_momentos_misa(),
        documentos=get_documentos_magisteriales(),
        tiempos_resumen=TIEMPOS_LITURGICOS_RESUMEN,
        grados_ms=GRADOS_PARTICIPACION_MS,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
        **get_datos_areas_extra(),
    )


@app.route('/formacion/otras')
def ver_formacion_otras():
    return render_template(
        'formacion.html',
        active_area='otras-celebraciones',
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momentos_misa=get_momentos_misa(),
        documentos=get_documentos_magisteriales(),
        tiempos_resumen=TIEMPOS_LITURGICOS_RESUMEN,
        grados_ms=GRADOS_PARTICIPACION_MS,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
        **get_datos_areas_extra(),
    )


@app.route('/formacion/misa/<slug>')
@app.route('/formacion/misa/<slug>/<seccion>')
def ver_formacion_misa_momento(slug, seccion='resumen'):
    momento = get_detalle_momento(slug)
    if not momento:
        abort(404)

    subvistas = get_subvistas_momento()
    valid_ids = {sv['id'] for sv in subvistas}
    if seccion not in valid_ids:
        seccion = 'resumen'

    todos_momentos = get_momentos_misa()
    idx_actual = next((i for i, m in enumerate(todos_momentos) if m['slug'] == slug), -1)
    prev_momento = todos_momentos[idx_actual - 1] if idx_actual > 0 else None
    next_momento = todos_momentos[idx_actual + 1] if 0 <= idx_actual < len(todos_momentos) - 1 else None

    canciones_especificas, canciones_sugeridas = get_repertorio_for_momento(slug)

    return render_template(
        'formacion_momento.html',
        active_area='santa-misa',
        areas=get_all_areas(),
        partes_misa=get_partes_misa(),
        momento=momento,
        seccion_activa=seccion,
        subvistas=subvistas,
        todos_momentos=todos_momentos,
        prev_momento=prev_momento,
        next_momento=next_momento,
        documentos=get_documentos_magisteriales(),
        canciones_especificas=canciones_especificas,
        canciones_sugeridas=canciones_sugeridas,
        citas_popover=get_citas_popover_dictionary(),
        buscador_estudio_index=get_buscador_estudio_index(),
        page_context='formacion',
    )


@app.route('/formacion/embed/<doc_id>')
def ver_formacion_embed(doc_id):
    import urllib.request
    doc = get_documento_by_id(doc_id)
    if not doc or not doc.get('embed_proxy_allowed'):
        abort(404)

    target_url = doc['url_oficial']
    try:
        req = urllib.request.Request(target_url, headers={'User-Agent': 'Mozilla/5.0'})
        raw_bytes = urllib.request.urlopen(req, timeout=10).read()
        try:
            html_doc = raw_bytes.decode('utf-8')
        except UnicodeDecodeError:
            html_doc = raw_bytes.decode('iso-8859-1', errors='replace')

        base_href = target_url.rsplit('/', 1)[0] + '/'
        style_inject = f"""
        <base href="{base_href}" target="_blank">
        <style>
            body {{
                font-family: 'Georgia', 'Lora', serif !important;
                background-color: #fdfbf7 !important;
                color: #2d2b29 !important;
                line-height: 1.72 !important;
                padding: 28px 36px !important;
                max-width: 860px !important;
                margin: 0 auto !important;
            }}
            a {{ color: #8e6c13 !important; }}
            table[ width="100%" ] {{ background: transparent !important; }}
        </style>
        """
        if '<head>' in html_doc:
            html_doc = html_doc.replace('<head>', '<head>' + style_inject, 1)
        elif '<HEAD>' in html_doc:
            html_doc = html_doc.replace('<HEAD>', '<HEAD>' + style_inject, 1)
        else:
            html_doc = style_inject + html_doc
        resp = make_response(html_doc)
        resp.headers['Content-Security-Policy'] = (
            "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src https://www.vatican.va data:;"
        )
        return resp
    except Exception as exc:
        app.logger.warning("Error cargando vista previa Vatican.va (%s): %s", target_url, exc)
        safe_url = html.escape(target_url, quote=True)
        resp = make_response(
            f"<html><body style='font-family:sans-serif;padding:24px;'>"
            f"<h3>No se pudo cargar la vista previa directa desde Vatican.va</h3>"
            f"<p><a href='{safe_url}' target='_blank' rel='noopener noreferrer'>Abrir documento directamente en Vatican.va ↗</a></p>"
            f"</body></html>"
        )
        resp.headers['Content-Security-Policy'] = "sandbox allow-popups allow-popups-to-escape-sandbox; default-src 'none'; style-src 'unsafe-inline';"
        return resp


# ============================================================
# ENDPOINTS AJAX DE LISTADO Y FILTRADO EN VIVO
# ============================================================
def _render_filtered_partial():
    context = request.args.get('context', 'index').strip() or 'index'
    tag_name = request.args.get('tag_name') or None
    search_query = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', '').strip() or None
    raw_cat = request.args.get('categoria')
    categoria = normalize_category_name(raw_cat) if raw_cat else None

    playlist, related_songs = get_playlist_songs_grouped(
        context,
        tag_name=tag_name,
        search_query=search_query,
        sort_by=sort_by,
        categoria=categoria,
    )
    main_category = tag_name.split(':')[0].strip() if (context == 'tag' and tag_name) else None
    effective_sort = sort_by or ('canonico' if (context == 'tag' and main_category in ORDENES_PERSONALIZADOS) else 'cronologico')

    html = render_template(
        '_song_list.html',
        composiciones=playlist,
        related_composiciones=related_songs,
        page_context=context,
        tag_nombre=tag_name,
        search_query=search_query,
        sort_by=effective_sort,
        categoria=categoria,
    )
    resp = make_response(html)
    resp.headers['X-Song-Count'] = str(len(playlist) + len(related_songs))
    return resp


@app.route('/get_playlist')
def get_playlist_partial():
    """Endpoint AJAX que retorna el partial HTML de la lista de canciones."""
    return _render_filtered_partial()


@app.route('/filter')
def filter_songs():
    """Endpoint de búsqueda en vivo y filtrado AJAX utilizado por base.html."""
    return _render_filtered_partial()


# ============================================================
# FICHA DETALLADA DE OBRA (URLS AMIGABLES + COMPATIBILIDAD ID)
# ============================================================
def _render_obra_detail(obra_encontrada: Cancion):
    comp_id = obra_encontrada.id
    context = request.args.get('context', 'index') or 'index'
    tag_name = request.args.get('tag_name') or None
    search_query = request.args.get('search') or None
    raw_cat = request.args.get('categoria')
    categoria = normalize_category_name(raw_cat) if raw_cat else None
    cal_fecha = request.args.get('fecha') or None

    main_category = tag_name.split(':')[0].strip() if (context == 'tag' and tag_name) else None
    default_sort = 'canonico' if (context == 'tag' and main_category in ORDENES_PERSONALIZADOS) else 'cronologico'
    sort_by = request.args.get('sort_by') or default_sort

    if context == 'calendario':
        sel_d = get_chile_today()
        if cal_fecha:
            try:
                sel_d = datetime.date.fromisoformat(cal_fecha)
            except ValueError:
                pass
        d_info = get_liturgical_day(sel_d)
        sug = match_songs_for_day(d_info, sort_songs(Cancion.query.all(), 'cronologico'))
        playlist = [it['obra'] for grp in ('propios', 'tiempo', 'ordinario') for it in sug[grp]]
        if not playlist:
            playlist = sort_songs(Cancion.query.all(), 'cronologico')
    else:
        playlist = get_playlist_songs(
            context,
            tag_name=tag_name,
            search_query=search_query,
            sort_by=sort_by,
            categoria=categoria,
        )

    playlist_ids = [s.id for s in playlist]
    if comp_id not in playlist_ids and not tag_name and not search_query and not raw_cat and context == 'index':
        categoria = 'todas'
        playlist = get_playlist_songs('index', sort_by=sort_by, categoria='todas')
        playlist_ids = [s.id for s in playlist]

    try:
        current_index = playlist_ids.index(comp_id)
    except ValueError:
        current_index = -1

    url_params = {
        k: v for k, v in dict(
            context=context,
            tag_name=tag_name,
            search=search_query,
            sort_by=sort_by,
            categoria=categoria,
            fecha=cal_fecha,
        ).items() if v
    }
    prev_song_url = url_for('ver_obra', slug=playlist[current_index - 1].slug, **url_params) if current_index > 0 else None
    next_song_url = url_for('ver_obra', slug=playlist[current_index + 1].slug, **url_params) if (0 <= current_index < len(playlist) - 1) else None

    filter_params = {k: v for k, v in dict(search=search_query, sort_by=sort_by).items() if v}
    if context == 'calendario':
        playlist_title = "Calendario Litúrgico"
        playlist_url = url_for('ver_calendario', fecha=cal_fecha) if cal_fecha else url_for('ver_calendario')
    elif context == 'tag' and tag_name:
        playlist_title = tag_name.split(':')[-1].strip() if ':' in tag_name else tag_name
        tag_params = dict(filter_params)
        if categoria and categoria != 'todas':
            tag_params['categoria'] = categoria
        playlist_url = url_for('ver_tag', tag_name=tag_name, **tag_params)
    elif context == 'composiciones':
        playlist_title = "Composiciones"
        playlist_url = url_for('ver_composiciones', **filter_params)
    elif context == 'arreglos':
        playlist_title = "Arreglos"
        playlist_url = url_for('ver_arreglos', **filter_params)
    elif context == 'todos':
        playlist_title = "Todas las Canciones"
        playlist_url = url_for('ver_todos', **filter_params)
    else:
        idx_params = dict(filter_params)
        if categoria and categoria != 'todas':
            idx_params['categoria'] = categoria
        if categoria == 'Arreglo':
            playlist_title = "Arreglos"
        elif categoria == 'Composición':
            playlist_title = "Composiciones"
        else:
            playlist_title = "Todas las Canciones"
        playlist_url = url_for('index', **idx_params)

    processed_tags = process_song_tags(obra_encontrada.tags)
    descargas_grupos = classify_song_downloads(obra_encontrada)
    comentarios_obra = Comentario.query.filter_by(obra_id=comp_id).order_by(Comentario.fecha_creacion.desc()).all()

    return render_template(
        'composicion.html',
        obra=obra_encontrada,
        partitura_path=obra_encontrada.partitura,
        descargas_grupos=descargas_grupos,
        comentarios=comentarios_obra,
        prev_song_url=prev_song_url,
        next_song_url=next_song_url,
        playlist=playlist,
        playlist_title=playlist_title,
        playlist_url=playlist_url,
        current_position=(current_index + 1) if current_index >= 0 else None,
        playlist_total=len(playlist),
        url_params=url_params,
        processed_tags=processed_tags,
        page_context='composicion',
    )


@app.route('/cancion/<slug>')
def ver_obra(slug):
    """Ruta principal amigable por slug (ej: /cancion/el-tesoro)."""
    obra = resolve_cancion(slug)
    if not obra:
        abort(404)
    # Si se accedió con ID numérico en /cancion/37, redirigir limpiamente al slug canónico
    if slug != obra.slug:
        return redirect(url_for('ver_obra', slug=obra.slug, **request.args), code=301)
    return _render_obra_detail(obra)


@app.route('/composicion/<int:comp_id>')
def ver_composicion(comp_id):
    """Ruta histórica por ID: redirige permanentemente (301) a la URL amigable /cancion/<slug>."""
    obra = db.session.get(Cancion, comp_id)
    if not obra:
        abort(404)
    return redirect(url_for('ver_obra', slug=obra.slug, **request.args), code=301)


@app.route('/cancion/<slug>/descargar-zip', methods=['POST'])
def descargar_partituras_zip(slug):
    """Empaqueta al vuelo las particellas o partituras seleccionadas en un archivo .zip."""
    obra = resolve_cancion(slug)
    if not obra:
        abort(404)

    grupos = classify_song_downloads(obra)
    allowed = grupos['allowed_paths']
    # Deduplicar preservando orden para evitar amplificación de memoria RAM (DoS)
    seleccionados = list(dict.fromkeys(p for p in request.form.getlist('archivos') if p in allowed))
    if not seleccionados:
        flash('Selecciona al menos una partitura o particella para descargar en ZIP.', 'info')
        return redirect(url_for('ver_obra', slug=obra.slug))

    static_root = Path(__file__).resolve().parent / 'static'
    mem_zip = io.BytesIO()
    added = 0
    with zipfile.ZipFile(mem_zip, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path in seleccionados:
            abs_file = (static_root / rel_path).resolve()
            if abs_file.is_file() and _is_within_directory(abs_file, static_root):
                zf.write(abs_file, arcname=abs_file.name)
                added += 1

    if added == 0:
        abort(404)

    mem_zip.seek(0)
    return send_file(
        mem_zip,
        as_attachment=True,
        download_name=f"{obra.slug}-partituras.zip",
        mimetype='application/zip',
    )


# ============================================================
# APIs INTERACTIVAS: TRANSPOSICIÓN 12 TONOS, SYNC Y TARJETAS OG
# ============================================================
@app.route('/api/partitura/<slug>')
def api_partitura_transpuesta(slug):
    """Devuelve el MusicXML de una obra transpuesto `semitones` semitonos (-12..+12)."""
    obra = resolve_cancion(slug)
    if not obra or not obra.partitura:
        abort(404)

    try:
        semitones = int(request.args.get('semitones', '0'))
    except ValueError:
        semitones = 0
    semitones = max(-12, min(12, semitones))

    static_root = Path(__file__).resolve().parent / 'static'
    abs_score = (static_root / obra.partitura).resolve()
    if not abs_score.is_file() or not _is_within_directory(abs_score, static_root):
        abort(404)

    is_download = (request.args.get('download') == '1')
    accepts_gzip = 'gzip' in (request.headers.get('Accept-Encoding') or '').lower()

    if accepts_gzip and not is_download:
        gz_bytes = get_transposed_musicxml_gzip(str(abs_score), abs_score.stat().st_mtime, semitones)
        resp = make_response(gz_bytes)
        resp.headers['Content-Encoding'] = 'gzip'
        resp.headers['Vary'] = 'Accept-Encoding'
    else:
        xml_bytes = get_transposed_musicxml(str(abs_score), abs_score.stat().st_mtime, semitones)
        resp = make_response(xml_bytes)

    resp.headers['Content-Type'] = 'application/vnd.recordare.musicxml+xml; charset=utf-8'
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    if is_download:
        suffix = f"_{semitones:+d}st" if semitones != 0 else ""
        resp.headers['Content-Disposition'] = f'attachment; filename="{obra.slug}{suffix}.musicxml"'
    return resp


@app.route('/api/score-sync/<slug>')
def api_score_sync(slug):
    """Devuelve la línea de tiempo calibrada [t0, t1] por compás para sincronizar OSMD con el MP3."""
    obra = resolve_cancion(slug)
    if not obra or not obra.partitura:
        abort(404)

    static_root = Path(__file__).resolve().parent / 'static'
    abs_score = (static_root / obra.partitura).resolve()
    if not abs_score.is_file() or not _is_within_directory(abs_score, static_root):
        abort(404)

    timeline = get_calibrated_score_timeline(str(abs_score), obra.letras)
    return jsonify(timeline)


def _format_total_duration(total_seconds: float) -> str:
    """Formatea una suma de segundos como '38 min' o '1 h 42 min'."""
    secs = int(round(total_seconds or 0))
    if secs <= 0:
        return ''
    if secs < 60:
        return f'{secs} s'
    mins = (secs + 30) // 60
    if mins < 60:
        return f'{mins} min'
    hrs = mins // 60
    rem = mins % 60
    return f'{hrs} h {rem} min' if rem else f'{hrs} h'


def _compute_playlist_audio_stats(songs) -> dict:
    """Calcula cuántas obras tienen grabación de audio y la duración total acumulada."""
    metrics = _load_audio_metrics_map() or {}
    playable = 0
    total_sec = 0.0
    for s in songs:
        if s and s.audio:
            playable += 1
            entry = metrics.get(s.audio) or {}
            total_sec += float(entry.get('seconds') or 0.0)
    return {
        'playable_count': playable,
        'total_seconds': round(total_sec, 1),
        'total_duration': _format_total_duration(total_sec),
    }


@app.route('/api/playlist')
def api_playlist_tracks():
    """
    Devuelve la lista completa de pistas con audio para cualquier etiqueta, categoría o búsqueda,
    respetando el orden canónico litúrgico/bíblico, cronológico o alfabético.
    """
    tag = (request.args.get('tag') or '').strip()
    raw_ctx = (request.args.get('context') or '').strip()
    effective_ctx = raw_ctx if raw_ctx in ('index', 'todos', 'composiciones', 'arreglos', 'tag') else ('tag' if tag else 'todos')

    raw_cat = request.args.get('categoria')
    categoria = normalize_category_name(raw_cat) if raw_cat else None
    sort_by = (request.args.get('sort_by') or '').strip() or None
    search_query = (request.args.get('search') or '').strip() or None

    if effective_ctx == 'tag' and tag:
        songs, related = get_playlist_songs_grouped(
            'tag',
            tag_name=tag,
            search_query=search_query,
            sort_by=sort_by,
            categoria=categoria or 'todas',
        )
        ordered_songs = list(songs) + [item['obra'] for item in related]
        title = tag.split(':')[-1].strip() if ':' in tag else tag
    else:
        songs, related = get_playlist_songs_grouped(
            effective_ctx,
            search_query=search_query,
            sort_by=sort_by,
            categoria=categoria,
        )
        ordered_songs = list(songs) + [item['obra'] for item in related]
        if categoria == 'Composición' or effective_ctx == 'composiciones':
            title = 'Composiciones'
        elif categoria == 'Arreglo' or effective_ctx == 'arreglos':
            title = 'Arreglos'
        else:
            title = 'Catálogo completo'

    metrics = _load_audio_metrics_map() or {}
    tracks = []
    total_sec = 0.0
    for s in ordered_songs:
        if not s.audio:
            continue
        entry = metrics.get(s.audio) or {}
        sec = float(entry.get('seconds') or 0.0)
        total_sec += sec
        tracks.append({
            'id': s.id,
            'slug': s.slug,
            'title': s.titulo,
            'artist': s.musica or 'Felipe Rodríguez',
            'duration': entry.get('duration') or s.duracion or '',
            'seconds': round(sec, 1),
            'audioUrl': url_for('static', filename=s.audio),
        })

    return jsonify({
        'title': title,
        'tag': tag or None,
        'context': effective_ctx,
        'total_songs': len(ordered_songs),
        'playable_count': len(tracks),
        'total_seconds': round(total_sec, 1),
        'total_duration': _format_total_duration(total_sec),
        'tracks': tracks,
    })


@app.route('/api/acordes/<slug>')
def api_acordes_guitarra(slug):
    """Extrae y estructura la hoja de Letras y Acordes desde el PDF de guitarra para transposición en vivo."""
    obra = resolve_cancion(slug)
    if not obra or not obra.letras_acordes or obra.tipo_pdf == 'partitura':
        abort(404)

    static_root = Path(__file__).resolve().parent / 'static'
    abs_pdf = (static_root / obra.letras_acordes).resolve()
    if not abs_pdf.is_file() or not _is_within_directory(abs_pdf, static_root):
        abort(404)

    sheet = extract_chord_sheet_from_pdf(str(abs_pdf), abs_pdf.stat().st_mtime)
    if not sheet:
        abort(404)
    return jsonify(sheet)


@app.route('/og/cancion/<slug>.png')
def og_cancion_png(slug):
    """Tarjeta gráfica OpenGraph 1200x630 PNG personalizada por canción para WhatsApp y redes."""
    obra = resolve_cancion(slug)
    if not obra:
        abort(404)
    png_bytes = build_song_og_png(obra)
    resp = make_response(png_bytes)
    resp.headers['Content-Type'] = 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@app.route('/og/catalogo.png')
def og_catalogo_png():
    """Tarjeta gráfica OpenGraph 1200x630 PNG general del catálogo."""
    total = Cancion.query.count() or 37
    png_bytes = render_catalog_og_png(total)
    resp = make_response(png_bytes)
    resp.headers['Content-Type'] = 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


# ============================================================
# AUTENTICACIÓN
# ============================================================
@app.route('/login', methods=['GET', 'POST'])
def login():
    """Inicio de sesión administrativo con protección anti-fuerza-bruta, comparación constante y rotación de sesión."""
    next_target = request.args.get('next', '')
    if request.method == 'POST':
        next_target = request.form.get('next', '') or next_target
        client_ip = request.remote_addr or 'unknown'

        if _is_rate_limited('login_fail', client_ip, max_hits=5, window_seconds=900, record_hit=False):
            flash('Demasiados intentos fallidos. Espera 15 minutos antes de volver a intentarlo.', 'danger')
            return render_template('login.html', next_url=next_target), 429

        expected_pw = str(app.config.get('ADMIN_PASSWORD') or '')
        submitted_pw = str(request.form.get('password') or '')

        # En producción (Render), bloquear inicio de sesión si ADMIN_PASSWORD quedó vacía o con el valor 'admin' por defecto
        if _IS_PRODUCTION and expected_pw in ('', 'admin'):
            app.logger.error("Intento de login bloqueado: ADMIN_PASSWORD insegura o por defecto en producción.")
            flash('El acceso administrativo está deshabilitado hasta configurar una contraseña segura en el servidor.', 'danger')
            return render_template('login.html', next_url=next_target), 403

        if expected_pw and hmac.compare_digest(submitted_pw.encode('utf-8'), expected_pw.encode('utf-8')):
            _reset_rate_limit('login_fail', client_ip)
            session.clear()
            session.permanent = True
            session['logged_in'] = True
            session['_csrf_token'] = secrets.token_hex(32)
            flash('Sesión de administrador iniciada.', 'success')
            return redirect(_safe_next_url(next_target))

        _is_rate_limited('login_fail', client_ip, max_hits=5, window_seconds=900, record_hit=True)
        flash('Contraseña incorrecta.', 'danger')
    return render_template('login.html', next_url=next_target)


@app.route('/logout', methods=['POST'])
def logout():
    """Cierre de sesión administrativo seguro vía POST."""
    session.clear()
    flash('Has cerrado sesión.', 'info')
    return redirect(url_for('index'))


# ============================================================
# COMENTARIOS
# ============================================================
@app.route('/composicion/<int:comp_id>/add_comment', methods=['POST'])
def add_comment(comp_id):
    """Registra un nuevo comentario validado y limitado por IP en una obra."""
    obra = db.session.get(Cancion, comp_id)
    if not obra:
        abort(404)

    # Honeypot anti-spam silencioso
    if request.form.get('website', '').strip():
        return redirect(url_for('ver_composicion', comp_id=comp_id))

    return_params = {
        k: request.form.get(k)
        for k in ('context', 'tag_name', 'search', 'sort_by', 'categoria')
        if request.form.get(k)
    }

    client_ip = request.remote_addr or 'unknown'
    if _is_rate_limited('comment_post', client_ip, max_hits=5, window_seconds=600):
        flash('Has enviado demasiados comentarios seguidos. Espera unos minutos antes de publicar otro.', 'danger')
        return redirect(url_for('ver_obra', slug=obra.slug, **return_params))

    autor = request.form.get('autor', '').strip()[:80]
    contenido = request.form.get('contenido', '').strip()[:2000]
    if autor and contenido:
        nuevo_comentario = Comentario(obra_id=comp_id, autor=autor, contenido=contenido)
        db.session.add(nuevo_comentario)
        db.session.commit()
        flash('¡Gracias! Tu comentario ha sido publicado.', 'success')

    return redirect(url_for('ver_obra', slug=obra.slug, **return_params))


@app.route('/comment/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    """Elimina un comentario existente (requiere admin)."""
    comentario_a_borrar = db.session.get(Comentario, comment_id)
    if not comentario_a_borrar:
        abort(404)
    obra = db.session.get(Cancion, comentario_a_borrar.obra_id)
    db.session.delete(comentario_a_borrar)
    db.session.commit()
    flash('Comentario borrado con éxito.', 'success')
    if obra:
        return redirect(url_for('ver_obra', slug=obra.slug))
    return redirect(url_for('index'))


# ============================================================
# ADMINISTRACIÓN DE OBRAS: CREACIÓN, EDICIÓN Y BORRADO
# ============================================================
def _clean_opt_str(val):
    if val is None:
        return None
    s = val.strip()
    return s if s else None


def _populate_cancion_from_form(cancion: Cancion) -> None:
    """Aplica y normaliza los campos del formulario administrativo sobre una instancia Cancion."""
    cancion.titulo = (request.form.get('titulo') or '').strip()
    cancion.musica = _clean_opt_str(request.form.get('musica'))
    cancion.letra = _clean_opt_str(request.form.get('letra'))
    cancion.adaptacion = _clean_opt_str(request.form.get('adaptacion'))
    cancion.arreglo = _clean_opt_str(request.form.get('arreglo'))
    cancion.idioma = _clean_opt_str(request.form.get('idioma'))
    cancion.descripcion = _clean_opt_str(request.form.get('descripcion'))
    cancion.audio = _clean_opt_str(request.form.get('audio'))
    cancion.letras_acordes = _clean_opt_str(request.form.get('letras_acordes'))
    cancion.partitura = _clean_opt_str(request.form.get('partitura'))
    cancion.midi = _clean_opt_str(request.form.get('midi'))

    tipo = _clean_opt_str(request.form.get('tipo'))
    cancion.tipo = tipo if tipo in ('local', 'youtube_selectable') else (cancion.tipo or 'local')

    cancion.youtube_video_embed = sanitize_youtube_embed(request.form.get('youtube_video_embed'))
    cancion.youtube_audio_embed = sanitize_youtube_embed(request.form.get('youtube_audio_embed'))
    cancion.interprete = _clean_opt_str(request.form.get('interprete'))

    tipo_pdf = _clean_opt_str(request.form.get('tipo_pdf'))
    if tipo_pdf in ('partitura', 'letras_acordes'):
        cancion.tipo_pdf = tipo_pdf
    elif not cancion.tipo_pdf:
        cancion.tipo_pdf = 'partitura' if cancion.partitura else 'letras_acordes'

    if 'letras_lrc' in request.form:
        letras = lrc_to_letras(request.form.get('letras_lrc'))
        cancion.letras_json = json.dumps(letras, ensure_ascii=False) if letras else None

    dia = (request.form.get('dia') or '').strip()
    mes = (request.form.get('mes') or '').strip()
    anio = (request.form.get('anio') or '').strip()
    cancion.dia = int(dia) if dia.isdigit() else None
    cancion.mes = int(mes) if mes.isdigit() else None
    cancion.anio = int(anio) if anio.isdigit() else None

    processed_tags = [tag.strip() for tag in (request.form.get('tags') or '').split(',') if tag.strip()]
    cancion.tags_json = json.dumps(processed_tags, ensure_ascii=False)

    processed_categorias = [
        normalize_category_name(cat)
        for cat in (request.form.get('categorias') or '').split(',')
        if cat.strip()
    ]
    cancion.categorias_json = json.dumps(processed_categorias, ensure_ascii=False)


def _get_existing_taxonomy():
    todas = Cancion.query.all()
    todos_los_tags = sorted({t.strip() for c in todas for t in c.tags if t and t.strip()})
    todas_las_categorias = sorted({cat.strip() for c in todas for cat in c.categorias if cat and cat.strip()})
    return todos_los_tags, todas_las_categorias


@app.route('/admin/nueva', methods=['GET', 'POST'])
@login_required
def nueva_cancion():
    """Creación administrativa de una nueva obra en la base de datos y data.json."""
    if request.method == 'POST':
        max_id = db.session.query(db.func.max(Cancion.id)).scalar() or 0
        nueva = Cancion(id=max_id + 1, titulo='', tipo='local', tipo_pdf='partitura')
        _populate_cancion_from_form(nueva)
        if not nueva.titulo:
            flash('El título es obligatorio.', 'danger')
        else:
            db.session.add(nueva)
            db.session.commit()
            try:
                write_catalog_json_atomic(Cancion.query.order_by(Cancion.id).all())
                flash(f'Obra «{nueva.titulo}» creada con éxito.', 'success')
            except Exception as exc:
                flash(f'Guardada en BD, pero ocurrió un error al escribir data.json: {exc}', 'danger')
            return redirect(url_for('ver_obra', slug=nueva.slug))

    todos_los_tags, todas_las_categorias = _get_existing_taxonomy()
    plantilla_vacia = Cancion(
        titulo='',
        musica='Felipe Rodríguez',
        idioma='Español',
        anio=get_chile_today().year,
        tipo='local',
        tipo_pdf='partitura',
        categorias_json=json.dumps(['Composición'], ensure_ascii=False),
        tags_json='[]',
    )
    return render_template(
        'edit_cancion.html',
        cancion=plantilla_vacia,
        is_new=True,
        letras_lrc='',
        todos_los_tags=todos_los_tags,
        todas_las_categorias=todas_las_categorias,
    )


@app.route('/composicion/<int:comp_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_cancion(comp_id):
    """Edición completa de metadatos de una canción sin pérdida de campos."""
    cancion_a_editar = db.session.get(Cancion, comp_id)
    if not cancion_a_editar:
        abort(404)

    if request.method == 'POST':
        _populate_cancion_from_form(cancion_a_editar)
        db.session.commit()
        try:
            write_catalog_json_atomic(Cancion.query.order_by(Cancion.id).all())
            flash('Canción actualizada con éxito.', 'success')
        except Exception as exc:
            flash(f'Error al guardar en data.json: {exc}', 'danger')
        return redirect(url_for('ver_obra', slug=cancion_a_editar.slug))

    todos_los_tags, todas_las_categorias = _get_existing_taxonomy()
    return render_template(
        'edit_cancion.html',
        cancion=cancion_a_editar,
        is_new=False,
        letras_lrc=letras_to_lrc(cancion_a_editar.letras),
        todos_los_tags=todos_los_tags,
        todas_las_categorias=todas_las_categorias,
    )


@app.route('/api/letras/<int:comp_id>')
def api_letras(comp_id):
    """Retorna en JSON la letra (sincronizada o plana) de una canción para el reproductor."""
    cancion = db.session.get(Cancion, comp_id)
    if not cancion:
        abort(404)
    return jsonify({
        'id': cancion.id,
        'slug': cancion.slug,
        'titulo': cancion.titulo,
        'musica': cancion.musica,
        'letra_autor': cancion.letra,
        'letras': cancion.letras,
    })


@app.route('/composicion/<int:comp_id>/delete', methods=['POST'])
@login_required
def delete_cancion(comp_id):
    """Elimina una canción de la base de datos y de data.json de forma consistente."""
    cancion_a_borrar = db.session.get(Cancion, comp_id)
    if not cancion_a_borrar:
        abort(404)

    IdeaCancion.query.filter_by(cancion_id=comp_id).update({'cancion_id': None})
    Comentario.query.filter_by(obra_id=comp_id).delete()
    db.session.delete(cancion_a_borrar)
    db.session.commit()

    try:
        write_catalog_json_atomic(Cancion.query.order_by(Cancion.id).all())
    except Exception as exc:
        flash(f'Error al actualizar data.json: {exc}', 'danger')

    flash('Canción eliminada correctamente.', 'success')
    return redirect(url_for('index'))


# ============================================================
# ADMINISTRACIÓN: TABLERO KANBAN DE IDEAS
# ============================================================
@app.route('/admin/ideas')
@login_required
def admin_ideas():
    """Tablero Kanban de ideas y estados de composición."""
    if not FEATURES.get('ideas_admin'):
        abort(404)
    ideas = {
        'idea':  IdeaCancion.query.filter_by(estado='idea').order_by(IdeaCancion.titulo).all(),
        'mitad': IdeaCancion.query.filter_by(estado='mitad').order_by(IdeaCancion.titulo).all(),
        'lista': IdeaCancion.query.filter_by(estado='lista').order_by(IdeaCancion.titulo).all(),
    }
    canciones = Cancion.query.order_by(Cancion.titulo).all()
    return render_template('admin/ideas.html', ideas=ideas, canciones=canciones, page_context='ideas')


@app.route('/admin/ideas/add', methods=['POST'])
@login_required
def admin_ideas_add():
    """Crea una nueva idea en la columna 'idea'."""
    titulo = request.form.get('titulo', '').strip()
    notas = request.form.get('notas', '').strip() or None
    if titulo:
        db.session.add(IdeaCancion(titulo=titulo, notas=notas, estado='idea'))
        db.session.commit()
    return redirect(url_for('admin_ideas'))


@app.route('/admin/ideas/<int:idea_id>/update', methods=['POST'])
@login_required
def admin_ideas_update(idea_id):
    """Actualiza el estado o metadatos de una idea preservando campos no enviados."""
    idea = db.session.get(IdeaCancion, idea_id)
    if not idea:
        abort(404)

    if 'estado' in request.form:
        nuevo_estado = request.form.get('estado', '').strip()
        if nuevo_estado in ('idea', 'mitad', 'lista'):
            idea.estado = nuevo_estado

    if 'titulo' in request.form:
        nuevo_titulo = request.form.get('titulo', '').strip()
        if nuevo_titulo:
            idea.titulo = nuevo_titulo

    if 'notas' in request.form:
        idea.notas = request.form.get('notas', '').strip() or None

    if 'cancion_id' in request.form:
        cid = request.form.get('cancion_id', '').strip()
        idea.cancion_id = int(cid) if cid.isdigit() else None

    db.session.commit()
    return redirect(url_for('admin_ideas'))


@app.route('/admin/ideas/<int:idea_id>/delete', methods=['POST'])
@login_required
def admin_ideas_delete(idea_id):
    """Elimina una idea del tablero Kanban."""
    idea = db.session.get(IdeaCancion, idea_id)
    if not idea:
        abort(404)
    db.session.delete(idea)
    db.session.commit()
    return redirect(url_for('admin_ideas'))


# ============================================================
# PIPELINE CANTAMUS: OPTIMIZACIÓN Y MEZCLA DE AUDIOS
# ============================================================
@app.route('/cantamus')
@login_required
def cantamus_view():
    """Panel de preprocesamiento de partituras para Cantamus."""
    from scripts.cantamus_pipeline import get_recent_scores
    recent = get_recent_scores(limit=15)
    return render_template('cantamus.html', recent_scores=recent, page_context='cantamus')


def _is_allowed_cantamus_path(filepath: str) -> bool:
    """Restringe rutas locales de Cantamus a los directorios de partituras conocidos."""
    if not filepath:
        return False
    from scripts.cantamus_pipeline import KNOWN_SCORE_DIRS
    candidate = Path(filepath).resolve()
    if not candidate.is_file() or candidate.suffix.lower() not in ('.musicxml', '.xml', '.mxl', '.mscz'):
        return False
    return any(_is_within_directory(candidate, d) for d in KNOWN_SCORE_DIRS if d.exists())


@app.route('/cantamus/inspect', methods=['POST'])
@login_required
def cantamus_inspect():
    """Inspecciona metadatos y tempos de una partitura MusicXML/MXL dentro de directorios permitidos."""
    from scripts.cantamus_pipeline import inspect_score_info
    data = request.get_json() or {}
    filepath = data.get('filepath')
    if not filepath or not _is_allowed_cantamus_path(filepath):
        return jsonify({'error': 'Archivo no permitido o no encontrado'}), 404
    info = inspect_score_info(filepath)
    return jsonify(info)


@app.route('/cantamus/process', methods=['POST'])
@login_required
def cantamus_process():
    """Procesa una partitura aplicando ritardando y optimizaciones vocales."""
    from scripts.cantamus_pipeline import process_cantamus

    filepath = request.form.get('filepath', '').strip()
    uploaded_file = request.files.get('score_file')
    action_type = request.form.get('action_type', 'download')

    target_path = None
    temp_upload = None

    if uploaded_file and uploaded_file.filename:
        safe_name = secure_filename(Path(uploaded_file.filename).name) or 'score.musicxml'
        temp_dir = Path.home() / 'Downloads'
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_upload = temp_dir / f"_upload_{secrets.token_hex(6)}_{safe_name}"
        uploaded_file.save(str(temp_upload))
        target_path = temp_upload
    elif filepath and _is_allowed_cantamus_path(filepath):
        target_path = Path(filepath).resolve()
    else:
        flash("No se proporcionó un archivo válido.", "danger")
        return redirect(url_for('cantamus_view'))

    try:
        initial_bpm = int(request.form.get('initial_bpm', 71) or 71)
    except ValueError:
        initial_bpm = 71

    rit_profile = request.form.get('rit_profile', 'ease-in')
    try:
        rit_drop = float(request.form.get('rit_drop', 75)) / 100.0
    except ValueError:
        rit_drop = 0.75

    try:
        rit_measures = int(request.form.get('rit_measures', 2) or 2)
    except ValueError:
        rit_measures = 2

    solo_voces = request.form.get('solo_voces') == '1'
    fix_tenor = request.form.get('fix_tenor') == '1'

    downloads_dir = Path.home() / 'Downloads'
    downloads_dir.mkdir(parents=True, exist_ok=True)
    clean_stem = re.sub(r'_Cantamus.*$', '', target_path.stem)
    out_file = downloads_dir / f"{clean_stem}_Cantamus.musicxml"

    try:
        process_cantamus(
            input_path=target_path,
            output_path=out_file,
            initial_bpm=initial_bpm,
            rit_profile=rit_profile,
            rit_drop=rit_drop,
            rit_measures=rit_measures,
            keep_accompaniment=not solo_voces,
            fix_tenor_breathing=fix_tenor,
        )

        if action_type == 'download':
            return send_file(
                str(out_file),
                as_attachment=True,
                download_name=out_file.name,
                mimetype='application/vnd.recordare.musicxml+xml',
            )
        flash(f"✅ ¡Partitura procesada con éxito! Guardada en: {out_file}", "success")
        return redirect(url_for('cantamus_view'))

    except Exception as e:
        flash(f"Error al procesar la partitura: {e}", "danger")
        return redirect(url_for('cantamus_view'))
    finally:
        if temp_upload and temp_upload.exists():
            try:
                temp_upload.unlink()
            except Exception:
                pass


@app.route('/cantamus/mix', methods=['POST'])
@login_required
def cantamus_mix():
    """Mezcla pista vocal de Cantamus con pista instrumental de MuseSounds."""
    vocal_file = request.files.get('vocal_file')
    inst_file = request.files.get('inst_file')

    if not vocal_file or not inst_file or not vocal_file.filename or not inst_file.filename:
        flash("Debes seleccionar ambos archivos de audio (voces e instrumental).", "danger")
        return redirect(url_for('cantamus_view'))

    try:
        from scripts.mezclar_audio import mezclar_cantamus_musesounds
    except Exception as e:
        flash(f"Error al cargar módulo de mezcla de audio: {e}", "danger")
        return redirect(url_for('cantamus_view'))

    try:
        gain = float(request.form.get('vocal_gain', 2.5) or 2.5)
    except ValueError:
        gain = 2.5

    try:
        delay = int(request.form.get('vocal_delay', 0) or 0)
    except ValueError:
        delay = 0

    temp_dir = Path.home() / 'Downloads'
    temp_dir.mkdir(parents=True, exist_ok=True)
    safe_vocal = secure_filename(Path(vocal_file.filename).name) or 'voces.mp3'
    safe_inst = secure_filename(Path(inst_file.filename).name) or 'inst.mp3'
    rand_tag = secrets.token_hex(6)
    vocal_temp = temp_dir / f"_temp_voces_{rand_tag}_{safe_vocal}"
    inst_temp = temp_dir / f"_temp_inst_{rand_tag}_{safe_inst}"
    clean_stem = re.sub(r'(_Cantamus|_voces|_vocal).*$', '', Path(safe_vocal).stem, flags=re.IGNORECASE) or 'Cancion'
    out_master = temp_dir / f"{clean_stem}_Master_MuseSounds_Cantamus.mp3"

    try:
        vocal_file.save(str(vocal_temp))
        inst_file.save(str(inst_temp))

        mezclar_cantamus_musesounds(
            vocal_path=vocal_temp,
            instrumental_path=inst_temp,
            output_path=out_master,
            vocal_gain_db=gain,
            vocal_delay_ms=delay,
        )

        return send_file(
            str(out_master),
            as_attachment=True,
            download_name=out_master.name,
            mimetype='audio/mpeg',
        )
    except Exception as e:
        flash(f"Error al mezclar audios: {e}", "danger")
        return redirect(url_for('cantamus_view'))
    finally:
        for tmp in (vocal_temp, inst_temp):
            if tmp.exists():
                try:
                    tmp.unlink()
                except Exception:
                    pass


# ============================================================
# INICIALIZACIÓN, MIGRACIONES Y SINCRONIZACIÓN AL ARRANQUE
# ============================================================
def initialize_database():
    """Inicializa tablas, aplica migraciones ligeras y sincroniza desde data.json."""
    with app.app_context():
        db.create_all()

        try:
            from add_midi_column import add_midi_column_to_db
            add_midi_column_to_db(app)
        except Exception as e:
            print(f"Nota migración columnas: {e}")

        if os.environ.get('SKIP_AUTO_SYNC') != '1':
            try:
                from sincronizar_canciones import sincronizar_canciones_desde_json
                sincronizar_canciones_desde_json(app)
            except Exception as e:
                print(f"Error al sincronizar canciones automáticamente: {e}")

            if FEATURES.get('ideas_admin') and IdeaCancion.query.count() == 0:
                miserere = Cancion.query.filter(Cancion.titulo.ilike('%miserere%')).first()
                profundis = Cancion.query.filter(Cancion.titulo.ilike('%profundis%')).first()
                sembrador = Cancion.query.filter(Cancion.titulo.ilike('%sembrador%')).first()
                eripe = Cancion.query.filter(Cancion.titulo.ilike('%eripe%')).first()
                seeds = [
                    IdeaCancion(titulo='El Sembrador', estado='lista', cancion_id=sembrador.id if sembrador else None),
                    IdeaCancion(titulo='Miserere', estado='lista', cancion_id=miserere.id if miserere else None),
                    IdeaCancion(titulo='De Profundis', estado='lista', cancion_id=profundis.id if profundis else None),
                    IdeaCancion(titulo='Salmo 6 (Señor, no me reprendas en tu enojo)', estado='idea'),
                    IdeaCancion(titulo='Salmo 32 (Dichoso el que es absuelto)', estado='idea'),
                    IdeaCancion(titulo='Salmo 38 (Señor, no me reprendas enojado)', estado='idea'),
                    IdeaCancion(titulo='Salmo 102 (Bendice, alma mía, al Señor)', estado='idea'),
                    IdeaCancion(titulo='Salmo 143 (Señor, escucha mi oración)', estado='lista', cancion_id=eripe.id if eripe else None),
                ]
                for s in seeds:
                    db.session.add(s)
                db.session.commit()
                print("Ideas iniciales sembradas.")


initialize_database()


if __name__ == '__main__':
    app.run(debug=(not _IS_PRODUCTION and os.environ.get('FLASK_DEBUG', '1') == '1'))
