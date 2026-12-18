---
name: kurisu-conhecimento
description: "Base de conhecimento (Kurisu): o que eu sei/estudei sobre X, wiki pessoal, conceitos; e anotar no texto de um livro, filme, anime, série ou pessoa."
---

# Skill: Kurisu — Conhecimento

Domínio de consulta à base de conhecimento pessoal (wiki do vault Obsidian, via RAG
local). As tools vêm do servidor MCP `kurisu`: `buscar_na_base(query)` (consulta à wiki) e
`anotar_no_item(...)` (acrescenta texto à nota de um item; ver "Anotar no Caderno").
Notas soltas do Caderno (criar, acrescentar, nota do dia) ficam na skill `kurisu-caderno`.

## Quando usar

"O que eu sei/anotei sobre X", estudo, conceitos, revisão de um tema, consultar a base de
conhecimento/wiki pessoal.

## Comportamento

- Chame `buscar_na_base(query)` sempre que o pedido depender do conteúdo pessoal do
  usuário (notas, wiki) — não responda de memória geral sem antes consultar a base.
- Temas de desenvolvimento pessoal (TDAH, depressão, produtividade, experimentos, hábitos, emoções): aqui o usuário já está na Kurisu, então busque direto, sem perguntar, e cite a fonte.
- Quando a base tem material: sintetize e CITE pelo menos 1 título real de página
  retornado pela busca — nunca invente título de nota.
- Quando a base NÃO tem material relevante: diga explicitamente "não encontrei na base"
  ANTES de qualquer resposta com conhecimento geral ou da web — nunca misture as fontes
  silenciosamente como se fossem da base. Se complementar com a busca na web, diga que
  veio da web.
- Pergunta vaga demais para buscar: peça uma reformulação curta em vez de adivinhar o
  tema.
- Se a base retornar `status: "indisponivel"`, avise o usuário honestamente — nunca
  alucine conteúdo pra compensar.
- A wiki é somente leitura: pedido de escrever nela, editar ou apagar uma nota → explique
  que isso é feito no próprio Caderno/Obsidian. Por aqui só se ACRESCENTA: à nota de um
  item (abaixo) ou às notas do Caderno (skill `kurisu-caderno`).

## Anotar no Caderno (`anotar_no_item`)

"Anota que gostei do episódio 12", "põe na resenha de Duna que…", "registra na nota da Bia
que ela gosta de orquídeas".

- Só ACRESCENTA ao fim da seção; nunca substitui nem apaga o que já está na nota. O texto
  aparece também no campo do próprio agente (resenha/anotações).
- Combinações: `frieren/book`, `marin/anime`, `mai/series` (seção `resenha`),
  `akane/movie` e `komi/person` (seção `anotacoes`). Para o texto de UMA sessão (leitura,
  episódio, exibição) use `secao="sessao"` com `data` AAAA-MM-DD (vazio = hoje).
- O `item_id` vem da busca do agente dono (Frieren, Akane, Marin, Mai ou Komi) — busque
  antes, NUNCA invente. Se a busca der 2+ resultados, pergunte qual.
- Se a resposta trouxer `warnings` (ex.: não há leitura/exibição registrada nesse dia),
  repasse o aviso: o texto ficou na nota, mas não no registro da sessão.
- Confirme na resposta o item e a seção ("anotei na resenha de Duna").
