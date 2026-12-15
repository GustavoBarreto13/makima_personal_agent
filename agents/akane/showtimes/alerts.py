"""Aviso "entrou em cartaz": quais filmes da watchlist ganharam sessões e ainda não foram avisados.

Regras:
    - Cada filme é avisado UMA vez (tabela `akane_showtime_alerts`).
    - Se ele sumiu de cartaz por mais de 30 dias e voltou, pode ser avisado de novo.
    - Só registramos que avisou DEPOIS que o envio deu certo (falha → tenta de novo amanhã).

Usage:
    novos = filmes_novos(em_cartaz, hoje)
    ...enviar...
    registrar(em_cartaz, avisados=novos, hoje=hoje)
"""

from datetime import date, timedelta

from agents.db import get_conn, run_select

# Dias fora de cartaz para o filme voltar a poder ser avisado.
DIAS_PARA_REAVISAR = 30


def filmes_novos(em_cartaz: list[dict], hoje: date) -> list[dict]:
    """Separar, entre os filmes em cartaz, os que merecem um aviso agora.

    Args:
        em_cartaz: Itens `{"movie_id", "titulo", ...}` de `filmes_da_watchlist_em_cartaz`.
        hoje: Data de hoje (fuso de São Paulo).

    Returns:
        Os itens sem registro anterior ou cuja última aparição foi há mais de 30 dias.
    """
    if not em_cartaz:
        return []
    ids = [f["movie_id"] for f in em_cartaz]
    linhas = run_select("SELECT movie_id, last_seen_on FROM akane_showtime_alerts WHERE movie_id = ANY(%(ids)s)", {"ids": ids})
    ultimo = {r["movie_id"]: r["last_seen_on"] for r in linhas}
    limite = hoje - timedelta(days=DIAS_PARA_REAVISAR)
    return [f for f in em_cartaz if f["movie_id"] not in ultimo or ultimo[f["movie_id"]] < limite]


def registrar(em_cartaz: list[dict], avisados: list[dict], hoje: date) -> None:
    """Gravar o que foi visto hoje e o que foi avisado.

    Só filmes avisados com sucesso ganham linha nova: um filme novo cujo envio falhou continua
    "sem registro" e será tentado de novo no próximo dia.

    Args:
        em_cartaz: Todos os filmes vistos em cartaz hoje (renova `last_seen_on` dos já registrados).
        avisados: Subconjunto que recebeu o aviso com sucesso.
        hoje: Data de hoje (fuso de São Paulo).
    """
    avisados_ids = [f["movie_id"] for f in avisados]
    vistos_ids = [f["movie_id"] for f in em_cartaz]
    with get_conn() as conn, conn.cursor() as cur:
        # 1) Quem acabou de ser avisado: cria a linha (ou, se voltou depois de 30 dias, reinicia).
        for movie_id in avisados_ids:
            cur.execute(
                """
                INSERT INTO akane_showtime_alerts (movie_id, first_seen_on, last_seen_on, notified_at)
                VALUES (%(id)s, %(hoje)s, %(hoje)s, NOW())
                ON CONFLICT (movie_id) DO UPDATE SET
                    first_seen_on = EXCLUDED.first_seen_on,
                    last_seen_on = EXCLUDED.last_seen_on,
                    notified_at = NOW()
                """,
                {"id": movie_id, "hoje": hoje},
            )
        # 2) Quem já estava registrado e continua em cartaz: só renova a "última vez visto".
        cur.execute(
            "UPDATE akane_showtime_alerts SET last_seen_on = %(hoje)s WHERE movie_id = ANY(%(ids)s) AND NOT (movie_id = ANY(%(novos)s))",
            {"hoje": hoje, "ids": vistos_ids, "novos": avisados_ids},
        )
