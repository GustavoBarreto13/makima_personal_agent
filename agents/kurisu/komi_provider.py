"""Provedor do Caderno da Kurisu para a Memória da Komi (spec 080, fatia 2).

Segue o contrato de ``agents.komi.integration``: as notas que citam uma pessoa com ``@[Nome](komi:id)`` aparecem
na Memória dela, ao lado do diário, das tarefas e do resto. Notas na lixeira não aparecem.

Tudo no Caderno é tratado como pessoal (``context = "personal"``).

Usage:
    >>> from agents.kurisu.komi_provider import LINK_TYPES
    >>> LINK_TYPES[0]["entity_type"]
    'kurisu_note'
"""

from __future__ import annotations

from agents.db import run_select
from agents.kurisu.notes import rules


def _resolve(ids: list[str]) -> list[dict]:
    """Buscar as notas (fora da lixeira) que citam a pessoa.

    Args:
        ids: Ids das notas (``kurisu_notes.id``) gravados em ``person_links``.

    Returns:
        Itens da Memória com o link para abrir a nota no Caderno. A data é a da última edição, no dia local.
    """
    # `deleted_at IS NULL` deixa a lixeira de fora; os ids viram texto porque person_links guarda entity_id como string.
    linhas = run_select(
        "SELECT id, title, path, folder, preview, updated_at FROM kurisu_notes WHERE id = ANY(%(ids)s) AND deleted_at IS NULL",
        {"ids": [str(i) for i in ids]},
    )
    return [
        {
            "entity_id": r["id"],
            "title": r["title"] or "Sem título",
            # Prévia da nota; sem prévia, mostra a pasta onde ela está.
            "snippet": (r["preview"] or r["folder"] or None),
            "date": r["updated_at"].astimezone(rules.SP).date().isoformat(),
            "deep_link": f"/kurisu#nota/{r['id']}",
            "context": "personal",
        }
        for r in linhas
    ]


def _last_activity(person_ids: list[str]) -> list[dict]:
    """Última nota editada que cita cada pessoa (alimenta o "há quanto tempo").

    Args:
        person_ids: Ids das pessoas.

    Returns:
        ``[{person_id, date, text}]`` — uma linha por pessoa citada.
    """
    # DISTINCT ON + ORDER BY ... DESC pega só a nota editada mais recentemente por pessoa.
    linhas = run_select(
        """
        SELECT DISTINCT ON (pl.person_id) pl.person_id, n.updated_at, n.title
        FROM person_links pl JOIN kurisu_notes n ON n.id = pl.entity_id
        WHERE pl.entity_type = 'kurisu_note' AND pl.person_id = ANY(%(ids)s) AND n.deleted_at IS NULL
        ORDER BY pl.person_id, n.updated_at DESC
        """,
        {"ids": person_ids},
    )
    return [{"person_id": r["person_id"], "date": r["updated_at"].astimezone(rules.SP).date().isoformat(), "text": r["title"]} for r in linhas]


def _on_unlink(person_id: str, note_id: str) -> bool:
    """Tirar a menção da pessoa do TEXTO da nota, senão o vínculo voltaria no próximo salvamento.

    Args:
        person_id: A pessoa a desvincular.
        note_id: Id da nota.

    Returns:
        ``True`` se o texto mudou.
    """
    # Import dentro da função: tools_links também importa a Komi, e no topo isso formaria um ciclo.
    from agents.kurisu.notes.tools_links import strip_person_mention  # noqa: PLC0415 — evita ciclo no import

    return strip_person_mention(person_id, note_id)


def _on_merge(drop_id: str, keep_id: str, keep_name: str) -> int:
    """Reapontar as menções da pessoa mesclada nos textos das notas.

    Args:
        drop_id: Pessoa absorvida.
        keep_id: Pessoa que fica.
        keep_name: Nome que passa a aparecer nos tokens.

    Returns:
        Quantas notas foram reescritas.
    """
    from agents.kurisu.notes.tools_links import rewrite_person_mentions  # noqa: PLC0415

    return rewrite_person_mentions(drop_id, keep_id, keep_name)


# Contrato da Komi: publicar este dicionário basta para o Caderno aparecer na Memória das pessoas citadas.
LINK_TYPES = [
    {
        "entity_type": "kurisu_note", "agent": "kurisu", "label": "Caderno", "icon": "journal",
        "resolve": _resolve, "last_activity": _last_activity, "activity_kind": "caderno",
        "on_unlink": _on_unlink, "on_merge": _on_merge,
    },
]
