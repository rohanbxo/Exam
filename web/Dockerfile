# The simple web version, small enough for a free server with 512 MB of memory.
# The full version uses the Dockerfile in the main folder.

FROM node:22-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM python:3.12-slim
RUN useradd -m -u 1000 user
WORKDIR /app
COPY web/requirements.txt web/
RUN pip install --no-cache-dir -r web/requirements.txt
COPY app ./app
COPY --from=frontend-build /frontend/dist ./static
RUN mkdir uploads chroma_store && chown user:user uploads chroma_store
USER user

# Fewer memory pools and threads, which matter more here than speed.
ENV PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    OMP_NUM_THREADS=1 \
    WEB_VERSION=true

# Render says which port to use.
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
