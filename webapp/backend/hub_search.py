"""Busca global e nomes dos itens fixados (spec 097, Entrega 4).

Cada tipo de item (tarefa, livro, viagem…) é uma `Source`: uma consulta que devolve sempre as mesmas colunas. A busca e os
fixados (`hub_pins.py`) usam a mesma lista, então um item tem o mesmo nome, ícone e endereço nos dois lugares.

Privacidade (FR-042): o diário da Violet e a Maomao não têm `Source`, então nunca são consultados. As notas do dia do Caderno
ficam de fora, e o que tem sinal de saúde (ou está marcado como privado na Kaguya) é retirado antes de responder.

Usage:
    from webapp.backend.hub_search import search
    search("japão", kinds={"trip", "note"}, since="2026-01-01")
"""

from __future__ import annotations

import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import quote

from agents.db import run_select

log = logging.getLogger(__name__)

MIN_CHARS = 2
# Quantas linhas buscar por tipo: sobra para retirar as privadas e ainda completar o limite pedido.
_FETCH = 60
# A busca por significado depende de outro serviço; se ele demorar, a pessoa recebe o resto sem esperar.
_MEANING_TIMEOUT = 1.2
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="busca-significado")

_ACCENTS = ("áàâãäéèêëíìîïóòôõöúùûüçñ", "aaaaaeeeeiiiiooooouuuucn")


@dataclass(frozen=True)
class Source:
    """Um tipo de item que pode ser achado

    Attributes:
        kind: Nome interno do tipo.
        group: Título do grupo na tela.
        agent: Agente dono.
        icon: Ícone do Design System.
        href: Endereço do item, com `{id}`.
        sql: Consulta com as colunas `id`, `label`, `context` (lista, pasta, categoria), `text` (onde procurar) e `day`.
        one: Nome no singular, usado quando o nome do item não pode ou não consegue aparecer.
        personal: Se o texto foi escrito pela pessoa e pode falar de saúde. Obras e baralhos não passam pelo filtro.
        pinnable: Se pode ser fixado (FR-043).
        folded: Se `text` já está guardado sem acento e em minúsculas. Tirar os acentos de todas as notas a cada busca levava 6 s.
    """

    kind: str
    group: str
    agent: str
    icon: str
    href: str
    sql: str
    one: str
    personal: bool = False
    pinnable: bool = True
    folded: bool = False


def _day(column: str) -> str:
    """Dia local (São Paulo) de uma coluna com hora"""
    return f"({column} AT TIME ZONE 'America/Sao_Paulo')::date"


def _work(kind: str, group: str, agent: str, table: str, path: str, one: str, extra: str = "''") -> Source:
    """Montar a `Source` de uma obra: livros, filmes, séries, animes e jogos têm a mesma forma"""
    return Source(kind, group, agent, kind, f"/{agent}/{path}/{{id}}",
                  f"SELECT id::text AS id, title AS label, '' AS context, title || ' ' || COALESCE({extra}, '') AS text, "
                  f"{_day('updated_at')} AS day FROM {table} WHERE deleted = FALSE", one)


