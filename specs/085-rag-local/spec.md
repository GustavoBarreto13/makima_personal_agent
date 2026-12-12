# Feature Specification: RAG Local Universal na VPS (Kurisu + Cofre PT-BR + Multi-LLM)

**Feature Branch**: `085-rag-local`

**Created**: 2026-12-12 · **Revisada**: 2026-12-12 (conferência contra o código: contrato dos consumidores, privacidade da porta externa, limites do modelo)

**Status**: Planned (plano completo em `plan.md`; tarefas na Kaguya: **#922** e subtarefas **#923–#928**, lista "VPS & Projetos")

**Input**: Substituir o Vertex AI RAG Engine (`VERTEX_RAG_CORPUS` / `VERTEX_RAG_CORPUS_OPERACIONAL`) por um RAG 100% local na VPS (4 vCPU / 16 GB RAM), indexando direto do PostgreSQL o novo Cofre em português (`Obisidan-Knowledge-Base`: `40 Biblioteca/`, `30 Temas/`, `20 Notas/`, corte por seção `##`) e todos os agentes da Makima sem duplicação, expondo consumo universal para Claude, Gemini, Hermes, IDEs e automações, painel visual em `/kurisu`, monitoramento no Uptime Kuma e documentação em `/opt/vps_configs/10-rag-local/`.

---

## Consumidores atuais que NÃO podem quebrar

A troca de motor é invisível para quem já usa o RAG. Todos chamam `buscar_na_base` / `buscar_na_wiki` (`agents/kurisu/tools.py`) e dependem do contrato `{status, trechos, mensagem}` e dos campos de cada trecho:

| Consumidor | Onde | O que ele usa do trecho |
|---|---|---|
| Hermes (Telegram/WhatsApp) e Makima interna | `/mcp/kurisu` → `agents/kurisu/toolset.py` | `texto`, `fonte` (cita a nota) |
| Conselho do Dia, conversa do Conselho, revisão semanal, leitura emocional (Violet) | `agents/kurisu/violet_ai.py::recuperar_amplo` | `uri` (deduplicação), `fonte` (identidade da nota em `_pagina`, título em `titulo_da_fonte`, `penalizar_repetidas`), `status` (`counsel._precisa_busca_web` dispara a busca web com < 2 trechos) |
| Digest da Kaguya | `agents/kaguya/digest.py::_query_kurisu_context` | `status`, top-5 `trechos` |
| Perguntar à Kurisu (Caderno) | `agents/kurisu/notes/ai.py::_rag_ids` | `fonte`/`uri` → `rag_note_id` (id da nota) |
| Recência e slot da wiki | `agents/kurisu/recency.py` | `score` em [0,1] (faixas de 0,02), `doc_date`, `domain is None` = wiki |

---

## User Scenarios & Testing

### User Story 1 - Busca Híbrida Local no Novo Cofre em Português e nos Agentes (Priority: P1)

Pergunto à Kurisu (pelo Hermes, pelo modal "Perguntar à Kurisu", pelo Conselho da Violet ou pelo Digest da Kaguya) sobre qualquer conceito, aula, vídeo, artigo de `40 Biblioteca/` ou fato pessoal registrado nos agentes, e recebo trechos precisos em português, cortados por seção `##` com cabeçalho `Título › Seção | tema | caminho`, link original (`url` do YouTube/Drive) e zero dependência do Vertex AI ou do GCS.

**Independent Test**: Com `RAG_BACKEND=local`, chamar `buscar_na_base("algoritmo caixa d'água hábitos")` retorna a seção `##` correspondente de `40 Biblioteca/Artigos/Algoritmo de hábitos da caixa d'água.md` com p95 < 150 ms (embedding da consulta incluso), sem chamadas externas à GCP.

**Acceptance Scenarios**:
1. **Given** uma nota tratada em `40 Biblioteca/` ou hub em `30 Temas/`, **When** o indexador roda, **Then** cada seção `##` autossuficiente (e o bloco `[!resumo]`) vira um pedaço em `rag_chunks` com cabeçalho `Título › Seção | tema | caminho`, frontmatter extraído para colunas/tags e `## Minhas notas` vazia descartada.
2. **Given** arquivos em `00 Inbox/`, `90 Sistema/`, `wiki_work/`, `Modelos/` ou qualquer pasta de espaço `work` em `kurisu_folder_prefs`, **When** o indexador roda, **Then** nenhum deles entra em `rag_chunks`, e `NOTES_GIT_READONLY` impede qualquer escrita de volta nas fontes brutas.
3. **Given** um filme/livro/série/anime/pessoa ligado a uma nota via `kurisu_note_entities`, **When** o exporter operacional roda, **Then** metadados da tabela do agente e resenha/sessões da nota são consolidados em **um único** registro por item, e essa nota **não** entra também no domínio `caderno`.
4. **Given** `RAG_BACKEND=shadow`, **When** `buscar_na_base` ou `buscar_na_wiki` é chamada, **Then** a resposta ao usuário continua vindo do Vertex enquanto a busca local roda em paralelo (sem atrasar a resposta) registrando latência e sobreposição do top-5 nos logs.
5. **Given** `RAG_BACKEND=local`, **When** o Conselho do Dia é gerado, **Then** ele continua citando a wiki/biblioteca (slot garantido), não cita a mesma nota mais de `MAX_PER_PAGE` vezes e cai na busca web quando a base não tem nada relevante — exatamente como com o Vertex.
6. **Given** `RAG_BACKEND=local`, **When** uso "Perguntar à Kurisu" no Caderno, **Then** as notas achadas pela busca semântica abrem pelo `note_id`, como hoje.

---

### User Story 2 - Consumo Universal em Outros LLMs e Automações (Priority: P1)

Conecto o mesmo RAG local no `claude.ai` (Web e App de celular), Claude Code, Antigravity, Gemini CLI, Cursor e fluxos externos (n8n / scripts / terminal) por um endpoint somente-leitura enxuto, sem expor tools de escrita do Caderno, **sem expor meus dados pessoais por padrão** e sem estourar a janela de contexto.

**Independent Test**: `POST https://mcp.gusstavo42-vps.cloud/mcp/rag/` com `Authorization: Bearer <TOKEN_EXTERNO>` lista exatamente as 4 tools read-only (`rag_search`, `rag_search_biblioteca`, `rag_read_note`, `rag_list_tags_and_themes`) e responde a uma consulta filtrada por `tema` ou `tag` — só com pedaços do corpus `biblioteca`.

**Acceptance Scenarios**:
1. **Given** `rag` em `MAKIMA_MCP_EXTERNAL_DOMAINS`, **When** um cliente MCP externo autenticado chama `rag_search(query, tema="neurociencia")`, **Then** recebe os melhores pedaços filtrados pelo vocabulário de `90 Sistema/Tags.md` com `url`, `autor`, `tags` e flag `cobertura`.
2. **Given** `RAG_EXTERNAL_CORPORA` sem `operacional` (padrão), **When** um cliente externo pede `rag_search(query, domain="diario")` ou `rag_read_note("Pessoas/Fulano")`, **Then** recebe resultado vazio / `forbidden` — diário, finanças, pessoas, tarefas e Caderno pessoal nunca saem pela porta externa sem opt-in explícito. `journal_unsaid` ("Não ditos") nunca é indexado.
3. **Given** uma automação sem suporte a MCP (n8n, script, atalho HTTP), **When** envia `POST https://mcp.gusstavo42-vps.cloud/api/rag/search` com Bearer token externo válido, **Then** recebe o mesmo payload JSON estruturado das tools (e `401` sem token, `403` com token fora do escopo `rag`).
4. **Given** acesso SSH à VPS, **When** rodo `python -m scripts.qmd "<pergunta>"`, **Then** consulto o índice híbrido direto no terminal (com acesso aos dois corpora, porque é local).

---

### User Story 3 - Painel Visual "Memória RAG" em `/kurisu` e Alertas no Uptime Kuma (Priority: P2)

Acompanho pelo Webapp ou App Android em `/kurisu` a cobertura do índice por pasta/agente, testo buscas inspecionando os chunks e scores (Semântico × BM25 × RRF) sem gastar chamadas de LLM, e sou alertado automaticamente pelo Uptime Kuma se o motor de embeddings, o banco vetorial, o sync agendado ou a rota MCP externa falharem.

**Independent Test**: Abrir o modal "Memória RAG" em `/kurisu`, disparar uma consulta na aba "Testar Busca (Raio-X)" e visualizar os chunks retornados com scores e latência; verificar `GET /api/rag/healthz` respondendo `{"status": "ok"}` para o Uptime Kuma.

**Acceptance Scenarios**:
1. **Given** o painel "Memória RAG" em `/kurisu`, **When** abro as abas *Saúde & Cobertura*, *Testar Busca / Raio-X* e *Atividade*, **Then** vejo contagens reais por domínio, avisos clicáveis de notas pendentes/BOM/YAML inválido, histórico de `rag_sync_runs` e consigo disparar sync incremental manual.
2. **Given** os 4 monitores no Uptime Kuma (`makima-embed`, `/api/rag/healthz`, Push `UPTIME_PUSH_RAG_SYNC` e HTTPS `/mcp/rag/`), **When** qualquer elo cai ou atrasa além do limite, **Then** o Kuma detecta e dispara alerta.

---

### User Story 4 - Acompanhar Qualidade e Desempenho Depois do Cutover (Priority: P2)

Depois que o `shadow` sai, continuo sabendo se o RAG está rápido e acertando nas buscas reais (Hermes, Conselho, Digest, Perguntar, portas externas). Se a qualidade cair aos poucos (nota nova mal cortada, piso de relevância desatualizado, modelo trocado), sou avisado sem precisar abrir o painel.

**Independent Test**: Fazer 10 buscas pelo Hermes e pelo Raio-X, abrir a aba *Desempenho* em `/kurisu` e ver as 10 linhas contadas (por consumidor), com p50/p95, taxa de `vazio` e taxa de queda para só texto; rodar `python -m scripts.eval_local_rag` e ver o Recall@5 gravado em `rag_eval_runs`.

**Acceptance Scenarios**:
1. **Given** qualquer chamada de `buscar_na_base`, `buscar_na_wiki`, `/mcp/rag/`, `/api/rag/search`, `qmd` ou Raio-X, **When** a busca termina (com sucesso, `vazio` ou erro), **Then** uma linha entra em `rag_query_log` com consumidor, motor, latência (embedding e banco separados), quantidade de trechos, melhor score e status — **sem o texto da pergunta** (só o hash) e sem atrasar a resposta.
2. **Given** a aba *Desempenho* do painel, **When** escolho 7 ou 30 dias, **Then** vejo por dia: p50/p95 de latência, volume por consumidor, taxa de `vazio`, taxa de queda para `fts`, distribuição do melhor score e o histórico do Recall@5 semanal.
3. **Given** o job semanal de avaliação, **When** o Recall@5 das perguntas-ouro fica abaixo de 0,8 (ou cai mais de 0,1 contra a semana anterior), **Then** chega um aviso na Central de Avisos (tipo `kurisu_rag_qualidade`) com as perguntas que erraram.
4. **Given** o p95 diário acima de 300 ms ou a taxa de `fts` (embed fora do ar) acima de 5% em um dia, **When** o resumo diário roda, **Then** chega um aviso `kurisu_rag_desempenho`.
5. **Given** linhas com mais de 90 dias em `rag_query_log`, **When** o job diário roda, **Then** elas são apagadas (os agregados diários ficam em `rag_query_daily`).

---

### Edge Cases

- **YAML inválido ou ausente**: a nota é indexada sem os metadados (só título/caminho), e um aviso entra em `rag_sync_runs.details` e no painel. Nunca derruba o sync.
- **BOM UTF-8 / CRLF**: removidos antes de calcular o `content_hash`, para não reindexar à toa.
- **`makima-embed` fora do ar**: a busca cai para **só texto** (FTS) com `status="ok"` e `motor="fts"` no trecho, mais um aviso no log. O sync aborta o ciclo (não grava pedaço sem vetor) e marca `status='error'`.
- **Nota movida ou renomeada**: o `source_ref` é `note:<id>` (estável), então os pedaços são atualizados no lugar (path/header novos), sem apagar e recriar.
- **Nota na lixeira** (`deleted_at`): os pedaços saem no próximo ciclo, respeitando a trava ≤ 50% por domínio.
- **Seção gigante** (> ~350 palavras): subdividida por `###` e depois por parágrafo, para caber nos 512 tokens do modelo.
- **Nada relevante**: abaixo do piso de relevância a resposta é `status="vazio"` (não devolve top-N lixo).
- **Troca de modelo de embeddings**: `embed_model` diferente do configurado força reindexação total, e a busca nunca mistura vetores de modelos diferentes.

---

## Requirements

- **FR-001** Armazenamento vetorial e lexical unificado no `makima-db` (`pgvector/pgvector:pg15` com **pgvector ≥ 0.8**, extensão `vector`, índice HNSW em `vector(768)` + GIN em `tsvector` e `tags TEXT[]`), coberto pelo `backup_postgres` diário.
- **FR-002** Geração de embeddings 100% local em container interno `makima-embed` (`FastEmbed` ONNX, `intfloat/multilingual-e5-base` registrado via `TextEmbedding.add_custom_model` — não está na lista nativa — com prefixos `query: ` / `passage: `; versão `int8` só se a quantização mantiver o recall das perguntas-ouro), com `healthcheck`, limite de memória e **nenhuma porta publicada em `0.0.0.0`**. Plano B nativo: `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` (768 dims).
- **FR-003** Chunking das pastas de conhecimento (`KURISU_RAG_FOLDERS="40 Biblioteca, 20 Notas, 30 Temas"`) por seção `##`; seção com mais de ~350 palavras é subdividida por `###` e depois por parágrafo (o e5 lê no máximo 512 tokens). Strip de BOM UTF-8, extração de frontmatter PT-BR sem poluir o vetor com YAML cru, descarte de `## Minhas notas` vazia e cabeçalho obrigatório `Título › Seção | tema | caminho`.
- **FR-004** Indexação incremental 100% Postgres → Postgres via `content_hash` (tanto para `kurisu_notes` quanto para os exporters dos agentes), bloqueando `00 Inbox`, `90 Sistema`, `wiki_work`, `Modelos` e **toda pasta de espaço `work`** (`notes/rules.py::effective_space`), com trava anti-catástrofe ≤ 50% em remoções. A `wiki/` legada continua indexada até ser arquivada na Fase 5 (só sai do índice depois de movida).
- **FR-005** Unificação dos itens de mídia e pessoas (`Akane`, `Frieren`, `Mai`, `Marin`, `Komi`) via `JOIN` entre as tabelas dos agentes, `kurisu_note_entities` e `kurisu_notes`, evitando duplicação: **nota com linha em `kurisu_note_entities` não entra no domínio `caderno`**. `journal_unsaid` nunca é indexado.
- **FR-006** Busca híbrida por Reciprocal Rank Fusion (RRF, `k=60`, 40 candidatos por ramo) entre similaridade de cosseno (HNSW, `hnsw.iterative_scan` para filtros) e Full-Text Search (`portuguese` + `simple` peso `'A'`), preservando `aplicar_recencia`, `garantir_slot_wiki` e o contrato de `buscar_na_base`/`buscar_na_wiki`:
  - `score` devolvido em **[0,1]** (cosseno do pedaço); RRF/BM25/cosseno brutos em `scores` (campo extra, só Raio-X);
  - **piso de relevância** (`KURISU_RELEVANCE_THRESHOLD`, calibrado no `shadow`): sem pedaço acima dele → `status="vazio"`;
  - corpus `biblioteca` devolve **`domain=None`** (a pasta vai em `subdomain`: `biblioteca`/`temas`/`notas`), para o slot da wiki seguir funcionando;
  - `fonte = "<Título>.md"` (uma por nota), `uri = "kurisu://<path>#<chunk_idx>"` (uma por pedaço); notas do Caderno mantêm `fonte` no padrão `AAAA-MM-DD__note-<id>.md` e todo trecho traz `note_id`;
  - campos extras: `note_id`, `section`, `header`, `url`, `tema`, `tags`, `autor`, `cobertura`, `motor` (`hibrido` | `fts`).
- **FR-007** Chave `RAG_BACKEND` (`vertex` | `shadow` | `local`, padrão inicial `shadow` após backfill), lida por `buscar_na_base`, `buscar_na_wiki` **e** `notes/ai.py::_rag_ids` (que deixa de depender de `VERTEX_RAG_CORPUS`). O shadow roda em thread separada com timeout e loga Jaccard do top-5 (`note_id`/`source_ref`) e latência p50/p95. **Critério de cutover**: Jaccard médio ≥ 0,6 e p95 local < 150 ms em 7 dias, mais o conjunto de perguntas-ouro aprovado. O sync do Vertex só é desligado **14 dias após** o cutover; até lá, `RAG_BACKEND=vertex` é rollback instantâneo.
- **FR-008** Portas externas somente-leitura, todas no host `makima-mcp` (`https://mcp.gusstavo42-vps.cloud`, mesmo middleware Bearer escopado por domínio):
  - domínio MCP `/mcp/rag/` (4 tools, `readOnlyHint`);
  - REST `POST /api/rag/search` (o middleware mapeia `/api/rag/*` para o domínio `rag`);
  - `RAG_EXTERNAL_CORPORA` (padrão `biblioteca`) define o que as portas externas enxergam, e `rag_read_note` só lê notas dentro de `KURISU_RAG_FOLDERS`.
  Internas: `GET /api/rag/healthz` no `makima-web` (sem auth, só status e contagens, rede interna), rotas do painel `/api/kurisu/rag/*` (JWT do webapp) e CLI `scripts/qmd.py`.
- **FR-009** Painel visual `RagDialog.tsx` integrado ao Design System em `/kurisu` (4 abas: *Saúde & Cobertura*, *Raio-X de Busca*, *Atividade* e *Desempenho* — ver FR-011), seguindo o fluxo `impeccable` + `makima-design-system` do repo (`audit:design`, `conformance.json`).
- **FR-010** Conformidade integral com `/opt/vps_configs/AGENTS.md`: testes/builds sempre com limites (`--memory=3g --cpus=2`, inclusive o `pytest`), zero segredos em documentação e registro completo em `/opt/vps_configs/10-rag-local/` (`simples.md`, `tecnico.md`, `originais/`) + arquivos transversais.

- **FR-011** Observabilidade contínua de qualidade e desempenho (vale em todos os modos, inclusive `vertex`, para comparar antes/depois):
  - `rag_query_log`: uma linha por busca (consumidor, porta, motor, `query_hash` SHA-256 com sal local — **nunca o texto**, latências separadas, nº de trechos, melhor score, status, `RAG_BACKEND` ativo), gravada fora do caminho da resposta (fila em memória + gravação em lote, perda tolerada em caso de crash); retenção de 90 dias;
  - `rag_query_daily`: agregados por dia × consumidor (volume, p50/p95, taxa de `vazio`, taxa de `fts`), guardados para sempre;
  - `rag_eval_runs`: avaliação semanal das perguntas-ouro (Recall@5, MRR, latência, modelo, perguntas que erraram);
  - avisos na Central de Avisos (`notifications`): `kurisu_rag_qualidade` (Recall@5 < 0,8 ou queda > 0,1) e `kurisu_rag_desempenho` (p95 diário > 300 ms ou `fts` > 5%);
  - aba *Desempenho* no painel `/kurisu` e, no modo `shadow`, as métricas de comparação (Jaccard, latência dos dois motores) também gravadas em `rag_query_log`, em vez de ficarem só no log do container.

### Key Entities

- **`rag_chunks`**: um pedaço indexável (seção `##` de nota ou documento operacional), com vetor, `tsvector`, metadados do frontmatter, `corpus`, `domain`, `space`, `embed_model` e `content_hash` da origem.
- **`rag_sync_runs`**: um ciclo do indexador (quem disparou, contagens, duração, avisos, erro).
- **`rag_query_log` / `rag_query_daily`**: registro de cada busca (sem o texto da pergunta) e o agregado diário que sobrevive à retenção.
- **`rag_eval_runs`**: uma execução da avaliação das perguntas-ouro.
- **Pergunta-ouro**: par pergunta → nota/seção esperada (`tests/fixtures/rag_golden.yaml`), usado para medir recall e aprovar o cutover.

## Success Criteria

- **SC-001** p95 de `buscar_na_base` em modo `local` < 150 ms (com embedding da consulta) e p95 da busca pura do Raio-X < 60 ms.
- **SC-002** Recall@5 ≥ 0,8 nas 20 perguntas-ouro (≥ o recall do Vertex nas mesmas perguntas).
- **SC-003** Zero chamadas à GCP (Vertex/GCS) com `RAG_BACKEND=local` — verificado por teste com o SDK do Vertex bloqueado.
- **SC-004** `makima-embed` usa ≤ 700 MB de RAM em regime, e o backfill completo termina em < 30 min.
- **SC-005** Os testes atuais de Conselho, memória e Perguntar (`test_kurisu_counsel.py`, `test_kurisu_memoria.py`, `test_kurisu_ai.py`) passam também com o motor local (fake), sem mudar as asserções.
- **SC-006** Nenhum pedaço dos domínios operacionais é devolvido por `/mcp/rag/` ou `/api/rag/search` com a configuração padrão.
- **SC-007** 100% das buscas aparecem em `rag_query_log` (conferido contra o contador do processo), o registro acrescenta < 2 ms ao p95, e o Recall@5 semanal fica gravado desde o primeiro backfill (o Vertex também é avaliado antes do cutover, para servir de linha de base).

## Fora de escopo (nesta spec)
- Indexação de `wiki_work/` e de qualquer pasta de espaço `work` (wiki corporativo BigQuery/Netshoes): permanece fora deste índice pessoal por decisão explícita.
- Conectores que exigem servidor OAuth 2.1 completo com DCR + PKCE (ChatGPT web) ou interfaces web fechadas sem suporte a MCP remoto customizado (`gemini.google.com` consumidor).
- Reranker neural (cross-encoder): só entra em spec futura se as perguntas-ouro mostrarem necessidade.
