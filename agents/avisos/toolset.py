"""Domínio MCP `avisos`: o Hermes manda um aviso para a Central de Avisos do app (spec 082).

É a única saída dos crons e webhooks "pensantes" do Hermes. Uma tool só, `enviar_aviso`, que:
valida o tipo (só os do catálogo permitido), converte o Markdown que o modelo escreve para o HTML
simples da central, respeita a chave de motor do job (`agents/motor.py`) e grava + notifica pelos
canais da tela de Canais via `scheduler.notify_channels.send_notification`.

Usage:
    from agents.avisos.toolset import TOOLS   # lista de tools para mcp_servers/makima/registry.py
"""

import html
import re
import uuid

from agents.motor import motor

# Tipos que o Hermes pode usar. É uma lista FECHADA de propósito: o modelo não inventa tipo, e
# conteúdo vindo de fora (webhook) não consegue se passar por aviso de outro sistema.
TIPOS_PERMITIDOS: tuple[str, ...] = (
    "makima_semana",
    "makima_pendencia",
    "infra_alerta",
    "nami_compra_detectada",
    "kurisu_leitura",
    "nami_budget_alert",
    "nami_monthly_report",
    "kaguya_digest",
    "violet_weekly_review",
    "lucy_digest",
)

# Limites de tamanho: o modelo às vezes devolve um texto gigante; a central não precisa disso.
_MAX_TITULO = 120
_MAX_RESUMO = 240
_MAX_TEXTO = 6000

_NEGRITO = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_ITALICO = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")
_CODIGO = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_ITEM_LISTA = re.compile(r"^[ \t]*[-*][ \t]+", re.MULTILINE)


def markdown_para_html(texto: str) -> str:
    """Converter o Markdown simples do modelo para o HTML simples da central.

    Escapa qualquer HTML que o modelo (ou um conteúdo externo) tenha mandado, e só depois
    transforma `**negrito**`, `*itálico*`, `` `código` ``, `[texto](https://link)` e itens `- `
    em `<b>`, `<i>`, `<code>`, `<a>` e `•`. Os links só aceitam http(s).

    Args:
        texto: Texto em Markdown simples.

    Returns:
        HTML no formato `telegram_html` que `notifications.store.record` sanitiza.

    Example:
        >>> markdown_para_html("**Oi** <script>x</script>")
        '<b>Oi</b> &lt;script&gt;x&lt;/script&gt;'
        >>> markdown_para_html("- um\\n- dois")
        '• um\\n• dois'
    """
    # 1º escapar: assim nada que veio "cru" vira tag; as tags abaixo são só as nossas.
    saida = html.escape(texto, quote=False)
    saida = _CODIGO.sub(r"<code>\1</code>", saida)
    saida = _NEGRITO.sub(r"<b>\1</b>", saida)
    saida = _ITALICO.sub(r"<i>\1</i>", saida)
    saida = _LINK.sub(r'<a href="\2">\1</a>', saida)
    saida = _ITEM_LISTA.sub("• ", saida)
    return saida.strip()


def enviar_aviso(
    tipo: str,
    titulo: str,
    texto: str,
    resumo: str,
    chave_dedup: str | None = None,
    origem: str | None = None,
    job: str | None = None,
) -> dict:
    """Enviar um aviso para a Central de Avisos do app (e push/canais conforme a tela de Canais).

    Use no FIM de uma rotina automática, uma vez, com o resultado já pensado. Não use para
    responder o usuário numa conversa. Se não há nada relevante a avisar, NÃO chame esta tool.

    Args:
        tipo: Tipo do aviso: makima_semana, makima_pendencia, infra_alerta, nami_compra_detectada,
            kurisu_leitura, nami_budget_alert, nami_monthly_report, kaguya_digest,
            violet_weekly_review ou lucy_digest.
        titulo: Título curto (até 120 caracteres).
        texto: Corpo completo em Markdown simples (negrito, listas com "-", links http/https).
        resumo: Uma frase em texto puro para a lista da central (até 240 caracteres).
        chave_dedup: Chave estável que impede o mesmo aviso de sair duas vezes (ex.: "pendencia:<id do e-mail>").
        origem: Nome do cron ou rota que escreveu o aviso (ex.: "fechamento-sexta"); é como o botão
            "Conversar sobre isso" acha a sessão para continuar.
        job: Nome do job do scheduler que este aviso substitui (ex.: "budget_alert"). Só para jobs em
            migração: em modo sombra o título ganha "(beta)"; em modo python nada é enviado.

    Returns:
        ``{"status": "ok", "id": int | None, "duplicado": bool}``; ``{"status": "ignored", ...}`` quando o
        motor do job é python; ou ``{"status": "error", "message": ..., "hint": ...}``.
    """
    if tipo not in TIPOS_PERMITIDOS:
        return {
            "status": "error",
            "message": f"Tipo de aviso inválido: {tipo!r}.",
            "hint": "Use um destes: " + ", ".join(TIPOS_PERMITIDOS),
        }
    titulo = (titulo or "").strip()
    texto = (texto or "").strip()
    resumo = (resumo or "").strip()
    if not titulo or not texto:
        return {
            "status": "error",
            "message": "Aviso sem título ou sem texto.",
            "hint": "Mande titulo e texto preenchidos, ou não chame a tool se não há nada a avisar.",
        }
    if len(texto) > _MAX_TEXTO:
        return {
            "status": "error",
            "message": f"Texto grande demais ({len(texto)} caracteres; máximo {_MAX_TEXTO}).",
            "hint": "Resuma e tente de novo: o aviso é para ler no celular.",
        }

    # Chave de motor: só importa para jobs em migração (spec 082, fases 4 e 5).
    modo = motor(job) if job else None
    if modo == "python":
        # O job Python segue sendo o dono: o Hermes não deve mandar nada deste job ainda.
        return {"status": "ignored", "message": f"O job {job} ainda roda só em Python (MOTOR_{job.upper()}=python)."}
    if modo == "shadow":
        titulo = f"(beta) {titulo}"
        # Prefixo na chave: a sombra nunca "ocupa" a chave do aviso do Python e vice-versa.
        chave_dedup = f"shadow:{chave_dedup}" if chave_dedup else None

    titulo = titulo[:_MAX_TITULO]
    resumo = resumo[:_MAX_RESUMO] or None
    # Sem chave, gera uma única: é ela que nos devolve o id do aviso gravado (store.id_by_dedup).
    chave = chave_dedup or f"avisos:{uuid.uuid4().hex}"

    # Imports tardios: o scheduler/ e o banco só são carregados quando a tool é chamada.
    from notifications import kinds, store
    from scheduler.notify_channels import send_notification

    duplicado = store.dedup_exists(chave)
    try:
        enviado = send_notification(
            markdown_para_html(texto),
            title=titulo,
            link="makima://avisos",
            agent=kinds.agent_for(tipo),
            long=bool(kinds.get_kind(tipo)["long"]),
            kind=tipo,
            summary=resumo,
            dedup_key=chave,
            skip_if_sent=True,
            source_ref=origem,
        )
    except Exception as exc:  # noqa: BLE001 — devolve o erro ao modelo em vez de derrubar o servidor
        return {"status": "error", "message": f"Falha ao enviar o aviso: {exc}"}
    if not enviado:
        return {"status": "error", "message": "Nenhum canal recebeu o aviso.", "hint": "Veja os logs do makima-mcp."}
    return {"status": "ok", "id": store.id_by_dedup(chave), "duplicado": duplicado}


TOOLS = [enviar_aviso]
