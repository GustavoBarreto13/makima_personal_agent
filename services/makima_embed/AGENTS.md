# AGENTS.md — services/makima_embed

## O que é

**`makima-embed`** (spec 085): serviço interno que transforma texto em vetores de 768 dimensões, na CPU da própria VPS
(FastEmbed + ONNX), sem nenhuma chamada externa. É a base do RAG local da Kurisu (`agents/kurisu/rag_local/embeddings.py`
é o cliente). Não publica porta fora da `dokploy-network` (`http://makima-embed:8095`).

## Arquivos

| Arquivo | Papel |
|---|---|
| `app.py` | FastAPI: `POST /embed` e `GET /healthz`; carrega o modelo uma vez (thread-safe) |
| `Dockerfile` / `requirements.txt` | imagem própria, com o modelo num volume (não rebaixa a cada deploy) |

## Rotas

- `POST /embed` `{"texts": [...], "kind": "query" | "passage"}` → `{model, dim, vectors}`.
- `GET /healthz` → `{status, model, dim}`; **503 enquanto o modelo ainda carrega** (o healthcheck do compose espera isso).

## Decisões

- **Modelo `intfloat/multilingual-e5-base`**: não está na lista nativa do FastEmbed, então é registrado com
  `TextEmbedding.add_custom_model`.
- **Prefixos do e5 aplicados aqui, numa fonte só** (`query: ` para perguntas, `passage: ` para trechos): quem chama só
  informa o `kind`. Sem os prefixos a qualidade da busca cai bastante.
- **Limite de textos por chamada** (`EMBED_MAX_TEXTS`) protege a memória do container.

## Variáveis de ambiente

| Variável | Padrão | Para quê |
|---|---|---|
| `EMBED_MODEL` | `intfloat/multilingual-e5-base` | Nome do modelo (compose) |
| `EMBED_DIM` | `768` | Dimensão esperada dos vetores (compose) |
| `EMBED_THREADS` | `2` | Threads de CPU do ONNX (compose) |
| `EMBED_MAX_TEXTS` | `128` | Máximo de textos por `POST /embed` |
| `EMBED_MODEL_REPO` | o próprio nome do modelo | Repositório do Hugging Face de onde baixar |
| `EMBED_MODEL_FILE` | `onnx/model.onnx` | Arquivo ONNX dentro do repositório |
| `EMBED_CACHE_DIR` | `/models` | Pasta (volume) onde o modelo fica guardado |

Quem consome (cliente, índice, fallback): `agents/kurisu/AGENTS.md` § "RAG local (spec 085)".
