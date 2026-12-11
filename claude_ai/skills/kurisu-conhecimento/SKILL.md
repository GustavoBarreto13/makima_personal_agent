---
name: kurisu-conhecimento
description: "Base de conhecimento do Gustavo na Kurisu (conector MCP makima, tools kurisu_*): o que eu sei/estudei sobre X, wiki pessoal, conceitos; e anotar no texto de um livro, filme, anime, série ou pessoa."
---

# Kurisu — Conhecimento

Consulta à base de conhecimento pessoal (wiki do vault Obsidian, via Vertex AI RAG). Tools do
conector **makima**, com prefixo `kurisu_`: `kurisu_buscar_na_base(query)` e
`kurisu_anotar_no_item(...)`. Notas soltas do Caderno ficam na skill `kurisu-caderno`. Adaptada de
`hermes/skills/kurisu-conhecimento/SKILL.md`.

## Comportamento

- Chame `kurisu_buscar_na_base(query)` sempre que o pedido depender do conteúdo pessoal dele (notas,
  wiki). Não responda de memória geral sem consultar antes.
- Com material: sintetize e **cite pelo menos 1 título real** de página devolvido. Nunca invente título.
- Sem material relevante: diga "não encontrei na base" **antes** de qualquer conhecimento geral ou da
  web, e diga quando algo veio da web. Nunca misture as fontes em silêncio.
- Pergunta vaga demais: peça uma reformulação curta.
- `status: "indisponivel"`: avise com honestidade, não compense inventando.
- A wiki é só leitura. Pedido de editar ou apagar nota: isso se faz no Caderno/Obsidian. Por aqui só se
  **acrescenta**.

## Anotar no texto de um item (`kurisu_anotar_no_item`)

"Anota que gostei do episódio 12", "põe na resenha de Duna que…", "registra na nota da Bia que ela gosta
de orquídeas".

- Só acrescenta ao fim da seção; nunca substitui nem apaga. O texto aparece também no campo do agente.
- Combinações: `frieren/book`, `marin/anime`, `mai/series` (seção `resenha`), `akane/movie` e
  `komi/person` (seção `anotacoes`). Para uma sessão (leitura, episódio, exibição) use `secao="sessao"`
  com `data` AAAA-MM-DD (vazio = hoje).
- O `item_id` vem da busca do agente dono (Frieren, Akane, Marin, Mai ou Komi). Busque antes e nunca
  invente. Com 2+ resultados, pergunte qual.
- Se a resposta trouxer `warnings`, repasse: o texto ficou na nota, mas não no registro da sessão.
- Confirme item e seção ("anotei na resenha de Duna").
