# Tasks: Timer visual do Foco

**Input**: [spec.md](spec.md), [plan.md](plan.md)

**Tests**: um por regra, dentro da tarefa que cria a regra.

## US1 - Ver o tempo que falta (P1)

- [X] T001 [US1] `lib/focusDial.ts` e `TimeDial.tsx`: faixas, escala de 60 minutos, números e mais de 60 minutos, com teste da geometria (FR-001, FR-002)
- [X] T002 [US1] Disco em `janela/Foco.tsx`, antes e durante o foco, cabendo em 300 × 320 (FR-003, SC-005)
- [X] T003 [US1] Disco no timer flutuante e no foco em andamento do Hoje (FR-004)

## US2 - Ouvir que acabou (P1)

- [X] T004 [US2] Toques em `assets/sons/`, com a origem e o script que os refaz (FR-012)
- [X] T005 [US2] `bell.ts`: tocar, repetir uma vez, parar, uma janela só e som bloqueado (FR-005 a FR-007)
- [X] T006 [US2] `FocusBell.tsx` na raiz e aviso de mudança em `kaguyaApi.focus`, com teste das horas do sinal (pausar, estender, atraso) (FR-005, FR-010)
- [X] T007 [US2] Ligar e desligar o som no próprio timer (FR-008)

## US3 - No celular (P2)

- [X] T008 [US3] `break_ends_at` em `widget_content.focus()`, com teste (D8)
- [X] T009 [US3] Fim da pausa em `FocusNotice.kt`, canais com o sinal, com teste de regra (FR-005, FR-007)
- [X] T010 [US3] Disco no `NowWidget.kt` (FR-004)

## US4 - Deixar do meu jeito (P3)

- [X] T011 [US4] `TimerSettings.tsx`: cores, ouvir, enviar e tirar som, com Desfazer; sons do Android pelo sistema (FR-009)

## Fechamento

- [X] T012 Conferir claro, escuro, 360 px, 300 × 320 e 2.560 × 1.440; som de ponta a ponta no navegador; compilar o app Android
- [ ] T013 Documentação: `FEATURE_MAP.md`, `FRONTEND.md`, `API.md`, `agents/kaguya/AGENTS.md`, `CHANGELOG.md`, manual do Obsidian e Kaguya
