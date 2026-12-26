---
description: "Tarefas do Makima Desktop"
---

# Tasks: Makima Desktop para Windows

**Input**: `specs/093-makima-desktop/` ([spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/))

**Tests**: só onde protegem login, privacidade, envio único e Desfazer.

**Formato**: `[P]` pode andar em paralelo na mesma fase. `[USn]` é a história da spec. **Parar e mostrar** é uma escolha do Gustavo.

**Agora**: só as fases 1 a 6 (marco 1). As fases 7 a 16 são backlog; cada uma abre com uma revisão do plano.

---

## Phase 1: Setup

**Goal**: Projeto que compila no Windows.

- [X] T001 Criar `desktop/` com Tauri 2: `desktop/package.json`, `desktop/src-tauri/Cargo.toml`, `tauri.conf.json`, `build.rs` e ícones a partir de `webapp/frontend/public/makima.png`
- [X] T002 Criar `.github/workflows/desktop.yml`: `windows-latest`, só `workflow_dispatch`, `cargo test`, instalador NSIS sem assinatura como artefato
- [X] T003 [P] Criar `desktop/AGENTS.md` com symlinks `CLAUDE.md` e `GEMINI.md`, e `desktop/README.md` com compilação e instalação

---

## Phase 2: Foundational

**Goal**: Permissões e detecção de recursos, usadas por todas as histórias.

- [X] T004 Declarar os comandos com `AppManifest::commands` em `desktop/src-tauri/build.rs` e criar `desktop/src-tauri/capabilities/local.json` e `site.json`, conforme `contracts/bridge.md`
- [X] T005 Criar `desktop/src-tauri/src/bridge.rs` com `desktop_info` e validação de origem, janela e argumentos; links externos abrem no navegador
- [X] T006 [P] Criar `webapp/frontend/src/native/desktop.ts` (`isDesktop`, `hasFeature`, chamadas tipadas) com resposta neutra no navegador e no Android, e teste em `webapp/frontend/src/native/desktop.test.ts`
- [X] T007 Provar no Windows, com um cookie de teste em `desktop/src-tauri/src/auth.rs`, que `set_cookie` grava `HttpOnly` e `Secure` e sobrevive ao reinício. Registrar o resultado em R3 de `specs/093-makima-desktop/research.md`. **Parar e mostrar** se falhar

**Checkpoint**: o instalador abre uma janela com o site e a ponte responde só a ele.

T001 a T006 (26/12/2026): código pronto, testes no Linux e instalador montado no servidor. O `desktop.yml` ainda não rodou no GitHub.

T007 (26/12/2026): aprovada num Windows pelo Gustavo. O código da prova foi removido.

---

## Phase 3: User Story 1 - Instalar e abrir (P1) · Marco 1

**Goal**: abrir pelo Iniciar e se recuperar de falhas.

**Independent Test**: História 1 de `quickstart.md`.

- [X] T008 [US1] Configurar o NSIS em `desktop/src-tauri/tauri.conf.json`: menu Iniciar, instalação por usuário e WebView2 quando faltar
- [X] T009 [P] [US1] Criar as telas locais conectando e sem conexão em `desktop/src/`, com os tokens do Design System, claro e escuro. **Parar e mostrar**. *Passos em `desktop/README.md`; falta a decisão e guardar os segredos*
- [X] T010 [US1] Criar `desktop/src-tauri/src/startup.rs`: testar o servidor, escolher login, Hoje ou recuperação, e "Tentar novamente"
- [X] T011 [US1] Registrar erros sem credenciais em `desktop/src-tauri/src/diagnostics.rs`, que só aceita códigos fixos e um número

T008, T010 e T011 (26/12/2026): prontas. Falha, demora e volta da rede conferidas no Linux; no Windows, só a instalação. Falta testar sem o WebView2. T009: visual aprovado pelo Gustavo em 26/12/2026.

**Checkpoint**: a história 1 funciona sozinha até a tela de login. O Google recusa login dentro da janela, então entrar na conta depende da história 2.

---

## Phase 4: User Story 2 - Entrar e proteger a sessão (P1) · Marco 1

**Goal**: login pelo navegador, cofre, sair, revogar e bloquear.

**Independent Test**: História 2 de `quickstart.md`.

