# Kurisu · Flashcards (`agents/kurisu/cards/` — spec 089)

Substituto completo do Anki (Desktop + AnkiDroid) dentro da **Kurisu**, com algoritmo **FSRS-6**, Scheduler v3, importação/exportação `.apkg`/`.colpkg` (incluindo `.anki21b` `zstd` + protobuf), áudio neural `edge-tts` e melhoria híbrida segura de decks importados.

> Spec completa: [`specs/089-kurisu-cards/`](../../../specs/089-kurisu-cards/spec.md) (`spec.md`, `plan.md`, `data-model.md`, `tasks.md`).

---

## Arquitetura

- **Motores puros (sem banco, 100% testáveis e espelhados em TypeScript):**
  - `fsrs.py` ↔ `webapp/frontend/src/pages/kurisu/cards/core/fsrs.ts` — FSRS-6 (21 pesos $w_0 \dots w_{20}$, curva em lei de potência, *same-day*, *linear damping*, *mean reversion*, *post-lapse stability*, `Desired Retention`, fuzzing + `Easy Days`). Paridade validada por `tests/fixtures/fsrs6_golden.json` (tolerância absoluta < 1e-9), gerado contra o oráculo oficial **py-fsrs 6.3.4**. `WEIGHT_BOUNDS` define os limites dos 21 pesos (limites do fsrs-rs) e é espelhado no `CHECK` canônico de `anki_deck_presets.fsrs_weights`; pesos fora da faixa são rejeitados por `validate_weights`.
  - `scheduler.py` ↔ `webapp/frontend/src/pages/kurisu/cards/core/scheduler.ts` — Anki v3 Scheduler (filas `learn`/`review`/`day_learn`/`new`, `learn_ahead_min`, virada configurável `04:00 America/Sao_Paulo`, hierarquia `Pai::Filho`, siblings burying, leeches, Modo 2 botões, Modo Baixa Energia e Retomada Acolhedora).
- **Persistência (`schema_pg.sql` + `schema.py`):** 10 tabelas `anki_*` idempotentes aplicadas automaticamente no primeiro acesso (`ensure_schema()` com advisory lock `789_001`) e registradas em `scripts/setup_schemas.py`.
- **Operações (`tools.py`):** CRUD de presets, decks, NoteTypes, notas e cards; fila de revisão, registro transacional em `anki_revlog` (com `client_rev_id` UUID para sync offline) e `Undo` (`Ctrl+Z`). Reenvio do mesmo `client_rev_id` não duplica o log: devolve `idempotent_replay: true`. Cards enterrados por irmãos guardam `buried_by_revlog_id`, para o Undo desenterrar só o que aquela revisão enterrou.
- **Fase 1 (spec 089, #1036):**
  - `templates.py` — motor puro: texto limpo, furigana legível, lista de mídias e cloze (nunca executa o HTML). Fase 2: `render_card` completo e `@font-face` seguro, sem URLs externas; vetores em `tests/fixtures/templates_golden.json`.
  - Mutações (`tools.py`, Fase 2): `bury_note`/`suspend_note` atuam na nota inteira; cards `user_buried` voltam sozinhos na virada do dia (`buried_until_day`).
  - `media.py` — mídia dos cards: tipo por *magic bytes*, nome validado contra *path traversal*, SVG sanitizado, máx. 20 MB; sobe ao GCS (`KURISU_ATTACHMENTS_BUCKET`, não o bucket de backup) **antes** do `INSERT` em `anki_media`. Áudio neural via `EdgeTtsProvider` (`edge-tts`).
  - `importer.py` — importação `.apkg` em 2 passos: `preview_apkg` valida e devolve um `import_token` (TTL de 30 min); `commit_apkg(import_token, reset_scheduling, duplicate_policy)` consome o token, com `duplicate_policy` `skip` (padrão, mantém notas de mesmo `guid`) ou `update`.
  - `mcp_tools.py` — 7 tools MCP **somente leitura** (`CARDS_READ_TOOLS`, registradas em `/mcp/kurisu`; `agents/kurisu/toolset.py` não muda): `listar_decks_cards`, `inspecionar_notetype_cards`, `ler_deck_cards`, `buscar_cards`, `ler_card`, `listar_leeches_cards`, `estatisticas_cards`.
  - Rotas HTTP: `webapp/backend/routers/kurisu_cards.py` (ver `webapp/docs/API.md`).
  - Pendência operacional: homologar com `.apkg` real (Kaishi) e GCS real (T018), depende do arquivo do usuário.

## Invariantes

1. **Zero streaks / zero culpa:** nenhuma métrica de sequência quebrada, contador de dias perdidos ou texto punitivo (`AGENTS.md` § Acessibilidade cognitiva).
2. **Virada de dia:** fila de estudo usa `rollover_hour` (padrão `04:00 America/Sao_Paulo`); o provider de hábito da Kaguya usa `00:00 America/Sao_Paulo`.
3. **Note ≠ Card:** toda nota gera 1..N cards a partir do seu `NoteType`; nunca simplificar para apenas frente/verso.
4. **Melhoria híbrida segura:** edições da Kurisu em decks importados gravam mnemônicos/explicações em PT-BR em `anki_notes.kurisu_notes`, preservam `guid` + `anki_revlog` e mantêm snapshots em `anki_note_revisions` com rollback em 1 clique.
5. **Desfazer de revisão:** quem sabe qual resposta quer desfazer manda `revlog_id` ou `client_rev_id` (`undo_last_review`). Só a última revisão ativa do card pode ser desfeita, a checagem é feita com a nota e os cards travados e repetir o pedido não desfaz uma segunda. Sem identificador vale "a última" (Ctrl+Z genérico).
6. **Formato de `anki_cards.prev_queue`:** guarda a fila para onde o card volta. Normalmente é só a fila (`new`, `learn`, `review`, `day_learn`). Quando um card **enterrado** é suspenso, vira `tipo:fila` (`sched_buried:review`, `user_buried:new`): o primeiro pedaço é o tipo de enterro e o segundo, a fila original. Ao reativar, o card volta a `queue = tipo` e `prev_queue = fila`; `buried_until_day` e `buried_by_revlog_id` ficam intactos enquanto suspenso. Quem lê `prev_queue` de um card suspenso precisa tratar o `:`.
7. **Desfazer do editor:** `create_note`, `update_note` e `delete_note` gravam a ação em `anki_note_revisions` (`actor='user'`, `reason` = `note_create`\|`note_update`\|`note_delete`, `status='applied'`, antes e depois da nota e dos cards) e devolvem `revision_id`. `undo_note_action(revision_id)` confere tudo com a nota e os cards travados, marca `reverted` e nunca apaga `guid`, card ou revisão. O `client_op_id` (criar, editar, fixar campo) fica em `batch_id`, sob `pg_advisory_xact_lock(789002, …)`, com a impressão do pedido em `after_json.request`; `delete_note` repetido devolve a exclusão já registrada. `note.version` (campos, etiquetas, Kurisu Notes e baralhos) protege contra aba antiga. Qualquer escrita nova em notas que o usuário possa desfazer deve registrar a ação do mesmo jeito.
8. **Ordem de travas:** baralho (`FOR SHARE`) → nota → cards por `id`. `delete_deck` usa `FOR NO KEY UPDATE` nos baralhos antes de tocar nos cards, para não deixar card vivo em baralho apagado.
