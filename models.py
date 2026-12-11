"""
Modelos de base de datos SQLAlchemy para el catálogo de obras, comentarios e ideas.
"""

import json
import re
import time
import datetime
from pathlib import Path
from flask_sqlalchemy import SQLAlchemy
from unidecode import unidecode

db = SQLAlchemy()

_AUDIO_METRICS_CACHE = {"mtime": None, "checked_at": 0.0, "data": {}}


def _load_audio_metrics_map():
    now = time.monotonic()
    if _AUDIO_METRICS_CACHE["data"] and (now - _AUDIO_METRICS_CACHE["checked_at"]) < 5.0:
        return _AUDIO_METRICS_CACHE["data"]
    _AUDIO_METRICS_CACHE["checked_at"] = now
    p = Path(__file__).resolve().parent / "static" / "audio_metrics.json"
    if not p.is_file():
        return _AUDIO_METRICS_CACHE["data"]
    mt = p.stat().st_mtime
    if _AUDIO_METRICS_CACHE["mtime"] != mt:
        try:
            _AUDIO_METRICS_CACHE["data"] = json.loads(p.read_text(encoding="utf-8"))
            _AUDIO_METRICS_CACHE["mtime"] = mt
        except Exception:
            return {}
    return _AUDIO_METRICS_CACHE["data"]


def _utcnow_naive():
    """Retorna fecha/hora UTC actual (naive para compatibilidad uniforme con SQLite y PostgreSQL)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Comentario(db.Model):
    """
    Comentario público registrado en la ficha de una obra musical.
    """
    __tablename__ = 'comentario'

    id = db.Column(db.Integer, primary_key=True)
    obra_id = db.Column(db.Integer, db.ForeignKey('cancion.id', ondelete='CASCADE'), nullable=False, index=True)
    autor = db.Column(db.String(80), nullable=False)
    contenido = db.Column(db.Text, nullable=False)
    fecha_creacion = db.Column(db.DateTime, default=_utcnow_naive, nullable=False)

    def __repr__(self):
        return f"<Comentario {self.id} por {self.autor} en obra {self.obra_id}>"


class Cancion(db.Model):
    """
    Entidad principal que representa una obra musical (composición o arreglo).
    Soporta metadatos de partituras (PDF/MusicXML/MIDI), audios, ensamble y etiquetas jerárquicas.
    """
    __tablename__ = 'cancion'

    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(200), nullable=False)
    musica = db.Column(db.String(150))
    letra = db.Column(db.String(150))
    adaptacion = db.Column(db.String(150))
    arreglo = db.Column(db.String(150), nullable=True)
    idioma = db.Column(db.String(60))
    dia = db.Column(db.Integer, nullable=True)
    mes = db.Column(db.Integer, nullable=True)
    anio = db.Column(db.Integer, nullable=True)
    descripcion = db.Column(db.Text)
    audio = db.Column(db.String(255))
    letras_acordes = db.Column(db.String(255))
    partitura = db.Column(db.String(255))
    midi = db.Column(db.String(255))
    tags_json = db.Column(db.Text)
    tipo = db.Column(db.String(50), nullable=False, default='local')
    categorias_json = db.Column(db.Text)
    youtube_video_embed = db.Column(db.Text)
    youtube_audio_embed = db.Column(db.Text)
    interprete = db.Column(db.String(255), nullable=True)
    ensambles_json = db.Column(db.Text, nullable=True)
    descargas_json = db.Column(db.Text, nullable=True)
    audios_json = db.Column(db.Text, nullable=True)
    tipo_pdf = db.Column(db.String(50), nullable=True)  # 'partitura' o 'letras_acordes'
    letras_json = db.Column(db.Text, nullable=True)  # {"sincronizada": bool, "lineas": [{"t": seg|null, "text": str}]}

    comentarios = db.relationship('Comentario', backref='cancion', lazy=True, cascade='all, delete-orphan')

    @staticmethod
    def _safe_loads(raw, default):
        if not raw:
            return default
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return default

    @property
    def slug(self) -> str:
        """Identificador legible para URL amigable (ej: 'el-tesoro', 'de-profundis-salmo-129')."""
        cleaned = re.sub(r'[^a-z0-9]+', '-', unidecode((self.titulo or '').lower())).strip('-')
        return cleaned or str(self.id)

    @property
    def letras(self):
        """Letra deserializada: dict con 'sincronizada' y 'lineas', o None si no hay."""
        return self._safe_loads(self.letras_json, None)

    @property
    def tags(self):
        """Lista deserializada de etiquetas."""
        return self._safe_loads(self.tags_json, [])

    @property
    def categorias(self):
        """Lista deserializada de categorías (Composición, Arreglo)."""
        return self._safe_loads(self.categorias_json, [])

    @property
    def ensambles(self):
        """Lista de configuraciones de ensamble para la obra."""
        return self._safe_loads(self.ensambles_json, [])

    @property
    def descargas(self):
        """Lista de archivos descargables adicionales (partituras por voz/instrumento)."""
        return self._safe_loads(self.descargas_json, [])

    @property
    def audios(self):
        """Lista de audios complementarios."""
        return self._safe_loads(self.audios_json, [])

    @property
    def duracion(self):
        """Duración formateada mm:ss de la pista principal si existe en static/audio_metrics.json."""
        if not self.audio:
            return None
        entry = _load_audio_metrics_map().get(self.audio)
        return entry.get("formatted") if entry else None

    @property
    def waveform(self):
        """Arreglo de 72 barras normalizadas [0.1..1.0] de la forma de onda acústica."""
        if not self.audio:
            return None
        entry = _load_audio_metrics_map().get(self.audio)
        return entry.get("peaks") if entry else None

    def to_catalog_dict(self):
        """Serializa la canción al esquema canónico de data.json sin perder campos."""
        data = {
            "id": self.id,
            "titulo": self.titulo,
            "musica": self.musica,
            "letra": self.letra,
            "adaptacion": self.adaptacion,
            "arreglo": self.arreglo,
            "idioma": self.idioma,
            "anio": self.anio,
            "mes": self.mes,
            "dia": self.dia,
            "descripcion": self.descripcion,
            "audio": self.audio,
            "letras_acordes": self.letras_acordes,
            "partitura": self.partitura,
            "midi": self.midi,
            "tags": self.tags,
            "tipo": self.tipo or "local",
            "categorias": self.categorias,
            "youtube_video_embed": self.youtube_video_embed,
            "youtube_audio_embed": self.youtube_audio_embed,
            "interprete": self.interprete,
            "tipo_pdf": self.tipo_pdf or ("partitura" if self.partitura else "letras_acordes"),
        }
        if self.ensambles:
            data["ensambles"] = self.ensambles
        if self.descargas:
            data["descargas"] = self.descargas
        if self.audios:
            data["audios"] = self.audios
        if self.letras:
            data["letras"] = self.letras
        return data

    def __repr__(self):
        return f"<Cancion {self.id}: {self.titulo}>"


class IdeaCancion(db.Model):
    """
    Registro para el tablero Kanban administrativo de ideas y borradores musicales.
    """
    __tablename__ = 'idea_cancion'

    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(150), nullable=False)
    notas = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(20), nullable=False, default='idea')  # 'idea', 'mitad', 'lista'
    cancion_id = db.Column(db.Integer, db.ForeignKey('cancion.id', ondelete='SET NULL'), nullable=True)
    cancion = db.relationship('Cancion', backref='ideas_vinculadas', foreign_keys=[cancion_id])

    def __repr__(self):
        return f"<IdeaCancion {self.id}: {self.titulo} [{self.estado}]>"