SOURCES: tuple[Source, ...] = (
    Source("task", "Tarefas", "kaguya", "task", "/kaguya/tarefa/{id}",
           f"SELECT t.id::text AS id, t.title AS label, p.name AS context, t.title AS text, COALESCE(t.due_date, {_day('t.updated_at')}) AS day "
           "FROM tasks t LEFT JOIN task_projects p ON p.id = t.project_id WHERE t.deleted_at IS NULL AND t.completed_at IS NULL",
           "Uma tarefa", personal=True, pinnable=False),
    Source("project", "Projetos", "kaguya", "folder", "/kaguya/grupo/{id}",
           f"SELECT id::text AS id, name AS label, '' AS context, name AS text, {_day('created_at')} AS day FROM task_project_groups",
           "Um projeto", personal=True),
    Source("task_list", "Listas", "kaguya", "list", "/kaguya/lista/{id}",
           f"SELECT id::text AS id, name AS label, '' AS context, name AS text, {_day('created_at')} AS day FROM task_projects "
           "WHERE deleted_at IS NULL AND archived_at IS NULL", "Uma lista", personal=True),
    Source("note", "Notas", "kurisu", "page", "/kurisu/nota/{id}",
           f"SELECT id, title AS label, folder AS context, search_text AS text, {_day('updated_at')} AS day FROM kurisu_notes "
           "WHERE deleted_at IS NULL", "Uma nota", personal=True, pinnable=False, folded=True),
    Source("notebook", "Cadernos", "kurisu", "notebook", "/kurisu/notas/pasta/{id}",
           "SELECT folder AS id, regexp_replace(folder, '^.*/', '') AS label, folder AS context, folder AS text, "
           f"MAX({_day('updated_at')}) AS day FROM kurisu_notes WHERE deleted_at IS NULL AND folder <> '' GROUP BY folder",
           "Um caderno", personal=True),
    Source("deck", "Baralhos", "kurisu", "cards", "/kurisu/cards/baralho/{id}",
           f"SELECT id::text AS id, name AS label, '' AS context, name AS text, {_day('updated_at')} AS day FROM anki_decks "
           "WHERE deleted_at IS NULL", "Um baralho"),
    Source("person", "Pessoas", "komi", "person", "/komi/pessoa/{id}",
           "SELECT id::text AS id, name AS label, '' AS context, concat_ws(' ', name, nickname, full_name) AS text, "
           f"{_day('updated_at')} AS day FROM people WHERE deleted = FALSE", "Uma pessoa", personal=True),
    Source("trip", "Viagens", "yato", "trip", "/yato/viagem/{id}",
           "SELECT id::text AS id, COALESCE(NULLIF(title, ''), city) AS label, city AS context, concat_ws(' ', title, city, state_uf) AS text, "
           "start_date AS day FROM trips WHERE deleted = FALSE", "Uma viagem"),
    _work("book", "Livros", "frieren", "books", "livro", "Um livro", "author"),
    _work("movie", "Filmes", "akane", "movies", "filme", "Um filme"),
    _work("series", "Séries", "mai", "series", "serie", "Uma série", "title_original"),
    _work("anime", "Animes", "marin", "anime", "anime", "Um anime", "title_english"),
    _work("game", "Jogos", "futaba", "games", "jogo", "Um jogo"),
    Source("account", "Contas", "nami", "bank", "/nami/contas",
           f"SELECT id::text AS id, name AS label, '' AS context, concat_ws(' ', name, institution) AS text, {_day('updated_at')} AS day "
           "FROM accounts WHERE status = 'ativa'", "Uma conta", personal=True),
    Source("transaction", "Lançamentos", "nami", "money", "/nami/corrigir/{id}",
           "SELECT id::text AS id, name || ' · R$ ' || replace(to_char(valor, 'FM999999990.00'), '.', ',') AS label, categoria AS context, "
           "name AS text, data AS day FROM transactions WHERE deleted = FALSE AND tipo IN ('Despesa', 'Receita')",
           "Um lançamento", personal=True, pinnable=False),
)
BY_KIND = {s.kind: s for s in SOURCES}


def fold(text: str) -> str:
    """Tirar acentos e maiúsculas, para "japao" achar "Japão"

    Example:
        >>> fold("Japão É AQUI")
        'japao e aqui'
    """
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def like(term: str) -> str:
    """Montar o padrão do LIKE: `%` e `_` digitados valem como letras, e espaço aceita qualquer coisa no meio

    Example:
        >>> like("Ouro  Preto"), like("50%")
        ('%ouro%preto%', '%50\\\\%%')
    """
    escaped = re.sub(r"([\\%_])", r"\\\1", fold(term))
    return f"%{'%'.join(escaped.split())}%"


# Documentos e termos de saúde que as listas da Nami e do registro rápido não têm (elas olham contas e sintomas).
# É a mesma lista de `looksHealth`, em src/incoming/incoming.ts: palavra nova entra nas duas.
_HEALTH_PAPERS_RE = re.compile(
    r"\b(?:exames?|laudos?|receitas?\s+medicas?|medicamentos?|diagnosticos?|hemograma|colonoscopia|endoscopia|biopsia"
    r"|terapia|psiquiatr\w*|psicolog\w*|depressao|tdah|vacinas?|cid[\s-]?10)\b")


