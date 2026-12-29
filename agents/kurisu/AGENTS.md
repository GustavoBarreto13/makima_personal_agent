# Kurisu — Assistente da Base de Conhecimento

## O que é

**Kurisu Makise** (de Steins;Gate) é a especialista de **conhecimento/estudo** da Makima.
Ela consulta a base de conhecimento curada do usuário — a wiki pessoal **"Knowledge Base
Karpathy"** (mantida via skill `obsidian-wiki`) — e responde perguntas ancoradas nela.

Persona **única** no v1: direta, rigorosa, levemente sarcástica, mas dedicada ao
crescimento intelectual do usuário. Sobre a **wiki** opera em **modo somente leitura** — recupera e
responde, nunca cria nem edita as páginas dela. (O **Caderno** é outra coisa: no host MCP o domínio `kurisu` também
expõe `buscar_notas`, `ler_nota`, `criar_nota`, `anexar_na_nota`, `anexar_na_nota_do_dia` — `agents/kurisu/caderno_tools.py` — e
`anotar_no_item` — `item_note_tools.py`; todas só **acrescentam**, nunca apagam. O `kurisu_agent` ADK do coordinator segue só com
`buscar_na_base`.)

> A spec completa é a **027** (`specs/027-kurisu-knowledge-base/spec.md`). A **028**
> (`specs/028-kurisu-unified-memory/`) estende a memória da Kurisu para os dados do
> Postgres (diário, tarefas, finanças, mídia, pessoas) — **parcialmente implementada**:
> a fundação vive em `agents/kurisu/memory/` (`exporters.py` e `render.py`, que o RAG local
> reaproveita para indexar a memória operacional) e o motor puro de recência em
> `agents/kurisu/recency.py` (`aplicar_recencia` — reordena trechos por `doc_date`).
> O antigo sync para o Vertex AI RAG (`store.py`/`sync.py`) foi removido em dez/2026. A **031**
> (`specs/031-violet-tutor-idiomas/`) adiciona o **Tutor de Idiomas** — ver seção própria
> abaixo — persona Kurisu aplicada a um domínio novo (correção de escrita na Violet),
> **✅ implementada**. A **061** (`specs/061-violet-conselho-diario/`) adiciona o
> **Conselho do Dia** — ver seção própria abaixo — outra persona aplicada a um domínio
> novo da Violet (análise diária ancorada no RAG), **✅ implementada**.

---

## Flashcards (spec 089) — `cards/`

Subpacote `agents/kurisu/cards/`: flashcards no lugar do Anki, com FSRS-6 e Scheduler v3 (motores puros espelhados em TypeScript). Detalhes e invariantes em [`cards/AGENTS.md`](cards/AGENTS.md).

- **Dados:** 10 tabelas `anki_*` no PostgreSQL; mídia no GCS (`KURISU_ATTACHMENTS_BUCKET`), áudio por `edge-tts`.
- **Web:** telas em `/kurisu/cards`, API em `/api/kurisu/cards/*` (estudo e sync offline, editor, modelos, baralhos e filtrados, navegador, propostas, importação/exportação, manutenção e estatísticas).
- **MCP (`/mcp/kurisu`):** a leitura é sempre registrada; a escrita só com `KURISU_CARDS_MCP_WRITE=1`. `toolset.py` não lista essas tools (quem monta é `mcp_servers/makima/registry.py::cards_tools`).
- **Pontes:** Caderno → cards, Tutor → card, hábito `kurisu_cards` da Kaguya e baralhos marcados no RAG (domínio `flashcards`).

## Caderno de notas (spec 080)

