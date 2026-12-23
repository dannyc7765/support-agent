FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
ARG PRELOAD_EMBEDDER=1
RUN if [ "$PRELOAD_EMBEDDER" = 1 ]; then python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction as E; E()(['x'])"; fi
COPY backend backend
COPY data data
WORKDIR /srv/backend
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
