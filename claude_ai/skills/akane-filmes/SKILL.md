---
name: akane-filmes
description: "Filmes do Gustavo na Akane (conector MCP makima, tools akane_*): assisti/quero assistir, diário de sessões, watchlist, nota 0.5–5, favoritos, Letterboxd, estatísticas, sessões de cinema (quais sessões de X hoje)."
---

# Akane — Filmes

Cinemateca pessoal (estilo Letterboxd, PostgreSQL + TMDB). Tools do conector **makima**, com prefixo
`akane_`. Adaptada de `hermes/skills/akane-filmes/SKILL.md`.

## Comportamento

- Use `akane_search_movie(q)` antes de `akane_add_movie` quando o filme não estiver claro: resolve o
  `tmdb_id` certo.
- Nota vai de **0.5 a 5.0**, em passos de 0.5 (escala Letterboxd). A Marin (animes) usa 0–10: nunca
  misture as réguas.
- A Akane não tem tool de apagar filme, sessão ou lista por aqui: se ele pedir, diga que isso é feito no
  webapp (`/akane`).
- Nunca invente `movie_id`: use o que as buscas devolveram.
- Favorito (`akane_set_like`) só faz sentido para filme já assistido.
- Ao concluir, confirme nota, status ou lista usados.
- "Anota que…" sobre um filme: `kurisu_anotar_no_item` com `agente="akane"`, `tipo="movie"` e o
  `movie_id` (seção `anotacoes`; para a review de uma sessão já registrada, `sessao` + `data`).
- "Me lembra de assistir X sábado": `akane_create_movie_reminder(movie_query, when)`, que cria a
  tarefa na Kaguya.

## Sessões de cinema

"Quais sessões de X hoje?", "o que da minha lista está em cartaz?": use `akane_buscar_sessoes` (filme, data AAAA-MM-DD,
hora_minima HH:MM, cinemas_filtro), `akane_em_cartaz_da_watchlist`, `akane_agendar_sessao` (com o `sessao_ref` devolvido
pela busca, que vale ~30 min) e, para gerenciar os cinemas favoritos, `akane_listar_cinemas_favoritos`,
`akane_descobrir_cinemas`, `akane_adicionar_cinema_favorito`, `akane_remover_cinema_favorito`. Sessão com
`disponivel=false` está lotada. "Estou perto da Paulista": `akane_buscar_sessoes` com `perto_de` (texto) ou
`latitude`/`longitude` e `raio_km`; procura em qualquer cinema da cidade no raio e devolve `distancia_km`. Sem resultado, diga em quais cinemas procurou; nunca invente horários.
