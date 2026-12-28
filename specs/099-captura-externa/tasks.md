---
description: "Tarefas da captura de fora do app"
---

# Tasks: Captura de fora do app

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md)

**Tests**: só gravação única, Desfazer, privacidade e regras de leitura.

**Formato**: `[P]` pode andar em paralelo. `K` = `webapp/frontend/android/app/src/main/java/br/com/gustavo/makima`.

## Phase 1: Setup

- [X] T001 Desenhar no Laboratório (`webapp/frontend/src/pages/design/`) três direções para a tela de receber e para a caixa. **Parar e mostrar**
- [X] T002 Ler os termos e os dados de uso do ML Kit, medir o tamanho do APK com ele e registrar em `specs/099-captura-externa/research.md`. Se a imagem ou o texto saírem do aparelho, **parar e mostrar**. Conferir também se a API do Hermes aceita imagem e se os downloads atuais funcionam no app

## Phase 2: Foundational

- [X] T003 Mover `prepare`, `looksHealth`, `noteBlock` e a prévia de `webapp/frontend/src/janela/` para `webapp/frontend/src/incoming/`, com a janela do Windows usando as mesmas peças e o teste atual (`Enviar.test.tsx`) passando
- [X] T004 Criar `inbox_items` em `webapp/backend/schema_pg.sql`, conforme `data-model.md`

## Phase 3: User Story 1 - Compartilhar qualquer coisa (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 1, 2 e 6.

- [X] T005 [US1] Receber um ou vários arquivos, com cópia imediata, limite e tipos, em `K/ShareIntentPlugin.java` e `AndroidManifest.xml` (FR-001, FR-006)
- [X] T006 [US1] Entrar pelo menu de texto selecionado (`ACTION_PROCESS_TEXT`) em `AndroidManifest.xml` e `K/ShareIntentPlugin.java` (FR-005)
- [X] T007 [P] [US1] Reconhecer YouTube, Amazon, mangá, Maps, rede social e artigo em `webapp/frontend/src/lib/shareTarget.ts`, com teste (FR-004)
- [X] T008 [US1] Criar `webapp/frontend/src/incoming/Receive.tsx` com prévia, destinos, saúde e cancelar, e usá-la em `webapp/frontend/src/native/share.ts` (FR-002, FR-003, FR-024)

## Phase 4: User Story 2 - Guardar para depois (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 3 a 5.

- [X] T009 [US2] Criar `webapp/backend/inbox_store.py` e `webapp/backend/routers/inbox.py` (FR-007, FR-008)
- [X] T010 [US2] Testar em `tests/test_inbox.py`: reenvio único, repetido, desfazer com conflito, item privado recusado fora de Maomao e Privado, e outra conta
- [X] T011 [US2] Enviar item e arquivo guardados sem internet pela fila em `webapp/frontend/src/lib/offlineWrites.ts` e incluir a rota em `webapp/backend/idempotency.py` (FR-009)
- [X] T012 [US2] Criar `webapp/frontend/src/incoming/Inbox.tsx`, com entrada em Apps e no Registrar, sem contador
- [ ] T013 Conferir a Entrega 1 e **parar e mostrar**

## Phase 5: User Story 8 - Fotos da galeria (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passos 1 a 3.

- [X] T014 [US8] Criar `K/FilesPlugin.kt` e `webapp/frontend/src/native/files.ts` com escolher fotos, salvar, compartilhar, imprimir e apagar o que foi salvo (FR-027, FR-031)
- [X] T015 [US8] Preparar a imagem (tamanho, formato, sem local) em `webapp/frontend/src/media/prepareImage.ts`, com teste de que o local sai (FR-028)
- [X] T016 [US8] Criar `webapp/frontend/src/media/PhotoPicker.tsx` com galeria, câmera, prévia, ordem e destino, e usá-lo no Registrar, nas notas e nos formulários que já aceitam foto (FR-026, FR-030)
- [X] T017 [US8] Guardar foto de refeição sem ler em `webapp/backend/routers/nutrition.py` e `webapp/frontend/src/pages/maomao/Forms.tsx`, com "Ler a foto" à parte e teste de que nada vai ao Gemini sem o toque (FR-029)
- [X] T018 [US8] Mandar fotos no Chat em `webapp/backend/routers/chat.py` e `webapp/frontend/src/pages/makima/screens/Chat.tsx`, com o aviso, se T002 confirmar o suporte (FR-029)

## Phase 6: User Story 9 - Exportar (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passos 4 a 6.

