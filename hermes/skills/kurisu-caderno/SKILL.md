---
name: kurisu-caderno
description: "Caderno de notas (Kurisu): anota aí, lembra de (sem data), criar nota, acrescentar numa nota, o que eu escrevi sobre X, nota do dia."
---

# Skill: Kurisu — Caderno de notas

O Caderno é o lugar das notas em Markdown do usuário (pastas, tags, `[[links]]`, nota do dia). As
tools vêm do servidor MCP `kurisu` (`/mcp/kurisu`): `buscar_notas`, `ler_nota`, `criar_nota`,
`anexar_na_nota` e `anexar_na_nota_do_dia`. Para a **wiki/base de conhecimento** (Vertex RAG) use a skill
`kurisu-conhecimento` (`buscar_na_base`); para o texto de **livros, filmes, animes, séries e pessoas**
use `anotar_no_item` (ela também atualiza o campo do agente dono).

## Quando usar

"Anota aí que…", "lembra de…" (sem data → é nota, não tarefa), "cria uma nota sobre…", "o que eu escrevi
sobre X?", "abre a nota Y", "acrescenta isso na nota Z".

## Escolher a tool

| Pedido | Tool |
|---|---|
| anotação rápida, ideia, lembrete sem prazo | `anexar_na_nota_do_dia(texto)` |
| nota nova com assunto próprio | `criar_nota(titulo, texto, pasta)` |
| acrescentar a uma nota que já existe | `anexar_na_nota(nota, texto)` |
| "o que eu anotei sobre X?" | `buscar_notas(consulta)` → `ler_nota(nota)` |

- **Tarefa com prazo ou ação a cobrar** ("me lembra amanhã de…") é da Kaguya, não do Caderno. Em dúvida,
  pergunte.
- Pessoas citadas: resolva antes pela Komi e escreva `@[Nome](komi:<id>)`. Outras notas: `[[Nome da nota]]`.

## Regras

- **Só acrescenta**: nenhuma tool substitui ou apaga texto. Pedido de editar ou apagar uma nota existente:
  explique que isso é feito no próprio Caderno.
- `nota` aceita o `id` (de `buscar_notas`), o caminho (`Pasta/Nota`) ou o nome. Se não achar, busque antes;
  se a busca trouxer 2 ou mais candidatas plausíveis, pergunte qual — nunca chute.
- `criar_nota` nunca sobrescreve: nome repetido ganha ` (2)`. Se o usuário não disse a pasta, deixe vazio.
- Ao responder com o que achou nas notas, cite o **título real** da nota; "não achei nas suas notas" é uma
  resposta válida — não complete com conhecimento geral como se fosse delas.
- Confirme o que fez e onde ("anotei na nota do dia", "criei *Reunião com o contador* em Trabalho").
- Se a tool avisar que a nota mudou durante a escrita, tente de novo uma vez antes de reportar o erro.
