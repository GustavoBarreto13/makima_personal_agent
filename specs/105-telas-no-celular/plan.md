# Implementation Plan: Telas dos agentes no celular

**Branch**: `105-telas-no-celular` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

## Summary

Completar o rascunho que já existe, resolver formulário curto e capa uma vez no Design System e aplicar agente por agente.

## Technical Context

**Language/Version**: TypeScript, Python 3.12 só se faltar o endereço da capa menor
**Primary Dependencies**: nenhuma nova
**Storage**: rascunhos em `lib/drafts.ts`, no aparelho, por conta
**Testing**: Vitest para rascunho por item, descarte e saída da conta
**Target Platform**: celular abaixo de 640 px. Computador sem piora
**Constraints**: a arte e as telas de cada agente continuam
**Scale/Scope**: 10 agentes

## Constitution Check

I a IV: OK. V: OK, sem tabela nem dependência.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | Usar o `useFormDraft` que já existe e ensiná-lo a guardar rascunho de item em edição, com a versão do item | Hoje ele fica desligado ao editar. Com a versão, a tela avisa se o item mudou |
| D2 | `MoreFields` no Design System | Mesmo jeito de recolher em todos |
| D3 | Componente `Cover` usado pelos cartões (`item.tsx`) e pelas capas dos agentes | Hoje cada um carrega de um jeito |
| D4 | TMDB em tamanho menor nas listas, trocando a medida no endereço | O serviço já oferece. Livros e jogos usam a imagem que existe |
| D5 | Levantamento agente por agente antes de mexer | Muita coisa já pode estar certa |

## Project Structure

```text
webapp/frontend/src/
├── lib/drafts.ts                         # reaproveitado
├── lib/useFormDraft.ts                   # muda: edição
├── design/ui/{form,item}.tsx             # mudam: MoreFields, Cover
└── pages/<agente>/                       # mudam: formulários, primeira tela, filtros
```

## Entregas

| # | Conteúdo | Chega como |
|---|---|---|
| 1 | Peças comuns, Kaguya, Nami e Kurisu | Site. No celular, APK |
| 2 | Frieren, Marin, Akane e Futaba | Igual |
| 3 | Komi, Violet e Maomao | Igual |

## Riscos

| Risco | Cuidado |
|---|---|
| Recolher um campo que o Gustavo usa sempre | Mostrar a divisão de cada formulário antes |
| Mudança demais de uma vez | Um agente por vez, com antes e depois |
| Rascunho antigo cobrir um item mudado em outro aparelho | Oferecer, nunca aplicar sozinho, e avisar que o item mudou |
