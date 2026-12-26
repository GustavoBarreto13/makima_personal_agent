# Implementation Plan: Continuar entre o celular e o Windows

**Branch**: `103-continuidade-aparelhos` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Guardar o ponto de leitura no servidor, ampliar o envio da spec 093 para conteúdo da caixa de entrada e dar permissões a cada aparelho.

## Technical Context

**Language/Version**: Python 3.12, TypeScript
**Primary Dependencies**: nenhuma nova
**Storage**: uma tabela e colunas novas no PostgreSQL
**Testing**: pytest para respostas, permissões e aviso segurado. Vitest para a oferta de retomada
**Target Platform**: app Android e programa do Windows
**Constraints**: nada abre sozinho, nenhuma tela ou programa é registrado
**Scale/Scope**: 1 pessoa, poucos aparelhos

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Um domínio por agente | OK. Só referências, sem lógica dos agentes |
| II. Batch e conversa | OK. O scheduler segura o aviso |
| III. Agentes independentes | OK |
| IV. Português | OK |
| V. Pegada mínima | Justificado abaixo |

## Project Structure

```text
webapp/backend/
├── handoff.py, routers/devices.py    # mudam
└── resume.py                         # novo
scheduler/notify_channels.py          # muda: aparelho em uso
webapp/frontend/src/
├── handoff/                          # muda: Handoff.tsx; novos: SendContent.tsx, ResumeOffer.tsx
├── pages/makima/components/Devices.tsx   # muda
└── pages/kurisu/                     # muda: nota e PDF informam o ponto
```

## Entregas

| # | Histórias | Conteúdo | Chega como |
|---|---|---|---|
| 1 | US1 | Retomar no mesmo ponto | Site e servidor. No celular, APK |
| 2 | US2, US3 | Enviar conteúdo e cuidar dos aparelhos | APK, site e servidor |
| 3 | US4 | Um aviso só | Site e servidor. No celular, APK |

## Riscos

| Risco | Cuidado |
|---|---|
| Oferta de retomada virar incômodo | Só quando o outro ponto é mais novo e diferente. Some ao rolar |
| Aviso segurado se perder | Reenvio pelo scheduler e padrão desligado |

## Complexity Tracking

| Item | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Tabela `resume_points` | Levar a posição entre aparelhos | A memória atual vive só na página aberta |
