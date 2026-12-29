FROM python:3.12-slim
WORKDIR /app
# tesseract-ocr: OCR fallback for scanned PDFs (W2-03). antiword: reads legacy .doc files
# (one in CTL-Docs) — not LibreOffice, which would be ~300MB for a single file.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr antiword \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml .
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
# [dev] extras too: this image is the dev/staging compose (W0-06 adds a separate prod build),
# and `make test`/`make check` run pytest inside this container (it's the one that can reach
# Postgres by its compose hostname).
RUN pip install --no-cache-dir -e ".[dev]"
