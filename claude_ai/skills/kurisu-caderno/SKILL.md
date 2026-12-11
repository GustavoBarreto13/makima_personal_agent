---
name: kurisu-caderno
description: "Caderno de notas do Gustavo na Kurisu (conector MCP makima, tools kurisu_*): anota aí, lembra de (sem data), criar nota, acrescentar numa nota, o que eu escrevi sobre X, nota do dia."
---

# Kurisu — Caderno de notas

O Caderno guarda as notas em Markdown dele (pastas, tags, `[[links]]`, nota do dia). Tools do conector
**makima**: `kurisu_buscar_notas`, `kurisu_ler_nota`, `kurisu_criar_nota`, `kurisu_anexar_na_nota` e
`kurisu_anexar_na_nota_do_dia`. Para a wiki use `kurisu-conhecimento`. Adaptada de
`hermes/skills/kurisu-caderno/SKILL.md`.

## Escolher a tool

| Pedido | Tool |
|---|---|
| anotação rápida, ideia, lembrete sem prazo | `kurisu_anexar_na_nota_do_dia(texto)` |
| nota nova com assunto próprio | `kurisu_criar_nota(titulo, texto, pasta)` |
| acrescentar a uma nota existente | `kurisu_anexar_na_nota(nota, texto)` |
| "o que eu anotei sobre X?" | `kurisu_buscar_notas(consulta)` → `kurisu_ler_nota(nota)` |

- **Tarefa com prazo ou algo a cobrar** ("me lembra amanhã de…") é da Kaguya, não do Caderno. Na dúvida,
  pergunte.
- Pessoas citadas: resolva antes pela Komi e escreva `@[Nome](komi:<id>)`. Outras notas: `[[Nome da nota]]`.

## Regras

- **Só acrescenta.** Nenhuma tool substitui ou apaga texto. Pedido de editar ou apagar: isso se faz no
  próprio Caderno.
- `nota` aceita o `id` (de `kurisu_buscar_notas`), o caminho (`Pasta/Nota`) ou o nome. Não achou? Busque.
  Com 2+ candidatas plausíveis, pergunte qual.
- `kurisu_criar_nota` nunca sobrescreve: nome repetido ganha ` (2)`. Sem pasta dita, deixe vazio.
- Ao responder com o que achou, cite o **título real** da nota. "Não achei nas suas notas" é resposta
  válida: não complete com conhecimento geral como se fosse dele.
- Confirme o que fez e onde ("anotei na nota do dia").
- Se a tool avisar que a nota mudou durante a escrita, tente de novo uma vez antes de reportar erro.
