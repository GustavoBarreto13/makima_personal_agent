"""Digest matinal da Kaguya escrito pelo Hermes (spec 082, Fase 5) — sem duplicar a lógica existente.

O Hermes só PENSA (escolhe e justifica as sugestões do dia); todo o resto é o código de sempre de
`agents/kaguya/digest.py`: `build_digest_context` (junta tarefas, agenda, capacidade, diário), `persist_digest`
(grava em `kaguya_digests` para o fluxo "só a 1 e 3" continuar igual) e `discard_digest`.

O digest é só do Hermes (spec 088): o script antigo em Python/Gemini e o job do scheduler foram removidos e a chave
`kaguya_digest` é fixa em `hermes` (`agents/motor.py::JOBS_SO_HERMES`). O cron `digest-dia` (07:15) chama estas duas tools.

Usage:
    from agents.kaguya.digest_hermes import preparar_digest_dia, salvar_digest_dia
"""

from __future__ import annotations

import json
import logging
import datetime
from datetime import date, timedelta

from agents.db import run_select
from agents.kaguya import agenda_engine as E
from agents.kaguya import digest as D
from agents.motor import motor

logger = logging.getLogger(__name__)

# Tetos: o modelo às vezes exagera; o digest é para ler em um minuto.
_MAX_ITENS = 8
_MAX_LABEL = 160
_MAX_MOTIVO = 240


def _candidatos(c: dict) -> list[dict]:
    """Juntar, sem repetir, as tarefas que podem entrar no plano do dia (vencidas, de hoje, próximas ações e rápidas).

    Args:
        c: Contexto de ``build_digest_context``.

    Returns:
        Lista de tarefas, uma por id, com os campos que o motor de agenda lê.
    """
    vistos: dict[int, dict] = {}
    for grupo in ("overdue", "today_tasks", "next_actions", "quick"):
        for t in c.get(grupo) or []:
            vistos.setdefault(t["id"], t)
    # Evento é compromisso com hora (já está na agenda), não tarefa para escolher.
    return [{**t, "espaco": t.get("context") or "personal"} for t in vistos.values() if t.get("type") != "event"]


def _intervalos_da_agenda(eventos: list[dict]) -> list[tuple[int, int]]:
    """Converter os compromissos do dia (início e fim ISO) em intervalos de minutos; dia inteiro fica de fora."""
    out: list[tuple[int, int]] = []
    for e in eventos:
        ini, fim = D._parse_minutes(e.get("start")), D._parse_minutes(e.get("end"))
        if ini is not None and fim is not None and fim > ini:
            out.append((ini, fim))
    return out


def _montar_plano(c: dict, hoje: date, schedule: dict | None) -> dict:
    """Rodar o motor de agenda e devolver o plano normal e o de baixa energia (o Hermes escolhe pelo diário).

    Os dois ficam prontos para o Hermes não precisar de outra chamada: ele só decide qual usar conforme
    o diário de ontem. Sem a agenda do usuário (migração pendente), cai num dia útil comum ou fim de semana.

    Args:
        c: Contexto de ``build_digest_context``.
        hoje: Data de hoje (São Paulo).
        schedule: Agenda do dia (``tools_schedule.get_day_schedule``) ou ``None`` se não deu para ler.

    Returns:
        ``{"janelas": {...}, "normal": plano, "baixa_energia": plano}``.
    """
    if schedule is None:
        # Reserva: expediente comum só de segunda a sexta (mesma regra antiga do digest).
        schedule = {
            "work": None if c.get("is_weekend") else (600, 1140), "lunch": (720, 840) if not c.get("is_weekend") else None,
            "lunch_is_free": False, "awake": (420, 1380),
        }
    janelas = E.janelas_do_dia(schedule, _intervalos_da_agenda(c.get("events") or []))
    candidatos = _candidatos(c)
    return {
        "janelas": E.formatar_janelas(janelas),
        "normal": E.planejar_dia(candidatos, janelas, hoje, baixa_energia=False),
        "baixa_energia": E.planejar_dia(candidatos, janelas, hoje, baixa_energia=True),
    }


