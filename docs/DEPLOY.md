# Deploy: Run with Docker

Two ways to run the project:

| Mode | What runs in Docker | Use it for |
|---|---|---|
| Dev (default, the Windows laptop) | Postgres, Redis, SearXNG, Chroma | Daily work. API and worker run natively with `uv run`, Ollama natively, the API uses the RTX 4050 |
| Full stack (profile `app`) | the above plus `migrate`, `api`, `worker`, `web` | A Linux or WSL2 host with an NVIDIA GPU, or a CPU-only demo |

Ollama always runs natively on the host (it needs the GPU and its own model store). Containers
reach it at `http://host.docker.internal:11434`.

**Why the containerised API is for GPU hosts or demos only.** The API embeds queries with BGE-M3
and reranks the top 20 passages with bge-reranker-v2-m3. On a CPU, reranking 20 passages takes
about 18 s per question. The default image ships CPU PyTorch (as `uv.lock` resolves it on
Linux), so without the GPU override it works but is slow. On the Windows laptop keep running the
API natively (see the Commands block in `CLAUDE.md`).

## Prerequisites

- Docker with Compose v2.24 or newer (Docker Desktop on Windows/macOS, Docker Engine on Linux).
- Ollama on the host with the model pulled: `ollama pull qwen3:8b`.
  - Linux: Ollama listens on 127.0.0.1 by default, which containers cannot reach. Start it with
    `OLLAMA_HOST=0.0.0.0` (systemd: `systemctl edit ollama`, add
    `Environment="OLLAMA_HOST=0.0.0.0"`), and keep port 11434 closed in the host firewall.
  - Docker Desktop (Windows/macOS): nothing to change; `host.docker.internal` reaches the host.
- About 10 GB of disk: the backend image (CPU torch) is about 3 GB unpacked (680 MB compressed),
  plus about 4.5 GB of model weights on first use.
- GPU mode only: an NVIDIA driver and the NVIDIA Container Toolkit (on WSL2, the Windows driver
  plus Docker Desktop's WSL2 backend is enough).

## 1. Create `.env`

Copy `.env.example` to `.env` in the repo root and set at least `JWT_SECRET` (a random string,
e.g. `py -c "import secrets; print(secrets.token_urlsafe(48))"`). Never commit `.env`. The app
containers set `REQUIRE_STRONG_JWT_SECRET=true`, so they refuse to start while `JWT_SECRET` is
missing, `change-me` or shorter than 32 characters (a native dev API only logs a warning).

Compose passes `.env` to the backend containers, then overrides the connection settings so they
use service names instead of host ports:

| Variable | Value in containers |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...@postgres:5432/...` (built from `POSTGRES_*`) |
| `REDIS_URL` | `redis://redis:6379/0` |
| `CHROMA_URL` | `http://chroma:8000` |
| `SEARXNG_URL` | `http://searxng:8080` |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` (change with `OLLAMA_DOCKER_URL` in `.env`) |
| `UPLOAD_DIR`, `BM25_DIR` | `/srv/data/...` on the shared `app_data` volume |

Optional host ports (in `.env`): `API_HOST_PORT` (default 8000), `WEB_HOST_PORT` (default 3000).
If the native API is already on 8000, set `API_HOST_PORT=8002`.

Keep `APP_ENV=dev` unless the site is served over HTTPS: in `prod` the auth cookie is marked
`Secure` and browsers drop it on plain `http://127.0.0.1:3000`.

## 2. Build, migrate, start

```bash
docker compose --profile app build                # backend image (api/worker/migrate) + web
docker compose up -d                              # infra only; wait until all four are healthy
docker compose --profile app run --rm migrate     # alembic upgrade head (one-shot)
docker compose --profile app up -d                # api, worker, web (+ infra)
docker compose --profile app ps
curl http://127.0.0.1:8000/api/health             # 200 ok, or 503 "degraded" naming the failing check
```

Open the web app at http://127.0.0.1:3000. nginx serves the built frontend and proxies `/api` to
the api service with buffering off, so chat answers stream (SSE).

Migrations never run on API start. Run `migrate` again after pulling new code that adds a
migration.

The first question (and the first upload) downloads BGE-M3 and the reranker into the `hf_cache`
volume; later starts reuse it.

## 3. Sample data (seed users, ingest the corpus)

Rendering the corpus (`scripts.generate_sample_docs`) needs Pillow, which is a dev dependency and
not in the image (`--no-dev`). Render it on the host, copy it into the shared volume, then seed
and ingest inside the api container:

```bash
cd backend && uv run python -m scripts.generate_sample_docs && cd ..   # writes data/sample_corpus
docker compose --profile app cp data/sample_corpus api:/srv/data/
docker compose --profile app exec api python -m scripts.seed_users       # prints passwords once
docker compose --profile app exec api python -m scripts.ingest_sample
docker compose --profile app exec api python -m eval.build_golden --check
```

## 4. GPU (Linux or WSL2 with an NVIDIA GPU)

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app build api
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d
```

`docker-compose.gpu.yml` builds the api with `--build-arg TORCH_VARIANT=cu130` (the CUDA wheel of
the locked torch version, tagged `college-rag-backend:gpu`), sets `ML_DEVICE=cuda` and reserves
one GPU for the api. The worker keeps embedding on the CPU (ADR-021). With a 6 GB card Ollama and
the API share the GPU exactly as in native mode (ADR-020); nothing else should use it.

The CUDA build is larger (about 5 GB more) and needs an NVIDIA driver that supports CUDA 13.

## Volumes

| Volume | Holds |
|---|---|
| `pg_data`, `redis_data`, `chroma_data` | infra data (unchanged from dev mode) |
| `app_data` | uploads, BM25 indexes, rendered sample corpus (api and worker share it) |
| `hf_cache` | Hugging Face model weights |

`docker compose --profile app down` stops everything and keeps the volumes. Adding `-v` deletes
them (all documents, indexes and accounts), so do not.

## Windows notes

- On the laptop, use the native API (`uv run uvicorn ... --loop asyncio:SelectorEventLoop`,
  ADR-024). Inside Linux containers the selector-loop flag is not needed.
- The api container and the native API both default to port 8000; stop one, or set
  `API_HOST_PORT`.
- Docker Desktop has no NVIDIA passthrough for Windows containers; GPU mode needs the WSL2
  backend. On a 6 GB laptop GPU it is simpler to keep the API native.
- Use `127.0.0.1`, not `localhost`, in URLs on the host.

## Image layout (backend/Dockerfile)

- Multi-stage: `uv sync --locked --no-dev` in a builder, then only the virtualenv and code are
  copied into a `python:3.12-slim` runtime with Tesseract (OCR) installed.
- Runs as a non-root user (`app`, uid 10001).
- Repo layout is kept (`/srv/backend`, `/srv/corpus`, `/srv/data`) so settings resolve paths the
  same way as on the laptop.
- One image, three commands: `uvicorn app.main:create_app --factory` (default, api),
  `arq app.worker.WorkerSettings` (worker), `alembic upgrade head` (migrate).
- Healthcheck: the API answers `/api/health` (200 or 503). A 503 means a dependency is down, which
  the body reports; it does not mark the container dead.
