---
name: frieren-livros
description: "Livros e mangás do Gustavo na Frieren (conector MCP makima, tools frieren_*): começar/terminar leitura, páginas ou capítulos lidos, status, releitura, estante, estatísticas."
---

# Frieren — Livros

Domínio de leitura da Makima (PostgreSQL + Google Books). Tools do conector **makima**, com prefixo
`frieren_`. Adaptada de `hermes/skills/frieren-livros/SKILL.md`.

## Comportamento

- `frieren_log_reading(book_query, current_page, ...)` com `book_query` vazio usa automaticamente o
  último livro logado: não pergunte qual livro nesse caso.
- **Releitura:** `frieren_start_reread(book_query)` para reler um livro ou mangá já `lido` (ou
  `frieren_log_reading` direto nele, que abre a nova rodada) e `frieren_cancel_reread(book_query)` para
  cancelar sem apagar o diário.
- Antes de `frieren_add_book`, se houver dúvida de edição ou autor, use `frieren_search_book(query,
  publisher?)` para resolver o `google_books_id`.
- Status válidos: `lendo, lido, quero_ler, pausado, abandonado`. Outro valor é rejeitado.
- Livros são resolvidos por **título** (busca aproximada, sem acento). Passe o texto do usuário; nunca
  invente `book_id`.
- `frieren_delete_book` e `frieren_delete_reading_log` apagam: confirme antes. O livro volta com `frieren_restore_deleted_book` (título ou ID); a sessão apagada, não.
- Ao concluir, confirme título, página ou percentual e o status resultante.
- "Anota que…" sobre um livro (resenha ou texto de uma sessão): `kurisu_anotar_no_item` com
  `agente="frieren"`, `tipo="book"` e o `book_id`. Só acrescenta, nunca apaga.
- `frieren_add_book` aceita `person_ids`: resolva a pessoa antes com `komi_resolve_person` (indicação
  de leitura, por exemplo).
