# Implementation Plan: Caderno da Kurisu

**Branch**: `080-kurisu-caderno` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/080-kurisu-caderno/spec.md`

## Summary

Notas em Markdown guardadas no PostgreSQL, organizadas por pastas (principal) e `#tags` (secundário), com editor
CodeMirror 6 em live preview (o protótipo aprovado vira o componente `NoteEditor` do Design System) e uma página
`/kurisu` sobre o `AppShell`. O texto cru é a única fonte de verdade: tags, links, tarefas e referências são
extraídos dele por um motor puro. A integração com os agentes faz da nota a fonte do texto de resenhas/anotações
(Frieren, Akane, Marin, Mai, Komi), mantendo os campos antigos como espelho gravado na mesma transação. O espelho
Obsidian usa a API REST do GitHub (sem binário `git` nem volume), os anexos vão ao GCS e a IA reaproveita os
helpers da Kurisu. Entrega em fatias; a **fatia 1** (P1) vem primeiro.

## Technical Context

**Language/Version**: Python 3.12 (backend, agentes) · TypeScript/React 19 + Vite 6 (frontend)

**Primary Dependencies**: FastAPI, psycopg2 (`agents/db.get_conn`), `google-cloud-storage` (já no requirements), `nh3` (já) · frontend: CodeMirror 6 (`@codemirror/{state,view,commands,language,lang-markdown,autocomplete}`, `@lezer/markdown`, `@lezer/highlight` — já instalados no protótipo). Nenhuma dependência Python nova na fatia 1 (frontmatter por parser mínimo próprio; ver research.md R3).

**Storage**: PostgreSQL (notas, links, tags, versões, vínculos, anexos, estado do espelho) + GCS (arquivos anexos) + repositório GitHub (espelho)

**Testing**: pytest (motores puros, tools contra Postgres de teste, rotas com `TestClient`) · Vitest (motor TS, componentes) · `npm run audit:design` · `impeccable detect`

**Target Platform**: container `web` (FastAPI + dist/), `makima-mcp`, `makima-scheduler`; PWA/Android (Capacitor) via o mesmo frontend

**Project Type**: web-service + frontend (monorepo existente)

**Performance Goals**: salvar sem atraso perceptível; filtrar 2 mil notas em < 1 s; nota de 10 mil palavras sem lag de digitação (SC-001/002)

**Constraints**: container `web` sem volume persistente (nada de arquivo em disco); VPS sem `unaccent`/`pg_trgm` garantidos; texto cru é a fonte; offline = fila de escrita (sem leitura offline de notas antigas); fuso America/Sao_Paulo; UI só com tokens `--ds-*`

**Scale/Scope**: um usuário; ~2 mil notas; ~15 rotas na fatia 1, ~40 ao final; 6 fatias

## Constitution Check

*GATE: passa antes da Fase 0; reavaliado após a Fase 1.*

| Princípio | Avaliação |
|---|---|
| **I. Agent Specialization** | ✅ com ajuste documental. Notas pertencem ao domínio da Kurisu (`agents/kurisu/notes/`). A constituição descreve a Kurisu só como "knowledge base (RAG)": propor **bump PATCH** da constituição ("kurisu → base de conhecimento + caderno de notas") junto com a entrega. A sincronização nota ↔ campos dos agentes é um **fluxo cross-domain explícito** (como Kaguya↔Nami): documentado no `CLAUDE.md` de Kurisu e de cada agente tocado, com tools próprias (`agents/kurisu/notes/entities.py`), sem que um agente importe a lógica interna do outro. |
| **II. Hybrid Batch + Agentic** | ✅ Espelho Git e importação são jobs do `makima-scheduler`; escrever/buscar notas pelo Hermes é tool interativa (fatia 4). |
| **III. Self-Contained Agents** | ✅ `agents/kurisu/notes/` importável e testável sem webapp; Frieren/Akane/Marin/Mai/Komi usam o contrato público (`entities.write_item_text`/`read_item_text`) com import tardio, como o contrato da Komi. |
| **IV. Portuguese-First** | ✅ Toda mensagem/UX em pt-BR; erros sem stacktrace. |
| **V. Minimal Footprint** | ✅ Justificado: tabelas novas (domínio novo de dado), CodeMirror (único jeito de ter live preview 1:1 com o `.md`). Sem `unaccent`/`pg_trgm`/PyYAML/Zustand/framer-motion/cmdk. Postgres continua o storage (GCS só para binários, que o Postgres não deveria guardar). |
| **Modelo** | ✅ IA (fatia 5) usa `KURISU_MODEL` em `models.py` (Gemini, mesmo padrão da Violet). |