- [X] T012 [US2] Acrescentar `platform` e `desktop_login_codes`, de forma idempotente, em `webapp/backend/schema_pg.sql`, e documentar em `docs/referencia/POSTGRES.md`
- [X] T013 [US2] Escrever antes `tests/test_auth_desktop.py`: código repetido, vencido, segredo errado, porta inválida, login do site intacto e cookie de aparelho revogado
- [X] T014 [US2] Criar `webapp/backend/desktop_auth.py`: gerar, trocar uma única vez e limpar códigos, conforme `data-model.md`
- [X] T015 [US2] Aceitar `platform` em `create_device` e `list_devices` de `webapp/backend/mobile_auth.py`
- [X] T016 [US2] Expor `/auth/desktop/start`, `/token` e `/session` e adaptar `/callback`, `/login`, `/logout` e `/me` em `webapp/backend/routers/auth.py`, conforme `contracts/auth.md`
- [X] T017 [US2] Conferir `did` do cookie em `require_user` de `webapp/backend/deps.py`
- [X] T018 [US2] Criar `desktop/src-tauri/src/auth.rs`: segredo, porta local, navegador, cancelar, trocar código, cofre, renovar e pôr o cookie
- [X] T019 [US2] Usar o login do programa em `webapp/frontend/src/pages/Login.tsx` e `sign_out` em `webapp/frontend/src/App.tsx`, com limpeza de rascunhos, fila e cópias locais
- [X] T020 [US2] Criar `desktop/src-tauri/src/lock.rs` e a tela bloqueado em `desktop/src/`: manual, ao minimizar, ao suspender e por inatividade, com nova identificação
- [X] T021 [P] [US2] Testar Windows Hello como desbloqueio em `desktop/src-tauri/src/lock.rs`; se não servir, manter a identificação pelo navegador e registrar em `research.md`

T012 a T017 (26/12/2026): servidor pronto e testado, ainda não publicado. Rodar `scripts/setup_schemas.py` **antes** de publicar: o login do Android também passa a ler `mobile_devices.platform`.

T018 e T019 (26/12/2026): prontas. Desistir, entrar, reabrir e sair conferidos no Linux, com servidor e banco descartáveis e o Google simulado. Publicadas na `master` (PR 4). Login real num Windows, e reabrir já conectado, confirmados pelo Gustavo em 26/12/2026. Falta confirmar a saída no Windows.

T020 e T021 (26/12/2026): código pronto. Botão, inatividade, reabrir e sair conferidos no Linux, com o Windows Hello simulado. Falta conferir num Windows: Hello real, suspender e minimizar.

**Checkpoint**: dados protegidos num computador compartilhado.

---

## Phase 5: User Story 3 - Receber mudanças do site (P1) · Marco 1

**Goal**: publicar uma vez e ver no programa.

**Independent Test**: História 3 de `quickstart.md`.

- [X] T022 [P] [US3] Publicar a versão do site no build em `webapp/frontend/vite.config.ts` e `webapp/frontend/src/vite-env.d.ts`
- [X] T023 [US3] Mostrar versão do site e do programa numa seção Ajuda em `webapp/frontend/src/pages/makima/`
- [X] T024 [US3] Adiar a recarga quando houver rascunho ou foco em `webapp/frontend/src/pwa/register.ts` e `webapp/frontend/src/pwa/PwaPrompt.tsx`, usando `webapp/frontend/src/lib/drafts.ts` e `/api/tasks/focus/active`
- [X] T025 [US3] Oferecer atualização quando faltar um recurso nativo, em `webapp/frontend/src/native/desktop.ts`, sem bloquear o caminho web
- [X] T026 [US3] Conferir o resultado antes de reenviar um envio incerto em `webapp/frontend/src/lib/offlineWrites.ts`, pela `Idempotency-Key` existente, com teste

**Checkpoint**: duas publicações seguidas aparecem sem reinstalar.

---

## Phase 6: User Story 4 - Janelas e atalhos (P1) · Marco 1

**Goal**: usar pelo teclado, com agentes lado a lado.

**Independent Test**: História 4 de `quickstart.md`.

- [X] T027 [US4] Criar `desktop/src-tauri/src/windows.rs`: instância única, `open_agent_window` e retorno à área visível quando um monitor some
- [X] T028 [US4] Ligar o plugin `window-state` em `desktop/src-tauri/src/lib.rs` para tamanho, posição e monitor
- [X] T029 [US4] Acrescentar os atalhos de `contracts/ui.md` em `webapp/frontend/src/design/headless/useHotkeys.ts`, cedendo a vez aos editores
- [X] T030 [US4] Oferecer "Abrir em outra janela" e ações recentes na paleta em `webapp/frontend/src/design/ui/palette.tsx`
- [X] T031 [US4] Criar `desktop/src-tauri/src/prefs.rs` e a seção de preferências do programa em `webapp/frontend/src/pages/makima/`, com Desfazer

**Checkpoint**: **MVP pronto.** Usar por alguns dias antes de escolher a próxima história.

---

## Phase 7: User Story 5 - Bandeja (P2) · Marco 2

**Goal**: ações frequentes sem janela aberta.

**Independent Test**: "Independent Test" da história 5 na `spec.md`.

