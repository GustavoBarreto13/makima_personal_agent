# Implementation Plan: Avisos, acesso rápido e proteção no Android

**Branch**: `100-android-avisos-acesso` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Ampliar os botões que já existem nos avisos, mostrar o foco com o cronômetro do próprio Android, criar blocos e atalhos criar um código próprio e levar uma trava por agente a todos os lugares que mostram conteúdo.

## Technical Context

**Language/Version**: Kotlin e Java, Python 3.12, TypeScript
**Primary Dependencies**: nenhuma nova
**Storage**: uma tabela pequena e colunas novas no PostgreSQL. Proteção no armazenamento seguro do aparelho
**Testing**: pytest para ações, retirada e busca sem agente trancado. Vitest para links e trava. Teste nativo para código, espera e recuperação. Celular real para o resto
**Target Platform**: Android 7 ou mais novo, com recursos extras quando houver
**Constraints**: nenhum conteúdo no push silencioso, nenhum link que grava, saúde e diário sempre neutros
**Scale/Scope**: 1 pessoa, poucos aparelhos

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. O botão chama a função do agente dono |
| II. Batch e conversa | OK. Os jobs de aviso continuam |
| III. Agentes independentes | OK |
| IV. Português | OK |
| V. Pegada mínima | Justificado abaixo |

## Project Structure

```text
notifications/{schema_pg.sql,store.py,prefs.py}      # mudam
scheduler/notify_channels.py                         # muda: preferência do aparelho e silêncio
webapp/backend/
├── push_actions.py, routers/{push_actions,notifications,hub}.py   # mudam
└── hub_search.py, hub_pins.py                       # mudam: agentes escondidos
agents/kaguya/tools_focus.py                         # muda: atividade

webapp/frontend/src/
├── native/{AppLock.tsx,privacy.ts,deepLink}         # mudam
├── native/{protection,focusNotice,shortcuts}.ts     # novos
├── native/{CodePad,PatternPad,Security}.tsx         # novos
├── lib/deepLink.ts                                  # muda
└── pages/avisos/                                    # muda: assunto e decisões

webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
├── MakimaMessagingService, PushActionReceiver, PushReplyWorker    # mudam
├── focus/, tiles/                                   # novos
└── ShortcutsPlugin.kt, ProtectionPlugin.kt          # novos
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US6, US3 | Código da Makima, proteção por agente e print bloqueado | APK, site e servidor |
| 2 | US1, US2 | Botões, retirada e foco no aviso | APK, site e servidor |
| 3 | US4 | Painel rápido, atalhos e links | APK e site |
| 4 | US5 | Central por assunto e por aparelho | Site e servidor. No celular, APK |

A proteção vem primeiro porque atalhos, avisos e widgets criam caminhos novos para dentro dos agentes.

## Riscos

| Risco | Cuidado |
|---|---|
| Um caminho esquecido vazar conteúdo | Lista única de caminhos em `quickstart.md`, conferida a cada entrega |
| Ficar preso do lado de fora | Recuperação mostrada e conferida na criação. Liberar pelo computador |
| Código fraco | Recusar os fáceis e espera crescente |
| Laço de biometria, que já aconteceu | Reusar `appLockRules` e o teste que o cobre |
| Economia de bateria atrasar o alarme | Explicar e mostrar como liberar, sem insistir |
| Avisos demais | Até três botões e três decisões. "Lembrar depois" só uma vez |

## Complexity Tracking

| Item | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Tabela `notification_device_prefs` | Silenciar um tipo só num aparelho | A preferência atual vale para todos |