def _ontem(c: dict, hoje: date) -> dict | None:
    """Pegar do diário o dia de ontem (texto e emoções), o sinal mais importante de como o usuário está."""
    ontem = (hoje - timedelta(days=1)).isoformat()
    for n in c.get("journal_notes") or []:
        if n.get("date") == ontem:
            return {"data": ontem, "texto": n.get("text"), "emocoes": n.get("emotions") or []}
    return None


def _conselho_ontem(hoje: date) -> list[str]:
    """Listar os passos que o Conselho do dia de ontem propôs (só o texto curto; melhor esforço)."""
    try:
        linhas = run_select(
            "SELECT c.actions_json FROM journal_counsel c JOIN journal_pages p ON p.id = c.page_id WHERE p.date = %(d)s",
            {"d": hoje - timedelta(days=1)},
        )
    except Exception as exc:  # noqa: BLE001 — a tabela pode não existir ainda; nunca derruba o digest
        logger.warning("digest: não consegui ler o conselho de ontem: %s", exc)
        return []
    if not linhas:
        return []
    acoes = linhas[0]["actions_json"] or []
    return [str(a.get("texto"))[:120] for a in acoes if isinstance(a, dict) and a.get("texto")][:2]


def _direcao() -> dict:
    """Ler a "direção leve" do usuário: no máximo 1 meta ativa, os experimentos em andamento e os valores (spec 088, T032).

    Metas são só direção, nunca cobrança (hoje: 0 metas, 1 experimento). Cada leitura é isolada: se uma falhar, a
    seção some e o digest segue. Este texto vai para o Hermes, então nada de saúde entra: nem a área dos valores,
    nem meta ou experimento de saúde (ou que ainda não sabemos se é; spec 113).

    Returns:
        ``{"meta": {...}|None, "experimentos": [...], "valores": str}`` (vazios quando não há nada).
    """
    out: dict = {"meta": None, "experimentos": [], "valores": ""}
    try:
        from agents.kaguya import hermes_goals  # noqa: PLC0415
        metas = hermes_goals.goals_for_auto()
        if metas:
            m = metas[0]
            out["meta"] = {"titulo": m.get("title"), "progresso_pct": m.get("progress_pct")}
    except Exception as exc:  # noqa: BLE001 — acessório
        logger.warning("digest: sem metas (%s)", exc)
    try:
        from agents.kaguya import hermes_goals  # noqa: PLC0415
        out["experimentos"] = [{"id": e.get("id"), "titulo": e.get("title") or e.get("action")}
                               for e in hermes_goals.experiments_for_auto()][:2]
    except Exception as exc:  # noqa: BLE001 — acessório
        logger.warning("digest: sem experimentos (%s)", exc)
    try:
        from agents.journal import values  # noqa: PLC0415
        out["valores"] = (values.values_context_for_counsel() or "")[:300]
    except Exception as exc:  # noqa: BLE001 — acessório
        logger.warning("digest: sem valores (%s)", exc)
    return out


