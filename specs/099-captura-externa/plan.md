# Implementation Plan: Captura de fora do app

**Branch**: `099-captura-externa` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Transformar a janela Enviar do Windows numa tela comum aos dois aparelhos, guardar o que não tem destino em `inbox_items`, aceitar fotos da galeria, exportar, ler fotos dentro do celular e trazer o "segurar para falar" ao Android.

## Technical Context

**Language/Version**: Java e Kotlin (plugins), TypeScript, Python 3.12
**Primary Dependencies**: três novas, só no Android: leitor de código, digitalizador e leitura de texto do ML Kit
**Storage**: PostgreSQL (uma tabela), anexos atuais e pasta particular do app
**Testing**: pytest para regras e caixa, Vitest para a tela, celular real para câmera e voz
**Target Platform**: Android 7 ou mais novo, Windows e navegador para a caixa
**Constraints**: nada sai do aparelho sem confirmação. Saúde nunca passa por leitura ou voz externa
**Scale/Scope**: 1 pessoa, até 20 MB por arquivo

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. A caixa só guarda e encaminha. Quem cria é o agente dono |
| II. Batch e conversa | OK |
| III. Agentes independentes | OK. Destino fora do ar mantém o item na caixa |
| IV. Português | OK |
| V. Pegada mínima | Justificado abaixo |

## Project Structure

```text
webapp/backend/
├── inbox_store.py              # novo: guardar, encaminhar, desfazer
├── routers/inbox.py            # novo
├── universal_capture.py        # muda: até 5 pedidos
└── idempotency.py              # muda: rota da caixa
agents/nami/receipt_parse.py    # novo: regras puras do recibo

webapp/frontend/src/
├── incoming/                   # novo: Receive.tsx, Inbox.tsx, prepare.ts (saem de janela/)
├── janela/Enviar.tsx           # muda: usa incoming/
├── media/                      # novo: PhotoPicker.tsx, prepareImage.ts, ExportMenu.tsx, csv.ts
├── quick/                      # muda: fotos, câmera, vários pedidos, voz
├── lib/shareTarget.ts          # muda: links novos
└── native/                     # muda: share.ts, voice.ts, HoldToTalk.tsx; novos: files.ts, scanner.ts, speaker.ts

webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
├── ShareIntentPlugin.java, VoiceInputPlugin.java   # mudam
└── FilesPlugin.kt, ScannerPlugin.kt, SpeakerPlugin.kt              # novos
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1, US2 | Compartilhar tudo e caixa de entrada | APK, site e servidor |
| 2 | US8, US9 | Fotos da galeria e exportar | APK, site e servidor |
| 3 | US3, US4, US5 | Livro, recibo e documento | APK, site e servidor |
| 4 | US6, US7 | Voz, ditado e leitura | APK, site e servidor |

## Riscos

| Risco | Cuidado |
|---|---|
| A caixa virar mais uma pilha de pendências | Sem contador na barra, sem aviso, recentes primeiro e arquivar com um toque |
| Foto privada ir ao Chat sem querer | Aviso na primeira vez, prévia sempre e destino visível no botão |
| Exportar algo privado sem perceber | Confirmação a cada vez no diário e na saúde |
| Leitura errada de valor | Campo incerto vazio e confirmação sempre |
| Voz "sem internet" ainda usar a rede | Só chamar de local com o idioma confirmado (D11) |
| App crescer com o ML Kit | Medir o APK antes e depois. Se passar de 15 MB a mais, usar a versão que baixa sob demanda |

## Complexity Tracking

| Item | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Tabela `inbox_items` | Guardar sem escolher agente e ver em qualquer aparelho | Nota ou tarefa obrigaria a classificar e indexaria tudo |
| Três bibliotecas do ML Kit | Ler no aparelho, sem mandar foto para fora | Gemini quebraria a decisão de privacidade |
