# Implementation Plan: Modos de uso e baixa energia

**Branch**: `101-modos-de-uso` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Guardar combinações de blocos e atalhos no aparelho, transformar o Dia leve em um desses modos e criar quatro blocos novos para o Hoje.

## Technical Context

**Language/Version**: TypeScript, Python 3.12
**Primary Dependencies**: nenhuma nova
**Storage**: preferência do aparelho. Fixados na tabela atual
**Testing**: Vitest para troca, conversão e virada do dia. pytest para a sugestão de lazer
**Target Platform**: Android, navegador e Windows
**Constraints**: nenhuma gravação nos agentes ao trocar de modo
**Scale/Scope**: seis modos prontos e até três próprios

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. O hub só lê os catálogos |
| II. Batch e conversa | OK |
| III. Agentes independentes | OK. Cada bloco falha sozinho |
| IV. Português | OK |
| V. Pegada mínima | OK. Sem tabela e sem dependência |

## Project Structure

```text
webapp/backend/
├── leisure_pick.py             # novo: regra pura
├── hub_pins.py                 # muda: formulário
└── routers/hub.py              # muda: GET /leisure

webapp/frontend/src/pages/makima/
├── lib.ts                      # muda: tamanho e modo
├── modes.ts                    # novo: padrões, troca, conversão
├── screens/Today.tsx           # muda
└── components/                 # novos: ModePicker, ModeEditor, ProjectBlock, StudyBlock, LeisureBlock, TripBlock
webapp/frontend/src/quick/      # muda: atalhos vêm do modo
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1, US2 | Troca de modo e Baixa energia | Site e servidor. No celular, APK |
| 2 | US3, US4 | Blocos próprios, editor, tamanhos e formulário fixado | Site e servidor. No celular, APK |

O APK entra porque o app leva as telas dentro dele.

## Riscos

| Risco | Cuidado |
|---|---|
| Modos virarem mais uma coisa para configurar | Prontos para uso. O editor fica em Preferências |
| Perder a organização já feita | Conversão testada e campos antigos mantidos por uma versão |

## Complexity Tracking

Nada a justificar.
