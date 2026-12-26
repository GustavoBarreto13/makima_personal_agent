# Implementation Plan: Widgets dos agentes e galeria

**Branch**: `098-widgets-agentes` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Evoluir os cinco widgets em Glance, criar a galeria numa tela web de Preferências e acrescentar nove modelos. O servidor ganha leituras pequenas em `/api/widgets/*` que reusam as regras do Hoje.

## Technical Context

**Language/Version**: Kotlin 2.1, Python 3.12, TypeScript
**Primary Dependencies**: Glance (1.1.1 → 1.2.0), WorkManager, Firebase Messaging, FastAPI, React 19. Nenhuma nova
**Storage**: preferências no aparelho. Sem tabela nova
**Testing**: pytest, Vitest, JUnit só para a regra de configuração antiga
**Target Platform**: Android 7 ou mais novo
**Performance Goals**: leitura de widget em até 1 s no servidor
**Constraints**: sem saúde e diário, sem consulta por segundo, compatível com o app instalado
**Scale/Scope**: 1 pessoa, 14 modelos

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
├── widget_content.py           # novo: monta Meu dia, Continuar e Agente
└── widget_signal.py            # novo: push silencioso, um por minuto

webapp/frontend/src/
├── widgets/                    # novo: catalog.ts, Gallery.tsx, Editor.tsx, Actions.tsx
├── native/widgets.ts           # muda: ponte
└── pages/design/widgets/       # reaproveitado nas prévias

webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
├── WidgetBridgePlugin.java     # muda
└── widgets/                    # muda: Store, Actions, Updater, Common; novos: WidgetCatalog.kt e um arquivo por família
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1, US2, US3 | Galeria, aparência e confiança, com os cinco widgets atuais | APK e servidor |
| 2 | US4 | Meu dia, Captura rápida e Agora | APK e servidor |
| 3 | US5 | Foco, Continuar, Estudar, Nota adesiva e Nami oculta | APK e servidor |
| 4 | US6 | Agente, Favoritos e atalhos privados | APK e servidor |

## Riscos

| Risco | Cuidado |
|---|---|
| Atualização apagar widgets instalados | Classes mantidas (D1) e teste sobre uma instalação antiga |
| Fabricante mata o trabalho em segundo plano | Horário da última atualização e botão de atualizar |
| Push demais gastar bateria | Um por minuto, prioridade normal, medir 24 h antes e depois |
| Muitos modelos parados na tela de escolha | Parar após cada entrega e perguntar quais fazem falta |

## Complexity Tracking

Nada a justificar.