def preparar_digest_dia() -> dict:
    """Montar o contexto do dia para o Hermes escrever o digest (só leitura).

    Reaproveita `build_digest_context` (a mesma fonte do digest antigo) e enxuga as tarefas com
    `_slim_tasks`, os mesmos campos que o Gemini via antes.

    Returns:
        ``{"status": "success", "hoje", "dia_da_semana", "fim_de_semana", "vencidas", "hoje_tarefas",
        "proximas_acoes", "rapidas", "aguardando_nao_cobrar", "capacidade", "agenda", "diario_recente",
        "aniversarios", "plano", "ontem", "conselho_ontem", "historico", "direcao", "dia_sem_tarefas"}`` ou
        ``{"status": "error", "message": ...}``. O ``plano`` (spec 088) já vem calculado pelo código, com
        as janelas de trabalho e de tempo livre, o plano normal e o de baixa energia; o Hermes só escolhe
        o plano pelo diário de ontem e escreve o aviso.
    """
    try:
        c = D.build_digest_context()
    except Exception as exc:  # noqa: BLE001 — a tool nunca levanta: devolve o erro ao agente
        return {"status": "error", "message": f"Não consegui montar o contexto do dia: {exc}"}
    hoje = date.fromisoformat(str(c["today"])[:10])
    try:
        from agents.kaguya.tools_schedule import get_day_schedule  # noqa: PLC0415
        schedule = get_day_schedule(hoje)
    except Exception as exc:  # noqa: BLE001 — sem a agenda do usuário, cai no horário comum
        logger.warning("digest: não consegui ler a agenda do usuário (%s); usando o horário comum.", exc)
        schedule = None
    plano = _montar_plano(c, hoje, schedule)
    ids_do_plano = [i for p in (plano["normal"], plano["baixa_energia"]) for i in
                    [x["id"] for x in p["prioridades"] + p["reagendar_proposta"]]]
    try:
        from agents.kaguya import digest_memory  # noqa: PLC0415
        historico = {str(k): v for k, v in digest_memory.resumo_por_tarefa(ids_do_plano).items()}
    except Exception as exc:  # noqa: BLE001 — sem memória, o digest segue (só não sabe o histórico)
        logger.warning("digest: não consegui ler a memória das sugestões: %s", exc)
        historico = {}
    dados = {
        "status": "success",
        "hoje": c["today"],
        "dia_da_semana": c["weekday"],
        "fim_de_semana": c["is_weekend"],
        "vencidas": D._slim_tasks(c["overdue"]),
        "hoje_tarefas": D._slim_tasks(c["today_tasks"]),
        "proximas_acoes": D._slim_tasks(c["next_actions"]),
        "rapidas": D._slim_tasks(c["quick"]),
        # Só contexto: está esperando terceiros, NÃO é pendência do usuário.
        "aguardando_nao_cobrar": D._slim_tasks(c["waiting"][:10]),
        "capacidade": c["capacity"],
        "agenda": [{"summary": e.get("summary"), "start": e.get("start"), "end": e.get("end")} for e in c["events"]],
        "diario_recente": c["journal_notes"],
        "aniversarios": c.get("birthdays", []),
        # spec 088: o que o código já calculou (o Hermes só escolhe o tom e escreve).
        "plano": plano,
        "ontem": _ontem(c, hoje),
        "conselho_ontem": _conselho_ontem(hoje),
        "historico": historico,
        # spec 088 (F4): direção leve — no máximo 1 meta, experimentos e valores; o Hermes cita só se ajudar.
        "direcao": _direcao(),
        # Sem nenhuma tarefa de ação, o aviso ainda sai com a agenda e os aniversários (nunca fica em silêncio).
        "dia_sem_tarefas": not (plano["normal"]["prioridades"] or plano["normal"]["reagendar_proposta"]),
    }
    # `default=str` + volta ao Python: datas/horas viram texto e o resultado é sempre serializável.
    return json.loads(json.dumps(dados, ensure_ascii=False, default=str))


def _ids_existentes(ids: list[int]) -> set[int]:
    """Dizer quais ids de tarefa existem de verdade (não apagados).

    Args:
        ids: Ids que o modelo citou.

    Returns:
        Subconjunto que existe. Vazio se a lista for vazia.
    """
    if not ids:
        return set()
    linhas = run_select(
        "SELECT id FROM tasks WHERE id = ANY(%(ids)s) AND deleted_at IS NULL", {"ids": list(ids)}
    )
    return {int(r["id"]) for r in linhas}


