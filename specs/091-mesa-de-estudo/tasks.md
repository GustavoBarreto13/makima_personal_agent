# Tasks: Mesa de estudo da Kurisu (spec 091)

**Input**: [`spec.md`](spec.md), [`plan.md`](plan.md), [`frontend.md`](frontend.md), [`data-model.md`](data-model.md), [`contracts/api.md`](contracts/api.md), [`research.md`](research.md)

**Tests**: incluídos, porque o repositório exige CI verde. Testes de banco seguem o padrão `tests/agents/test_kurisu_*_db.py`.

**Regras para todas**: comentários e docstrings em português; Desfazer em toda escrita; UTC-3; sem cobrança nem sequência; UI só com o Design System. `[P]` = pode andar em paralelo.

## Phase 0: Teste do Hermes, antes de tudo

- [ ] T000 Provar numa cópia temporária do Hermes, sem ligação com WhatsApp, Telegram, Discord ou crons, o perfil `estudo`: login do Claude, nenhuma ferramenta, nenhum modelo reserva, imagem em `/v1/runs` e efeito de `multiplex_profiles` no perfil comum; registrar em `specs/091-mesa-de-estudo/research.md`

**Motivo:** a Mesa inteira depende deste perfil, e o Gustavo decidiu manter tudo no mesmo Hermes que atende o WhatsApp e os avisos. Ligar vários perfis muda o Hermes todo, inclusive a leitura de segredos. Descobrir um problema na cópia não derruba nada, e descobrir agora evita construir em cima de algo que não funciona.

**Passa se** o perfil responder pelo Claude, não alcançar ferramentas de outros domínios, não cair em outro modelo e o perfil comum seguir igual. **Se falhar**, parar e decidir com o Gustavo.

## Phase 1: Setup (Fase 0 do plano)

- [x] T001 Emendar `.specify/memory/constitution.md` para a versão 2.1.0 (Claude via Hermes; histórico de estudo como dado de domínio), aprovada pelo Gustavo em 2026-12-23
- [ ] T002 [P] Criar o pacote `agents/hermes_jobs/` com `__init__.py`, `AGENTS.md` e symlinks `CLAUDE.md` e `GEMINI.md`
- [ ] T003 [P] Criar o pacote `agents/kurisu/estudo/` com `__init__.py`, `AGENTS.md` e symlinks `CLAUDE.md` e `GEMINI.md`

## Phase 2: Foundational: motor e fila (Fase 0, tarefa #1118)

**Bloqueia todas as histórias.**

