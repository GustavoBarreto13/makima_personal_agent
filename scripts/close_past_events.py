"""Fecha sozinho os eventos da Kaguya cujo dia já passou.

Um evento (tarefa com ``type='event'``) é um compromisso com data fixa: não existe "fazer" ou
"não fazer". Sem este job ele ficaria aberto para sempre nas listas — e, se for recorrente, a
próxima ocorrência da série nunca nasceria, porque quem gera a próxima é a conclusão da atual.

Regras:
    - só ``type='event'``, aberto, não excluído, em lista não arquivada;
    - só quem tem ``due_date`` ANTES de hoje (America/Sao_Paulo) — o evento de hoje espera o dia virar;
    - fecha com ``complete_task(cascade=True)``, uma tarefa por vez, cada uma na própria
      transação: se uma falhar, as outras seguem e a falha vai para o log.

O evento fechado aqui NÃO conta como "tarefa feita": as estatísticas e as concluídas
(``tools_stats``/``tools_logbook``) ignoram ``type='event'``, e o espelho no Google não ganha "✓".

Agendado todo dia às 00:10 pelo ``makima-scheduler`` (job ``close_past_events``). Para conferir
o que seria fechado antes de ligar o job (a 1ª execução fecha o histórico acumulado):

    docker exec makima-web sh -c "cd /app && python -m scripts.close_past_events --dry-run"

Usage:
    python -m scripts.close_past_events [--dry-run]
"""

import argparse
import logging
import sys

from agents.db import run_select
from agents.kaguya.tools_tasks import complete_task

log = logging.getLogger("close-past-events")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def run(dry_run: bool = False) -> dict:
    """Fechar os eventos de dias passados que ainda estão abertos.

    Args:
        dry_run: Se True, só lista o que seria fechado, sem gravar nada.

    Returns:
        ``{"found": n, "closed": n, "errors": [id, ...]}`` — ``errors`` traz os ids que falharam.
    """
    # "Hoje" no fuso do usuário no próprio SQL: nunca CURRENT_DATE (o servidor roda em UTC).
    eventos = run_select(
        """
        SELECT t.id, t.title, t.due_date
          FROM tasks t JOIN task_projects p ON p.id = t.project_id
         WHERE t.type = 'event'
           AND t.completed_at IS NULL
           AND t.deleted_at IS NULL
           AND p.archived_at IS NULL
           AND t.due_date < (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
         ORDER BY t.due_date, t.id
        """
    )
    # Contadores devolvidos ao chamador (e usados nos testes); `errors` guarda os ids que falharam para investigar.
    resultado = {"found": len(eventos), "closed": 0, "errors": []}
    log.info("%d evento(s) de dias passados abertos%s", len(eventos), " (dry-run)" if dry_run else "")

    # Um evento por vez, cada um na própria transação: uma falha não desfaz nem impede os demais.
    for ev in eventos:
        if dry_run:
            log.info("  [dry-run] #%s %s — %s", ev["id"], ev["due_date"], ev["title"])
            continue
        try:
            # cascade=True fecha também subtarefas abertas; evento não tem "pergunta de confirmação" porque ninguém vai concluí-lo à mão.
            r = complete_task(ev["id"], cascade=True)
            if r.get("status") == "ok":
                resultado["closed"] += 1
            else:
                resultado["errors"].append(ev["id"])
                log.warning("Não fechou #%s: %s", ev["id"], r.get("message"))
        except Exception as exc:  # noqa: BLE001 — uma falha não pode impedir o resto
            resultado["errors"].append(ev["id"])
            log.warning("Erro ao fechar #%s: %s", ev["id"], exc)

    log.info("fechados: %d · com erro: %d", resultado["closed"], len(resultado["errors"]))
    return resultado


def main() -> int:
    """Ponto de entrada de linha de comando. Devolve 1 se algum evento falhou."""
    parser = argparse.ArgumentParser(description="Fecha eventos da Kaguya de dias passados.")
    parser.add_argument("--dry-run", action="store_true", help="só lista, não grava")
    args = parser.parse_args()
    # Código 1 faz o runner do scheduler registrar erro e alertar; eventos que falharam ficam abertos e entram de novo amanhã.
    return 1 if run(dry_run=args.dry_run)["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
