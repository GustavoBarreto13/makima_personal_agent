# Implementation Plan: Filtros ao lado da lista, em todos os agentes

**Branch**: `110-kaguya-filtros` | **Date**: 2026-12-30 | **Spec**: [spec.md](spec.md)

## Summary

O Design System ganha o painel de filtros pronto. Cada lista passa a ser escrita com uma peça só, `CollectionLayout`, que traz a barra, a linha do que está ligado e o painel. As peças antigas (folha de filtros, tira de chips e barra soltas) saem do que as telas podem importar: assim, tela nova não consegue nascer fora do padrão.

Na Kaguya, o mesmo painel recebe também as regras avançadas, as subtarefas e os filtros salvos. No servidor, muda só a regra do Meu Dia e a de atrasadas.

## Technical Context

**Language/Version**: TypeScript 5.8 com React 19; Python 3.12

**Primary Dependencies**: as que já existem. Nenhuma nova

**Storage**: navegador (`ds:collection:*`, como hoje; `ds:prefs:filters.<agente>` para o painel aberto; `kaguya:filter-extra:*` para regras e subtarefas). PostgreSQL sem tabela nem coluna nova

**Testing**: Vitest e pytest, pelo `./scripts/makima-check affected`

**Target Platform**: navegador no computador e no celular; app Android e Makima Desktop pelo mesmo site

**Project Type**: aplicação web (servidor e tela)

**Performance Goals**: contagens recalculadas numa passada só pela lista, sem consulta nova

**Constraints**: filtros já guardados continuam valendo; nada rola para o lado em 390 px; usa a largura em 2.560 × 1.440

**Scale/Scope**: 1 peça nova no Design System, cerca de 30 telas, 2 regras no servidor, cerca de 15 testes

## Constitution Check

| Princípio | Situação |
|---|---|
| I. Especialização dos agentes | OK. O painel é genérico; o que é de tarefa fica na Kaguya |
| II. Lote e agente | Não se aplica |
| III. Agentes autocontidos | OK. A regra do Meu Dia mora em `agents/kaguya/` |
| IV. Português primeiro | OK |
| V. Pegada mínima | OK. Sem tabela, dependência ou ferramenta nova; sai mais código de filtro do que entra |

**Regras do projeto**: Desfazer em limpar, tirar, abrir e excluir filtro; horário de São Paulo; poucas escolhas à vista.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | Uma peça só para a tela (`CollectionLayout`); as antigas deixam de ser exportadas | O próprio compilador recusa filtro fora do padrão |
| D2 | Peças menores (`useFilterPanel`, `FilterBar`, `FilterSplit`, `FilterGroup`) para telas com barra própria | Quadro, Calendário, Avisos e Kurisu não cabem na barra comum |
| D3 | O painel começa **fechado** e é lembrado por agente | Poucas escolhas à vista. O Laboratório o mostrava aberto só para avaliar |
| D4 | Coluna ou folha conforme a **largura da área da lista** (720 px), não da janela | Serve também à lista estreita de Avisos |
| D5 | Contagem calculada ignorando o próprio grupo; grupo que não separa nada na tela some | O número diz o que a opção traria, e o painel não muda de forma a cada clique |
| D6 | Limpar e tirar um filtro mostram Desfazer dentro do `useCollection` | Toda tela ganha, sem repetir código |
| D7 | Com o painel aberto, a página larga cresce o tamanho do painel | Em 2K a lista não perde espaço |
| D8 | Filtro salvo é a smart-list que já existe. Os filtros rápidos são traduzidos para as mesmas regras | Um tipo só, já lido pelas ferramentas de conversa |
| D9 | Filtro antigo de View vira filtro salvo por um passo repetível no schema | Sem perda e sem passo manual |
| D10 | Regra incompleta fica guardada, mas não vai ao servidor | Hoje ela filtra por vazio e esconde tudo |
| D11 | "Todas" esconde subtarefas; as outras telas não mudam | Subtarefa que vence hoje não pode sumir de Hoje |

## Project Structure

```text
webapp/frontend/src/design/core/collection.ts        # contagens e opções
webapp/frontend/src/design/headless/useCollection.ts # desfazer e aplicar
webapp/frontend/src/design/ui/filterPanel.tsx        # novo: painel, linha e grupos
webapp/frontend/src/design/ui/collection.tsx         # CollectionLayout
webapp/frontend/scripts/lib/design-audit.mjs         # regra contra filtro em modal
webapp/frontend/src/pages/<agente>/                  # telas trocadas
webapp/frontend/src/pages/kaguya/                    # regras, subtarefas e filtros salvos
agents/kaguya/tools_filters.py                       # Meu Dia e atrasadas
```

Detalhes: [research.md](research.md) · [data-model.md](data-model.md) · [quickstart.md](quickstart.md) · [tasks.md](tasks.md)