A Kurisu também é dona do **Caderno**: notas em Markdown no Postgres, com pastas, tags, versões, lixeira e busca, editadas na página `/kurisu`. Lógica, regras e testes em [`notes/AGENTS.md`](notes/AGENTS.md). Os nomes das pastas do vault (modelos, nota do dia, filmes…) são configuráveis por `KURISU_FOLDER_<CHAVE>` (`notes/vault_layout.py`; ex.: `KURISU_FOLDER_FILMES="50 Mídia/Filmes"`) — trocar exige reiniciar `makima-web`, `makima-mcp` e `makima-scheduler`; `scripts/rename_kurisu_folders.py` move as notas existentes. Além de pastas/tags/versões/lixeira/busca, o Caderno tem `[[links]]` e backlinks, notas ligadas aos itens dos outros agentes, anexos no GCS, espelho Git com o vault do Obsidian, IA nas notas (perguntar, resumir, sugerir links/tags, extrair tarefas — sempre como proposta), **Estatísticas** (`tools_stats.get_stats_payload`, `GET /api/kurisu/stats`) e **Grafo** de notas (`tools_stats.get_graph`, `GET /api/kurisu/graph`). Continua valendo que a persona RAG (`buscar_na_base`) é somente leitura; o Caderno é a parte que escreve. No Hermes, `anotar_no_item` (`item_note_tools.py`, registrada só no domínio `kurisu` do host MCP, não no `kurisu_agent`) acrescenta texto à nota de um livro/filme/anime/série/pessoa — só acrescenta, nunca substitui nem apaga.

---

## Tutor de Idiomas na Violet (spec 031) — `tutor_mastery.py` + `tutor.py`

Um botão discreto em cada bullet do diário (Violet) pede uma análise de escrita em
inglês. A Kurisu analisa via **Gemini one-shot** (`google-genai`, não ADK — o webapp
nunca instancia ADK) e devolve correção gramatical mínima, reescrita natural/idiomática,
erros por conceito gramatical (com explicação em PT-BR), um resumo na voz dela e uma
nota 0–100. O resultado alimenta um **toggle no próprio bullet** (original ↔ corrigido,
o original nunca é sobrescrito) e um **perfil de maestria por conceito** que evolui ao
longo do tempo, exibido numa tela de progresso própria (`/journal` → aba "Tutor").

### Por que aqui e não em `agents/journal/`

O tutor **é** a Kurisu (persona + gancho futuro com a memória unificada — spec 028).
Isso cria um acoplamento cross-domain aceito e documentado: as tabelas
`journal_tutor_*` têm FK para `journal_bullets(id)` (ON DELETE CASCADE), mas
`agents/journal/` continua **sem** nenhuma dependência da Kurisu — quem conhece os
dois ao mesmo tempo é só o **router do webapp** (`webapp/backend/routers/journal.py`),
que importa `agents.kurisu.tutor` e compõe o campo `tutor` no payload de `GET /page`.

### Motor puro — `tutor_mastery.py`

Espelha `agents/kaguya/habit_strength.py` (EMA, sem banco, testável isolado), mas com
sinal por **análise em que o conceito apareceu** (não por dia — sem escrita, sem sinal;
**não há decaimento por ausência**, diferente do modelo de hábitos):

- `mastery(signals, weight=0.3)` — EMA cronológica (0–1); peso maior que o dos hábitos
  (0.1) porque a escrita melhora mais rápido e há menos amostras.
- `trend(signals)` — 2 EMAs (rápida/lenta); `None` com <3 sinais ("poucos dados").
- `summarize(signals)` — `{mastery, mastery_pct, trend, samples, correct}`.
- `estimate_cefr(recent_scores)` — nível A1–C2 pela média das notas recentes;
  `preliminary=True` com <5 análises. Derivado na leitura, **sem** chamada extra ao Gemini.
- `pick_next_focus(skills, guide_targets)` — sugestão determinística de próximo foco:
  prioriza os alvos do guia de estudo ativo (menor maestria entre eles); sem guia (ou
  sem dados nos alvos), cai para o conceito de menor maestria com `samples >= 3`.

Gate: `tests/agents/test_kurisu_tutor_mastery.py`.

### Lógica + Gemini — `tutor.py`