- [X] T032 [US5] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T033 [US5] Criar `desktop/src-tauri/src/tray.rs` com menu só de ações disponíveis e Sair completo
- [X] T034 [US5] Acrescentar em `desktop/src-tauri/src/prefs.rs` fechar, início com o Windows (desligado) e destino ao abrir, com explicação no primeiro fechamento
- [ ] T035 [US5] Medir memória, processamento e reabertura após 30 minutos, contra a PWA, e registrar em `specs/093-makima-desktop/research.md`. *Script pronto em `desktop/scripts/medir.ps1`; falta medir no Windows*

---

## Phase 8: User Story 6 - Atualização segura (P2) · Marco 2

**Goal**: atualizar sem perder trabalho.

**Independent Test**: "Independent Test" da história 6 na `spec.md`.

- [X] T036 [US6] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T037 [US6] Decidir o certificado do Windows e guardar as chaves do atualizador nos segredos do GitHub, descrito em `desktop/README.md`. **Parar e mostrar**. Decidido em 26/12/2026: sem certificado pago; chave guardada no GitHub e no gerenciador de senhas; versão 0.3.0 publicada pelo GitHub
- [X] T038 [US6] Separar compilação de teste e publicação assinada, com manifesto, em `.github/workflows/desktop.yml`
- [X] T039 [US6] Criar `desktop/src-tauri/src/updates.rs`: consultar, notas, adiar, reiniciar após salvar, recusar pacote inválido e voltar à versão anterior
- [X] T040 [US6] Informar o destino de preferências e pendências na desinstalação, em `desktop/src-tauri/tauri.conf.json`

---

## Phase 9: User Story 7 - Avisos do Windows (P2) · Marco 2

**Goal**: agir direto no aviso, sem repetição.

**Independent Test**: "Independent Test" da história 7 na `spec.md`.

- [X] T041 [US7] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [ ] T042 [US7] Provar botões de aviso no Windows e escolher a biblioteca, em R9 de `specs/093-makima-desktop/research.md`. *Escolhida e escrita; falta ver funcionar no Windows*
- [X] T043 [US7] Entregar avisos por aparelho, com deduplicação e preferências, em `notifications/` e `webapp/backend/routers/notifications.py`, com teste
- [X] T044 [US7] Criar `desktop/src-tauri/src/notices.rs`: texto genérico, silêncio, foco, agrupamento e estado do item conferido antes da ação
- [X] T045 [US7] Ligar ações e Desfazer às rotas de `webapp/backend/routers/push_actions.py`

---

## Phase 10: User Story 8 - Makima Quick (P2) · Marco 2

**Goal**: registrar em até dois passos.

**Independent Test**: "Independent Test" da história 8 na `spec.md`.

- [X] T046 [US8] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T047 [US8] Criar `desktop/src-tauri/src/quick.rs`: atalho global configurável, conflito, monitor ativo e retorno de foco
- [X] T048 [US8] Criar a rota compacta do Quick em `webapp/frontend/src/quick/`, reaproveitando `CaptureForm.tsx` e `Recents.tsx`
- [X] T049 [US8] Ampliar `webapp/backend/universal_capture.py` com os comandos de `contracts/ui.md` e ampliar `tests/test_universal_capture.py`
- [X] T050 [US8] Juntar a busca entre agentes ao Quick em `webapp/frontend/src/quick/`, com itens privados protegidos

---

## Phase 11: User Story 9 - Mini janelas (P2) · Marco 2

**Goal**: ferramentas pequenas sobre outros programas.

**Independent Test**: "Independent Test" da história 9 na `spec.md`.

- [X] T051 [US9] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T052 [US9] Criar `desktop/src-tauri/src/mini.rs`: tamanho, sempre visível e bloqueio
- [X] T053 [US9] Criar a versão compacta do foco em `webapp/frontend/src/pages/kaguya/`
- [X] T054 [P] [US9] Criar as versões compactas de nota em `webapp/frontend/src/pages/kurisu/` e de conversa em `webapp/frontend/src/pages/makima/`

---

## Phase 12: User Story 10 - Arquivos, texto e capturas (P3) · Marco 3

**Goal**: enviar conteúdo com prévia.

**Independent Test**: "Independent Test" da história 10 na `spec.md`.

- [X] T055 [US10] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T056 [US10] Criar `desktop/src-tauri/src/imports.rs`: validar tipo, tamanho e origem, prévia local e limpeza de temporários
- [X] T057 [US10] Ligar PDF e texto selecionado à Kurisu em `desktop/src-tauri/src/imports.rs` e `webapp/frontend/src/native/desktop.ts`, com Desfazer
- [X] T058 [US10] Acrescentar região da tela, menu Enviar para e links `makima://` com destinos permitidos em `desktop/src-tauri/src/imports.rs`, com teste de link malformado

---

## Phase 13: User Story 11 - Widgets (P3) · Marco 3

**Goal**: informação na área de trabalho.