# Nomes dos dias da semana (0 = segunda), para o título do aviso.
_DIAS_PT = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
# Rótulos do esforço de uma tarefa (spec 088): 1 rápida, 2 média, 3 alta energia.
_ESFORCO_PT = {1: "rápida", 2: "média", 3: "alta energia"}


def _hora(iso: str | None) -> str:
    """Extrair ``HH:MM`` de um instante ISO (ou ``""`` se não houver).

    Example:
        >>> _hora("2026-12-18T10:00:00-03:00")
        '10:00'
    """
    return iso[11:16] if iso and len(iso) >= 16 else ""


def _secoes_do_dia(ctx: dict, itens: list[dict]) -> dict:
    """Montar, só com dados do código, as seções fixas do aviso (agenda, prioridades, janelas, IA, aniversários).

    O Hermes escreve só a frase de abertura; o resto vem sempre no mesmo formato para o usuário achar cada
    coisa no mesmo lugar todo dia (menos esforço para ler, spec 088).

    Args:
        ctx: Resultado de ``preparar_digest_dia``.
        itens: Prioridades numeradas escolhidas (``n``, ``id``, ``label``, ``reason``).

    Returns:
        Dicionário com as chaves ``titulo``, ``agenda``, ``prioridades``, ``janelas``, ``ia``, ``reagendar`` e
        ``aniversarios`` (texto Markdown ou ``""`` quando a seção não se aplica).
    """
    plano = ctx.get("plano") or {}
    # Usa o plano de baixa energia só se for o que o Hermes seguiu (ele escolhe pelas prioridades que mandou).
    ids = {i["id"] for i in itens}
    escolhido = next((plano.get(m) for m in ("baixa_energia", "normal")
                      if plano.get(m) and ids and ids <= {x["id"] for x in plano[m].get("prioridades", [])}),
                     plano.get("normal") or {})
    por_id = {x["id"]: x for x in escolhido.get("prioridades", [])}
    janelas = plano.get("janelas") or {}

    try:
        d = datetime.date.fromisoformat(ctx["hoje"])
        titulo = f"{_DIAS_PT[d.weekday()]}, {d.strftime('%d/%m')}"
    except (KeyError, ValueError):
        titulo = ""

    agenda = "\n".join(
        f"- {_hora(e.get('start'))}\u2013{_hora(e.get('end'))} {e.get('summary', '')}".replace("\u2013 ", " ")
        for e in (ctx.get("agenda") or []) if e.get("summary")
    )

    linhas = []
    for it in itens:
        info = por_id.get(it["id"], {})
        marcas = [m for m in (_ESFORCO_PT.get(info.get("esforco")),
                              {"work": "no expediente", "livre": "fora do expediente"}.get(info.get("janela"))) if m]
        extra = f" _({' · '.join(marcas)})_" if marcas else ""
        motivo = f" \u2014 {it['reason']}" if it.get("reason") else ""
        linhas.append(f"{it['n']}. **{it['label']}**{extra}{motivo}")

    partes = []
    if janelas.get("work") and ctx.get("fim_de_semana") is False:
        partes.append("trabalho " + ", ".join(janelas["work"]))
    if janelas.get("livre"):
        partes.append("livre " + ", ".join(janelas["livre"]))

    ia = "\n".join(f"- {x.get('titulo') or x.get('title')}" for x in escolhido.get("ia_pode_adiantar", []))
    total = escolhido.get("reagendar_total") or 0
    reag = (f"Tem {total} tarefa(s) com data passada. Quer que eu proponha reorganizar para esta semana? "
            "(só mudo se você aprovar)") if total else ""
    anivs = "\n".join(
        f"- {a.get('nickname') or a.get('name')} \u2014 "
        + ("hoje" if a.get("in_days") == 0 else "amanhã" if a.get("in_days") == 1 else f"em {a.get('in_days')} dias")
        + (f" ({a['turning']} anos)" if a.get("turning") else "")
        for a in (ctx.get("aniversarios") or [])
    )
    return {"titulo": titulo, "agenda": agenda, "prioridades": "\n".join(linhas),
            "janelas": " \u00b7 ".join(partes), "ia": ia, "reagendar": reag, "aniversarios": anivs}