def is_health(text: str) -> bool:
    """Dizer se um texto tem sinal de saúde (na dúvida, tem): junta as listas da Nami, do registro rápido e dos exames

    Example:
        >>> is_health("Consulta com a dentista"), is_health("Dor de barriga"), is_health("Reunião de planejamento")
        (True, True, False)
    """
    from agents.nami.boleto import sugere_saude  # noqa: PLC0415
    from webapp.backend.universal_capture import _HEALTH_RE  # noqa: PLC0415

    # Nome de arquivo usa "_" no lugar do espaço, e "_" não separa palavras para a busca.
    plain = fold(text).replace("_", " ")
    return sugere_saude(text) or bool(_HEALTH_RE.search(plain) or _HEALTH_PAPERS_RE.search(plain))


def _daily(folder: str) -> bool:
    """Dizer se a pasta é a das notas do dia: é um diário, só que escrito no Caderno"""
    from agents.kurisu.notes import vault_layout  # noqa: PLC0415

    daily = vault_layout.folder("diario").lower()
    return folder.lower() == daily or folder.lower().startswith(daily + "/")


def visible(source: Source, rows: list[dict]) -> list[dict]:
    """Retirar o que é privado: diário, saúde e tarefas marcadas como privadas"""
    if not source.personal:
        return rows
    rows = [r for r in rows if not is_health(f"{r['label']} {r['context'] or ''}")]
    if source.agent == "kurisu":
        from agents.kurisu.notes.paths import is_private  # noqa: PLC0415

        rows = [r for r in rows if not _daily(r["context"] or "") and not is_private(r["context"] or "")]
    if source.kind == "task":
        from webapp.backend.hub_week import private_ids  # noqa: PLC0415

        hidden = private_ids([int(r["id"]) for r in rows])
        rows = [r for r in rows if int(r["id"]) not in hidden]
    return rows


def href(source: Source, ref_id: str) -> str:
    """Endereço do item; a pasta do Caderno vai codificada, mantendo as barras"""
    return source.href.replace("{id}", quote(ref_id, safe="/"))


def by_ids(source: Source, ids: list[str]) -> list[dict]:
    """Ler itens pelo id, já sem os privados"""
    return visible(source, run_select(f"SELECT * FROM ({source.sql}) s WHERE id = ANY(%(ids)s)", {"ids": ids})) if ids else []


def _by_meaning(term: str) -> list[str]:
    """Ids das notas com sentido parecido, da mais próxima para a mais distante"""
    from agents.kurisu.rag_local.exporters import DOMINIOS_NOTAS  # noqa: PLC0415
    from agents.kurisu.rag_local.search import buscar  # noqa: PLC0415

    found = buscar(term, domain=DOMINIOS_NOTAS)
    # Sem o serviço de significado, o motor devolve só palavras parecidas: isso a busca por texto já faz melhor.
    if found["motor"] != "hibrido":
        return []
    return list(dict.fromkeys(t["note_id"] for t in found["trechos"] if t.get("note_id")))


