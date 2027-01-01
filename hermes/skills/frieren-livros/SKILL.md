---
name: frieren-livros
description: "Livros e mangás (Frieren): começar/terminar leitura, registrar páginas ou capítulos, status, releitura, estante, estatísticas de leitura."
---

# Skill: Frieren — Livros

Domínio de leitura do Makima. Todas as tools deste domínio vêm do servidor MCP
`frieren` (`agents/frieren/toolset.py`, exposto em `/mcp/frieren`).

## Quando usar

Qualquer pedido sobre livros: começar/terminar uma leitura, registrar páginas lidas,
status de leitura ("quero ler", "lendo", "abandonei"), estante/prateleiras, estatísticas
de leitura, histórico de um livro.

## Comportamento

- `log_reading(book_query, current_page, ...)` com `book_query` vazio usa
  AUTOMATICAMENTE o último livro logado — não pergunte qual livro nesse caso.
- **Releitura:** para reler um livro/mangá já `lido`, use `start_reread(book_query)` (ou
  `log_reading` direto num livro já lido, que abre nova rodada automaticamente) e
  `cancel_reread(book_query)` para cancelar sem apagar o diário. Mantém `status='lido'` com
  `is_rereading=TRUE` (preserva metas da Kaguya e `date_finished` original; sincroniza
  `is_rereading`/`num_times_reread` com o MAL nos mangás).
- Antes de `add_book`, use `search_book(query, publisher?)` quando houver ambiguidade de
  edição/autor — resolve o `google_books_id` correto a partir do Google Books.
- Status válidos: `lendo, lido, quero_ler, pausado, abandonado` — qualquer outro valor é
  rejeitado.
- Livros são resolvidos por TÍTULO com fuzzy match acento-insensível — nunca hardcode
  `book_id`; sempre passe o texto do usuário e deixe a tool resolver.
- `delete_book` e `delete_reading_log` apagam — confirme explicitamente antes de chamar. O livro volta com
  `restore_deleted_book(título ou ID)`; se ela listar mais de um, pergunte qual. A sessão apagada não volta.
- Ao concluir uma ação, confirme na resposta: título, página/percentual e status
  resultantes.
- "Anota que…" sobre um livro (resenha ou o texto de uma sessão de leitura): use
  `anotar_no_item` do domínio `kurisu` com `agente="frieren"`, `tipo="book"` e o `book_id`
  — acrescenta à nota do Caderno sem apagar nada.

## Cross-agent (Kaguya, Komi)

- Progresso de leitura alimenta metas (`frieren_books`) e hábitos (`frieren_reading`,
  soma de páginas por dia) da Kaguya — não são tools que a Frieren chama, é só contexto
  pra não estranhar menções cruzadas em relatórios. Leitura é lazer: não cobre meta de páginas nem sequência de dias; "leia N páginas" só como convite.
- `add_book` aceita `person_ids` — use `find_people` da Komi antes de vincular um livro a
  uma pessoa (ex.: indicação de leitura).
