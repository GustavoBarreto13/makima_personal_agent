# makima-embed — embeddings locais (FastEmbed/ONNX) para o RAG da Kurisu (spec 085).
FROM python:3.12-slim

WORKDIR /app

# curl só para o healthcheck do compose.
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

COPY services/makima_embed/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Só o serviço (nada do resto do monorepo).
COPY services/__init__.py services/__init__.py
COPY services/makima_embed services/makima_embed

# Cache do modelo em volume (não rebaixa a cada deploy).
ENV EMBED_CACHE_DIR=/models
VOLUME ["/models"]

EXPOSE 8095
CMD ["uvicorn", "services.makima_embed.app:app", "--host", "0.0.0.0", "--port", "8095"]