def _montar_texto(narrativa: str, itens: list[dict], responder: bool = True, secoes: dict | None = None) -> str:
    """Juntar a abertura do Hermes e as seções fixas no texto do aviso (o usuário responde pelos números).

    Sem ``secoes`` (falha ao ler o contexto) cai no formato simples: narrativa + lista numerada.

    Example:
        >>> _montar_texto("Dia leve.", [{"n": 1, "label": "Pagar luz", "reason": "vence hoje"}], secoes={})
        'Dia leve.\\n\\n- **1.** Pagar luz \u2014 vence hoje\\n\\nResponda com os números que quer no Meu Dia (ex.: "só a 1").'
    """
    if not secoes:
        linhas = [narrativa.strip(), ""]
        if not itens:
            return narrativa.strip()
        for it in itens:
            motivo = f" \u2014 {it['reason']}" if it.get("reason") else ""
            linhas.append(f"- **{it['n']}.** {it['label']}{motivo}")
        if responder:
            linhas += ["", 'Responda com os números que quer no Meu Dia (ex.: "só a 1").']
        return "\n".join(linhas)

    out = []
    if secoes.get("titulo"):
        out.append(f"**{secoes['titulo']}**")
    out.append(narrativa.strip())
    # Cada seção só aparece se tiver conteúdo: dia vazio não vira lista de "nada".
    for emoji, nome, chave in (("\U0001F5D3", "Agenda", "agenda"), ("\U0001F3AF", "Prioridades de hoje", "prioridades"),
                               ("\U0001F552", "Janelas livres", "janelas"), ("\U0001F916", "A IA pode adiantar", "ia"),
                               ("\U0001F501", "Reorganizar?", "reagendar"), ("\U0001F382", "Aniversários", "aniversarios")):
        if secoes.get(chave):
            out.append(f"{emoji} **{nome}**\n{secoes[chave]}")
    if itens and responder:
        out.append('Responda com os números que quer no Meu Dia (ex.: "só a 1").')
        # Energia 1–5 (spec 088, T031): opcional e com a palavra "energia" para não colidir com os números das tarefas.
        out.append('_Se quiser, diga "energia" de 1 a 5 e eu ajusto o dia._')
    return "\n\n".join(out)


def _texto_estruturado(texto: str, itens: list[dict], responder: bool) -> str:
    """Montar o aviso estruturado; se o contexto falhar, devolve o formato simples (nunca impede o envio)."""
    try:
        secoes = _secoes_do_dia(preparar_digest_dia(), itens)
    except Exception as exc:  # noqa: BLE001 — seções são acessório: o aviso sai de qualquer jeito
        logger.warning("digest: sem seções estruturadas: %s", exc)
        secoes = None
    return _montar_texto(texto, itens, responder=responder, secoes=secoes)


