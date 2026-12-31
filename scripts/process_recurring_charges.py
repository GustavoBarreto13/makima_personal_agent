"""Job diário de cobranças recorrentes (spec 048, US1+US2).

Um único loop sobre `subscriptions` ativas (assinaturas e contas fixas — spec 044):

- **D-3**: avisa que a cobrança vem em 3 dias.
- **No vencimento (ou atrasada — recuperação de job perdido)**:
  - `auto_lancar=True` → lança a despesa e rola o próximo ciclo, com `pay_subscription`: a pergunta "já foi pago?" e o
    lançamento são uma transação só.
  - `auto_lancar=False` → vira a pergunta "Pagou a luz?" num aviso próprio, com "Paguei" e "Ainda não" (spec 092, FR-040).
    São no máximo 3 por dia; o resto fica no resumo. Parcela de empréstimo segue a mesma regra.
  - No máximo 2 avisos por vencimento: no dia e dois dias depois. "Ainda não" encerra os dois.
- Vencimento anterior ao "Recomeçar de hoje" não é cobrado nem lançado (FR-022).

Rodar de novo nunca repete (FR-002): cada linha e cada pergunta tem uma chave em `nami_notice_log`, reservada logo antes de
sair. Só volta a ser tentado o que o canal disse que não entregou. O que foi lançado e ainda não foi contado à pessoa é achado
no próprio banco, então uma queda entre lançar e avisar não esconde nada.

Dois agendadores ao mesmo tempo: uma trava do banco deixa um processar por vez, e quem espera relê tudo depois.

Mensagens do dia são agrupadas numa única notificação (FR-007).

Falha estrutural (DB/envio) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_recurring_charges`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.process_recurring_charges
"""

import logging
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date

from agents.db import get_conn, run_select
from agents.nami.schema import ensure_schema
from agents.nami.tools import _today_date, pay_subscription, vencimento_a_lancar
from agents.nami.tools_ritual import (
    antes_do_recomeco,
    chave_do_aviso,
    concluir,
    itens_a_pagar,
    ja_avisados,
    perguntar_vencimento,
    reservar,
    vagas_de_pergunta,
    valores_do_mes,
    vez_do_aviso,
)
from agents.nami.sigilo import nome_publico
from scheduler.notify_channels import send_notification

log = logging.getLogger("recurring-charges")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

# Antecedência (em dias) para o aviso preventivo de cobrança (D-3)
_WARNING_DAYS = 3
# Origem gravada no lançamento automático: é por ela que o resumo acha, no banco, o que ainda não foi contado à pessoa.
SOURCE = "automatico"
# Os blocos do resumo, na ordem em que aparecem.
_BLOCOS = {
    "lancado": "✅ <b>Já lançadas no seu mapa</b>",
    "d3": "🔔 <b>Vencem em 3 dias</b>",
    "vence": "🗓️ <b>Contas para confirmar quando pagar</b>",
    "erro": "ℹ️ <b>Não consegui lançar sozinha</b>",
}


