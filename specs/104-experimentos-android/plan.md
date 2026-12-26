# Implementation Plan: Experimentos no Android

**Branch**: `104-experimentos-android` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Uma tela de experimentos e seis protótipos independentes. Cada um tem um portão antes (decidir testar) e um depois (decidir manter).

## Technical Context

**Language/Version**: TypeScript, Kotlin
**Primary Dependencies**: nenhuma no começo. Localização usaria o Google Play Services Location, e o relógio, o Compose para Wear. Só entram se o experimento for aprovado
**Storage**: preferências do aparelho
**Testing**: Vitest para rotinas e códigos. Celular e relógio reais para o resto
**Constraints**: nada ligado por padrão, nenhuma localização no servidor
**Scale/Scope**: 1 pessoa, 1 celular e 1 relógio

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. Só abre telas e ações que existem |
| II. Batch e conversa | OK |
| III. Agentes independentes | OK |
| IV. Português | OK |
| V. Pegada mínima | OK. Dependência só depois do "sim" |

## Project Structure

```text
webapp/frontend/src/
├── routines/                   # muda: Android
└── experiments/                # novo: registry.ts, Experiments.tsx
webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
└── experiments/                # novos, um por experimento aprovado: NfcTags, AssistActivity, ChatBubble, Places, TaskerReceiver
webapp/frontend/android/wear/   # só se o passo 2 do relógio for aprovado
```

## Entregas

| # | História | Esforço | Permissão pedida |
|---|---|---|---|
| 1 | US1 Rotinas | Pequeno | Nenhuma |
| 2 | US2 NFC | Pequeno | NFC, sem pergunta |
| 3 | US3 Bolha e assistente | Médio | Escolha de assistente, opcional |
| 4 | US4 Relógio | Passo 1 pequeno, passo 2 grande | Nenhuma no passo 1 |
| 5 | US5 Lugares | Médio | Localização o tempo todo |
| 6 | US6 Tasker | Médio | Nenhuma, com chave própria |

Cada entrega chega por APK.

## Riscos

| Risco | Cuidado |
|---|---|
| Muitos testes abertos juntos | Um por vez, no máximo |
| Protótipo ficar para sempre | Data de fim de 14 dias e lembrete para decidir |
| Porta nova para dados privados | Tudo passa pela checagem de destino e trava da spec 100 |

## Complexity Tracking

Nada a justificar agora. O app do relógio, se aprovado, ganha justificativa própria antes de começar.