- `CONCEPTS_EN` — vocabulário canônico (~27 slugs + rótulo PT-BR: `verb-to-be`,
  `articles`, `past-simple`, `prepositions`, `phrasal-verbs`, ...). Injetado no prompt
  para manter os slugs estáveis entre análises; qualquer slug fora da lista vira
  `"outros"` (`_normalize_slug`). Rótulos são sempre derivados server-side (nunca
  confiamos no rótulo que o modelo eventualmente devolvesse).
- `_ensure_tutor_tables()` — cria as 4 tabelas `journal_tutor_{analyses,events,skills,guides}`
  (idempotente, chamada na importação — mesmo padrão de `agents/journal/tools.py`).
- `_build_prompt` + `_call_gemini` — chamada one-shot (`genai.Client(...).models.generate_content`,
  `response_schema` força JSON estruturado); autentica com `GEMINI_API_KEY`. Quando há um
  guia de estudo ativo, o prompt ganha um bloco extra de ênfase nos conceitos-alvo.
- `analisar_escrita(bullet_id, language='en')` — a tool principal (US1): chamada ao
  Gemini acontece **fora** da transação de escrita; falha → `{status:'error'}` sem
  gravar nada (FR-010). Sucesso: insere 1 `analyses`, N `events` (1 por conceito tocado)
  e recomputa (`UPSERT`) a `skills` de cada conceito a partir do histórico completo de
  events daquele `(language, concept_slug)`.
- `get_bullet_analysis` / `get_bullets_tutor_meta` — leitura para o toggle (US2); a
  segunda é 1 query agregada (`DISTINCT ON`) para compor o campo `tutor` de vários
  bullets de uma vez (evita N+1 no `GET /page`).
- `list_skills` / `list_analyses` / `get_progress` — tela de progresso (US3): `get_progress`
  junta skills + `estimate_cefr` + `pick_next_focus` + guia ativo num único payload.
- `get_active_guide` / `set_active_guide` / `deactivate_guide` — guia de estudo (US4):
  no máximo um ativo por idioma (índice único parcial); trocar de guia desativa o
  anterior na mesma transação; editar/remover só afeta análises **futuras**.

### Tabelas (`journal_tutor_*`)

`analyses` (1 por análise pedida) → `events` (1 por conceito tocado, fonte da verdade
do progresso) → `skills` (cache materializado por conceito, recomputável dos events) +
`guides` (guia de estudo, no máx. 1 ativo por idioma). Coluna a coluna:
`docs/referencia/POSTGRES.md`.

---

## IA da Violet: Conselho do Dia, Revisão semanal e leitura emocional (specs 061 → 076)

A *voz* é da Violet (persona no prompt); o *conhecimento e a recuperação* são da Kurisu, dona do RAG.
`agents/journal/` continua sem depender da Kurisu: quem conhece os dois é `webapp/backend/routers/journal.py`
e, no MCP, `agents/kurisu/violet_tools.py` (juntado ao domínio `journal` em `mcp_servers/makima/registry.py`).
**Modelo único:** `models.py::VIOLET_MODEL` (env `VIOLET_GEMINI_MODEL`, padrão `gemini-4-hydrogen`) — também
usado pelo Tutor e pelo `violet_agent`.

### Peças comuns

- `violet_ai.py` — Gemini (`gemini_json`, `gemini_web`), **RAG amplo** (`recuperar_amplo`: até 8 consultas,
  `buscar_na_wiki(q, top_n=8, top_k=15)`, no máx. 2 trechos por nota e 25 no total, intercalando as
  consultas; complementa com `buscar_na_base` se a wiki render < 4), `penalizar_repetidas` (notas citadas nos
  últimos dias vão para o fim da fila), `normalizar_citacoes` (os `[N]` do texto são validados contra os
  trechos recuperados e renumerados por nota; índice inválido some) e `TOM_VIOLET` (franca: confronta o que vai
  contra metas/valores/compromissos, dureza proporcional à evidência, nunca humilhação).
- `violet_context.py` — leitura pura: `dias` (texto sem a sintaxe dos tokens), `conselhos` (digest + desfecho
  das ações na Kaguya), `kaguya` (tarefas, hábitos, metas), `sinais` (força, emoção, foco: semana vs. anterior),
  `valores` (Avaliação dos Valores), `padroes_emocionais`, `compromissos_da_ultima_revisao`.

