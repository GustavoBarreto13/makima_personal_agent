"""Revisão semanal da Violet escrita pelo Hermes (spec 082, Fase 5) — sem duplicar a lógica existente.

Tudo que não é "pensar" continua em `agents/kurisu/weekly_review.py`: `_contexto` (diário, conselhos, sinais,
Kaguya, valores), `_metricas`, `gravar_revisao` (único ponto que escreve em `journal_weekly_reviews`),
`marcar_enviada` e `resumo_chat`. O tom vem de `violet_ai.TOM_VIOLET`, devolvido pela tool para não ficar
copiado na skill.

Chave de motor `MOTOR_VIOLET_WEEKLY_REVIEW` (`agents/motor.py`):
    python -> o Hermes não faz nada (o script do scheduler segue sozinho);
    shadow -> só o aviso "(beta)"; NADA é gravado em `journal_weekly_reviews`;
    hermes -> grava a revisão, manda o aviso oficial e marca como enviada.

Usage:
    from agents.kurisu.revisao_hermes import preparar_revisao_semanal, salvar_revisao_semanal
"""

from __future__ import annotations

from datetime import date, timedelta

from agents.motor import motor

# Limites de validação do que o Hermes devolve (o modelo pode errar o formato; tudo é checado antes de gravar).
_TONS = ("tapa_na_cara", "guia")
_MIN_ACOES, _MAX_ACOES = 3, 5
_MAX_ESSAY = 12000
_MAX_VERDICT = 400
_MAX_LINHA = 300


def _semana(week: str | None) -> tuple[date, date]:
    """Resolver a semana pedida (qualquer data dela) ou a que a revisão de domingo deve cobrir."""
    # Imports tardios: weekly_review é pesado e importa a Violet; no topo criaria ciclo e atrasaria o carregamento do host MCP.
    from agents.journal.tools import _today_sp
    from agents.kurisu import weekly_review as W

    return W.week_bounds(date.fromisoformat(week)) if week else W.last_closed_week(_today_sp())


def preparar_revisao_semanal(week: str | None = None) -> dict:
    """Montar o contexto da semana para o Hermes escrever a revisão (só leitura).

    Args:
        week: Qualquer data (AAAA-MM-DD) da semana. Sem valor: a semana que a revisão de domingo cobre.

    Returns:
        ``{"status": "success", "week_start", "week_end", "tom", "contexto", "formato"}`` ou
        ``{"status": "error", "message"}``. ``tom`` é o tom oficial da Violet; ``contexto`` traz diário,
        conselhos, sinais, Kaguya e valores.
    """
    try:
        from agents.kurisu import violet_ai as AI
        from agents.kurisu import weekly_review as W

        # `a`..`b` = segunda a domingo da semana; `_contexto` junta diário, conselhos, sinais, Kaguya e valores.
        a, b = _semana(week)
        contexto, _meta = W._contexto(a, b)
    except Exception as exc:  # noqa: BLE001 — a tool nunca levanta: devolve o erro ao agente
        return {"status": "error", "message": f"Não consegui montar o contexto da semana: {exc}"}
    return {
        "status": "success", "week_start": a.isoformat(), "week_end": b.isoformat(), "tom": AI.TOM_VIOLET,
        "contexto": contexto,
        "formato": ("essay_md em Markdown (900 a 1.400 palavras) com os títulos ##: Veredito, Onde você foi bem, "
                    "Onde você piorou, Comparado com a semana passada, Padrões, Para esta semana. "
                    "tone = tapa_na_cara (chave antiga = 'semana pesada': acolha, sem culpa nem ironia) ou guia (semana boa)."),
    }


def _limpar_linhas(valor: object) -> list[str]:
    """Aceitar só lista de textos curtos (o modelo às vezes devolve outra coisa)."""
    if not isinstance(valor, list):
        return []
    return [str(x).strip()[:_MAX_LINHA] for x in valor if str(x).strip()]


def _texto_aviso(verdict: str, foi_bem: list[str], piorou: list[str], acoes: list[dict]) -> str:
    """Versão condensada em Markdown para a Central (a revisão completa fica na tela da Violet)."""
    linhas = [f"**{verdict}**", ""]
    if foi_bem:
        linhas.append("✅ " + foi_bem[0])
    if piorou:
        linhas.append("⚠️ " + piorou[0])
    linhas += ["", "**Para esta semana:**"] + [f"- {a['texto']}" for a in acoes]
    return "\n".join(linhas)