**Independent Test**: "Independent Test" da história 11 na `spec.md`.

- [X] T059 [US11] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T060 [US11] Criar `desktop/src-tauri/src/widgets.rs` com configuração por instância e recuperação de posição
- [X] T061 [US11] Criar Meu dia, agenda, foco e hábitos em `webapp/frontend/src/pages/makima/`, com privacidade e Desfazer
- [X] T062 [US11] Criar a galeria e "ocultar todos" em `webapp/frontend/src/pages/makima/`, e medir o consumo em repouso

---

## Phase 14: User Story 12 - Continuar entre aparelhos (P3) · Marco 3

**Goal**: trocar de aparelho sem perder o ponto.

**Independent Test**: "Independent Test" da história 12 na `spec.md`.

- [X] T063 [US12] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T064 [US12] Criar envio com aceite, validade e recusa em `webapp/backend/routers/devices.py` e `webapp/backend/schema_pg.sql`, com teste
- [X] T065 [US12] Criar a central de aparelhos com nome, último uso e revogação em `webapp/frontend/src/pages/makima/`
- [X] T066 [US12] Receber e enviar no programa em `desktop/src-tauri/src/bridge.rs` e no Android em `webapp/frontend/src/native/push.ts`
- [X] T067 [US12] Avisar sobre edição simultânea sem sobrescrever nos editores de `webapp/frontend/src/pages/kurisu/`

---

## Phase 15: User Story 13 - Personagem e voz (P3) · Marco 3

**Goal**: assistente opcional, desligada por padrão.

**Independent Test**: "Independent Test" da história 13 na `spec.md`.

- [X] T068 [US13] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [ ] T069 [US13] Comparar formatos de arte por licença, consumo e acessibilidade em `specs/093-makima-desktop/research.md`. **Parar e mostrar**
- [X] T070 [US13] Criar `desktop/src-tauri/src/voice.rs`: pressionar para falar, indicador e desligamento ao soltar
- [X] T071 [US13] Criar revisão da transcrição e envio ao chat em `webapp/frontend/src/pages/makima/`
- [X] T072 [US13] Criar a personagem com movimento reduzido, silêncio e ocultação total em `desktop/src/`

---

## Phase 16: User Story 14 - Rotinas e sem conexão (P3) · Marco 3

**Goal**: sequências próprias e registro sem internet.

**Independent Test**: "Independent Test" da história 14 na `spec.md`.

- [X] T073 [US14] Revisar `plan.md`, `data-model.md` e contratos para esta história e escrever o roteiro em `quickstart.md`, em `specs/093-makima-desktop/`
- [X] T074 [US14] Criar `desktop/src-tauri/src/routines.rs`: programas cadastrados, prévia, interrupção e resultado por passo
- [X] T075 [US14] Criar o editor de rotinas em `webapp/frontend/src/pages/makima/`, com Trabalho, Estudo e Encerrar o dia
- [X] T076 [US14] Separar a fila por conta e acrescentar estados e cancelamento em `webapp/frontend/src/lib/offlineWrites.ts`, com teste de envio único
- [X] T077 [US14] Criar a comparação de conflito e o aviso ao sair com pendências em `webapp/frontend/src/pwa/PwaPrompt.tsx`

---

## Phase 17: Polish

**Goal**: ao fechar cada marco.

- [ ] T078 Conferir o site no navegador e no Android, claro e escuro e abaixo de 640 px, com `npm run audit:design` em `webapp/frontend/`
- [X] T079 [P] Atualizar `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, `webapp/docs/FEATURE_MAP.md`, `README.md` e o mapa do `AGENTS.md`
- [ ] T080 Atualizar a tarefa Makima Desktop na Kaguya e registrar as medições em `specs/093-makima-desktop/research.md`

---

## Dependencies & Execution Order

- Fase 1 → Fase 2 → US1 → US2 → US3 e US4. US3 e US4 podem andar em paralelo depois da US2.
- Marco 2: US5 antes de US7, US8 e US9. US6 antes de qualquer distribuição automática.
- Marco 3: depende do marco 1. US11 usa a US9; US12 usa a US7. As demais são independentes entre si.
- Dentro da US2, o teste vem antes do código do servidor, e o servidor é publicado antes do programa que o usa.

## Parallel Example

- Fase 2: `native/desktop.ts` anda junto com `bridge.rs`.
- US1: as telas locais andam junto com a configuração do instalador.
- US3 e US4: uma pessoa em `pwa/` e outra em `windows.rs`.

## Implementation Strategy

1. Confirmar que há um Windows 11 para testar.
2. Fases 1 e 2, com a prova do cookie. É o maior risco técnico do MVP.
3. US1 a US4, uma por vez, com conferência no Windows ao fim de cada uma.
4. Usar o MVP por alguns dias e escolher **uma** história do backlog.