def search(term: str, agents: set[str] | None = None, kinds: set[str] | None = None, since: str | None = None, limit: int = 5,
           hide: set[str] | None = None) -> dict:
    """Procurar em todos os agentes; cada tipo falha sozinho

    Args:
        term: O que a pessoa escreveu.
        agents: Só estes agentes (None = todos).
        kinds: Só estes tipos (None = todos).
        since: Só itens deste dia (AAAA-MM-DD) em diante.
        limit: Máximo por grupo.
        hide: Agentes trancados neste aparelho (spec 100): não são consultados, então nem a quantidade sai.

    Returns:
        `{"q", "results", "errors", "private"}`. `private` diz que o assunto é de saúde: só obras e baralhos foram consultados, e o
        aparelho não guarda a busca nas recentes.
    """
    term = term.strip()[:80]
    empty = {"q": term, "results": [], "errors": [], "private": False}
    if len(term) < MIN_CHARS:
        return empty
    private = is_health(term)
    wanted = [s for s in SOURCES if s.agent not in (hide or ()) and (not agents or s.agent in agents) and (not kinds or s.kind in kinds) and not (private and s.personal)]
    # Começa já, em paralelo, para não somar o tempo dela ao das outras.
    meaning = _POOL.submit(_by_meaning, term) if any(s.kind == "note" for s in wanted) else None

    column = f"translate(lower(text), '{_ACCENTS[0]}', '{_ACCENTS[1]}')"
    label = f"translate(lower(label), '{_ACCENTS[0]}', '{_ACCENTS[1]}')"
    params = {"q": like(term), "start": like(term)[1:], "since": since, "n": _FETCH}
    results, errors = [], []
    for source in wanted:
        where = "text" if source.folded else column
        try:
            # Primeiro o que começa com o texto, depois o que tem no nome, depois o mais recente.
            rows = visible(source, run_select(
                f"SELECT id, label, context, day FROM ({source.sql}) s WHERE {where} LIKE %(q)s AND (%(since)s::date IS NULL OR day >= %(since)s::date) "
                f"ORDER BY ({label} LIKE %(start)s) DESC, ({label} LIKE %(q)s) DESC, day DESC NULLS LAST, id LIMIT %(n)s", params))[:limit]
            if source.kind == "note" and len(rows) < limit:
                rows += _notes_by_meaning(meaning, source, {r["id"] for r in rows}, since)[:limit - len(rows)]
        except Exception:  # noqa: BLE001 — falha de uma fonte nunca derruba a busca
            log.warning("busca: %s indisponível", source.kind, exc_info=True)
            errors.append(source.group)
            continue
        results += [{"id": f"{source.kind}:{r['id']}", "kind": source.kind, "ref_id": r["id"], "group": source.group, "agent": source.agent,
                     "label": r["label"], "context": r["context"] or "", "icon": source.icon, "href": href(source, r["id"]),
                     "date": str(r["day"]) if r["day"] else None, "pinnable": source.pinnable} for r in rows]
    return {"q": term, "results": results, "errors": errors, "private": private}


def offline_index(hide: set[str] | None = None) -> list[dict]:
    """Listar o que a busca sem internet pode achar (spec 102)

    As exclusões são aplicadas aqui, e não no aparelho: o app recebe só o que a busca de hoje já mostraria. O texto das notas não
    vem, porque o app já o tem guardado e procura nele.

    Args:
        hide: Agentes trancados no aparelho.

    Returns:
        Os mesmos campos de um resultado da busca, mais `text` (onde procurar) e `personal` (se pode falar de saúde).
    """
    out = []
    for source in SOURCES:
        if source.agent in (hide or ()):
            continue
        text = "''" if source.kind == "note" else "text"
        try:
            rows = visible(source, run_select(f"SELECT id, label, context, {text} AS text, day FROM ({source.sql}) s ORDER BY day DESC NULLS LAST", {}))
        except Exception:  # noqa: BLE001 — uma fonte fora do ar não tira as outras
            log.warning("busca sem internet: %s indisponível", source.kind, exc_info=True)
            continue
        out += [{"kind": source.kind, "ref_id": r["id"], "group": source.group, "agent": source.agent, "label": r["label"], "context": r["context"] or "",
                 "icon": source.icon, "href": href(source, r["id"]), "date": str(r["day"]) if r["day"] else None, "pinnable": source.pinnable,
                 "personal": source.personal, "text": r["text"] or ""} for r in rows]
    return out


def _notes_by_meaning(meaning, source: Source, seen: set[str], since: str | None) -> list[dict]:
    """Completar as notas com as de sentido parecido; se o serviço falhar ou demorar, segue sem elas"""
    try:
        ids = [i for i in meaning.result(timeout=_MEANING_TIMEOUT) if i not in seen]
        rows = {r["id"]: r for r in by_ids(source, ids)}
    except Exception:  # noqa: BLE001 — é um extra: a busca por texto já respondeu
        return []
    return [rows[i] for i in ids if i in rows and (not since or str(rows[i]["day"]) >= since)]