### Conselho do Dia — `counsel.py`

Antes (061): 2–4 cards presos a um trecho cada. Agora: **texto longo e denso (800–1.200 palavras)** que cruza
várias notas. Pipeline (tudo antes da escrita no banco — falha não grava nada):
temas (6–8 consultas) → RAG amplo → web só se a base vier quase vazia → **mapa de ideias** (JSON: espelho,
humor, observações, evolução, cobranças, princípios × trechos) → **conselho** (Markdown com as seções "O que eu
li no seu dia", "O que está acontecendo", "Como você evoluiu", "O que a sua base ensina sobre isso", "Como
aplicar amanhã" + ações) → citações validadas. O contexto inclui os conselhos dos **últimos 7 dias**
(`VIOLET_COUNSEL_HISTORY_DAYS`), os compromissos da última revisão semanal e os valores. Persistência em
`journal_counsel` (`essay_md`, `sources_json`, `digest_json`; o digest alimenta os conselhos seguintes).
`VIOLET_COUNSEL_WEB_ENABLED` (padrão `true`; `false` proíbe a busca na web quando a base vem quase vazia — o conselho então usa só a base).
Linhas antigas (só `toolkit_json`) continuam sendo exibidas no formato antigo.

### Conversa sobre o conselho — `counsel_chat.py`

O conselho vira conversa: o usuário responde e a Violet responde de volta, um fio por dia em
`journal_counsel_messages` (o payload do conselho traz `messages`; regerar mantém o fio com um `marker`).
`responder_conselho(date, message)` — tudo antes da escrita no banco (falha não grava nada, nem a mensagem dele):
conselho do dia + últimas 20 mensagens → 1–3 buscas curtas (JSON) → `recuperar_amplo` cortado em 10 trechos (notas já
citadas no conselho/conversa no fim da fila) → resposta de 80–300 palavras com `TOM_VIOLET` e o mesmo bloco de contexto do
conselho (`counsel._contexto`/`_bloco_contexto`) → `normalizar_citacoes` (fontes por mensagem) → INSERT das duas
mensagens numa transação. Sem trecho que sustente, a resposta diz que a base não tem e não cita. Só web por enquanto
(sem tool no MCP/Hermes). Peças puras: `validar_mensagem`, `bloco_historico`, `bloco_conselho`, `fontes_da_conversa`,
`montar_prompt_resposta`.

### Revisão semanal — `weekly_review.py`

`gerar_revisao_semanal(week)` lê a semana (segunda a domingo, America/Sao_Paulo): diário, conselhos com
desfecho, sinais, Kaguya, valores, padrões emocionais e a revisão anterior (cobra o que ela exigiu). Texto com
Veredito · Onde você foi bem · Onde você piorou · Comparado com a semana passada · Padrões · O que a sua base
diz · Para esta semana; `tone` = `tapa_na_cara` (chave antiga = "semana pesada", tom acolhedor desde a spec 088) | `guia` pela evidência. Uma linha por semana em
`journal_weekly_reviews`. Envio: job `violet_weekly_review` (domingo 20:30, `VIOLET_WEEKLY_REVIEW_HOUR/MINUTE`)
→ `scripts/send_violet_weekly_review.py` (idempotente; `--dry-run`, `--week`, `--force`) → Hermes
(`scheduler/notify_channels.py`) com a versão curta e o link `WEBAPP_PUBLIC_URL/journal#refletir/semana/<data>`
(sem a env, deriva de `OAUTH_REDIRECT_URL`).

### Registro emocional — `emotion_analysis.py`

- `classificar_distorcoes(log_id)`: rótulos de distorção cognitiva do pensamento automático (catálogo fixo em
  `agents/journal/emotion_patterns.py::DISTORTIONS`), best-effort em segundo plano ao salvar o registro.
  Backfill: `scripts/backfill_violet_distortions.py`.
- `analisar_emocoes(since, until)`: a "leitura da Violet" (camada 2) sobre os achados determinísticos da
  camada 1 + registros + valores + RAG (TCC). Cache por período em `journal_emotion_analyses`.

### Peças feitas para o Hermes (spec 077 / 082)

- `person_summary.py` — resumo por IA da Memória de uma pessoa (Komi): resumo, pontos, pendências e sugestões de
  anotação, sempre com fonte numerada; item sem fonte válida é descartado. Cache em `person_memory_summaries` com a
  impressão digital da Memória: se ela mudar, a tela mostra "desatualizado" em vez de regerar sozinha.
- `komi_tools.py` — expõe `summarize_person_memory` como tool do domínio `komi` (a Komi não depende da Kurisu; o
  registry do MCP junta as duas).
- `revisao_hermes.py` — `preparar_revisao_semanal` / `salvar_revisao_semanal`: o Hermes escreve a revisão e a tool
  grava (via `weekly_review.gravar_revisao`). Respeita a chave `MOTOR_VIOLET_WEEKLY_REVIEW` (`agents/motor.py`):
  `python` = o Hermes não faz nada; `shadow` = só o aviso "(beta)", sem gravar; `hermes` = grava e envia o oficial.

### Endpoints (`webapp/backend/routers/journal.py`)

`POST/GET /counsel`, `POST /counsel/messages`, `GET /counsel/history`, `PATCH /counsel/actions`, `GET/POST /weekly-review`,
`GET /weekly-review/history`, `PATCH /weekly-review/actions`, `GET/POST /emotion-analysis`.

Testes: `tests/agents/test_kurisu_counsel.py` (peças puras do conselho), `tests/agents/test_kurisu_counsel_chat.py` (conversa) e `tests/agents/test_violet_076.py`
(citações, RAG amplo, semanas).

---

## RAG local (spec 085) — `rag_local/`

Índice próprio no Postgres (pgvector); substituiu o Vertex AI RAG, que foi removido do código (dez/2026). Não há mais chave de motor: toda busca responde pelo índice local e nada chama a GCP. `tools.py::buscar_na_base`/`buscar_na_wiki` mantêm o contrato `{status, trechos, mensagem}` (`rag_local/facade.py`).

| Módulo | Papel |
|---|---|
| `querylog.py` | log de buscas do RAG: guarda só o hash SHA-256 da pergunta com sal `RAG_QUERY_SALT` (padrão `makima-rag`), para contar repetidas sem armazenar o texto; `RAG_QUERYLOG=off` desliga o log; o consumidor da busca (hermes, webapp…) vem do contexto da chamada ou de `RAG_DEFAULT_CONSUMER` (padrão `outro`; o `makima-mcp` define `hermes` no `docker-compose.yml`) |
| `config.py` | envs e constantes (`MAKIMA_EMBED_URL`, `RAG_EXTERNAL_CORPORA`, `KURISU_RELEVANCE_THRESHOLD`) |
| `parser.py` / `chunker.py` | nota → pedaços (corte por `##`, ≤ ~350 palavras, cabeçalho `Título › Seção \| tema \| caminho`) |
| `embeddings.py` | cliente do `makima-embed` (serviço interno em `services/makima_embed/`) |
| `exporters.py` / `indexer.py` | Postgres → `rag_chunks`, incremental por hash, advisory lock 85085, trava anti‑catástrofe (um domínio não perde mais de 50% do que já está indexado numa rodada; só vale para domínios com pelo menos `TRAVA_MIN_DOCS`=4 documentos, porque domínio minúsculo oscila naturalmente; não vale para `DOMINIOS_SEM_TRAVA` (`flashcards`), em que a retirada é escolha do usuário); ficam de fora `journal_unsaid`, espaço `work`, `00 Inbox`, `90 Sistema`, modelos |
| `search.py` | HNSW (cosseno) + FTS `portuguese`/`simple` fundidos por RRF (k=60); `score` ∈ [0,1] = cosseno, também para quem só casou pelas palavras; `domain=None` na biblioteca; sem embeddings cai para só texto (`motor="fts"`) |
| `metrics.py` | agregado diário das buscas (lê o log do `querylog.py`), perguntas‑ouro (`tests/fixtures/rag_golden.yaml`, escrito pelo Gustavo; **ainda não existe no repo** — sem o arquivo a avaliação só avisa "nada a avaliar" e não falha), avisos `kurisu_rag_qualidade`/`kurisu_rag_desempenho` |
| `facade.py` | monta a resposta (busca + recência + slot da wiki) e grava o log; `tools.py` chama só ela |
| `external_tools.py` | `/mcp/rag/` (`rag_search`, `rag_read_note`, `rag_status`): só a biblioteca por padrão |

Rotas: `POST /api/rag/search` (Bearer `RAG_API_TOKENS`), `GET /api/rag/healthz` (pública), `/api/kurisu/rag/{status,sync,inspect,performance,eval}` (sessão). CLI: `python -m scripts.qmd "pergunta"`, `scripts.sync_local_rag`, `scripts.eval_local_rag`. Jobs: `sync_local_rag` (30 min), `rag_daily_metrics` (00:15), `rag_weekly_eval` (domingo 06:00).

## Arquitetura

```
Usuário → Makima → kurisu_agent
                      └── buscar_na_base (FunctionTool — agents/kurisu/tools.py)
                              └── rag_local/facade.py → search.py (HNSW + texto, RRF)
                                      └── rag_chunks (pgvector no PostgreSQL)
                                          ↑ indexador incremental (job sync_local_rag, 30 min)
```

- **Backend de recuperação:** o próprio PostgreSQL (pgvector) + o serviço interno `makima-embed`
  (embeddings `intfloat/multilingual-e5-base`, PT/EN/JA). Sem GCP, sem custo por busca.
- **Fontes indexadas:** a biblioteca (notas do Caderno / vault) e a memória operacional (diário,
  tarefas, finanças, mídia, pessoas), via `memory/exporters.py` + `rag_local/exporters.py`, e os
  flashcards dos baralhos marcados (domínio `flashcards`, `cards/rag_exporter.py`; spec 089).
- **LLM:** `gemini-4-hydrogen` (agente da Kurisu); a IA da Violet usa `VIOLET_MODEL` (ver acima).
- **Singleton:** Kurisu não usa McpToolset (sem processo filho). `buscar_na_base` é uma FunctionTool
  comum e o motor local só carrega na primeira chamada.

### Por que Kurisu encapsula o RAG (e não a Makima diretamente)

- Pode pré-processar a query (clarificar) e pós-processar o resultado com seu estilo.
- Mantém a separação de domínios: cada especialista é dono do seu. A Makima fica enxuta.

---

## A tool: `buscar_na_base`

FunctionTool em [tools.py](tools.py), fina de propósito: chama `rag_local/facade.buscar`.

- `top_n` final (`KURISU_TOP_N_NARROW`, default 5): trechos retornados ao agente.
- Limiar `KURISU_RELEVANCE_THRESHOLD` (0.83 em produção): trechos abaixo não contam → `status: "vazio"`.
- Índice sem chunks ou serviço de embeddings fora → cai para busca só por texto (`motor="fts"`) ou `status: "indisponivel"` (estado válido — FR-009).

Retorna `dict` `{status, trechos, mensagem}` — ver [contrato](../../specs/027-kurisu-knowledge-base/contracts/buscar_na_base.md).
Cada trecho tem `texto`, `fonte`, `uri`, `score`, `domain` e `doc_date`.

> **`buscar_na_wiki(query)`** (spec 061): variante que consulta **só** a biblioteca
> (sem mesclar com a memória operacional). Mesmo formato de retorno. Existe porque a
> mescla de `buscar_na_base` reordena por recência e a memória operacional (sempre com
> `doc_date` recente) expulsa sistematicamente a wiki (`doc_date=None`) do corte — ver
> "Conselho do Dia" acima e `specs/061-violet-conselho-diario/research.md` R9.

---

## Comportamento (regras da persona)

| Situação | Comportamento (spec) |
|---|---|
| Base tem material | Sintetiza e **cita** ≥1 página real da wiki por título; menciona a fonte `raw/` quando ajuda a rastrear (FR-002/FR-003) |
| Base não tem | Diz **explicitamente** "não encontrei na base" antes de qualquer conhecimento geral; nunca passa conhecimento geral como se fosse da base (FR-004) |
| Tema espalhado | Cruza e conecta **múltiplas páginas** numa resposta coerente (FR-007) |
| Pedido de quiz | Gera perguntas só do conteúdo da base; recusa se não há material suficiente (FR-008) |
| Pergunta vaga | Pede reformulação curta em vez de adivinhar (FR-010) |
| Base indisponível | Avisa que a base não está pronta, sem travar nem alucinar (FR-009) |
| Pedido de escrita | Explica que só consulta — somente leitura (FR-005) |

**Formatação:** HTML do Telegram (`<b>`, `<i>`, `<code>`, `<pre>`), **nunca** markdown —
o Telegram do projeto renderiza HTML (ver `coordinator/AGENTS.md`). Sempre em português.

---

## Manter o índice atualizado

Não há mais ingestão manual: o job `sync_local_rag` (a cada 30 min, no `makima-scheduler`) reindexa só o que mudou, e
`python -m scripts.sync_local_rag` força uma rodada. O Vertex AI RAG (corpus `6199890982331219968` e a pasta
`kurisu-memoria/` no bucket do GCS) deixou de ser usado; apagar esses recursos na GCP é manual e opcional.

---

## Roteamento pela Makima

A Makima envia para a Kurisu quando o assunto é **conhecimento, estudo, conceitos ou
memória das notas** ("o que eu sei/anotei sobre X?"). Perguntas fora desse domínio
(ex.: "lança uma despesa") vão para outro agente (Nami) — a Kurisu só atua quando recebe.

---

## Escopo v1 (o que **não** faz)

- Sem os modos Tutora/Amiga (cortados — persona única no v1).
- O `kurisu_agent` (ADK) não escreve em nada; escrita só pelas tools do Caderno no host MCP (ver o topo), que apenas acrescentam.
- Sem indexar o vault Obsidian geral nem a camada `raw/` — só a `wiki/` curada.
- Os dados do Postgres (diário/finanças/mídia) entram pela memória operacional (**spec 028**, parcial) e pelo RAG local (spec 085); a `buscar_na_base` busca nos dois pelo RAG local.
- Cross-agent com a Kaguya (sugerir tarefa de estudo ao detectar gap) — gancho futuro.

## Conselho do Dia escrito pelo Hermes (spec 088, Fase 5)

`counsel_hermes.py`: `preparar_conselho(date)` entrega ao Hermes o dia, o contexto, trechos numerados da base e as memórias
recentes (e guarda os trechos em `journal_counsel_draft`); `salvar_conselho(...)` valida (≤480 palavras, ≤2 ações, sem
vocabulário de cobrança), confere cada `[N]` contra os mesmos trechos e grava em `journal_counsel` (`model = 'hermes'`),
então a tela do Caderno não muda. **Memórias:** até 2 por conselho em `digest_json.memorias` (só dentro da Makima; dado de
saúde nunca sai) e voltam como contexto por 30 dias. Tools MCP: `preparar_conselho_do_dia`, `salvar_conselho_do_dia`.
Plano B intacto: `gerar_conselho_do_dia` (Gemini, 3 passos).

**Botão do app:** `POST /api/journal/counsel` usa `webapp/backend/counsel_via_hermes.py::gerar_via_hermes`: manda ao Hermes um pedido curto numa sessão própria (`app-conselho:<data>:<ts>`) e **confere no banco** (`journal_counsel.model='hermes'` e `updated_at` mais novo que antes). Hermes fora do ar, demora (>170 s) ou sem gravação → `counsel.gerar_conselho` (Gemini). A resposta traz `counsel.via`. Não há cron do conselho: só o botão ou o chat.
