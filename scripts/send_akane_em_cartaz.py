"""Aviso diário "entrou em cartaz" (Akane, spec 086).

Olha os próximos 7 dias nos cinemas favoritos, cruza com a watchlist e avisa (Central de Avisos
+ canais configurados) os filmes que ainda não foram avisados. Silencioso quando não há novidade.

Falha estrutural (banco/envio) devolve código 1 — o wrapper do scheduler (`run_akane_em_cartaz`)
converte isso em erro e o runner alerta.

Usage:
    python -m scripts.send_akane_em_cartaz
"""

import html
import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from agents.akane.showtimes import alerts
from agents.akane.showtimes.service import filmes_da_watchlist_em_cartaz
from scheduler.notify_channels import send_notification

log = logging.getLogger("akane-em-cartaz")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

_TZ = ZoneInfo("America/Sao_Paulo")


def _mensagem(novos: list[dict]) -> str:
    """Montar o texto do aviso (HTML simples) com os filmes novos e as primeiras sessões."""
    linhas = ["🎬 <b>Akane:</b> filme da sua watchlist em cartaz!", ""]
    for f in novos:
        linhas.append(f"<b>{html.escape(f['titulo'])}</b> — {f['total_sessoes']} sessão(ões) nos próximos dias")
        for s in f["sessoes"][:3]:
            linhas.append(f"  • {s['data'][8:]}/{s['data'][5:7]} {s['horario']} — {html.escape(s['cinema'])} ({html.escape(s['idioma_formato'])})")
    linhas.append("")
    linhas.append("Pergunte \"sessões de <filme>\" para ver tudo.")
    return "\n".join(linhas)


def main() -> int:
    """Executa o job. Returns 0 em sucesso (com ou sem aviso), 1 em falha estrutural."""
    hoje = datetime.now(_TZ).date()
    try:
        # cache desligado: o job roda uma vez por dia e precisa de dados frescos
        resultado = filmes_da_watchlist_em_cartaz(dias=7, usar_cache=False)
        if not resultado.get("ok"):
            log.error("Não deu para olhar a programação: %s", resultado.get("erro"))
            return 1
        em_cartaz = resultado["filmes"]
        novos = alerts.filmes_novos(em_cartaz, hoje)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (banco)
        log.error("Falha ao verificar filmes em cartaz: %s", exc)
        return 1

    if resultado.get("avisos"):
        log.warning("Avisos da busca: %s", "; ".join(resultado["avisos"]))

    if not novos:
        alerts.registrar(em_cartaz, [], hoje)
        print(f"[akane-em-cartaz] {hoje}: {len(em_cartaz)} em cartaz, nenhum novo — nada a enviar")
        return 0

    enviou = send_notification(
        _mensagem(novos), title="Akane · Em cartaz", link="makima://akane", agent="akane",
        kind="akane_em_cartaz", dedup_key=f"akane_em_cartaz:{hoje}:" + ",".join(sorted(f["movie_id"] for f in novos)),
        skip_if_sent=True,
    )
    if not enviou:
        log.error("Nenhum canal recebeu o aviso")
        return 1
    alerts.registrar(em_cartaz, novos, hoje)
    print(f"[akane-em-cartaz] {hoje}: {len(novos)} filme(s) novo(s) avisado(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
