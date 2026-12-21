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

## Invariantes

1. **Zero streaks / zero culpa:** nenhuma métrica de sequência quebrada, contador de dias perdidos ou texto punitivo (`AGENTS.md` § Acessibilidade cognitiva).
2. **Virada de dia:** fila de estudo usa `rollover_hour` (padrão `04:00 America/Sao_Paulo`); o provider de hábito da Kaguya usa `00:00 America/Sao_Paulo`.
3. **Note ≠ Card:** toda nota gera 1..N cards a partir do seu `NoteType`; nunca simplificar para apenas frente/verso.
4. **Melhoria híbrida segura:** edições da Kurisu em decks importados gravam mnemônicos/explicações em PT-BR em `anki_notes.kurisu_notes`, preservam `guid` + `anki_revlog` e mantêm snapshots em `anki_note_revisions` com rollback em 1 clique.
