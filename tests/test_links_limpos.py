"""Garante que os links de frontend gerados em Python usam o nome do agente e não usam #hash.

Varre o código-fonte (sem banco e sem rede) atrás de rotas antigas como `/books` ou
`/tasks#hoje` dentro de strings que viram `deep_link`/`href`.

Execute com:
    pytest tests/test_links_limpos.py -v
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
PASTAS = ["agents", "notifications", "scheduler", "scripts", "webapp/backend", "mcp_servers"]
# Rotas antigas (por assunto) que não podem mais ser geradas como link de tela
ANTIGAS = r"(books|tasks|movies|animes|series|people|journal|travel|games)"
# String que COMEÇA com a rota antiga, ex.: "/books", f"/tasks#hoje", "{base}/journal#..."
PADRAO_ANTIGO = re.compile(r"""(?:["']|\{base\})/""" + ANTIGAS + r"""(?:[#/"'?{]|\b)""")
# Link de tela com #hash: "/agente#algo"
PADRAO_HASH = re.compile(r"""["'{}a-z]/(?:nami|kaguya|frieren|akane|marin|mai|komi|violet|yato|kurisu|futaba|maomao|avisos)(?:/[^"'\s#]*)?#""")
# Linhas que são rotas de API/arquivos, não links de tela
IGNORAR = re.compile(r"/api/|@(?:media_)?router|prefix=|include_router|/media/|/uploads/")


def _linhas():
    for pasta in PASTAS:
        for arq in (RAIZ / pasta).rglob("*.py"):
            for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
                code = linha.split("#", 1)[0] if linha.lstrip().startswith("#") else linha
                if linha.lstrip().startswith("#") or IGNORAR.search(code):
                    continue
                yield arq.relative_to(RAIZ), n, code


def test_nenhum_link_usa_rota_antiga() -> None:
    """Nenhuma string de link aponta para /books, /tasks, /movies etc."""
    achados = [
        f"{a}:{n}: {c.strip()}"
        for a, n, c in _linhas()
        if re.search(r"""(deep_link|href|link|\{base\})""", c) and PADRAO_ANTIGO.search(c)
        and not str(a).startswith("webapp/backend/routers/auth.py")
    ]
    assert not achados, "\n".join(achados)


def test_nenhum_link_usa_hash() -> None:
    """Nenhum link de tela usa '#hash' depois do nome do agente."""
    achados = [f"{a}:{n}: {c.strip()}" for a, n, c in _linhas() if PADRAO_HASH.search(c)]
    assert not achados, "\n".join(achados)


def test_busca_global_usa_links_por_agente() -> None:
    """A busca global do Hub só devolve links /<agente>/..."""
    from webapp.backend.routers.hub import _SEARCH_SOURCES

    for _grupo, agente, _sql, _icone, href, _desc in _SEARCH_SOURCES:
        assert href.startswith(f"/{agente}") or href.startswith("/komi"), href
        assert "#" not in href


def test_hub_week_continue_sem_hash() -> None:
    """Destinos de 'continue de onde parou' usam o nome do agente e não têm '#'."""
    from webapp.backend import hub_week

    for agente, (base, _sql) in hub_week._CONTINUE.items():
        assert base.startswith(f"/{agente}/") and "#" not in base, base


@pytest.mark.parametrize("link", ['"/kaguya/hoje#x"', '"/frieren/livro/1#x"', 'f"/nami#a"', '"/avisos/notificacoes/ler/{id}#x"'])
def test_regex_de_hash_pega_subrotas(link: str) -> None:
    """A regex acusa '#' em qualquer subrota de agente, não só logo após o nome."""
    assert PADRAO_HASH.search(link)