- [ ] T004 Com a T000 aprovada e o ok do Gustavo, ligar o perfil `estudo` no Hermes que está no ar, com cópia da configuração antes e volta atrás pronta, e conferir WhatsApp, avisos e crons (Kaguya #1139)
- [ ] T005 Versionar o perfil `estudo` em `hermes/profiles/estudo/config.yaml` e documentar criação, login e volta atrás em `hermes/AGENTS.md`
- [ ] T006 [P] Criar `agents/hermes_jobs/schema_pg.sql` e registrar em `scripts/setup_schemas.py`
- [ ] T007 [P] Escrever testes do motor em `tests/agents/test_hermes_jobs_engine.py`: formato errado, limite, fora do ar, resposta de modelo que não é Claude e ausência de qualquer uso do Gemini em `agents/hermes_jobs/` e `agents/kurisu/estudo/`
- [ ] T008 [P] Escrever testes da fila em `tests/agents/test_hermes_jobs_db.py`: disputa, lease vencido, duplicidade, cancelar e espera do limite
- [ ] T009 Implementar `StudyEngine`, `HermesEngine` e `FakeEngine` em `agents/hermes_jobs/engine.py`
- [ ] T010 Implementar a fila em `agents/hermes_jobs/store.py`
- [ ] T011 Implementar o trabalhador em `agents/hermes_jobs/worker.py` e ligá-lo ao ciclo de vida em `webapp/backend/main.py`, com chave para desligar
- [ ] T012 Criar as rotas de pedido (`/api/jobs`) em `webapp/backend/routers/jobs.py`, com `require_user`, registrar em `webapp/backend/main.py` e testar em `tests/routers/test_jobs_router.py`
- [ ] T013 Migrar "Sugerir flashcards" para a fila em `agents/kurisu/cards/bridges.py` e `webapp/frontend/src/pages/kurisu/cards/SuggestCardsDialog.tsx`
- [ ] T014 Incluir a limpeza de pedidos antigos na rotina `history_purge` em `scheduler/jobs.py`
- [ ] T015 Medir 10 pedidos reais (tempo, qualidade e gasto) e registrar a decisão de seguir em `specs/091-mesa-de-estudo/research.md`

**Checkpoint**: o motor funciona, nada caiu para o Gemini e há números para decidir.

## Phase 3: User Story 1 - Continuar de onde parei (P1)

**Goal**: assunto, histórico e ficha, iguais na Mesa e na Makima. **Independent Test**: dúvida anotada no WhatsApp aparece na API da Mesa, é corrigida e desfeita.

- [ ] T016 [P] [US1] Escrever testes das regras em `tests/agents/test_kurisu_estudo_rules.py`: para rever, dúvidas, próximo passo e frase sem IA
- [ ] T017 [P] [US1] Escrever testes de banco em `tests/agents/test_kurisu_estudo_memory_db.py`: versões, Desfazer, conflito, `client_op_id` e sessão parada
- [ ] T018 [US1] Criar `agents/kurisu/estudo/schema_pg.sql` com assuntos, fontes, sessões, eventos, ficha, versões e Desfazer; registrar em `scripts/setup_schemas.py`
- [ ] T019 [P] [US1] Implementar as regras puras em `agents/kurisu/estudo/rules.py`
- [ ] T020 [US1] Implementar assuntos em `agents/kurisu/estudo/subjects.py` e fontes em `agents/kurisu/estudo/sources.py`, com até 30 sugestões de `40 Biblioteca` e `30 Temas`, trabalho e documentação só à mão, bloqueio de diário, dados pessoais de saúde e finanças, e transcrição retirada pelo par `fonte_bruta` (FR-051; 5 das 891 notas não têm par), com teste em `tests/agents/test_kurisu_estudo_sources_db.py`
- [ ] T021 [US1] Implementar eventos, sessões, ficha e versões em `agents/kurisu/estudo/memory.py`
- [ ] T022 [US1] Implementar Desfazer em `agents/kurisu/estudo/undo.py`
- [ ] T023 [US1] Criar as rotas de assunto, fontes, ficha, eventos, sessões e `/undo` em `webapp/backend/routers/kurisu_estudo.py`, com testes em `tests/routers/test_kurisu_estudo_router.py`
- [ ] T024 [US1] Implementar `ler_ficha_estudo`, `ler_historico_estudo`, `anotar_estudo`, `corrigir_ficha_estudo` e `desfazer_estudo` em `agents/kurisu/estudo/mcp_tools.py`
- [ ] T025 [US1] Registrar as ferramentas no domínio `kurisu` em `mcp_servers/makima/registry.py` e testar em `tests/agents/test_kurisu_estudo_mcp.py` que não chegam a `kurisu_caderno`
- [ ] T026 [US1] Criar a skill `hermes/skills/kurisu-estudo/SKILL.md`: ficha primeiro, aviso em uma linha, retomada acolhedora e o que não anotar
- [ ] T027 [US1] Gerar a frase de encerramento pelo pedido `closing_phrase` em `agents/kurisu/estudo/memory.py`, sem trocar frase escrita pelo usuário

**Checkpoint**: a memória já funciona pelo WhatsApp, antes da tela.

## Phase 4: User Story 2 - Conversar com as notas (P1)

**Goal**: conversa com citação que não se perde. **Independent Test**: 20 perguntas com base e 5 sem.

- [ ] T028 [P] [US2] Escrever testes de citação e de texto hostil em `tests/agents/test_kurisu_estudo_chat.py`
- [ ] T029 [US2] Acrescentar o filtro `note_ids` em `agents/kurisu/rag_local/search.py`, com teste em `tests/agents/test_kurisu_rag_db.py`
- [ ] T030 [US2] Acrescentar a tabela de mensagens em `agents/kurisu/estudo/schema_pg.sql`
- [ ] T031 [P] [US2] Implementar numeração, validação e trecho guardado em `agents/kurisu/estudo/citations.py`
- [ ] T032 [US2] Implementar a conversa em `agents/kurisu/estudo/chat.py`: resposta curta com uma pergunta opcional, modo "me faz pensar", transcrição só a pedido, ficha, últimas 8 mensagens, trechos, modo geral a pedido, leitura até o fim com a tela fechada e pedido `chat_answer` quando o limite acabar
- [ ] T033 [US2] Criar as rotas de conversa em SSE, parar, listar, apagar, salvar como nota em `60 Estudo/<assunto>` (nunca editando nota existente) e sugerir flashcards em `webapp/backend/routers/kurisu_estudo.py`
- [ ] T034 [US2] Medir as 25 perguntas do SC-003 e o tempo do SC-007 com `scripts/eval_kurisu_estudo.py` e guardar o resultado em `specs/091-mesa-de-estudo/research.md`

## Phase 5: User Story 3 - Quiz (P1)

**Goal**: quiz no app e no WhatsApp alimentando a mesma ficha. **Independent Test**: 5 perguntas no app e 3 no WhatsApp.

- [ ] T035 [P] [US3] Escrever testes de geração, trecho inexistente, correção, pausa e resposta em dobro em `tests/agents/test_kurisu_estudo_quiz_db.py`
- [ ] T036 [US3] Acrescentar quizzes e perguntas em `agents/kurisu/estudo/schema_pg.sql`
- [ ] T037 [P] [US3] Implementar correção sem IA e escolha de perguntas em `agents/kurisu/estudo/quiz_rules.py`
- [ ] T038 [US3] Implementar geração pela fila, correção de pergunta aberta, descarte, repetir e flashcards aceitos em `agents/kurisu/estudo/quiz.py`
- [ ] T039 [US3] Criar as rotas de quiz e perguntas em `webapp/backend/routers/kurisu_estudo.py`, sem enviar gabarito antes da resposta
- [ ] T040 [US3] Implementar `iniciar_quiz_estudo`, `salvar_perguntas_estudo` e `responder_quiz_estudo` em `agents/kurisu/estudo/mcp_tools.py`, com o limite de 3 no servidor
- [ ] T041 [US3] Acrescentar o quiz curto à skill `hermes/skills/kurisu-estudo/SKILL.md`, uma pergunta por vez

## Phase 6: User Story 4 - A Mesa e a imersão (P1)

**Goal**: o lugar de estudar, com tudo da Fase 1 à mão. **Independent Test**: roteiro da Fase 1 no `quickstart.md`, em 1440 e 390 px.

**Vem depois da US2 e antes da US3** (publicação 1A). A T052 e as partes de quiz da T055 à T057 ficam para a 1B, junto com a US3. Confirmar antes que a #1113 está publicada.

- [ ] T042 [US4] Montar as 3 direções da Mesa em `webapp/frontend/src/pages/design/views/StudyDeskLab.tsx` (claro, escuro, 1440 e 390 px) e obter a escolha do Gustavo
- [ ] T043 [US4] Extrair `ChatLog` e `ChatComposer` de `webapp/frontend/src/pages/makima/screens/Chat.tsx` para `webapp/frontend/src/design/ui/chat.tsx`, sem mudar o chat da Makima e com os testes atuais verdes
- [ ] T044 [US4] Criar `Citation` e `JobStatus` em `webapp/frontend/src/design/ui/chat.tsx` e mostrá-los em `/design`
- [ ] T045 [US4] Acrescentar a visão `study` em `webapp/frontend/src/pages/kurisu/lib/routes.ts` e `webapp/frontend/src/pages/kurisu/KurisuShell.tsx`: rota, menu, barra do celular, paleta e `immersive`
- [ ] T046 [P] [US4] Criar cliente e tipos em `webapp/frontend/src/pages/kurisu/estudo/estudoApi.ts` e `types.ts`, com teste de contrato
- [ ] T047 [US4] Criar o início do estudo e o assistente de assunto em `webapp/frontend/src/pages/kurisu/estudo/StudyHome.tsx` e `SubjectWizard.tsx`
- [ ] T048 [US4] Criar a estrutura da Mesa em `webapp/frontend/src/pages/kurisu/estudo/DeskLayout.tsx`: palco, laterais que recolhem, folhas no celular e estado preservado
- [ ] T049 [US4] Criar o painel de fontes com leitura do trecho e da nota em `webapp/frontend/src/pages/kurisu/estudo/SourcesPane.tsx`
- [ ] T050 [US4] Criar o painel de ferramentas e a regra das 3 sugestões em `webapp/frontend/src/pages/kurisu/estudo/ToolTray.tsx` e `toolRules.ts`
- [ ] T051 [US4] Criar a conversa da Mesa em `webapp/frontend/src/pages/kurisu/estudo/StudyChat.tsx`: resposta aos poucos, parar, citações, ações e voz
- [ ] T052 [US4] Criar o quiz em `webapp/frontend/src/pages/kurisu/estudo/QuizPlayer.tsx`: teclado, pausa, correção, fim e flashcards
- [ ] T053 [US4] Criar a ficha "O que a Kurisu sabe" em `webapp/frontend/src/pages/kurisu/estudo/SheetView.tsx`, com corrigir, versões e Desfazer
- [ ] T054 [US4] Implementar imersão, "Pouca energia" e "Fechar por hoje" em `webapp/frontend/src/pages/kurisu/estudo/DeskLayout.tsx` e `LowEnergy.tsx`
- [ ] T055 [US4] Acrescentar os atalhos "Estudar esta nota" em `webapp/frontend/src/pages/kurisu/components/NoteBar.tsx` e "Continuar estudando" em `webapp/frontend/src/pages/makima/screens/Today.tsx`
- [ ] T056 [US4] Escrever testes das telas em `webapp/frontend/src/pages/kurisu/estudo/*.test.tsx`: estados, teclado, estado preservado, celular e ausência de textos de cobrança (FR-050)
- [ ] T057 [US4] Fazer a revisão visual (`impeccable`, `transitions-polish`, `audit:design`, prints) e atualizar `webapp/frontend/src/design/conformance.json`

**Checkpoint**: publicar a 1A com o ok do Gustavo e seguir para a US3 enquanto ele checa (Kaguya #1140 e #1141; quiz na #1142).

## Phase 7: User Story 5 - Plano e passo de hoje (P2)

**Independent Test**: aceitar, concluir, trocar e desfazer.

- [ ] T058 [P] [US5] Escrever testes em `tests/agents/test_kurisu_estudo_plan_db.py`, incluindo a ausência de prazo e atraso
- [ ] T059 [US5] Implementar plano e passos em `agents/kurisu/estudo/plan.py`, `schema_pg.sql` e nas rotas de `webapp/backend/routers/kurisu_estudo.py`
- [ ] T060 [US5] Criar proposta e passo de hoje em `webapp/frontend/src/pages/kurisu/estudo/PlanView.tsx` e ligar à ficha e à Makima em `agents/kurisu/estudo/mcp_tools.py`

## Phase 8: User Story 6 - Praticar mais fundo (P2)

**Independent Test**: prova com pausa e explicação por texto e voz.

- [ ] T061 [P] [US6] Escrever testes de prova e explicação em `tests/agents/test_kurisu_estudo_practice.py`
- [ ] T062 [US6] Implementar o modo prova em `agents/kurisu/estudo/quiz.py` e `webapp/frontend/src/pages/kurisu/estudo/ExamSetup.tsx`
- [ ] T063 [US6] Implementar "Explica com suas palavras" em `agents/kurisu/estudo/explain.py` e `webapp/frontend/src/pages/kurisu/estudo/ExplainView.tsx`, com ditado por voz
- [ ] T064 [US6] Mostrar a nota de origem no flashcard criado por erro em `agents/kurisu/cards/bridges.py` e `webapp/frontend/src/pages/kurisu/cards/ReviewScreen.tsx`

## Phase 9: User Story 7 - Inglês (P2)

**Independent Test**: progresso idêntico antes e depois; prática sem criar bullet.

- [ ] T065 [P] [US7] Escrever testes de migração e prática em `tests/agents/test_kurisu_estudo_english_db.py`
- [ ] T066 [US7] Permitir análise sem diário em `agents/kurisu/tutor.py` (`bullet_id` vazio e `origin`), pelo motor do Claude; cumpre a parte do Tutor na #1122
- [ ] T067 [US7] Implementar o assunto "Inglês" em `agents/kurisu/estudo/english.py`, com frases do diário só a pedido
- [ ] T068 [US7] Criar `webapp/frontend/src/pages/kurisu/estudo/EnglishView.tsx` e fazer `webapp/frontend/src/pages/violet/screens/Tutor.tsx` apontar para ela

## Phase 9B: User Story 11 - Ligar com a minha vida (P2)

**Independent Test**: um assunto de saúde mental e um de finanças; trecho tirado na prévia não é enviado nem salvo.

- [ ] T090 [P] [US11] Escrever testes em `tests/agents/test_kurisu_estudo_personal_db.py`: nada é lido sem o botão, item tirado não é enviado, Maomao bloqueada e parte pessoal fora de nota, quiz, flashcard, material, podcast e histórico
- [ ] T091 [US11] Implementar a busca só de leitura em `agents/kurisu/estudo/personal.py`, com as funções públicas da Violet (até 5 trechos ou emoções) e da Nami (totais por categoria e mês)
- [ ] T092 [US11] Ligar prévia, envio e coluna `personal` em `agents/kurisu/estudo/chat.py`, `agents/kurisu/estudo/schema_pg.sql` e `webapp/backend/routers/kurisu_estudo.py`, com a instrução de não diagnosticar
- [ ] T093 [US11] Criar a folha de prévia e o bloco "Da sua vida" em `webapp/frontend/src/pages/kurisu/estudo/PersonalLink.tsx`, com testes

## Phase 10: User Story 8 - Entender o todo (P3)

**Independent Test**: gerar, abrir citação, salvar e desfazer cada material.

- [ ] T069 [P] [US8] Escrever testes em `tests/agents/test_kurisu_estudo_materials.py`
- [ ] T070 [US8] Implementar guia, mapa, diagrama, comparação e insights em `agents/kurisu/estudo/materials.py`, `schema_pg.sql` e nas rotas de `webapp/backend/routers/kurisu_estudo.py`
- [ ] T071 [US8] Criar `webapp/frontend/src/pages/kurisu/estudo/MaterialView.tsx`, com Mermaid seguro, versão em texto do diagrama, aviso de notas mudadas e salvar como nota

## Phase 11: User Story 9 - Livros em PDF (P3)

**Independent Test**: 5 páginas e depois uma lição inteira.

- [ ] T072 [US9] Comparar OCR, Claude e os dois em 5 páginas com `scripts/eval_livro_pdf.py`; registrar acerto, tempo e gasto em `specs/091-mesa-de-estudo/research.md` e só seguir com SC-010 atendido
- [ ] T073 [US9] Verificar e fixar as dependências de PDF e OCR em `requirements.txt` e `webapp/backend/Dockerfile`, com o crédito exigido pela licença
- [ ] T074 [P] [US9] Escrever testes com PDFs sintéticos em `tests/agents/test_kurisu_estudo_books_db.py`: texto, imagem, misto, corrompido e reinício
- [ ] T075 [US9] Implementar envio de até 200 MB, índice e lições em `agents/kurisu/estudo/books/intake.py`, conferindo o limite do proxy
- [ ] T076 [US9] Implementar a leitura por página em `agents/kurisu/estudo/books/pages.py`: tipo, extração, OCR, Claude e marcação de dúvida
- [ ] T077 [US9] Implementar a montagem da lição em `agents/kurisu/estudo/books/lessons.py`: nota, índice, itens, resumo, quiz e aviso na Central
- [ ] T078 [US9] Garantir em `agents/kurisu/notes/git_sync.py` que as notas do livro sobem e as imagens não, com teste em `tests/agents/test_kurisu_git_scope.py`
- [ ] T079 [US9] Tratar busca de texto em japonês em `agents/kurisu/rag_local/search.py`
- [ ] T080 [US9] Criar envio, lista de lições e leitor em `webapp/frontend/src/pages/kurisu/estudo/BookView.tsx` e `LessonReader.tsx`: furigana, áudio, palavra e conferência com a página

## Phase 12: User Story 10 - Ouvir e trazer material (P3)

**Independent Test**: um podcast, um conjunto de slides e um link.

- [ ] T081 [P] [US10] Escrever testes em `tests/agents/test_kurisu_estudo_media.py`, incluindo bloqueio de endereço interno
- [ ] T082 [US10] Implementar roteiro e áudio em `agents/kurisu/estudo/podcast.py`, com `edge-tts`, sem dados pessoais de saúde
- [ ] T083 [US10] Implementar slides em `agents/kurisu/estudo/slides.py`
- [ ] T084 [US10] Implementar link e YouTube, com prévia e proteção SSRF, em `agents/kurisu/estudo/imports.py`
- [ ] T085 [US10] Criar `webapp/frontend/src/pages/kurisu/estudo/PodcastPlayer.tsx`, `SlidesView.tsx` e `ImportDialog.tsx`

## Phase 13: Polish (repetir ao fim de cada fase publicada)

- [ ] T086 [P] Atualizar `docs/referencia/POSTGRES.md`, `webapp/docs/API.md`, `webapp/docs/FRONTEND.md` e `webapp/docs/FEATURE_MAP.md`
- [ ] T087 [P] Atualizar `agents/kurisu/AGENTS.md`, `agents/journal/AGENTS.md`, `hermes/AGENTS.md`, `mcp_servers/makima/AGENTS.md` e `README.md`
- [ ] T088 Rodar o roteiro da fase em `specs/091-mesa-de-estudo/quickstart.md` e anotar o resultado
- [ ] T089 Atualizar o manual no Obsidian (skill `manual-makima`), o `CHANGELOG.md` e a Kaguya

## Dependencies & Execution Order

```text
T000 ─► Fase 0 (T002–T015) ─► US1 ─► US2 ─► US4 ─► [publica 1A] ─► US3 + T052 ─► [publica 1B]
[publica 1B] ─► US5 ─► US6 ─► US7 ─► US11 ─► US8 ─► US9 ─► US10
```

- US1, US2 e US3 mexem em `schema_pg.sql` e no mesmo router, então os backends andam em sequência.
- T042 e T043 podem começar com a US1 e a US2 em andamento.
- Cada publicação (push e deploy) pede o ok do Gustavo. A construção segue enquanto ele checa.
- US8, US9 e US10 são independentes entre si.
- O vídeo (#1128) fica fora destas tarefas.

## Parallel Examples

- **Fase 0:** T006, T007 e T008.
- **US1:** T016, T017 e T019.
- **US4:** T046 junto com T043.
- **Polish:** T086 e T087.

## Implementation Strategy

1. **Provar o motor** (T000 primeiro, depois T002 a T015). Se o piloto falhar, parar e rever o motor.
2. **Publicar a 1A:** memória, conversa e a tela com imersão (US1, US2, US4).
3. **Publicar a 1B:** quiz (US3).
4. **Seguir até a fase 5**, publicando cada parte pronta. A fase 4 só passa das 5 páginas com o SC-010 atendido.
5. **Repetir a Phase 13** a cada publicação.
