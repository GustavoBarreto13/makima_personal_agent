# Tasks: Trava do Foco no celular

**Input**: [spec.md](spec.md), [plan.md](plan.md)

**Tests**: um por regra, dentro da tarefa que cria a regra.

## US3 - Chegar ao fim já basta (P1)

- [X] T001 [US3] `tools_focus.py`: foco que chegou ao fim é concluído, com o hábito, ao fechar, desistir ou começar outro, com teste (FR-006)

## US2 - Sair e voltar (P1)

- [X] T002 [US2] Passo `leave` com a hora da saída e Desfazer, com teste (FR-005)
- [X] T003 [US2] `FocusLock.kt`: saída, 15 segundos, ligação, tela apagada e Desfazer, com teste da regra (FR-003 a FR-005)

## US1 - Ficar no foco (P1)

- [X] T004 [US1] Fixar, soltar, tela acesa e brilho em `FocusLock.kt` e `MainActivity.java` (FR-002, FR-007)
- [X] T005 [US1] Opção ao começar, cadeado no timer e tela travada (FR-001, FR-008)

## Fechamento

- [X] T006 Conferir a tela em claro, escuro, retrato e paisagem; compilar o app Android
- [X] T007 Documentação: `FEATURE_MAP.md`, `FRONTEND.md`, `API.md`, `POSTGRES.md`, `agents/kaguya/AGENTS.md`, `CHANGELOG.md` e Kaguya
