"""Migrar o contexto de sessões da Akane para locais e acompanhantes.

Usage:
    python -m scripts.migrate_akane_watch_context
"""

from agents.db import get_conn


def main() -> None:
    """Aplicar a migração idempotente exigida pela fase 063.

    A operação pode ser repetida com segurança: cria a tabela de locais, adiciona
    a FK opcional à sessão. Os tipos aceitos pela Komi ficam a cargo do schema da
    Komi (spec 077), não deste script.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS movie_watch_locations (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, normalizado TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN ('cinema','streaming')),
                created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW())""")
            cur.execute(
                "ALTER TABLE diary_entries ADD COLUMN IF NOT EXISTS watch_location_id "
                "TEXT REFERENCES movie_watch_locations(id) ON DELETE SET NULL"
            )
            # A lista fixa de entity_type em person_links NÃO é mais recriada aqui: a spec 077
            # trocou essa lista por uma regra de formato (person_links_entity_type_format, em
            # agents/komi/schema_pg.sql). Recriar a lista antiga quebraria (ou bloquearia) os
            # tipos novos de outros agentes, como "kurisu_note" e "journal_unsaid".


if __name__ == "__main__":
    main()