def salvar_digest_dia(itens: list[dict], texto: str) -> dict:
    """Validar o que o Hermes escreveu, gravar o digest pendente e mandar o aviso.

    Args:
        itens: Sugestões ``[{"id": <id da tarefa>, "label": str, "reason": str}]`` (no máximo 8).
        texto: Narrativa curta do dia (o plano em 2 a 4 frases).

    Returns:
        ``{"status": "success", "modo", "persistido": bool, "itens": N}`` ou ``{"status": "error", "message", "hint"}``
        se algo for inválido.
    """
    modo = motor("kaguya_digest")  # sempre "hermes" desde a spec 088
    texto = (texto or "").strip()
    if not texto or not isinstance(itens, list):
        return {"status": "error", "message": "Faltou o texto ou a lista de itens.", "hint": "Passe texto e itens=[{id,label,reason}]."}
    # Dia sem tarefa (spec 088): lista vazia + texto = aviso só com a agenda e os aniversários. Antes essa
    # combinação dava erro e o digest ficava calado justo nos dias em que o usuário mais precisa de leveza.
    if not itens:
        return _enviar_sem_itens(texto, modo)

    # Só tarefas que existem: o modelo não pode inventar um id que depois o "sim" tentaria aplicar.
    pedidos = [i for i in itens if isinstance(i, dict) and isinstance(i.get("id"), int) and i.get("label")]
    existem = _ids_existentes([i["id"] for i in pedidos])
    validos = [i for i in pedidos if i["id"] in existem][:_MAX_ITENS]
    numerados = [
        {"n": n, "type": "task", "id": i["id"], "label": str(i["label"])[:_MAX_LABEL],
         "reason": str(i.get("reason") or "")[:_MAX_MOTIVO]}
        for n, i in enumerate(validos, start=1)
    ]
    if not numerados:
        return {"status": "error", "message": "Nenhum item válido (ids inexistentes ou sem label).",
                "hint": "Use só ids vindos de preparar_digest_dia."}

    hoje = D._today_sp().isoformat()
    digest_id = None
    persistido = False
    # Memória (spec 088): guarda o que foi sugerido hoje e o motivo, também em sombra (para medir o beta).
    try:
        from agents.kaguya import digest_memory  # noqa: PLC0415
        digest_memory.registrar_sugestoes(hoje, numerados, modo=modo)
    except Exception as exc:  # noqa: BLE001 — a memória é acessório: falhar aqui não impede o aviso
        logger.warning("digest: não consegui gravar a memória das sugestões: %s", exc)
    if modo == "hermes":
        # Grava ANTES de enviar (igual ao script antigo): a resposta do usuário precisa achar o digest.
        digest_id = D.persist_digest(hoje, numerados)
        persistido = True

    from agents.avisos.toolset import enviar_aviso  # import tardio: evita ciclo no registro das tools

    r = enviar_aviso(
        tipo="kaguya_digest", titulo="Kaguya · Seu dia", texto=_texto_estruturado(texto, numerados, persistido),
        resumo=texto.split("\n")[0][:240], chave_dedup=f"kaguya_digest:{hoje}", origem="digest-dia", job="kaguya_digest",
    )
    if r.get("status") not in ("success", "ok", "duplicate") and persistido and digest_id is not None:
        # Não chegou a ninguém: tira de "pendente" para um "sim" solto não aplicar nada (como no script).
        D.discard_digest(digest_id)
        return {"status": "error", "message": f"Aviso não enviado: {r.get('message')}"}
    return {"status": "success", "modo": modo, "persistido": persistido, "itens": len(numerados), "aviso": r.get("status")}


def _enviar_sem_itens(texto: str, modo: str) -> dict:
    """Mandar o aviso de um dia sem tarefa (só agenda e aniversários), sem gravar digest pendente.

    Args:
        texto: Narrativa do dia escrita pelo Hermes.
        modo: ``shadow`` ou ``hermes`` (``python`` já foi tratado antes).

    Returns:
        ``{"status": "success", ..., "itens": 0}`` ou o erro do envio.
    """
    from agents.avisos.toolset import enviar_aviso  # import tardio: evita ciclo no registro das tools

    hoje = D._today_sp().isoformat()
    r = enviar_aviso(
        tipo="kaguya_digest", titulo="Kaguya · Seu dia", texto=_texto_estruturado(texto, [], False),
        resumo=texto.split("\n")[0][:240], chave_dedup=f"kaguya_digest:{hoje}", origem="digest-dia", job="kaguya_digest",
    )
    if r.get("status") not in ("success", "ok", "duplicate"):
        return {"status": "error", "message": f"Aviso não enviado: {r.get('message')}"}
    return {"status": "success", "modo": modo, "persistido": False, "itens": 0, "aviso": r.get("status")}
