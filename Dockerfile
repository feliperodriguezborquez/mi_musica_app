FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencias del sistema (PostgreSQL y FFmpeg para procesamiento de audio con pydub)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app/

# Crear directorio de caché local y ejecutar Gunicorn con usuario sin privilegios (no-root)
RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/instance/transpose_cache \
    && chown -R appuser:appuser /app/instance

USER appuser

EXPOSE 5000

ENV FLASK_APP=app.py
ENV FLASK_RUN_HOST=0.0.0.0

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "120", "app:app"]
