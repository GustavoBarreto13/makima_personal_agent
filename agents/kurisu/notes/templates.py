"""Modelos de nota do Caderno (spec 080, fatia 2) — motor PURO, sem banco.

Um modelo é uma nota comum na pasta ``Modelos/`` (como o plugin Templates do Obsidian). Ao criar uma nota a partir
dele, as variáveis são trocadas:

- ``{{title}}`` — título da nova nota
- ``{{date}}`` / ``{{date:DD/MM/YYYY}}`` — data local (padrão ``YYYY-MM-DD``)
- ``{{time}}`` / ``{{time:HH:mm}}`` — hora local (padrão ``HH:mm``)

Os formatos aceitam ``YYYY``, ``MM``, ``DD``, ``HH`` e ``mm``.

Usage:
    >>> from datetime import datetime
    >>> render("# {{title}} — {{date:DD/MM/YYYY}}", "Reunião", datetime(2026, 12, 4, 9, 30))
    '# Reunião — 04/12/2026'
"""

from __future__ import annotations

import re
from datetime import datetime

TEMPLATES_FOLDER = "Modelos"
DAILY_FOLDER = "Notas do dia"
DAILY_TEMPLATE = "Nota do dia"

_VAR_RE = re.compile(r"\{\{\s*(title|date|time)(?::([^{}\n]+?))?\s*\}\}")
_FMT_RE = re.compile(r"YYYY|MM|DD|HH|mm")

_DEFAULT_FORMAT = {"date": "YYYY-MM-DD", "time": "HH:mm"}


def format_datetime(fmt: str, when: datetime) -> str:
    """Aplicar um formato simples (``YYYY MM DD HH mm``) a uma data/hora."""
    parts = {
        "YYYY": f"{when.year:04d}", "MM": f"{when.month:02d}", "DD": f"{when.day:02d}",
        "HH": f"{when.hour:02d}", "mm": f"{when.minute:02d}",
    }
    return _FMT_RE.sub(lambda m: parts[m.group(0)], fmt)


def render(body: str, title: str, now_local: datetime) -> str:
    """Trocar ``{{title}}``, ``{{date}}`` e ``{{time}}`` pelo valor de agora."""
    def swap(m: re.Match) -> str:
        kind, fmt = m.group(1), m.group(2)
        if kind == "title":
            return title
        return format_datetime((fmt or _DEFAULT_FORMAT[kind]).strip(), now_local)
    return _VAR_RE.sub(swap, body or "")


def daily_path(day_iso: str) -> str:
    """Caminho da nota do dia (``Notas do dia/2026-12-04.md``)."""
    return f"{DAILY_FOLDER}/{day_iso}.md"


# Modelos que o caderno semeia na primeira vez em que a pasta ``Modelos/`` não existe. Depois disso são notas
# comuns: o usuário edita, apaga e cria os seus.
SEED: dict[str, str] = {
    "Reunião": (
        "# {{title}}\n\n"
        "**Data:** {{date:DD/MM/YYYY}} às {{time}}\n"
        "**Participantes:** \n\n"
        "## Pauta\n\n- \n\n"
        "## Decisões\n\n- \n\n"
        "## Próximos passos\n\n- [ ] \n"
    ),
    "Estudo": (
        "# {{title}}\n\n"
        "#estudo\n\n"
        "## O que preciso entender\n\n- \n\n"
        "## Anotações\n\n\n"
        "## Dúvidas\n\n- \n\n"
        "## Resumo em uma frase\n\n"
    ),
    DAILY_TEMPLATE: (
        "# {{date:DD/MM/YYYY}}\n\n"
        "## Para hoje\n\n- [ ] \n\n"
        "## Anotações\n\n\n"
        "## Para lembrar\n\n"
    ),
}