@contextmanager
def _um_por_vez() -> Iterator[None]:
    """Deixar só um processo por vez rodar o job; quem espera relê tudo depois e não encontra nada a repetir."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nami:recurring_charges'))")
        yield


def _desde() -> date | None:
    """Ler o dia do "Recomeçar de hoje": o que venceu antes dele não é cobrado nem lançado (FR-022)."""
    linhas = run_select("SELECT tracking_since FROM nami_settings WHERE id = 1")
    return linhas[0]["tracking_since"] if linhas else None


def _lancados_sem_aviso(hoje: date) -> list[dict]:
    """Achar no banco os lançamentos automáticos recentes que o resumo ainda não contou.

    Vem do banco, e não da memória, porque o processo pode cair entre lançar e avisar.
    """
    return run_select(
        "SELECT t.id, COALESCE(s.name, t.name) AS name, COALESCE(s.categoria, t.categoria) AS categoria, t.valor FROM transactions t LEFT JOIN subscriptions s ON s.id = t.subscription_id "
        "WHERE t.source = %(s)s AND t.deleted = FALSE AND (t.created_at AT TIME ZONE 'America/Sao_Paulo')::date >= %(h)s::date - 2 "
        "AND NOT EXISTS (SELECT 1 FROM nami_notice_log l WHERE l.key = 'lancado:' || t.id AND l.status <> 'failed') "
        "ORDER BY t.created_at, t.id", {"s": SOURCE, "h": hoje})


def process() -> dict:
    """Lançar as automáticas e montar o que há para avisar, sem avisar nada ainda.

    Returns:
        ``perguntas`` (viram aviso com botões), ``linhas`` do resumo (``{"key", "bloco", "texto"}``), ``html`` do resumo e
        contadores.

    Raises:
        Exception: Erro estrutural (banco); quem chama decide o tratamento.
    """
    today = _today_date()
    ensure_schema()      # a coluna `subscription_due` pode ainda não existir no primeiro uso
    desde = _desde()

    rows = run_select(
        """
        SELECT id, name, categoria, valor, ciclo, next_billing::text AS next_billing,
               COALESCE(kind, 'assinatura') AS kind, COALESCE(auto_lancar, TRUE) AS auto_lancar, next_billing_day, dia_util,
               (SELECT ARRAY_AGG(DISTINCT DATE_TRUNC('month', t.subscription_due)::date) FROM transactions t
                 WHERE t.subscription_id = subscriptions.id AND t.deleted = FALSE AND t.subscription_due IS NOT NULL) AS quitados
          FROM subscriptions
         WHERE status = 'ativa' AND (deleted = FALSE OR deleted IS NULL)
         ORDER BY name, id
        """,
    )

    launched = 0
    linhas: list[dict] = []
    vencendo: list[dict] = []
    # O valor esperado de cada mês, lido uma vez por mês.
    por_mes: dict[tuple[int, int], dict[str, float]] = {}

    def valor_esperado(sub: dict, dia: date) -> float:
        mes = (dia.year, dia.month)
        if mes not in por_mes:
            por_mes[mes] = valores_do_mes(dia)
        return float(por_mes[mes].get(sub["id"], sub["valor"]))

    for sub in rows:
        next_billing = date.fromisoformat(sub["next_billing"]) if sub["next_billing"] else None
        if next_billing is None:
            continue
        days_until = (next_billing - today).days

        if days_until <= 0:
            # Só o vencimento atual: meses esquecidos não são lançados nem lembrados.
            next_billing = vencimento_a_lancar(sub, today)
            if next_billing is None or antes_do_recomeco(next_billing, desde):
                continue
            valor = valor_esperado(sub, next_billing)
            if sub["auto_lancar"]:
                # No vencimento ou atrasada (job perdido): lança com a DATA DEVIDA, não hoje. `vencimento` faz a conferência
                # "já foi pago?" com a conta travada: a pessoa pode ter pago no app neste mesmo instante.
                result = pay_subscription(sub["id"], valor, next_billing.isoformat(), vencimento=next_billing, source=SOURCE,
                                          so_com_vencimento=True)
                if result.get("status") != "ok":
                    linhas.append({"key": f"erro:{sub['id']}:{today.isoformat()}", "bloco": "erro",
                                   "texto": f"{nome_publico(sub['name'], sub.get('categoria'))}: {result.get('message')}"})
                elif not result.get("already"):
                    launched += 1
                continue
            vencendo.append({"tipo": "conta", "id": sub["id"], "name": sub["name"], "publico": nome_publico(sub["name"], sub.get("categoria"), "Uma entrada" if sub["kind"] == "renda" else "Uma conta"), "due": next_billing, "valor": valor,
                             "renda": sub["kind"] == "renda"})
        elif days_until == _WARNING_DAYS:
            linhas.append({"key": f"d3:{sub['id']}:{next_billing.isoformat()}", "bloco": "d3",
                           "texto": f"• <b>{nome_publico(sub['name'], sub.get('categoria'))}</b> — R${valor_esperado(sub, next_billing):.2f} em {next_billing:%d/%m}"})

    # Parcela de empréstimo segue a mesma regra da conta fixa.
    vencendo += [{"tipo": tipo, "id": id_, "name": item["name"], "publico": nome_publico(item["name"], "Emprestimo"), "due": date.fromisoformat(vence), "valor": float(item["valor"]), "renda": False}
                 for (tipo, id_, vence), item in itens_a_pagar().items()
                 if tipo == "emprestimo" and not antes_do_recomeco(date.fromisoformat(vence), desde)]

    perguntas = _separar(vencendo, linhas, today)
    linhas += [{"key": f"lancado:{t['id']}", "bloco": "lancado", "texto": f"• <b>{nome_publico(t['name'], t.get('categoria'))}</b> — R${float(t['valor']):.2f}"}
               for t in _lancados_sem_aviso(today)]
    ja = ja_avisados([linha["key"] for linha in linhas])
    linhas = [linha for linha in linhas if linha["key"] not in ja]
    conta = {b: sum(1 for linha in linhas if linha["bloco"] == b) for b in _BLOCOS}
    return {"html": _html(linhas), "linhas": linhas, "perguntas": perguntas, "launched": launched,
            "warned_d3": conta["d3"], "pending_confirmation": conta["vence"], "errors": conta["erro"]}


def _separar(vencendo: list[dict], linhas: list[dict], today: date) -> list[dict]:
    """Escolher o que vira pergunta com botões e pôr o resto em `linhas`.

    Cada vencimento tem no máximo 2 avisos (no dia e dois dias depois), contando os dois jeitos de avisar, e nenhum depois de
    "Ainda não". O limite de perguntas do dia é lido do banco: rodar de novo não abre vagas novas.
    """
    itens = [{**v, "key": chave_do_aviso(v["tipo"], v["id"], v["due"], vez), "fim": chave_do_aviso(v["tipo"], v["id"], v["due"], "resposta")}
             for v in vencendo if (vez := vez_do_aviso(v["due"], today))]
    ja = ja_avisados([k for v in itens for k in (v["key"], v["fim"])])
    itens = [v for v in itens if v["key"] not in ja and v["fim"] not in ja]
    vagas, perguntas = vagas_de_pergunta(today), []
    for v in itens:
        if not v["renda"] and len(perguntas) < vagas:
            perguntas.append(v)
            continue
        # Entrada que ainda não caiu, ou conta além das perguntas do dia: uma linha no resumo.
        passo = "quando cair, toque em Recebi no app" if v["renda"] else "quando pagar, toque em Paguei no app ou me diga o valor"
        linhas.append({"key": v["key"], "bloco": "vence", "texto": f"• <b>{v['publico']}</b> — previsto R${v['valor']:.2f} ({passo})"})
    return perguntas


def _html(linhas: list[dict]) -> str:
    """Montar o resumo agrupado (FR-007), leve e factual (FR-038); vazio quando não há nada a dizer."""
    blocos = [titulo + "\n" + "\n".join(linha["texto"] for linha in linhas if linha["bloco"] == b)
              for b, titulo in _BLOCOS.items() if any(linha["bloco"] == b for linha in linhas)]
    return "🧭 <b>Nami:</b> resumo das suas contas recorrentes\n\n" + "\n\n".join(blocos) if blocos else ""


def _avisar(keys: list[str], form: str, today: date, enviar: Callable[[list[str]], bool]) -> bool:
    """Reservar, enviar e anotar o resultado de um aviso; uma falha aqui nunca impede os outros.

    Se `enviar` levanta exceção, não se sabe se o aviso saiu: a reserva fica como está e ele não se repete.

    Returns:
        False quando o aviso não saiu ou ficou em dúvida.
    """
    minhas = reservar(keys, form, today)
    if not minhas:
        return True
    try:
        entregue = enviar(minhas)
    except Exception as exc:  # noqa: BLE001 — um aviso com problema não cala os seguintes
        log.error("Aviso interrompido no envio (%s)", type(exc).__name__)
        return False
    concluir(minhas, "sent" if entregue else "failed")
    return entregue


def _perguntar(perguntas: list[dict], today: date) -> int:
    """Mandar as perguntas do dia, cada uma com a própria reserva, e devolver quantas falharam."""
    return sum(not _avisar([p["key"]], "push", today,
                           lambda _, p=p: perguntar_vencimento(p["tipo"], p["id"], p["name"], p["due"], p["valor"], today))
               for p in perguntas)


def _resumir(linhas: list[dict], today: date) -> int:
    """Mandar o resumo só com as linhas reservadas agora; devolve 1 se falhou."""
    if not linhas:
        return 0
    return int(not _avisar([linha["key"] for linha in linhas], "resumo", today, lambda minhas: send_notification(
        _html([linha for linha in linhas if linha["key"] in minhas]),
        title="Nami · Contas recorrentes", link="makima://nami", agent="nami", kind="nami_recurring")))


def main() -> int:
    """Executar o job. Returns 0 em sucesso (com ou sem envio), 1 se algo falhou."""
    try:
        with _um_por_vez():
            today = _today_date()
            summary = process()
            falhas = _perguntar(summary["perguntas"], today) + _resumir(summary["linhas"], today)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao processar cobranças recorrentes: %s", type(exc).__name__)
        return 1
    if falhas:
        log.error("%d aviso(s) de contas não saíram", falhas)
    print(
        f"[recurring-charges] lançadas={summary['launched']}, perguntas={len(summary['perguntas'])}, avisos_d3={summary['warned_d3']}, "
        f"pendentes_confirmacao={summary['pending_confirmation']}, erros={summary['errors']}"
    )
    # Código 1 também quando algum lançamento deu erro, mesmo com o resumo enviado
    return 1 if summary["errors"] or falhas else 0


if __name__ == "__main__":
    sys.exit(main())