def salvar_revisao_semanal(week_start: str, verdict: str, tone: str, essay_md: str, foi_bem: list[str],
                           piorou: list[str], padroes: list[str], actions: list[dict]) -> dict:
    """Validar a revisão escrita pelo Hermes, gravar (se o motor for hermes) e mandar o aviso.

    Args:
        week_start: Segunda-feira da semana (devolvida por `preparar_revisao_semanal`).
        verdict: Veredito em uma ou duas frases.
        tone: ``tapa_na_cara`` ou ``guia``.
        essay_md: Revisão completa em Markdown.
        foi_bem: Frases curtas do que foi bem.
        piorou: Frases curtas do que piorou.
        padroes: Frases curtas dos padrões.
        actions: 3 a 5 compromissos ``[{"texto", "motivo"}]``.

    Returns:
        ``{"status": "success", "modo", "gravado": bool}``, ``{"status": "ignored"}`` com motor python, ou
        ``{"status": "error", "message", "hint"}``.
    """
    # Chave de motor decide o papel do Hermes: python (nada), shadow (só aviso beta) ou hermes (grava e envia).
    modo = motor("violet_weekly_review")
    if modo == "python":
        return {"status": "ignored", "message": "MOTOR_VIOLET_WEEKLY_REVIEW=python: o script do scheduler segue sozinho."}
    try:
        a = date.fromisoformat(week_start)
    except (TypeError, ValueError):
        return {"status": "error", "message": f"week_start inválido: {week_start!r}.", "hint": "Use o week_start da tool de preparo."}
    # Higieniza a entrada do modelo: corta tamanhos, descarta ações sem texto e ignora o que não for lista de dicionários.
    verdict, essay_md = (verdict or "").strip()[:_MAX_VERDICT], (essay_md or "").strip()
    acoes = [
        {"texto": str(x.get("texto", "")).strip()[:_MAX_LINHA], "motivo": str(x.get("motivo", "")).strip()[:_MAX_LINHA]}
        for x in (actions if isinstance(actions, list) else []) if isinstance(x, dict) and str(x.get("texto", "")).strip()
    ]
    # Recusa revisão incompleta (tom inválido, sem veredito, texto curto demais ou fora de 3–5 ações): melhor devolver erro do que gravar lixo.
    if tone not in _TONS or not verdict or len(essay_md) < 200 or not (_MIN_ACOES <= len(acoes) <= _MAX_ACOES):
        return {"status": "error", "message": "Revisão inválida.",
                "hint": f"tone em {_TONS}, verdict, essay_md com texto e {_MIN_ACOES} a {_MAX_ACOES} actions."}
    foi_bem, piorou, padroes = _limpar_linhas(foi_bem), _limpar_linhas(piorou), _limpar_linhas(padroes)

    from agents.avisos.toolset import enviar_aviso  # import tardio: evita ciclo no registro das tools
    from agents.kurisu import weekly_review as W

    # Em `shadow` nada é gravado: só o aviso sai. Em `hermes` grava antes de avisar, para o link do aviso já abrir a revisão.
    gravado = False
    if modo == "hermes":
        _texto, meta = W._contexto(a, a + timedelta(days=6))  # mesmas métricas do fluxo antigo
        digest = {"foi_bem": foi_bem, "piorou": piorou, "padroes": padroes, "fontes_citadas": []}
        W.gravar_revisao(a, {"verdict": verdict, "tone": tone, "actions": acoes}, essay_md[:_MAX_ESSAY], digest, [],
                         W._metricas(meta), "hermes", 0, 0)
        gravado = True

    # chave_dedup por semana: reenviar a mesma revisão não duplica o aviso na Central.
    r = enviar_aviso(
        tipo="violet_weekly_review", titulo="Violet · Revisão da semana", texto=_texto_aviso(verdict, foi_bem, piorou, acoes),
        resumo=verdict[:240], chave_dedup=f"violet_weekly_review:{a.isoformat()}", origem="revisao-violet", job="violet_weekly_review",
    )
    if r.get("status") != "ok":
        return {"status": "error", "message": f"Aviso não enviado: {r.get('message')}", "gravado": gravado}
    if gravado:
        W.marcar_enviada(a.isoformat())  # mesma marca do script antigo: evita reenviar
    return {"status": "success", "modo": modo, "gravado": gravado}
