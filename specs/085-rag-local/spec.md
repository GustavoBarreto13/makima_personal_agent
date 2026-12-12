# Feature Specification: RAG Local Universal na VPS (Kurisu + Cofre PT-BR + Multi-LLM)

**Feature Branch**: `085-rag-local`

**Created**: 2026-12-12

**Status**: Planned (plano completo em `plan.md`; tarefas na Kaguya: **#922** e subtarefas **#923–#928**, lista "VPS & Projetos")

**Input**: Substituir o Vertex AI RAG Engine (`VERTEX_RAG_CORPUS` / `VERTEX_RAG_CORPUS_OPERACIONAL`) por um RAG 100% local na VPS (4 vCPU / 16 GB RAM), indexando direto do PostgreSQL o novo Cofre em português (`Obisidan-Knowledge-Base`: `40 Biblioteca/`, `30 Temas/`, `20 Notas/`, corte por seção `##`) e todos os agentes da Makima sem duplicação, expondo consumo universal para Claude, Gemini, Hermes, IDEs e automações, painel visual em `/kurisu`, monitoramento no Uptime Kuma e documentação em `/opt/vps_configs/10-rag-local/`.

---

## User Scenarios & Testing

### User Story 1 - Busca Híbrida Local no Novo Cofre em Português e nos Agentes (Priority: P1)

Pergunto à Kurisu (pelo Hermes, pelo modal "Perguntar à Kurisu", pelo Conselho da Violet ou pelo Digest da Kaguya) sobre qualquer conceito, aula, vídeo, artigo de `40 Biblioteca/` ou fato pessoal registrado nos agentes, e recebo trechos precisos em português, cortados por seção `##` com cabeçalho `Título › Seção | tema | caminho`, link original (`url` do YouTube/Drive) e zero dependência do Vertex AI ou do GCS.

**Independent Test**: Com `RAG_BACKEND=local`, chamar `buscar_na_base("algoritmo caixa d'água hábitos")` retorna a seção `##` correspondente de `40 Biblioteca/Artigos/Algoritmo de hábitos da caixa d'água.md` em < 100 ms, sem chamadas externas à GCP.

**Acceptance Scenarios**:
1. **Given** uma nota tratada em `40 Biblioteca/` ou hub em `30 Temas/`, **When** o indexador roda, **Then** cada seção `##` autossuficiente (e o bloco `[!resumo]`) vira um pedaço em `rag_chunks` com cabeçalho `Título › Seção | tema | caminho`, frontmatter extraído para colunas/tags e `## Minhas notas` vazia descartada.
2. **Given** arquivos em `00 Inbox/`, `90 Sistema/`, `wiki/` (legado), `wiki_work/` ou `Modelos/`, **When** o indexador roda, **Then** nenhum deles entra em `rag_chunks`, e `NOTES_GIT_READONLY` impede qualquer escrita de volta nas fontes brutas.
3. **Given** um filme/livro/série/anime/pessoa ligado a `50 Mídia/` ou `60 Pessoas/` via `kurisu_note_entities`, **When** o exporter operacional roda, **Then** metadados da tabela do agente e resenha/sessões da nota são consolidados em um único registro por item, sem duplicação.
4. **Given** `RAG_BACKEND=shadow`, **When** `buscar_na_base` ou `buscar_na_wiki` é chamada, **Then** a resposta ao usuário continua vindo do Vertex enquanto a busca local roda em paralelo registrando latência e sobreposição nos logs.

---

### User Story 2 - Consumo Universal em Outros LLMs e Automações (Priority: P1)

Conecto o mesmo RAG local no `claude.ai` (Web e App de celular), Claude Code, Antigravity, Gemini CLI, Cursor e fluxos externos (n8n / scripts / terminal) por um endpoint somente-leitura enxuto, sem expor tools de escrita do Caderno nem estourar a janela de contexto.

**Independent Test**: `POST https://mcp.gusstavo42-vps.cloud/mcp/rag/` com `Authorization: Bearer <TOKEN_EXTERNO>` lista exatamente as 4 tools read-only (`rag_search`, `rag_search_biblioteca`, `rag_read_note`, `rag_list_tags_and_themes`) e responde a uma consulta filtrada por `tema` ou `tag`.

**Acceptance Scenarios**:
1. **Given** `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS`, **When** um cliente MCP externo autenticado chama `rag_search(query, tema="neurociencia")`, **Then** recebe os melhores pedaços filtrados pelo vocabulário de `90 Sistema/Tags.md` com `url`, `autor`, `tags` e flag `cobertura`.
2. **Given** uma automação sem suporte a MCP (n8n, script, atalho HTTP), **When** envia `POST /api/rag/search` com Bearer token válido, **Then** recebe o mesmo payload JSON estruturado (e `401` sem token).
3. **Given** acesso SSH à VPS, **When** rodo `python -m scripts.qmd "<pergunta>"`, **Then** consulto o índice híbrido direto no terminal.

---

### User Story 3 - Painel Visual "Memória RAG" em `/kurisu` e Alertas no Uptime Kuma (Priority: P2)

Acompanho pelo Webapp ou App Android em `/kurisu` a cobertura do índice por pasta/agente, testo buscas inspecionando os chunks e scores (Semântico × BM25 × RRF) sem gastar chamadas de LLM, e sou alertado automaticamente pelo Uptime Kuma se o motor de embeddings, o banco vetorial, o sync agendado ou a rota MCP externa falharem.

**Independent Test**: Abrir o modal "Memória RAG" em `/kurisu`, disparar uma consulta na aba "Testar Busca (Raio-X)" e visualizar os chunks retornados com scores e latência; verificar `GET /api/rag/healthz` respondendo `{"status": "ok"}` para o Uptime Kuma.

**Acceptance Scenarios**:
1. **Given** o painel "Memória RAG" em `/kurisu`, **When** abro as 3 abas (*Saúde & Cobertura*, *Testar Busca / Raio-X*, *Atividade*), **Then** vejo contagens reais por domínio, avisos clicáveis de notas pendentes/BOM/YAML inválido, histórico de `rag_sync_runs` e consigo disparar sync incremental manual.
2. **Given** os 4 monitores no Uptime Kuma (`makima-embed`, `/api/rag/healthz`, Push `UPTIME_PUSH_RAG_SYNC` e HTTPS `/mcp/rag/`), **When** qualquer elo cai ou atrasa além do limite, **Then** o Kuma detecta e dispara alerta.

---

## Requirements

- **FR-001** Armazenamento vetorial e lexical unificado no `makima-db` (`pgvector/pgvector:pg15`, extensão `vector`, índice HNSW em `vector(768)` + GIN em `tsvector` e `tags TEXT[]`), coberto pelo `backup_postgres` diário.
- **FR-002** Geração de embeddings 100% local em container interno `makima-embed` (`FastEmbed` ONNX `int8`, `intfloat/multilingual-e5-base` com prefixos `query: ` / `passage: `), com `healthcheck`, limite de memória e **nenhuma porta publicada em `0.0.0.0`**.
- **FR-003** Chunking das pastas de conhecimento (`KURISU_RAG_FOLDERS="40 Biblioteca, 20 Notas, 30 Temas"`) por seção `##` (e `###` se > 700 palavras), strip de BOM UTF-8, extração de frontmatter PT-BR sem poluir o vetor com YAML cru, descarte de `## Minhas notas` vazia e cabeçalho obrigatório `Título › Seção | tema | caminho`.
- **FR-004** Indexação incremental 100% Postgres → Postgres via `content_hash` (tanto para `kurisu_notes` quanto para os exporters dos agentes), bloqueando `00 Inbox`, `90 Sistema`, `wiki` legado e `wiki_work`, com trava anti-catástrofe ≤ 50% em remoções.
- **FR-005** Unificação dos itens de mídia e pessoas (`Akane`, `Frieren`, `Mai`, `Marin`, `Komi`) via `JOIN` entre as tabelas dos agentes, `kurisu_note_entities` e `kurisu_notes` (`50 Mídia/`, `60 Pessoas/`), evitando duplicação no índice.
- **FR-006** Busca híbrida por Reciprocal Rank Fusion (RRF) entre similaridade de cosseno (HNSW) e Full-Text Search (`portuguese` + `simple` peso `'A'`), preservando `aplicar_recencia`, `garantir_slot_wiki` e o contrato `{status, trechos, mensagem}` de `buscar_na_base` e `buscar_na_wiki`.
- **FR-007** Chave `RAG_BACKEND` (`vertex` | `shadow` | `local`, padrão inicial `shadow` após backfill) permitindo validação comparativa e rollback instantâneo sem downtime.
- **FR-008** Domínio MCP somente-leitura `/mcp/rag/` (4 tools), endpoint REST `POST /api/rag/search` autenticado por Bearer token, `GET /api/rag/healthz` e CLI `scripts/qmd.py`.
- **FR-009** Painel visual `RagDialog.tsx` integrado ao Design System em `/kurisu` (3 abas: *Saúde & Cobertura*, *Raio-X de Busca* e *Atividade*).
- **FR-010** Conformidade integral com `/opt/vps_configs/AGENTS.md`: testes/builds sempre com limites (`--memory=3g --cpus=2`), zero segredos em documentação e registro completo em `/opt/vps_configs/10-rag-local/` (`simples.md`, `tecnico.md`, `originais/`) + arquivos transversais.

## Fora de escopo (nesta spec)
- Indexação de `wiki_work/` (wiki corporativo BigQuery/Netshoes): permanece isolado com `space = 'work'` fora deste índice pessoal por decisão explícita.
- Conectores que exigem servidor OAuth 2.1 completo com DCR + PKCE (ChatGPT web) ou interfaces web fechadas sem suporte a MCP remoto customizado (`gemini.google.com` consumidor).
