"""Mescla por IA do espelho Git (spec 080, fatia 5c): quando o Caderno e o Obsidian mudam o MESMO trecho de uma nota,
o Gemini junta as duas versões em vez de o ciclo criar uma cópia ``Nota (conflito …)``.

A IA nunca decide sozinha o que se perde: o resultado só é aceito se passar por travas determinísticas (``validate``) e,
mesmo aceito, as duas versões originais ficam guardadas em ``kurisu_merges`` para o dono restaurar uma delas. Qualquer
falha (IA fora do ar, chave ausente, resposta fora das travas, nota grande demais) levanta ``MergeUnavailable`` e o ciclo
cai no caminho antigo — a cópia de conflito, que não perde nada.

Usage:
    >>> validate("a\\nb\\n", "a\\nB\\n", "a\\nbb\\n", "a\\nB bb\\n")   # None = aceita
    >>> resolve("Ideia.md", base, ours, theirs)                       # texto mesclado ou MergeUnavailable
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

MAX_CHARS = 60_000          # nota maior que isso nem vai à IA: vira cópia de conflito
MAX_PER_CYCLE = 8           # mesclas por ciclo (custo e tempo); o resto cai na cópia de conflito
# Marcadores que o git deixa em arquivo conflitado; se a IA os devolver sem que existissem nas versões, a mescla é recusada.
_MARKERS = ("<<<<<<<", "=======", ">>>>>>>")

# Formato JSON que o Gemini é obrigado a devolver: só o texto da nota inteira (nada de explicação junto).
SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string", "description": "A nota inteira, já mesclada."}},
    "required": ["text"],
}


class MergeUnavailable(Exception):
    """A mescla por IA não aconteceu (motivo em ``str(exc)``); o chamador usa a cópia de conflito."""


def enabled() -> bool:
    """Ligada por padrão; ``NOTES_AI_MERGE=off`` desliga (os conflitos voltam a virar cópia)."""
    return os.environ.get("NOTES_AI_MERGE", "on").strip().lower() not in {"off", "0", "false", "no", "nao", "não"}


# (função auxiliar) Conjunto das linhas não vazias, sem espaços nas pontas: base da trava "linhas em comum não somem".
def _lines(text: str) -> set[str]:
    return {ln.strip() for ln in text.splitlines() if ln.strip()}


def validate(base: str | None, ours: str, theirs: str, merged: str) -> str | None:
    """Confere o texto que a IA devolveu. Devolve o MOTIVO da recusa, ou ``None`` se pode ser aceito.

    Travas (todas determinísticas): não vazio; sem marcadores de conflito; frontmatter preservado; tamanho plausível;
    e **toda linha em que os dois lados concordam continua lá** (a IA só pode mexer no que divergia).
    """
    if not merged or not merged.strip():
        return "a IA devolveu um texto vazio"
    # Marcador só é erro se a IA o INVENTOU: se já estava numa das versões (ex.: nota sobre git), é conteúdo legítimo.
    for marker in _MARKERS:
        if any(ln.startswith(marker) for ln in merged.splitlines()) and not any(
                ln.startswith(marker) for src in (ours, theirs) for ln in src.splitlines()):
            return "a IA deixou marcadores de conflito no texto"
    if (ours.startswith("---\n") or theirs.startswith("---\n")) and not merged.startswith("---\n"):
        return "a IA perdeu o bloco de propriedades (frontmatter)"
    # Tamanho plausível: nem menos da metade da menor versão (perdeu conteúdo), nem mais que as duas somadas (inventou).
    if len(merged) < 0.5 * min(len(ours), len(theirs)):
        return "o texto mesclado ficou curto demais"
    if len(merged) > len(ours) + len(theirs) + 200:
        return "o texto mesclado ficou maior que as duas versões somadas"
    # Trava principal: toda linha em que Caderno e Obsidian concordam TEM de continuar; a IA só pode mexer no que divergia.
    agreed = _lines(ours) & _lines(theirs)
    missing = agreed - _lines(merged)
    if missing:
        return f"a IA removeu {len(missing)} linha(s) em que os dois lados concordavam"
    return None


def build_prompt(path: str, base: str | None, ours: str, theirs: str) -> str:
    """Monta o pedido ao modelo: versão original (se houver), a do Caderno e a do Obsidian, com as regras da junção."""
    base_block = (f"VERSÃO ORIGINAL (de onde as duas partiram):\n<<<\n{base}\n>>>\n\n" if base is not None else
                  "(Não há versão original: as duas notas nasceram separadas com o mesmo nome.)\n\n")
    return (
        "Você junta duas edições da MESMA nota em Markdown que mudaram o mesmo trecho. Uma foi feita no Caderno e a "
        "outra no Obsidian. Devolva a nota inteira já mesclada.\n\n"
        "Regras:\n"
        "- Preserve TUDO em que as duas versões concordam, exatamente como está (inclusive o bloco `---` do início, "
        "links `[[...]]`, tags, tabelas e blocos de código).\n"
        "- Onde elas divergem, combine as intenções: se uma só acrescentou, mantenha; se as duas reescreveram a mesma "
        "frase, escolha a redação mais completa ou una as informações sem repetir.\n"
        "- Não invente conteúdo, não comente, não explique, não use marcadores de conflito.\n"
        "- Mantenha o idioma e o estilo do texto.\n"
        "- Responda só com o JSON pedido; o campo `text` é a nota inteira.\n\n"
        f"Arquivo: {path}\n\n"
        f"{base_block}"
        f"VERSÃO DO CADERNO:\n<<<\n{ours}\n>>>\n\n"
        f"VERSÃO DO OBSIDIAN:\n<<<\n{theirs}\n>>>\n"
    )


def resolve(path: str, base: str | None, ours: str, theirs: str) -> str:
    """O texto mesclado pela IA, já validado — ou ``MergeUnavailable``."""
    if not enabled():
        raise MergeUnavailable("mescla por IA desligada")
    if max(len(ours), len(theirs), len(base or "")) > MAX_CHARS:
        raise MergeUnavailable("a nota é grande demais para a IA")
    # Import tardio: o espelho Git precisa funcionar mesmo sem a IA configurada (aí cai na cópia de conflito).
    from agents.kurisu import violet_ai  # noqa: PLC0415 — lazy: o espelho funciona sem a IA configurada
    try:
        data = violet_ai.gemini_json(build_prompt(path, base, ours, theirs), SCHEMA, temperature=0.1)
    except violet_ai.VioletAIError as exc:
        raise MergeUnavailable(str(exc)) from exc
    # Normaliza fim de linha do Windows e preserva a quebra final quando as duas versões a tinham (evita diff falso).
    merged = str(data.get("text") or "").replace("\r\n", "\n")
    if merged and ours.endswith("\n") and theirs.endswith("\n") and not merged.endswith("\n"):
        merged += "\n"
    reason = validate(base, ours, theirs, merged)
    if reason:
        logger.warning("ai_merge: resultado recusado em %s: %s", path, reason)
        raise MergeUnavailable(reason)
    return merged