Pós-Fase 1: sem violações novas. Complexity Tracking vazio.

## Project Structure

### Documentation (this feature)

```text
specs/080-kurisu-caderno/
├── plan.md
├── research.md          # decisões e alternativas
├── data-model.md        # tabelas, chaves, regras
├── quickstart.md        # como validar cada fatia
├── contracts/
│   ├── api.md           # rotas /api/kurisu (fatia 1 detalhada, demais resumidas)
│   └── note-format.md   # formato do .md: frontmatter, seções, tokens, sessões
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks (não criado aqui)
```

### Source Code (repository root)

```text
agents/kurisu/notes/                 # NOVO — domínio "Caderno" dentro da Kurisu
├── __init__.py
├── schema_pg.sql                    # 9 tabelas kurisu_* (idempotente)
├── schema.py                        # ensure_schema() com lock consultivo (padrão da Komi)
├── mdparse.py                       # motor PURO: frontmatter, links, embeds, tags, tarefas, tokens, seções, sessões
├── paths.py                         # motor PURO: normalizar caminho/nome de arquivo, pastas, slug, conflito de nome
├── tools.py                         # CRUD, mover/renomear (+reescrita de links), lixeira, versões, busca, árvore, backlinks
├── conflicts.py                     # base_hash divergente → cópia de conflito
├── entities.py                      # vínculo nota↔item de agente + sync nota→campos (fatias 2–3)
├── attachments.py                   # GCS (fatia 3)
├── git_sync.py + merge3.py          # espelho GitHub e merge em 3 vias (fatia 3)
├── ai.py                            # perguntar / ações com proposta (fatia 5)
└── CLAUDE.md

agents/kurisu/komi_provider.py       # entity_type "kurisu_note" (fatia 2)
agents/kurisu/toolset.py             # + criar_nota, anexar_na_nota, buscar_notas, ler_nota (fatia 4)
agents/{frieren,akane,marin,mai,komi}/notes_bridge.py   # ponte fina para entities.py (fatias 2–3)
scripts/migrate_kurisu_notes.py      # migração única das resenhas (dry-run por padrão)
scheduler/                           # job notes_git_sync (fatia 3)

webapp/backend/routers/kurisu.py     # NOVO — /api/kurisu/* (Depends(require_user))
webapp/backend/main.py               # registra o router; idempotency.py ganha PATCH/POST de notas

webapp/frontend/src/design/ui/note-editor/   # NOVO — NoteEditor (do protótipo): editor.ts, livePreview.ts,
│                                    #   commands.ts, completions.ts, notebook.css → note-editor.css, index.tsx
webapp/frontend/src/design/core/notes.ts     # motor TS puro (tags, árvore de pastas/tags, outline) — espelho de mdparse
webapp/frontend/src/pages/kurisu/    # NOVO — KurisuShell, kurisuApi.ts, screens/, components/, kurisu.css
webapp/frontend/src/pages/design/views/LabNotebook.tsx   # passa a consumir NoteEditor (continua como laboratório)
webapp/frontend/src/design/{agents.json,conformance.json,art/kurisu.css}   # registro do agente (status active)
```

