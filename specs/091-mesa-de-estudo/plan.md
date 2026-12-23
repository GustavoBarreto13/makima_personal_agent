# Implementation Plan: Mesa de estudo da Kurisu

**Branch**: `091-mesa-de-estudo` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: `specs/091-mesa-de-estudo/spec.md`

## Summary

Criar na Kurisu um lugar de estudo sobre as próprias notas: assunto com fontes, ficha de memória compartilhada com a Makima, conversa com citações, quiz e um conjunto de ferramentas, em uma tela com modo imersão. A IA roda no Claude pelo Hermes, em perfil sem ferramentas, com fila no Postgres. Entrega em 6 fases, cada uma útil sozinha.

## Technical Context

**Language/Version**: Python (backend) e TypeScript/React (front), nas versões do repositório; Node 22

**Primary Dependencies**: FastAPI, `psycopg2`, `httpx`, `mcp==1.29.0` (fixo), Design System Makima. Dependências novas só nas fases 4 e 5, após `scan_dependencies`

**Storage**: PostgreSQL com pgvector; bucket `KURISU_ATTACHMENTS_BUCKET` para PDF, imagens de página e áudio

**Testing**: `pytest` (com banco de teste), Vitest, `./scripts/makima-check affected`, `impeccable detect`, `npm run audit:design`

**Target Platform**: VPS com Docker Swarm (4 CPUs, 15 GB); navegador no PC e no celular, e o app Android

**Project Type**: aplicação web + ferramentas MCP

**Performance Goals**: resposta começa em até 10 s em 9 de 10 perguntas; abertura da Mesa sem chamada de IA

**Constraints**: nada pago por uso; limite dividido com o Claude Code; Desfazer em toda escrita; UTC-3

**Scale/Scope**: 1 usuário, cerca de 1.800 notas no índice, livros de até 300 páginas

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Especialização | **Passa.** Tudo fica em `agents/kurisu/estudo/`. A Violet só aponta para o progresso; a lógica do Tutor já é da Kurisu |
| II. Batch + agente | **Passa.** Leitura de livro e geração são trabalhos do servidor; a conversa e as anotações usam ferramentas |
| III. Agente independente | **Passa.** O pacote é testável com `FakeEngine`; ligações com Violet, Nami e flashcards usam funções públicas, só de leitura no caso da US11, e ficam documentadas no `AGENTS.md` |
| IV. Português | **Passa.** Textos e erros em português, sem detalhe técnico |
| V. Pegada mínima | **Passa com justificativa** (abaixo) |
| Restrição de modelo | **Passa.** A constituição 2.1.0 define o Claude via Hermes e proíbe o Gemini em recurso novo |
| Restrição de memória | **Passa.** A 2.1.0 registra o histórico de estudo como dado de domínio da Kurisu |

**Resultado:** sem conflito aberto. A implementação só começa depois de o Gustavo aprovar a spec.

## Project Structure

### Documentation (this feature)

```text
specs/091-mesa-de-estudo/
├── spec.md
├── frontend.md            # telas, chat, imersão e estados
├── plan.md
├── research.md
├── data-model.md
├── contracts/api.md
├── quickstart.md
├── analysis.md            # resultado do analyze
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
agents/hermes_jobs/            # fila compartilhada com a #1117
├── AGENTS.md  __init__.py  schema_pg.sql
├── engine.py                  # StudyEngine, HermesEngine, FakeEngine
├── store.py                   # criar, pegar, concluir, cancelar
└── worker.py                  # laço com lease e espera do limite

agents/kurisu/estudo/
├── AGENTS.md  __init__.py  schema_pg.sql
├── subjects.py  sources.py    # assunto e notas resultantes
├── memory.py  rules.py        # eventos, ficha, versões; regras puras
├── chat.py  citations.py      # pedido, trechos e validação
├── quiz.py  quiz_rules.py     # geração, correção e perguntas
├── undo.py  mcp_tools.py
├── plan.py  explain.py  english.py          # fase 2
├── materials.py                             # fase 3
├── books/                                   # fase 4
└── podcast.py  slides.py  imports.py        # fase 5

webapp/backend/routers/kurisu_estudo.py
webapp/frontend/src/design/ui/chat.tsx       # ChatLog, ChatComposer, Citation, JobStatus
webapp/frontend/src/pages/kurisu/estudo/     # telas da Mesa
hermes/skills/kurisu-estudo/SKILL.md
tests/agents/test_kurisu_estudo_*.py · tests/agents/test_hermes_jobs*.py
```

