"""Digest matinal da Kaguya escrito pelo Hermes (spec 082, Fase 5) — sem duplicar a lógica existente.

O Hermes só PENSA (escolhe e justifica as sugestões do dia); todo o resto é o código de sempre de
`agents/kaguya/digest.py`: `build_digest_context` (junta tarefas, agenda, capacidade, diário), `persist_digest`
(grava em `kaguya_digests` para o fluxo "só a 1 e 3" continuar igual) e `discard_digest`.

Chave de motor `MOTOR_KAGUYA_DIGEST` (ver `agents/motor.py`):
    python  -> o Hermes não faz nada aqui (o script `send_kaguya_digest.py` segue sozinho);
    shadow  -> o Hermes manda o aviso "(beta)" e NÃO grava o digest (senão haveria dois pendentes);
    hermes  -> o Hermes grava e envia o aviso oficial (o script antigo sai de cena).

Usage:
    from agents.kaguya.digest_hermes import preparar_digest_dia, salvar_digest_dia
"""

from __future__ import annotations

import json

from agents.db import run_select
from agents.kaguya import digest as D
from agents.motor import motor

# Tetos: o modelo às vezes exagera; o digest é para ler em um minuto.
_MAX_ITENS = 8
_MAX_LABEL = 160
_MAX_MOTIVO = 240


def preparar_digest_dia() -> dict:
    """Montar o contexto do dia para o Hermes escrever o digest (só leitura).

    Reaproveita `build_digest_context` (a mesma fonte do digest antigo) e enxuga as tarefas com
    `_slim_tasks`, os mesmos campos que o Gemini via antes.

    Returns:
        ``{"status": "success", "hoje", "dia_da_semana", "fim_de_semana", "vencidas", "hoje_tarefas",
        "proximas_acoes", "rapidas", "aguardando_nao_cobrar", "capacidade", "agenda", "diario_recente",
        "aniversarios"}`` ou ``{"status": "error", "message": ...}``.
    """
    try:
        c = D.build_digest_context()
    except Exception as exc:  # noqa: BLE001 — a tool nunca levanta: devolve o erro ao agente
        return {"status": "error", "message": f"Não consegui montar o contexto do dia: {exc}"}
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


def _montar_texto(narrativa: str, itens: list[dict], responder: bool = True) -> str:
    """Juntar a narrativa e a lista numerada no texto do aviso (o usuário responde pelos números).

    Example:
        >>> _montar_texto("Dia leve.", [{"n": 1, "label": "Pagar luz", "reason": "vence hoje"}])
        'Dia leve.\\n\\n- **1.** Pagar luz — vence hoje\\n\\nResponda com os números que quer no Meu Dia (ex.: "só a 1").'
    """
    linhas = [narrativa.strip(), ""]
    for it in itens:
        motivo = f" — {it['reason']}" if it.get("reason") else ""
        linhas.append(f"- **{it['n']}.** {it['label']}{motivo}")
    if responder:
        linhas += ["", 'Responda com os números que quer no Meu Dia (ex.: "só a 1").']
    else:
        # Em sombra o digest oficial (com outra numeração) é o do script: responder aqui não aplicaria nada.
        linhas += ["", "_Versão beta: a resposta por números vale só para o digest oficial._"]
    return "\n".join(linhas)


def salvar_digest_dia(itens: list[dict], texto: str) -> dict:
    """Validar o que o Hermes escreveu, gravar o digest pendente e mandar o aviso.

    Args:
        itens: Sugestões ``[{"id": <id da tarefa>, "label": str, "reason": str}]`` (no máximo 8).
        texto: Narrativa curta do dia (o plano em 2 a 4 frases).

    Returns:
        ``{"status": "success", "modo", "persistido": bool, "itens": N}``, ``{"status": "ignored"}`` quando
        o motor é python, ou ``{"status": "error", "message", "hint"}`` se algo for inválido.
    """
    modo = motor("kaguya_digest")
    if modo == "python":
        return {"status": "ignored", "message": "MOTOR_KAGUYA_DIGEST=python: o script do scheduler segue sozinho."}
    texto = (texto or "").strip()
    if not texto or not isinstance(itens, list):
        return {"status": "error", "message": "Faltou o texto ou a lista de itens.", "hint": "Passe texto e itens=[{id,label,reason}]."}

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
    if modo == "hermes":
        # Grava ANTES de enviar (igual ao script antigo): a resposta do usuário precisa achar o digest.
        digest_id = D.persist_digest(hoje, numerados)
        persistido = True

    from agents.avisos.toolset import enviar_aviso  # import tardio: evita ciclo no registro das tools

    r = enviar_aviso(
        tipo="kaguya_digest", titulo="Kaguya · Seu dia", texto=_montar_texto(texto, numerados, responder=persistido),
        resumo=texto.split("\n")[0][:240], chave_dedup=f"kaguya_digest:{hoje}", origem="digest-dia", job="kaguya_digest",
    )
    if r.get("status") not in ("success", "ok", "duplicate") and persistido and digest_id is not None:
        # Não chegou a ninguém: tira de "pendente" para um "sim" solto não aplicar nada (como no script).
        D.discard_digest(digest_id)
        return {"status": "error", "message": f"Aviso não enviado: {r.get('message')}"}
    return {"status": "success", "modo": modo, "persistido": persistido, "itens": len(numerados), "aviso": r.get("status")}