**Structure Decision**: o domínio mora em `agents/kurisu/notes/` (subpacote), não em agente novo (princípio V). O motor do editor sobe do protótipo para `src/design/ui/note-editor/` porque Frieren, Akane, Marin, Mai e Komi o reutilizam nas suas páginas (a camada `design/` nunca chama a rede; a tela liga a API). O `KurisuShell` segue o padrão Shell do webapp (rota `/kurisu/*` antes do `/*`).

## Fatias de entrega

| # | Fatia | Histórias | Conteúdo |
|---|---|---|---|
| 1 | **Base** | US1 (P1) | schema, `mdparse`/`paths`, CRUD, árvore de pastas e de tags, busca, versões, lixeira, conflito de edição, `NoteEditor` no DS, página `/kurisu` (Início, Notas, Lixeira), registro no DS, fila offline |
| 2 | **Conexões e vínculos** | US2 | wikilinks/backlinks/menções, renomear com reescrita de links, `@` Komi, `/` agentes, modelos e nota do dia, `komi_provider` |
| 3 | **Agentes** | US3 | `entities.py`, faixa do item, sync nota ↔ campos (Frieren → Akane → Marin → Mai → Komi), marcações, migração, tools Hermes de resenha |
| 4 | **Arquivos e espelho** | US4, US5 | anexos GCS, `git_sync`, merge 3 vias, job agendado, tela de sincronização |
| 5 | **IA e Hermes** | US6 | exporter RAG, Perguntar, ações com proposta, toolset/skill Hermes |
| 6 | **Fechamento** | — | estatísticas (`StatsPage`), grafo, docs, CHANGELOG, bump da constituição |
| 7 | **Cartões e paridade** | US3 (estende) | 7.0 correções de sincronização; 7a ordem de pastas/tags e espaço Trabalho/Pessoal (schema 9); 7b cartões (`sections.py`, `core/noteBlocks.ts`, `blockCards.ts`, `CardDialog`, `migrate_kurisu_blocks.py`); 7c "Nota completa" nas páginas dos itens, cartões gerados (`Interações` da Komi, `Cofre` da Akane, `Estantes` da Frieren via `GENERATED_CARDS`), id por linha nas marcações (`<!--q:ID-->`), local/acompanhantes/episódio/páginas no título da sessão, "Ligar a um item…" e painel "Citado em" (T075) |

**Decisões da fatia 7:** o cartão é um **callout no fluxo do texto** (não janela flutuante) e há **um por tipo** (move-se o grupo; editar abre modal). O conteúdo interno do cartão é igual ao corpo da seção antiga, o que preserva as regras de sincronização e permite ler os dois formatos. A paridade total vem de um campo único, a **nota completa**, em vez de uma coluna nova por tipo de texto. Ordem e espaço (7a) ficam só no banco (`kurisu_folder_prefs`, `kurisu_tag_prefs`), sem entrar no espelho Git nem no Hermes.

As fatias 2 e 3 vêm antes de 4 porque a integração com os agentes é a decisão central do dono; o espelho Git só
depende do formato de arquivo, já fixado em `contracts/note-format.md`.

## Riscos e mitigação

- **Reconciliação nota → campos** (maior risco): regra única e idempotente em `entities.py`; só atualiza sessão cuja data existe; nunca apaga sem confirmação (FR-022); coberta por testes de propriedade (re-aplicar N vezes = mesmo resultado).
- **Busca sem extensões**: coluna `search_text` normalizada em Python + `tsvector` com `portuguese` (sem `unaccent`); fallback `LIKE` na coluna normalizada.
- **Editor em CodeMirror**: decorações multi-linha só em `StateField`; tooltip ancorado fora de ancestral com `transform`; um `EditorState` por nota (já validados no protótipo).
- **Concorrência**: `content_hash` por nota + `base_hash` na escrita; divergência vira cópia de conflito (FR-009).
