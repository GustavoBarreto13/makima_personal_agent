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

from agents.kurisu.notes import vault_layout

TEMPLATES_FOLDER = vault_layout.folder("modelos")   # KURISU_FOLDER_MODELOS (padrão "Modelos")
DAILY_FOLDER = vault_layout.folder("diario")   # KURISU_FOLDER_DIARIO (padrão "Notas do dia")
# Nome do modelo usado ao criar a nota do dia (precisa existir em `SEED`).
DAILY_TEMPLATE = "Nota do dia"

# Casa {{title}}, {{date}} e {{time}}, com formato opcional depois dos dois-pontos ({{date:DD/MM/YYYY}}).
_VAR_RE = re.compile(r"\{\{\s*(title|date|time)(?::([^{}\n]+?))?\s*\}\}")
# Os únicos tokens de formato aceitos; qualquer outro texto do formato fica como está (ex.: "/" e "-").
_FMT_RE = re.compile(r"YYYY|MM|DD|HH|mm")

_DEFAULT_FORMAT = {"date": "YYYY-MM-DD", "time": "HH:mm"}


def format_datetime(fmt: str, when: datetime) -> str:
    """Aplicar um formato simples (``YYYY MM DD HH mm``) a uma data/hora."""
    # Valores já formatados com zeros à esquerda; a regex troca cada token de uma vez (evita que "MM" e "mm" se confundam).
    parts = {
        "YYYY": f"{when.year:04d}", "MM": f"{when.month:02d}", "DD": f"{when.day:02d}",
        "HH": f"{when.hour:02d}", "mm": f"{when.minute:02d}",
    }
    return _FMT_RE.sub(lambda m: parts[m.group(0)], fmt)


def render(body: str, title: str, now_local: datetime) -> str:
    """Trocar ``{{title}}``, ``{{date}}`` e ``{{time}}`` pelo valor de agora."""
    def swap(m: re.Match) -> str:
        """Calcula o valor de uma variável ``{{…}}`` achada no modelo."""
        kind, fmt = m.group(1), m.group(2)
        # Título não tem formato; data/hora usam o formato pedido ou o padrão.
        if kind == "title":
            return title
        return format_datetime((fmt or _DEFAULT_FORMAT[kind]).strip(), now_local)
    # `body or ""` protege modelo vazio (None) sem quebrar.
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


# Modelos técnicos (documentação de código, SQL e decisões). Semeados UMA vez à parte (chave própria em
# ``kurisu_meta``), para chegarem também a quem já tinha a pasta ``Modelos/`` antes deles existirem — sem recriar
# o que a pessoa apagar depois. Os blocos de código usam a moldura do Caderno (linguagem + ``title="…"``).
TECH_SEED: dict[str, str] = {
    "Nota de código": (
        "---\n"
        "tipo: codigo\n"
        "linguagem: python\n"
        "---\n"
        "# {{title}}\n\n"
        "O que este código faz e quando usar.\n\n"
        "```python title=\"{{title}}.py\"\n\n```\n"
    ),
    # Desenho (Excalidraw): mesmo formato do plugin do Obsidian, sem compressão; o JSON fica numa linha só.
    "Desenho": (
        "---\nexcalidraw-plugin: parsed\ntipo: desenho\n---\n"
        "# {{title}}\n\n"
        "# Excalidraw Data\n\n## Text Elements\n\n%%\n## Drawing\n```json\n"
        '{"type":"excalidraw","version":2,"source":"makima","elements":[],"appState":{"viewBackgroundColor":"transparent","gridSize":null},"files":{}}\n'
        "```\n%%\n"
    ),
    "Decisão (ADR)": (
        "# {{title}}\n\n"
        "**Data:** {{date:DD/MM/YYYY}} · **Status:** proposta\n\n"
        "## Contexto\n\nQual problema levou a essa decisão?\n\n"
        "## Decisão\n\nO que ficou decidido.\n\n"
        "## Alternativas consideradas\n\n- \n\n"
        "## Consequências\n\n- \n"
    ),
    "Runbook": (
        "# {{title}}\n\n"
        "#runbook\n\n"
        "## Quando usar\n\n\n"
        "## Antes de começar\n\n- [ ] \n\n"
        "## Passo a passo\n\n1. \n\n"
        "```bash\n\n```\n\n"
        "## Como saber se deu certo\n\n\n"
        "## Se der errado\n\n"
    ),
    "Snippet": (
        "# {{title}}\n\n"
        "#snippet\n\n"
        "Para que serve.\n\n"
        "```\n\n```\n\n"
        "## Observações\n\n"
    ),
    "Aprendi hoje (TIL)": (
        "# {{title}}\n\n"
        "#til\n\n"
        "**Data:** {{date:DD/MM/YYYY}}\n\n"
        "## O que aprendi\n\n\n"
        "## Exemplo\n\n```\n\n```\n\n"
        "## Fonte\n\n"
    ),
    "Doc de tabela SQL": (
        "# {{title}}\n\n"
        "#banco\n\n"
        "Para que serve esta tabela.\n\n"
        "## Colunas\n\n"
        "| Coluna | Tipo | Nulo? | O que guarda |\n|---|---|---|---|\n|  |  |  |  |\n\n"
        "## Consulta de exemplo\n\n"
        "```sql title=\"exemplo.sql\"\nSELECT *\nFROM {{title}}\nLIMIT 10;\n```\n\n"
        "## Relacionamentos\n\n- \n"
    ),
    "Post-mortem": (
        "# {{title}}\n\n"
        "**Data:** {{date:DD/MM/YYYY}}\n\n"
        "## O que aconteceu\n\n\n"
        "## Linha do tempo\n\n- \n\n"
        "## Causa raiz\n\n\n"
        "## O que fizemos\n\n\n"
        "## O que muda daqui para frente\n\n- [ ] \n"
    ),
}
