"""De onde vêm os documentos do RAG local (spec 085): o Cofre (``kurisu_notes``) e as tabelas dos agentes.

Cada exportador recebe um cursor **somente leitura** e devolve ``Documento`` já cortados em pedaços. Tudo aqui é
leitura: nada é gravado nas tabelas de origem. As regras de decisão (que nota entra, em qual corpus/domínio) são
funções PURAS (``classificar_nota`` e as ``ficha_*``), testáveis sem banco.

Regras de privacidade (FR-004/FR-005):
- pastas de espaço ``work``, ``00 Inbox``, ``90 Sistema``, ``wiki_work`` e ``Modelos`` nunca entram;
- nota ligada a um item de agente (``kurisu_note_entities``) NÃO entra como ``caderno`` — vira parte do item;
- "Não ditos" (``journal_unsaid``) nunca é lido;
- pessoas não levam telefone, e-mail nem redes sociais, só nome, relação, cidade e anotações.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from agents.kurisu.memory import exporters as memoria
from agents.kurisu.notes import mdparse, rules, vault_layout
from agents.kurisu.notes.paths import is_private
from agents.kurisu.rag_local import chunker, parser

logger = logging.getLogger("kurisu.rag_local.exporters")

#: Pastas (e arquivos da raiz) que nunca entram no índice, qualquer que seja o espaço.
BLOQUEADAS = ("00 Inbox", "90 Sistema", "wiki_work", "TEste", "Excalidraw", "dev", ".claude", ".trash")
#: Arquivos soltos na raiz do Cofre que não são conhecimento.
ARQUIVOS_RAIZ_BLOQUEADOS = {"index.md", "log.md", "claude.md", "agents.md", "gemini.md"}
#: Pasta de conhecimento → domínio (chave em minúsculas). Pasta desconhecida em KURISU_RAG_FOLDERS = ``biblioteca``.
DOMINIO_POR_PASTA = {"40 biblioteca": "biblioteca", "30 temas": "temas", "20 notas": "notas", "wiki": "wiki"}
#: Domínios que o grupo "notas" produz (para o prune saber o que pode apagar quando o grupo roda).
DOMINIOS_NOTAS = ("biblioteca", "temas", "notas", "wiki", "caderno")


@dataclass
class Documento:
    """Um documento de origem, já cortado em pedaços.

    Attributes:
        source_ref: Identidade estável da origem (``note:<id>``, ``bullet:<id>``, ``movie:<id>``…).
        corpus: ``"biblioteca"`` ou ``"operacional"``.
        domain: Domínio (``biblioteca``, ``caderno``, ``diario``, ``filmes``…).
        grupo: Grupo do exportador (falha de um grupo não apaga o que é dos outros).
        content_hash: SHA-256 da origem; mudou → reindexa.
        pedacos: Pedaços prontos.
        title/path/note_id/space/doc_date: Metadados gravados em cada pedaço.
        meta: Metadados do frontmatter (``tema``, ``autor``, ``url``…).
        tags: Tags do documento.
        avisos: Problemas que não impedem a indexação (BOM, YAML inválido).
    """

    source_ref: str
    corpus: str
    domain: str
    grupo: str
    content_hash: str
    pedacos: list
    title: str = ""
    path: str | None = None
    note_id: str | None = None
    space: str = "personal"
    doc_date: date | None = None
    meta: dict = field(default_factory=dict)
    tags: list = field(default_factory=list)
    avisos: list = field(default_factory=list)


# ─── Decisão: que nota entra e onde (PURO) ─────────────────────────────────────────────────────────────────

def _sob(path: str, pasta: str) -> bool:
    """``path`` está dentro de ``pasta`` (comparação sem diferenciar maiúsculas)?

    Example:
        >>> _sob("90 Sistema/Tags.md", "90 sistema"), _sob("90 Sistemas/x.md", "90 Sistema")
        (True, False)
    """
    p, f = path.lower(), pasta.strip("/").lower()
    return p == f or p.startswith(f + "/")


def classificar_nota(path: str, space: str, tem_entidade: bool, rag_folders: tuple[str, ...] | None = None,
                     caderno_excluidas: tuple[str, ...] | None = None, modelos: str | None = None) -> tuple[str, str] | None:
    """Decidir se uma nota entra no índice e como: ``(corpus, domain)`` ou ``None`` (fica de fora).

    Args:
        path: Caminho da nota no Cofre (``Pasta/Nota.md``).
        space: Espaço efetivo da pasta (``personal`` ou ``work``).
        tem_entidade: A nota está ligada a um item de agente (``kurisu_note_entities``).
        rag_folders: Pastas de conhecimento (padrão: ``vault_layout.rag_folders()``).
        caderno_excluidas: Prefixos (com ``/``) que o ``caderno`` ignora (padrão: ``vault_layout.caderno_excluded()``).
        modelos: Pasta de modelos (padrão: ``vault_layout.folder("modelos")``).

    Returns:
        ``("biblioteca", domínio)`` para pasta de conhecimento, ``("operacional", "caderno")`` para nota pessoal solta,
        ``None`` quando a nota não deve ser indexada.

    Example:
        >>> classificar_nota("40 Biblioteca/Artigos/X.md", "personal", False, ("40 Biblioteca",), (), "Modelos")
        ('biblioteca', 'biblioteca')
        >>> classificar_nota("90 Sistema/Tags.md", "personal", False, ("40 Biblioteca",), (), "Modelos") is None
        True
        >>> classificar_nota("Filmes/Duna.md", "personal", True, ("40 Biblioteca",), (), "Modelos") is None
        True
        >>> classificar_nota("Ideias/solta.md", "personal", False, ("40 Biblioteca",), ("40 Biblioteca/",), "Modelos")
        ('operacional', 'caderno')
        >>> classificar_nota("40 Biblioteca/X.md", "work", False, ("40 Biblioteca",), (), "Modelos") is None
        True
    """
    rag = rag_folders if rag_folders is not None else vault_layout.rag_folders()
    excl = caderno_excluidas if caderno_excluidas is not None else vault_layout.caderno_excluded()
    pasta_modelos = modelos if modelos is not None else vault_layout.folder("modelos")

    # 1. Bloqueios de privacidade e ruído (arquivos de sistema na raiz, espaço work e pastas bloqueadas).
    if "/" not in path and path.lower() in ARQUIVOS_RAIZ_BLOQUEADOS:
        return None
    if space == "work" or is_private(path) or any(_sob(path, b) for b in (*BLOQUEADAS, pasta_modelos)):
        return None
    # 2. Pastas configuradas como conhecimento entram no corpus `biblioteca`.
    for pasta in rag:
        if _sob(path, pasta):
            return "biblioteca", DOMINIO_POR_PASTA.get(pasta.strip("/").lower(), "biblioteca")
    # 3. Notas ligadas a entidades são indexadas junto do item do agente (evita duplicação no caderno).
    if tem_entidade or any(path.lower().startswith(p.lower()) for p in excl):
        return None
    return "operacional", "caderno"


# ─── Fichas de itens dos agentes (PURO) ────────────────────────────────────────────────────────────────────

def _linhas(*pares: tuple[str, object]) -> str:
    """``[("Nota", 4.5), ("Ano", None)]`` → ``"Nota: 4.5"`` (só o que tem valor; listas viram ``a, b``).

    Example:
        >>> _linhas(("Nota", 4.5), ("Ano", None), ("Gêneros", ["a", "b"]), ("Vazio", ""))
        'Nota: 4.5\\nGêneros: a, b'
    """
    saida = []
    for rotulo, valor in pares:
        if isinstance(valor, (list, tuple)):
            valor = ", ".join(str(v) for v in valor if v)
        if valor is None or valor == "" or valor is False:
            continue
        saida.append(f"{rotulo}: {valor}")
    return "\n".join(saida)


def ficha_filme(r: dict) -> str:
    """Ficha de um filme da Akane (sem anotações: elas vêm da nota ligada ou de ``notes``)."""
    return _linhas(("Filme", r.get("title")), ("Ano", r.get("year")), ("Direção", r.get("director")),
                   ("Gêneros", r.get("genres")), ("Situação", r.get("status")), ("Nota (0 a 5)", r.get("rating")),
                   ("Curtiu", "sim" if r.get("liked") else None), ("Vezes que assistiu", r.get("times_watched") or None),
                   ("Última sessão", r.get("last_watched_date")), ("Tags", r.get("tags")), ("Sinopse", r.get("overview")))


def ficha_livro(r: dict) -> str:
    """Ficha de um livro da Frieren."""
    return _linhas(("Livro", r.get("title")), ("Autor", r.get("author")), ("Gênero", r.get("genre")),
                   ("Ano", r.get("published_year")), ("Situação", r.get("status")), ("Nota", r.get("rating")),
                   ("Começou em", r.get("date_started")), ("Terminou em", r.get("date_finished")),
                   ("Sobre o livro", r.get("description")))


def ficha_anime(r: dict) -> str:
    """Ficha de um anime da Marin."""
    return _linhas(("Anime", r.get("title")), ("Título em inglês", r.get("title_english")), ("Estúdio", r.get("studio")),
                   ("Formato", r.get("media_type")), ("Temporada", r.get("season")), ("Situação", r.get("status")),
                   ("Nota (0 a 10)", r.get("score")), ("Episódios vistos", r.get("episodes_watched")),
                   ("Episódios no total", r.get("episodes_total")), ("Gêneros", r.get("genres")), ("Tags", r.get("tags")),
                   ("Começou em", r.get("date_started")), ("Terminou em", r.get("date_finished")), ("Sinopse", r.get("overview")))


def ficha_serie(r: dict) -> str:
    """Ficha de uma série da Mai."""
    return _linhas(("Série", r.get("title")), ("Rede", r.get("network")), ("Exibição", r.get("series_status")),
                   ("Situação", r.get("status")), ("Nota", r.get("rating")), ("Temporadas", r.get("seasons_count")),
                   ("Episódios vistos", r.get("episodes_watched")), ("Episódios no total", r.get("episodes_count")),
                   ("Gêneros", r.get("genres")), ("Tags", r.get("tags")), ("Começou em", r.get("date_started")),
                   ("Terminou em", r.get("date_finished")), ("Sinopse", r.get("overview")))


def ficha_pessoa(r: dict) -> str:
    """Ficha de uma pessoa da Komi — sem telefone, e-mail ou redes sociais (privacidade)."""
    return _linhas(("Pessoa", r.get("name")), ("Relação", r.get("relationship")), ("Categoria", r.get("category")),
                   ("Cidade", r.get("city")))


def texto_financas(mes: date, linhas: list[tuple[str, str, float, int]]) -> str:
    """Resumo mensal da Nami: total e por categoria, de despesas e receitas.

    Args:
        mes: Primeiro dia do mês.
        linhas: ``(tipo, categoria, total, quantidade)`` com tipo ``despesa`` ou ``receita``.

    Returns:
        Texto em português pronto para indexar.

    Example:
        >>> print(texto_financas(date(2026, 11, 1), [("despesa", "Mercado", 800.0, 12), ("despesa", "Lazer", 200.5, 3), ("receita", "Salário", 5000.0, 1)]))
        Finanças de 2026-11:
        Despesas no mês: R$ 1000,50
        • Mercado: R$ 800,00 (12 lançamentos)
        • Lazer: R$ 200,50 (3 lançamentos)
        Receitas no mês: R$ 5000,00
        • Salário: R$ 5000,00 (1 lançamentos)
    """
    def brl(v: float) -> str:
        """Formata um valor em reais no padrão brasileiro (``R$ 12,50``)."""
        return f"R$ {v:.2f}".replace(".", ",")

    saida = [f"Finanças de {mes:%Y-%m}:"]
    for tipo, rotulo in (("despesa", "Despesas"), ("receita", "Receitas")):
        itens = sorted((l for l in linhas if l[0] == tipo), key=lambda l: -l[2])
        if not itens:
            continue
        saida.append(f"{rotulo} no mês: {brl(sum(i[2] for i in itens))}")
        saida.extend(f"• {i[1]}: {brl(i[2])} ({i[3]} lançamentos)" for i in itens)
    return "\n".join(saida)


# ─── Exportadores (leem o banco) ───────────────────────────────────────────────────────────────────────────

def _dicts(cur) -> list[dict]:
    """Linhas do último ``execute`` como dicionários (independe do tipo de cursor)."""
    nomes = [d[0] for d in cur.description]
    return [dict(zip(nomes, r if not isinstance(r, dict) else r.values())) for r in cur.fetchall()]


def _colunas(cur, tabela: str) -> set[str]:
    """Colunas que uma tabela tem (para tolerar bancos em versões diferentes)."""
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s", (tabela,))
    return {r[0] for r in cur.fetchall()}


def _espacos_das_pastas(cur) -> dict[str, str]:
    """``{pasta: espaço}`` das pastas com espaço escolhido (``kurisu_folder_prefs``)."""
    cur.execute("SELECT path, space FROM kurisu_folder_prefs WHERE space IS NOT NULL")
    return {r[0]: r[1] for r in cur.fetchall()}


def exportar_notas(cur) -> list[Documento]:
    """Notas do Cofre → documentos (biblioteca/temas/notas/wiki e caderno).

    Args:
        cur: Cursor somente leitura.

    Returns:
        Um ``Documento`` por nota que passa em ``classificar_nota`` e tem conteúdo.
    """
    espacos = _espacos_das_pastas(cur)
    cur.execute(
        """
        SELECT n.id, n.path, n.folder, n.title, n.body_md,
               (n.updated_at AT TIME ZONE 'America/Sao_Paulo')::date,
               EXISTS (SELECT 1 FROM kurisu_note_entities e WHERE e.note_id = n.id)
        FROM kurisu_notes n
        WHERE n.deleted_at IS NULL AND btrim(n.body_md) <> ''
        ORDER BY n.path
        """
    )
    docs: list[Documento] = []
    # Ignora notas curtas demais para formar um pedaço útil e descarta doc_date na biblioteca (atemporal).
    for note_id, path, folder, title, body, dia, tem_ent in cur.fetchall():
        space = rules.effective_space(folder or "", espacos)
        decisao = classificar_nota(path, space, bool(tem_ent))
        if decisao is None:
            continue
        corpus, domain = decisao
        meta, corpo, avisos = parser.ler_nota(body)
        titulo = meta.get("titulo") or title
        if len(corpo.strip()) < chunker.MIN_CHARS:
            continue
        pedacos = chunker.cortar_nota(corpo, titulo, path, meta.get("tema"))
        if not pedacos:
            continue
        docs.append(Documento(
            source_ref=f"note:{note_id}", corpus=corpus, domain=domain,
            grupo="notas", content_hash=parser.hash_conteudo(path, titulo, body), pedacos=pedacos,
            title=titulo, path=path, note_id=note_id, space=space,
            doc_date=None if corpus == "biblioteca" else dia,
            meta=meta, tags=meta.get("tags") or [], avisos=[f"{path}: {a}" for a in avisos],
        ))
    return docs


def _doc_operacional(memdoc, rotulo: str) -> Documento:
    """``MemoryDoc`` (diário/tarefas) → ``Documento`` com um ou poucos pedaços."""
    header = f"{rotulo} | {memdoc.doc_date.isoformat()}"
    return Documento(
        source_ref=memdoc.source_ref, corpus="operacional", domain=memdoc.domain, grupo=memdoc.domain,
        content_hash=parser.hash_conteudo(memdoc.texto), pedacos=chunker.pedacos_simples(memdoc.texto, header),
        title=header, doc_date=memdoc.doc_date, tags=[memdoc.domain],
    )


def exportar_diario(cur) -> list[Documento]:
    """Bullets do diário da Violet → documentos (reaproveita ``memory.exporters.export_diario``).

    "Não ditos" e cartas NÃO são lidos: só ``journal_bullets``.
    """
    return [d for d in (_doc_operacional(m, "Diário") for m in memoria.export_diario(cur, None)) if d.pedacos]


def exportar_tarefas(cur) -> list[Documento]:
    """Resumo diário de tarefas concluídas da Kaguya → documentos (reaproveita ``memory.exporters.export_tarefas``)."""
    return [d for d in (_doc_operacional(m, "Tarefas concluídas") for m in memoria.export_tarefas(cur, None)) if d.pedacos]


def _notas_das_entidades(cur, entity_type: str, espacos: dict[str, str]) -> dict[str, tuple]:
    """``{entity_id: (note_id, path, corpo_sem_yaml)}`` das notas ligadas a itens de um tipo (só as ativas e pessoais)."""
    cur.execute(
        """
        SELECT e.entity_id, n.id, n.path, n.folder, n.body_md
        FROM kurisu_note_entities e JOIN kurisu_notes n ON n.id = e.note_id
        WHERE e.entity_type = %s AND n.deleted_at IS NULL
        """,
        (entity_type,),
    )
    saida: dict[str, tuple] = {}
    for entity_id, note_id, path, folder, body in cur.fetchall():
        if rules.effective_space(folder or "", espacos) == "work" or is_private(path):
            continue
        _, corpo, _ = parser.ler_nota(body)
        # O "# Título" da nota é o próprio item: sai, para não duplicar o nome no meio da ficha.
        saida[str(entity_id)] = (note_id, path, re.sub(r"^\s*#\s+.*\n?", "", mdparse.strip_frontmatter(corpo), count=1))
    return saida


# (domínio, tipo da entidade, SQL do item, função da ficha, campo das anotações soltas do item)
_MIDIA: list[tuple[str, str, str, Callable[[dict], str], str]] = [
    ("filmes", "movie",
     "SELECT id, title, year, director, genres, overview, status, rating, liked, tags, notes, last_watched_date, times_watched, "
     "(updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia FROM movies WHERE COALESCE(deleted, FALSE) = FALSE",
     ficha_filme, "notes"),
    ("livros", "book",
     "SELECT id, title, author, genre, published_year, status, rating, date_started, date_finished, description, notes, "
     "(updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia FROM books WHERE COALESCE(deleted, FALSE) = FALSE",
     ficha_livro, "notes"),
    ("animes", "anime",
     "SELECT id, title, title_english, studio, media_type, season, status, score, episodes_watched, episodes_total, genres, tags, "
     "date_started, date_finished, overview, notes, (updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia "
     "FROM anime WHERE NOT deleted",
     ficha_anime, "notes"),
    ("series", "series",
     "SELECT id, title, network, series_status, status, rating, seasons_count, episodes_watched, episodes_count, genres, tags, "
     "date_started, date_finished, overview, notes, (updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia "
     "FROM series WHERE NOT deleted",
     ficha_serie, "notes"),
]


def _documento_de_item(domain: str, etype: str, item: dict, ficha: str, nota: tuple | None, campo_notas: str) -> Documento | None:
    """Juntar a ficha do item + a nota ligada (ou as anotações soltas) num único documento, sem duplicar."""
    titulo = str(item.get("title") or item.get("name") or "").strip()
    if not titulo:
        return None
    anotacoes = nota[2] if nota else (item.get(campo_notas) or "")
    corpo = f"## Ficha\n{ficha}\n"
    if anotacoes.strip():
        # A nota ligada já vem em seções (## Resenha, ## Sessões…); texto solto vira "Anotações".
        corpo += ("\n" + anotacoes.strip()) if nota else f"\n## Anotações\n{anotacoes.strip()}\n"
    caminho = nota[1] if nota else f"{domain}/{titulo}"
    pedacos = chunker.cortar_nota(corpo, titulo, caminho)
    if not pedacos:
        return None
    return Documento(
        source_ref=f"{etype}:{item['id']}", corpus="operacional", domain=domain, grupo=domain,
        content_hash=parser.hash_conteudo(domain, titulo, corpo), pedacos=pedacos,
        title=titulo, path=caminho if nota else None, note_id=nota[0] if nota else None,
        doc_date=item.get("dia"), tags=[domain],
    )


def exportar_midia(cur, dominio: str) -> list[Documento]:
    """Itens de um agente de mídia (filmes, livros, animes, séries) + a nota ligada → um documento por item.

    Args:
        cur: Cursor somente leitura.
        dominio: ``filmes`` | ``livros`` | ``animes`` | ``series``.

    Returns:
        Documentos (ficha estruturada + resenha/sessões da nota, num registro só).

    Raises:
        KeyError: Domínio desconhecido.
    """
    espacos = _espacos_das_pastas(cur)
    domain, etype, sql, ficha_fn, campo = next(m for m in _MIDIA if m[0] == dominio)
    notas = _notas_das_entidades(cur, etype, espacos)
    cur.execute(sql)
    docs = []
    for item in _dicts(cur):
        d = _documento_de_item(domain, etype, item, ficha_fn(item), notas.get(str(item["id"])), campo)
        if d:
            docs.append(d)
    return docs


def exportar_pessoas(cur) -> list[Documento]:
    """Pessoas da Komi (só as de espaço Pessoal/Ambos) + a nota ligada → um documento por pessoa."""
    espacos = _espacos_das_pastas(cur)
    # Tolera bancos antigos sem a coluna `context` em `people` antes de aplicar o filtro de espaço.
    colunas = _colunas(cur, "people")
    filtro_espaco = " AND COALESCE(context, 'personal') <> 'work'" if "context" in colunas else ""
    cur.execute(
        "SELECT id, name, relationship, category, city, notes, (updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia "
        f"FROM people WHERE COALESCE(deleted, FALSE) = FALSE{filtro_espaco}"
    )
    notas = _notas_das_entidades(cur, "person", espacos)
    docs = []
    for pessoa in _dicts(cur):
        d = _documento_de_item("pessoas", "person", pessoa, ficha_pessoa(pessoa), notas.get(str(pessoa["id"])), "notes")
        if d:
            docs.append(d)
    return docs


def exportar_financas(cur) -> list[Documento]:
    """Resumo mensal de despesas e receitas por categoria da Nami (sem descrição de lançamento, conta ou cartão).

    O código da Nami grava ``tipo`` com inicial maiúscula (``Despesa``/``Receita``); o ``LOWER`` abaixo
    é necessário porque a comparação do Postgres diferencia maiúsculas — sem ele o resumo saía vazio.
    """
    cur.execute(
        """
        SELECT date_trunc('month', data)::date AS mes, LOWER(tipo), categoria, SUM(valor), COUNT(*)
        FROM transactions
        WHERE COALESCE(deleted, FALSE) = FALSE AND LOWER(tipo) IN ('despesa', 'receita')
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
        """
    )
    # Agrupa despesas e receitas por mês para gerar um documento resumido por competência.
    por_mes: dict[date, list] = {}
    for mes, tipo, categoria, total, qtd in cur.fetchall():
        por_mes.setdefault(mes, []).append((tipo, categoria, float(total), int(qtd)))
    docs = []
    for mes, linhas in por_mes.items():
        texto = texto_financas(mes, linhas)
        docs.append(Documento(
            source_ref=f"financas-mes:{mes:%Y-%m}", corpus="operacional", domain="financas", grupo="financas",
            content_hash=parser.hash_conteudo(texto), pedacos=chunker.pedacos_simples(texto, f"Finanças | {mes:%Y-%m}"),
            title=f"Finanças {mes:%Y-%m}", doc_date=mes, tags=["financas"],
        ))
    return [d for d in docs if d.pedacos]


def exportar_flashcards(cur) -> list[Documento]:
    """Notas dos baralhos com ``rag_indexed`` → documentos (ver ``agents.kurisu.cards.rag_exporter``)."""
    # Import tardio: o exportador dos cards usa o ``Documento`` deste módulo.
    from agents.kurisu.cards import rag_exporter

    return rag_exporter.exportar_flashcards(cur)


#: Domínios em que o usuário escolhe o que sai do índice (apagar ou desmarcar baralho): a trava de 50% do
#: indexador não vale para eles, senão o conteúdo retirado continuaria aparecendo na busca.
DOMINIOS_SEM_TRAVA = frozenset({"flashcards"})


#: Grupo → (domínios que produz, função). O indexador roda cada grupo isolado (savepoint) e só apaga o que é de grupo que deu certo.
GRUPOS: dict[str, tuple[tuple[str, ...], Callable]] = {
    "notas": (DOMINIOS_NOTAS, exportar_notas),
    "diario": (("diario",), exportar_diario),
    "tarefas": (("tarefas",), exportar_tarefas),
    "filmes": (("filmes",), lambda cur: exportar_midia(cur, "filmes")),
    "livros": (("livros",), lambda cur: exportar_midia(cur, "livros")),
    "animes": (("animes",), lambda cur: exportar_midia(cur, "animes")),
    "series": (("series",), lambda cur: exportar_midia(cur, "series")),
    "pessoas": (("pessoas",), exportar_pessoas),
    "financas": (("financas",), exportar_financas),
    "flashcards": (("flashcards",), exportar_flashcards),
}