- [X] T019 [US9] Criar `webapp/frontend/src/media/ExportMenu.tsx` com salvar, compartilhar, Desfazer e o aviso de diário e saúde, com teste do aviso (FR-031, FR-033, FR-035)
- [X] T020 [US9] Exportar nota, carta, receita e relatório em PDF ou texto pelo `ExportMenu` nas telas de `webapp/frontend/src/pages/{kurisu,violet,maomao}/` (FR-032)
- [X] T021 [P] [US9] Exportar listas em planilha em `webapp/frontend/src/media/csv.ts`, ligado às coleções do Design System, com teste (FR-032)
- [X] T022 [US9] Trocar os downloads atuais pelo caminho novo em `webapp/frontend/src/pages/nami/`, `pages/maomao/SupportModals.tsx` e `pages/kurisu/cards/` (FR-034)
- [ ] T023 Conferir a Entrega 2 e **parar e mostrar**

## Phase 7: User Story 3 - Livro (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3", parte do livro.

- [X] T024 [US3] Criar `K/ScannerPlugin.kt` e `webapp/frontend/src/native/scanner.ts` com código de barras, texto e disponibilidade (FR-011)
- [X] T025 [US3] Criar `GET /api/books/by-isbn/{isbn}` em `webapp/backend/routers/books.py`, procurando primeiro na biblioteca (FR-012)
- [X] T026 [US3] Acrescentar Câmera ao Registrar em `webapp/frontend/src/media/PhotoPicker.tsx`, com digitação, e o caminho do livro (FR-010, FR-025)

## Phase 8: User Story 4 - Recibo (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3", parte do recibo.

- [X] T027 [US4] Criar `agents/nami/receipt_parse.py` e testar em `tests/test_receipt_parse.py` com 20 recibos inventados (FR-013)
- [X] T028 [US4] Criar `POST /api/finances/receipt/parse` com gasto parecido em `webapp/backend/routers/finances.py` (FR-014)
- [X] T029 [US4] Preencher a prévia do gasto, apagar temporários e oferecer guardar a foto em `webapp/frontend/src/quick/ReceiptReview.tsx` (FR-015)

## Phase 9: User Story 5 - Documento (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3", parte do documento.

- [X] T030 [US5] Digitalizar várias páginas em `K/ScannerPlugin.kt` e revisar em `webapp/frontend/src/incoming/DocumentReview.tsx` (FR-016)
- [X] T031 [US5] Guardar em nota da Kurisu ou na viagem do Yato a partir de `webapp/frontend/src/incoming/DocumentReview.tsx`, com saúde na pasta Privado e sem leitura de texto (FR-024)
- [ ] T032 Conferir a Entrega 3 e **parar e mostrar**

## Phase 10: User Story 6 - Vários pedidos por voz (P2) · Entrega 4

**Independent Test**: roteiro "Entrega 4", primeira parte.

- [X] T033 [US6] Reescrever `K/VoiceInputPlugin.java` com apoio, idioma, segurar e cancelar, mantendo `listen()` (FR-018, FR-019)
- [X] T034 [US6] Levar `webapp/frontend/src/native/HoldToTalk.tsx` ao Android, com a escolha de privacidade, no Hoje, Registrar e Chat (FR-017)
- [X] T035 [US6] Ampliar `webapp/backend/universal_capture.py` para até 5 pedidos e testar 20 frases em `tests/test_universal_capture.py` (FR-020)
- [X] T036 [US6] Mostrar cartões selecionáveis, envio individual e falha parcial em `webapp/frontend/src/quick/ManyReview.tsx` (FR-021)

## Phase 11: User Story 7 - Ditado e leitura (P3) · Entrega 4

**Independent Test**: roteiro "Entrega 4", segunda parte.

- [X] T037 [US7] Traduzir comandos falados em Markdown em `webapp/frontend/src/lib/dictation.ts`, com teste, e ligar ao editor de notas (FR-022)
- [X] T038 [P] [US7] Criar `K/SpeakerPlugin.kt` e o botão de ouvir no Chat, desligado por padrão (FR-023)

## Phase 12: Fechamento (a cada entrega)

- [X] T039 Atualizar `docs/referencia/POSTGRES.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md`, os `AGENTS.md` afetados e o manual no Obsidian
- [X] T040 Rodar `impeccable detect` e `npm run audit:design`, conferir pelo `quickstart.md` e atualizar #1167, #1168 e #1191 na Kaguya

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T041 Escolher no Laboratório a tela de receber e a dos Guardados: A, B ou C. A A está no app (vem da T001)
- [ ] T042 Atualizar o manual no Obsidian, depois da `master` (a Kaguya já foi atualizada em 27/12) (vem da T039 e da T040)

## Dependencies

T001 a T004 → US1 → US2. Entregas 2, 3 e 4 dependem só da base e podem trocar de ordem. A câmera da Entrega 3 usa o `PhotoPicker` de T016. US4 e US5 usam T024.

**MVP**: Entrega 1.
