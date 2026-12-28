"""Token assinado dos botões da notificação (tarefas da Kaguya e compras da Nami).

O botão da notificação roda código nativo SEM a sessão do usuário (o token de sessão do app gira
a cada uso, e reaproveitar um antigo revoga o aparelho). Por isso o servidor manda, junto com o
push, um token próprio: ele só vale para UM item, de UM tipo, e por poucas horas, e só serve para
este endpoint — nunca abre o resto da API.

Usage:
    token = sign_action_token(42)                      # tarefa 42
    token = sign_action_token("<uuid>", "nami_inbox")  # compra em "Pra conferir"
    kind, id = read_action_token(token)                # ou levanta PushActionError
"""

from typing import NamedTuple

import itsdangerous

from webapp.backend.config import SESSION_SECRET

# Salt próprio: um token de sessão, de cookie ou de outro contexto nunca vale aqui (nem o contrário).
_serializer = itsdangerous.URLSafeTimedSerializer(SESSION_SECRET, salt="makima-push-action")

# O lembrete sai até 15 min depois da hora e a tarefa pode ser adiada: 36 h cobrem "dormi e toquei de manhã".
ACTION_MAX_AGE_SECONDS = 36 * 3600

# O que cada tipo de token pode fazer. Um token nunca age fora da sua linha.
# `nami_undo` é separado de propósito: o id dele é o RECIBO de uma ação, não a compra. Assim um aviso
# antigo não desfaz uma confirmação mais nova, feita depois pelo app.
# "Ainda não" pode chegar dias depois, quando o celular volta a ter internet. Como só silencia um aviso, vale por mais tempo;
# os botões que gravam dinheiro continuam com a validade curta.
NOT_YET_MAX_AGE_SECONDS = 15 * 24 * 3600

ACTIONS_BY_KIND: dict[str, tuple[str, ...]] = {
    "task": ("complete", "focus", "snooze_1h", "tomorrow"),
    # Foco começado pelo aviso: o id é a sessão (spec 100).
    "focus_undo": ("focus_undo",),
    # Aviso comum da Central: o id é o aviso. "open" só abre a tela, e o servidor nunca o recebe para gravar.
    "notice": ("open", "snooze_notice"),
    "notice_undo": ("notice_undo",),
    # O id é o recibo com o antes e o depois da tarefa (agents/kaguya/reminder_undo.py).
    "task_undo": ("task_undo",),
    "nami_inbox": ("nami_accept", "nami_ignore"),
    "nami_undo": ("nami_undo",),
    # "Pagou a luz?": o id junta conta, vencimento e valor mostrado. "Ainda não"
    # encerra os avisos daquele vencimento.
    "nami_due": ("nami_paid", "nami_not_yet"),
    "nami_due_undo": ("nami_undo",),
}

# Todas as ações aceitas pelo endpoint (as mesmas que o app desenha como botões).
VALID_ACTIONS = tuple(dict.fromkeys(acao for acoes in ACTIONS_BY_KIND.values() for acao in acoes))


class ActionTarget(NamedTuple):
    """Item a que um token dá acesso.

    Attributes:
        kind: Tipo do item (chave de `ACTIONS_BY_KIND`).
        id: Id da tarefa (número), da compra ou do recibo (texto).
    """

    kind: str
    id: int | str


class PushActionError(Exception):
    """Token de ação inválido ou vencido.

    Attributes:
        status: Código HTTP que o router deve devolver.
        message: Texto seguro para mostrar ao usuário.
    """

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def sign_action_token(id: int | str, kind: str = "task") -> str:
    """Gerar o token que autoriza os botões de UM item.

    Args:
        id: Id da tarefa, da compra ou do recibo de desfazer.
        kind: Tipo do item (chave de `ACTIONS_BY_KIND`).

    Returns:
        Token assinado (seguro para ir em dado de push).

    Raises:
        ValueError: Se o tipo não existir.
    """
    if kind not in ACTIONS_BY_KIND:
        raise ValueError(f"tipo de token desconhecido: {kind!r}")
    return _serializer.dumps({"kind": kind, "id": int(id) if kind == "task" else str(id)})


def read_action_token(token: str, max_age: int | None = None) -> ActionTarget:
    """Validar o token e devolver o item a que ele dá acesso.

    Args:
        token: Token recebido do app.
        max_age: Validade em segundos; sem valor, a de sempre (`ACTION_MAX_AGE_SECONDS`).

    Returns:
        O tipo e o id do item.

    Raises:
        PushActionError: 401 se o token for inválido, adulterado ou vencido.
    """
    try:
        data = _serializer.loads(token, max_age=ACTION_MAX_AGE_SECONDS if max_age is None else max_age)
        if "task_id" in data:
            # Formato de antes da spec 092: avisos que já estavam no celular continuam funcionando.
            return ActionTarget("task", int(data["task_id"]))
        kind, id = data["kind"], data["id"]
        if kind not in ACTIONS_BY_KIND or not id:
            raise ValueError("conteúdo inesperado")
        return ActionTarget(kind, int(id) if kind == "task" else str(id))
    except (itsdangerous.BadSignature, KeyError, TypeError, ValueError) as exc:
        # SignatureExpired é subclasse de BadSignature: cai aqui também.
        raise PushActionError(401, "Botão expirado — abra o app.") from exc
