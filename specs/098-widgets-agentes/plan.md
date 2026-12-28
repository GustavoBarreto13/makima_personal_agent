# Implementation Plan: Widgets dos agentes e galeria

**Branch**: `098-widgets-agentes` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Deixar Captura rápida, Tarefas, Agenda e Maomao suaves primeiro e só então seguir. A base muda de "servidor primeiro" para "tela primeiro": o toque altera o cache local, redesenha só os widgets afetados e o envio segue numa fila. O visual segue o Makima Desktop. O servidor ganha leituras pequenas em `/api/widgets/*` que reusam as regras do Hoje e os filtros do desktop.

## Technical Context

**Language/Version**: Kotlin 2.1, Python 3.12, TypeScript
**Primary Dependencies**: Glance (1.1.1 → 1.2.0), WorkManager, Firebase Messaging, FastAPI, React 19. Nenhuma nova
**Storage**: preferências no aparelho. Sem tabela nova
**Testing**: pytest, Vitest, JUnit só para a regra de configuração antiga
**Target Platform**: Android 7 ou mais novo
**Performance Goals**: toque visível em até 0,5 s, teclado da Captura em até 1 s com o app fechado, leitura no servidor em até 1 s
**Constraints**: sem detalhe de saúde nem diário à mostra, sem consulta por segundo, compatível com o app instalado
**Scale/Scope**: 1 pessoa, 9 modelos, mais 4 em espera

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. O router só lê e chama as funções dos donos |
| II. Batch e conversa | OK. Nenhum job migrado |
| III. Agentes independentes | OK. Uma fonte fora do ar não derruba outra |
| IV. Português | OK |
| V. Pegada mínima | OK. Sem tabela e sem dependência nova |

## Project Structure

```text
webapp/backend/
├── routers/widgets.py          # muda: rotas novas finas
├── hub_widgets.py              # reaproveitado: filtros do desktop
├── widget_content.py           # novo: monta Meu dia, Agora e Continuar
└── widget_signal.py            # novo: push silencioso, um por minuto

webapp/frontend/src/
├── widgets/                    # novo: catalog.ts, Gallery.tsx, Editor.tsx, Actions.tsx
├── native/widgets.ts           # muda: ponte
└── pages/design/widgets/       # reaproveitado nas prévias

webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
├── WidgetBridgePlugin.java     # muda
└── widgets/                    # muda: Store, Actions, Updater, Common; novos: WidgetQueue.kt, WidgetCatalog.kt, CaptureWidget.kt, CareWidget.kt e um arquivo por família
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1 a US5 | Base suave, Captura rápida, Tarefas, Agenda e Maomao | APK e servidor |
| 2 | US6 | Galeria, ajustes, "Feito pelos widgets", e Hábitos e Nami no visual novo | APK e servidor |
| 3 | US7 | Agora com foco, e Continuar | APK e servidor |
| 4 | US8 | Em espera: só o que o Gustavo pedir | A decidir |

A entrega 1 é grande. Ela pode ir ao celular em quatro APKs de teste, um por widget, com a base no primeiro. Entre uma entrega e outra há três dias de uso e o aceite da SC-005.

## Riscos

| Risco | Cuidado |
|---|---|
| O Glance demorar para redesenhar | Aconteceu: 620 a 660 ms no primeiro toque (T001). Tarefas, Agenda e Maomao usam `RemoteViews` direto (D23) |
| O primeiro toque com o app fechado ainda não foi medido em `RemoteViews` | Medir no primeiro APK com o widget Tarefas, antes de fazer Agenda e Maomao |
| O app demorar para abrir na Captura | A Captura usa uma janela nativa leve (D13), e T001 confere se ela fica em até 1 s |
| Mostrar como feito algo que o servidor recusa | O item volta com explicação, e a fila nunca envia duas vezes |
| Dado de saúde visível na tela inicial | O servidor só manda nome da refeição, se foi anotada e o total de água. O teste compara os campos da resposta |
| Atualização apagar widgets instalados | Classes mantidas (D1) e teste sobre uma instalação antiga |
| Fabricante mata o trabalho em segundo plano | Horário da última atualização e botão de atualizar |
| Push demais gastar bateria | Um por minuto, prioridade normal, medir 24 h antes e depois |
| Muitos modelos parados na tela de escolha | Quatro ficam em espera até serem pedidos |

## Complexity Tracking

Nada a justificar.
