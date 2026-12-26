# Implementation Plan: Tudo sem internet

**Branch**: `102-offline-confiavel` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

O servidor publica um índice do que cada tela mostra. O app mantém uma cópia cifrada, usa essa cópia quando não há rede e envia depois o que foi registrado, conferindo repetições e conflitos.

## Technical Context

**Language/Version**: TypeScript, Python 3.12
**Primary Dependencies**: nenhuma nova
**Storage**: IndexedDB cifrado no app. Coluna `email` em `idempotency_keys`
**Testing**: Vitest para cofre, fila, conferência, junção e saída. pytest para índice, lote, `409` e chave de outra conta
**Target Platform**: app Android. Fila ampliada também no navegador e no Windows
**Performance Goals**: agente sem rede em até 2 s
**Constraints**: tudo cifrado, nada em backup, um registro por intenção
**Scale/Scope**: 1 conta por vez, 12 agentes, até 1 GB de arquivos

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. O catálogo chama as funções de leitura de cada agente. A junção fica na edição do agente dono |
| II. Batch e conversa | OK |
| III. Agentes independentes | OK. Um agente com erro não impede a cópia dos outros |
| IV. Português | OK |
| V. Pegada mínima | OK. Sem dependência nem tabela |

## Project Structure

```text
webapp/backend/
├── offline_catalog.py, routers/offline.py   # novos: índice e lotes
├── idempotency.py                           # muda: rotas, dono e consulta
└── routers/                                 # mudam: base nas edições
agents/<agente>/                             # mudam: edição com versão de origem

webapp/frontend/src/
├── lib/api.ts, lib/offlineWrites.ts         # mudam: leitura guardada, estados, edição
├── offline/                                 # muda: PendingWrites; novos: vault.ts, reads.ts, sync.ts, files.ts, search.ts, Storage.tsx, CompareFields.tsx, LeaveGuard.tsx
├── pages/kurisu/cards/offline/              # muda: usa o cofre
└── design/core/offlineQueue.ts              # muda
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1, US2, US3, US6 | Cofre, fila e saída segura, com Hoje, Kaguya, Violet, Maomao e Nami | APK, site e servidor |
| 2 | US1, US2, US5 | Demais agentes, busca, imagens e espaço | APK, site e servidor |
| 3 | US4 | Editar o que já existe e resolver conflitos | APK, site e servidor |

Recomendado antes: entrega 1 da [spec 100](../100-android-avisos-acesso/spec.md), com o código próprio da Makima, já que o celular passa a carregar tudo. Não é obrigatório: a trava atual já vale.

## Riscos

| Risco | Cuidado |
|---|---|
| Celular perdido com tudo dentro | Cifra, trava, desconexão remota e código próprio |
| Aparelho sem rede não recebe a ordem de apagar | A trava continua valendo. A tela de aparelhos explica o limite |
| Perder a fila ao mudar de lugar | Copiar, conferir e só então apagar a antiga. Teste com fila cheia |
| Índice pesado para o servidor | Versão calculada por data de mudança, sem montar o conteúdo. Medir em T001 |
| Mostrar dado velho como atual | Data sempre visível. Nami em destaque |
| Juntar campos que dependem um do outro | Data e hora contam como um campo só. Valor, conta e forma de pagamento também |

## Complexity Tracking

Nada a justificar.
