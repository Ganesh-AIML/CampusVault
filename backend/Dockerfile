# syntax=docker/dockerfile:1.7
# One image for the API, the ingestion worker and the one-shot migrate job.
# Build context is the repo root (see docker-compose.yml): docker build -f backend/Dockerfile .
#
# PyTorch: the lock file resolves the small CPU-only wheel on Linux. For a Linux/WSL2 host
# with an NVIDIA GPU, build with --build-arg TORCH_VARIANT=cu130 (see docs/DEPLOY.md).

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.13.9

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---------- builder: resolve the venv from uv.lock ----------
FROM python:${PYTHON_VERSION}-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/srv/backend/.venv
WORKDIR /srv/backend

# dependencies first (cached unless pyproject.toml or uv.lock change)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    uv sync --locked --no-dev --no-install-project

# cpu (default) keeps the locked wheel; cu130 swaps in the CUDA build of the same version.
ARG TORCH_VARIANT=cpu
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$TORCH_VARIANT" != "cpu" ]; then \
      v="$(.venv/bin/python -c 'import importlib.metadata as m; print(m.version("torch").split("+")[0])')" && \
      uv pip install --python .venv/bin/python --reinstall-package torch "torch==${v}" \
        --index-url "https://download.pytorch.org/whl/${TORCH_VARIANT}" \
        --extra-index-url https://pypi.org/simple ; \
    fi

# ---------- runtime ----------
FROM python:${PYTHON_VERSION}-slim AS runtime
# Tesseract: OCR for scanned PDFs (PyMuPDF calls it; English data only)
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s "$(dirname "$(find /usr/share/tesseract-ocr -name eng.traineddata | head -n1)")" /usr/share/tessdata

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --create-home --home-dir /home/app app

# Layout mirrors the repo, so app/core/config.py finds REPO_ROOT=/srv and data/ under it.
#   /srv/backend   code + .venv      /srv/corpus   sample corpus sources (synthetic)
#   /srv/data      uploads, bm25 indexes, rendered sample corpus (named volume)
#   /home/app/.cache/huggingface     BGE-M3 + reranker weights (named volume)
COPY --from=builder /srv/backend/.venv /srv/backend/.venv
COPY --chown=app:app corpus /srv/corpus
COPY --chown=app:app backend /srv/backend
RUN mkdir -p /srv/data/uploads /srv/data/bm25 /home/app/.cache/huggingface \
 && chown -R app:app /srv/data /home/app/.cache

ENV PATH=/srv/backend/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/home/app/.cache/huggingface \
    TESSDATA_PREFIX=/usr/share/tessdata \
    UPLOAD_DIR=/srv/data/uploads \
    BM25_DIR=/srv/data/bm25

USER app
WORKDIR /srv/backend
EXPOSE 8000

# Liveness: the API answers at all. /api/health returns 503 "degraded" when a dependency
# (e.g. Ollama) is down; that is reported in the body, not treated as a dead container.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import sys,urllib.request as u,urllib.error as e\ntry: u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)\nexcept e.HTTPError as x: sys.exit(x.code != 503)\nexcept Exception: sys.exit(1)"]

# API by default (Linux needs no selector-loop flag). Worker: arq app.worker.WorkerSettings
# Migrations: alembic upgrade head (run explicitly, never on API start).
# --proxy-headers: client IPs (login rate limit) come from X-Forwarded-For, trusted only from
# FORWARDED_ALLOW_IPS (uvicorn default 127.0.0.1; compose sets it for the web proxy).
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