**Structure Decision**: subpacote `estudo/`, no mesmo padrão de `notes/` e `cards/`. A fila fica fora da Kurisu porque Violet, Komi e Maomao também vão usá-la.

## Fases

| Fase | Entrega | Histórias | Libera a próxima quando |
|---|---|---|---|
| 0 | Emenda, piloto do Hermes e fila | base | "Sugerir flashcards" sai pelo Claude, com tempo e gasto anotados |
| 1A | **Mesa usável:** ficha (também no WhatsApp), conversa e front com imersão | US1, US2, US4 | testes verdes e publicação autorizada |
| 1B | Quiz no app e no WhatsApp | US3 | idem |
| 2 | Plano, prova, explicar, inglês | US5 a US7, US11 | idem |
| 3 | Guia, mapa, diagrama, comparar, insights | US8 | idem |
| 4 | Livros em PDF | US9 | teste de 5 páginas (SC-010) |
| 5 | Podcast, slides, link e YouTube | US10 | fim da spec |

A entrega é completa: não há pausa de uso entre as fases. Cada parte é publicada quando fica pronta, com o ok do Gustavo, e a construção segue enquanto ele checa (Kaguya #1138). Só dois testes param tudo: o do Hermes (fase 0) e o das 5 páginas (só a fase 4).

As fases 3, 4 e 5 não dependem uma da outra. Se o japonês virar prioridade, a fase 4 passa na frente.

## Riscos

| Risco | Resposta |
|---|---|
| Ligar vários perfis no Hermes quebra WhatsApp ou crons | testar numa cópia temporária e voltar atrás se algo mudar; se o perfil não servir, parar e decidir com o Gustavo |
| Limite do plano acaba com uso normal | medir no piloto; 1 pedido por vez; espera visível; ficha e quiz prontos funcionam sem IA |
| Regras da Anthropic mudam | motor trocável |
| Dado pessoal ir longe demais | desligado por padrão, prévia editável, coluna separada e testes que provam que não vai para notas, GitHub, quiz ou podcast |
| Regra "saúde só dentro da Makima" | o diário pode citar saúde; só sai para o Claude o trecho que o Gustavo viu e confirmou. Registros da Maomao ficam bloqueados |
| Aula citada em dobro | usar `fonte_bruta` para tirar a transcrição das fontes |
| Pergunta ou resposta sem base | trecho conferido no texto da nota; citação inexistente removida |
| Tela com coisa demais | 3 ferramentas em destaque, laterais que somem e 3 direções para escolher |

## Complexity Tracking

| Ponto | Por que é necessário | Alternativa mais simples, e por que não serve |
|---|---|---|
| 10 tabelas de estudo na fase 1 | conversa, ficha, quiz, sessão e Desfazer têm ciclos de vida diferentes | JSON único: perde histórico, concorrência e Desfazer seguro |
| Fila própria | o Hermes esquece o pedido ao reiniciar | esperar a resposta na requisição: perde tudo ao fechar a tela |
| `kurisu_study_undo` separado de `kurisu_undo` | o Desfazer do Caderno entende só notas e pastas | reaproveitar: misturaria regras de texto com as de estudo |
| Perfil novo no Hermes | trava real contra outras ferramentas e modelos reserva | instrução no pedido: não é trava |
