"""Leva os vínculos antigos de experimento (``tiny_experiment_links``) para o modelo novo.

Antes, um Tiny Experiment tinha N "checkpoints" (tarefas ou hábitos vinculados). Agora o check-in É
a ocorrência de UMA tarefa recorrente do experimento (``tiny_experiments.series_id`` =
``tasks.series_id``). Este script, para cada experimento ainda sem série:

    - escolhe a tarefa vinculada mais recente (de preferência a ainda aberta);
    - garante o ``series_id`` dela (e das ocorrências irmãs que também estavam vinculadas);
    - grava ``tiny_experiments.series_id``;
    - preenche ``tiny_experiment_logs.task_id`` dos check-ins automáticos que casam com a data de
      conclusão de uma tarefa vinculada.

Não mexe na repetição das tarefas (a regra antiga continua valendo; para trocar pela do
experimento, use "Usar tarefa existente" na tela). Vínculos com hábitos e experimentos com várias
tarefas soltas (que não são da mesma série) vão para o relatório e ficam ignorados.

Idempotente. Dry-run por padrão; ``--apply`` grava. Rodar no VPS de dentro do ``makima-web``
DEPOIS do deploy (o schema novo precisa existir):

    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_kaguya_experiment_series"
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_kaguya_experiment_series --apply"
"""

import argparse
import uuid

from agents.db import get_conn


def run(apply: bool = False) -> dict:
    """Migra os vínculos. Devolve o relatório ``{migrated, multi, habits}``."""
    report = {"migrated": [], "multi": [], "habits": []}
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Sai cedo se a tabela legada já foi removida ou nunca existiu neste ambiente.
            cur.execute("SELECT to_regclass('tiny_experiment_links')")
            if not cur.fetchone()[0]:
                print("Sem tiny_experiment_links — nada a migrar.")
                return report

            # Registra vínculos com hábitos apenas para aviso — o modelo novo só suporta tarefas recorrentes.
            cur.execute(
                "SELECT DISTINCT l.experiment_id, e.title FROM tiny_experiment_links l "
                "JOIN tiny_experiments e ON e.id = l.experiment_id WHERE l.item_type = 'habit'"
            )
            report["habits"] = cur.fetchall()

            # Agrupa tarefas vinculadas priorizando abertas e mais recentes para eleger a série principal.
            cur.execute(
                """
                SELECT e.id, e.title,
                       array_agg(t.id ORDER BY (t.completed_at IS NULL) DESC, t.due_date DESC NULLS LAST, t.id DESC),
                       array_agg(t.series_id::text ORDER BY (t.completed_at IS NULL) DESC, t.due_date DESC NULLS LAST, t.id DESC)
                FROM tiny_experiments e
                JOIN tiny_experiment_links l ON l.experiment_id = e.id AND l.item_type = 'task'
                JOIN tasks t ON t.id = l.item_id AND t.deleted_at IS NULL
                WHERE e.series_id IS NULL
                GROUP BY e.id, e.title
                ORDER BY e.id
                """
            )
            for exp_id, title, task_ids, series_ids in cur.fetchall():
                # Tarefa líder define a série do experimento; se não tiver series_id, gera um novo UUID.
                chosen = task_ids[0]
                series = series_ids[0] or str(uuid.uuid4())
                # Irmãs = vinculadas que já são da mesma série (ou sem série nenhuma, se só há uma).
                siblings = [t for t, s in zip(task_ids, series_ids) if s == series_ids[0]] if series_ids[0] else [chosen]
                # Tarefas de outras séries ou soltas são ignoradas e reportadas para revisão manual.
                outros = [t for t in task_ids if t not in siblings]
                if outros:
                    report["multi"].append((exp_id, title, outros))
                report["migrated"].append((exp_id, title, chosen, len(siblings)))
                if not apply:
                    continue
                cur.execute("UPDATE tasks SET series_id = %s WHERE id = ANY(%s) AND series_id IS NULL",
                            (series, siblings))
                cur.execute("UPDATE tiny_experiments SET series_id = %s, updated_at = now() WHERE id = %s",
                            (series, exp_id))
                # Check-ins automáticos ganham a ocorrência concluída naquele dia (UTC-3).
                cur.execute(
                    """
                    UPDATE tiny_experiment_logs lg SET task_id = t.id
                    FROM tasks t
                    WHERE lg.experiment_id = %s AND lg.task_id IS NULL AND lg.auto_logged
                      AND t.id = ANY(%s) AND t.completed_at IS NOT NULL
                      AND (t.completed_at AT TIME ZONE 'America/Sao_Paulo')::date
                          BETWEEN lg.period_date AND lg.period_date + CASE WHEN
                              (SELECT cadence FROM tiny_experiments WHERE id = lg.experiment_id) = 'weekly'
                              THEN 6 ELSE 0 END
                    """,
                    (exp_id, siblings),
                )
            # Em dry-run, desfaz a transação por garantia mesmo sem ter executado UPDATEs.
            if not apply:
                conn.rollback()
    return report


def main() -> None:
    """Ponto de entrada: lê os argumentos da linha de comando, executa o script e devolve o código de saída."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="grava (sem isto, só mostra o que faria)")
    args = parser.parse_args()
    rep = run(apply=args.apply)
    modo = "APLICADO" if args.apply else "DRY-RUN (nada gravado; use --apply)"
    print(f"== {modo} ==")
    for exp_id, title, task_id, n in rep["migrated"]:
        print(f"  experimento {exp_id} '{title}': série da tarefa {task_id} ({n} ocorrência(s) vinculada(s))")
    for exp_id, title, outros in rep["multi"]:
        print(f"  ATENÇÃO experimento {exp_id} '{title}': tarefas soltas ignoradas {outros}")
    for exp_id, title in rep["habits"]:
        print(f"  ATENÇÃO experimento {exp_id} '{title}': vínculo com hábito ignorado (hábitos não geram mais check-in)")
    if not rep["migrated"]:
        print("  nada a migrar")


if __name__ == "__main__":
    main()
