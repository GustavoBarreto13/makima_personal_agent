"""Estatísticas e grafo do Caderno (spec 080, fechamento).

Estatísticas no contrato ``StatsPayload`` do Design System (mesmo padrão da Komi) e o grafo de notas
(local de uma nota e global). Regras de correção do padrão (webapp/docs/DESIGN_SYSTEM.md):

  - datas SEMPRE no fuso America/Sao_Paulo — nunca ``CURRENT_DATE`` nem ``date.today()``;
  - notas na lixeira ficam fora da conta;
  - o ano em andamento compara com o MESMO trecho do ano anterior;
  - sequências em dias corridos; a atual vale até ontem;
  - o que veio do espelho Git (``last_source = 'git'``) não conta como escrita: importar o vault do Obsidian
    não pode virar "1.044 notas criadas hoje".

Usage:
    from agents.kurisu.notes.tools_stats import get_stats_payload, get_graph
    get_stats_payload(2026)
    get_graph()                      # global
    get_graph(note_id="...", depth=2)  # em volta de uma nota
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from agents.kurisu.notes import rules, vault_layout
from agents.kurisu.notes.tools import _cursor, _err, _space_folders
from agents.komi.tools_stats import MESES, compute_streaks, period_bounds

# Quantas notas/arestas o grafo devolve no máximo (o desenho fica ilegível e pesado acima disso).
GRAPH_MAX_NODES = 400
GRAPH_MAX_TAGS = 150
# Máximo de "saltos" a partir da nota central no grafo local (mais que isso vira o grafo inteiro).
GRAPH_MAX_DEPTH = 3
# Quantos itens cada ranking (mais linkadas, tags, pastas...) mostra.
RANK_SIZE = 8


def today_sp() -> date:
    """Hoje no fuso America/Sao_Paulo."""
    # `rules.SP` é o fuso de São Paulo; nunca date.today(), que seria UTC no container.
    return datetime.now(rules.SP).date()


def build_stats_payload(
    *,
    year: int,
    month: int | None,
    today: date,
    totals: dict,
    prev_totals: dict,
    daily: list[dict],
    snapshot: dict,
    rankings: dict[str, dict],
    longest: dict | None,
    first_year: int | None = None,
) -> dict:
    """Montar o ``StatsPayload`` a partir de números já consultados — função pura, sem banco.

    Args:
        year: Ano pedido.
        month: Mês 1–12 ou ``None`` (ano inteiro).
        today: Hoje no fuso local.
        totals: ``{notes, words}`` escritos no período.
        prev_totals: O mesmo, para o trecho equivalente do ano anterior.
        daily: ``[{date, value}]`` de atividade (notas criadas ou editadas) do ANO inteiro, só dias com atividade.
        snapshot: Retrato de hoje: ``{notes, orphans, links}``.
        rankings: ``{chave: {title, items: [{label, count}]}}``; chaves sem itens são omitidas.
        longest: Nota mais longa (``{title, words}``) ou ``None``.
        first_year: Ano da primeira nota (limite do seletor).

    Returns:
        O ``StatsPayload`` (sem a chave ``status``).

    Example:
        >>> p = build_stats_payload(year=2026, month=None, today=date(2026, 6, 1), totals={"notes": 2, "words": 90},
        ...     prev_totals={"notes": 0, "words": 0}, daily=[], snapshot={"notes": 5, "orphans": 1, "links": 3},
        ...     rankings={}, longest=None)
        >>> [k["key"] for k in p["kpis"]]
        ['notes_created', 'words', 'notes_total', 'orphans']
    """
    # Sem nada escrito no período anterior não há comparação: a tela esconde a variação.
    tem_anterior = (prev_totals["notes"] + prev_totals["words"]) > 0
    label = f"{MESES[month - 1]} de {year}" if month else str(year)
    label_ant = f"{MESES[month - 1]} de {year - 1}" if month else str(year - 1)

    def kpi(chave: str, rotulo: str, valor, anterior, **extra) -> dict:
        """Monta um KPI no formato do ``StatsPayload`` (valor, anterior quando existe, extras)."""
        return {"key": chave, "label": rotulo, "value": valor, "prev": anterior if tem_anterior else None, "decimals": 0, **extra}

    kpis = [
        kpi("notes_created", "Notas escritas", totals["notes"], prev_totals["notes"]),
        kpi("words", "Palavras escritas", totals["words"], prev_totals["words"]),
        {"key": "notes_total", "label": "Notas no Caderno", "value": snapshot["notes"], "prev": None, "decimals": 0},
        {"key": "orphans", "label": "Notas órfãs", "value": snapshot["orphans"], "prev": None, "decimals": 0},
    ]

    # Soma a atividade diária por mês; `d["date"][5:7]` é o "MM" do texto "AAAA-MM-DD".
    por_mes = [0] * 12
    for d in daily:
        por_mes[int(d["date"][5:7]) - 1] += int(d["value"])
    monthly = [{"month": m + 1, "value": por_mes[m]} for m in range(12)]

    # Recordes valem só para o período pedido (a série `daily` cobre o ano todo).
    inicio, fim, _, _ = period_bounds(year, month, today)
    no_periodo = [d for d in daily if inicio.isoformat() <= d["date"] <= fim.isoformat()]
    recordes: list[dict] = []
    if no_periodo:
        # Dia com mais atividade; a data desempata para o resultado ser sempre o mesmo.
        dia_top = max(no_periodo, key=lambda d: (d["value"], d["date"]))
        if dia_top["value"] > 1:
            recordes.append({"label": "Dia mais produtivo", "value": f"{dia_top['value']} notas",
                             "detail": f"{dia_top['date'][8:]}/{dia_top['date'][5:7]}/{dia_top['date'][:4]}"})
        seq = compute_streaks([d["date"] for d in no_periodo], today)
        if seq["best"] > 1:
            recordes.append({"label": "Maior sequência escrevendo", "value": f"{seq['best']} dias"})
        # Sequência atual só faz sentido quando o período vai até hoje.
        if seq["current"] > 1 and fim == today:
            recordes.append({"label": "Sequência atual", "value": f"{seq['current']} dias"})
    if longest:
        recordes.append({"label": "Nota mais longa", "value": longest["title"], "detail": f"{longest['words']} palavras"})
    if snapshot["links"]:
        recordes.append({"label": "Ligações entre notas", "value": str(snapshot["links"])})

    return {
        "period": {"year": year, "month": month, "label": label},
        "previous": {"label": label_ant} if tem_anterior else None,
        "kpis": kpis,
        "daily": daily,
        "monthly": monthly,
        "monthlyUnit": "notas",
        "distribution": [],
        # Rankings sem itens são omitidos (a tela não desenha cartão vazio).
        "rankings": {k: {"title": v["title"], "items": [{**i, "count": int(i["count"])} for i in v["items"]]}
                     for k, v in rankings.items() if v["items"]},
        "records": recordes,
        "first_year": min(first_year or year, year),
        "moments": [],
    }


# Notas escritas por gente: tudo o que não veio do espelho Git (a importação do vault não é "escrever").
# (`last_source` diz de onde veio a última gravação: "git" = importação do espelho do Obsidian.)
_ESCRITA = "n.deleted_at IS NULL AND n.last_source <> 'git'"
# Converte um instante para o DIA LOCAL de São Paulo; `%s` é trocado pelo nome da coluna (ex.: _DIA % 'n.created_at').
_DIA = "(%s AT TIME ZONE 'America/Sao_Paulo')::date"


def _in(alias: str, folders: list[str] | None) -> str:
    """Trecho SQL do filtro de espaço (``folders`` = pastas do espaço; ``None`` = sem filtro). Parâmetro ``%(sp)s``."""
    # Sem pastas (None) = sem filtro de espaço; com pastas, restringe às notas dessas pastas.
    return "" if folders is None else f" AND {alias}.folder = ANY(%(sp)s)"


def _totais(cur, inicio: date, fim: date, folders: list[str] | None = None) -> dict:
    """Notas e palavras escritas num intervalo (dias locais de São Paulo)."""
    cur.execute(
        f"SELECT COUNT(*) AS notas, COALESCE(SUM(n.word_count), 0) AS palavras FROM kurisu_notes n "
        f"WHERE {_ESCRITA}{_in('n', folders)} AND {_DIA % 'n.created_at'} BETWEEN %(a)s AND %(b)s",
        {"a": inicio, "b": fim, "sp": folders},
    )
    r = cur.fetchone()
    return {"notes": int(r["notas"]), "words": int(r["palavras"])}


def get_stats_payload(year: int = 0, month: int | None = None, space: str | None = None) -> dict:
    """Estatísticas do Caderno de um ano (ou de um mês dele) no contrato ``StatsPayload``.

    Args:
        year: Ano (0 = ano corrente em America/Sao_Paulo).
        month: Mês 1–12 para fechar o foco num mês; ``None`` = ano inteiro.
        space: ``'personal'``/``'work'`` conta só as notas das pastas daquele espaço; ``'all'``/vazio = tudo.

    Returns:
        ``{"status": "ok", **StatsPayload}`` ou ``{"status": "error", "message": ...}``.
    """
    # Hoje e ano padrão sempre no fuso de São Paulo.
    hoje = today_sp()
    year = year or hoje.year
    if month is not None and not 1 <= month <= 12:
        return _err("month deve estar entre 1 e 12")
    inicio, fim, ini_ant, fim_ant = period_bounds(year, month, hoje)
    # As notas do dia antigas (o recurso saiu em jan/2027) ficam fora da conta de órfãs: elas raramente têm ligação.
    daily_folder = vault_layout.folder("diario")
    with _cursor() as cur:
        fl = _space_folders(cur, space)
        sp = {"sp": fl}
        totals, prev_totals = _totais(cur, inicio, fim, fl), _totais(cur, ini_ant, fim_ant, fl)

        # Atividade do ano: uma ocorrência por nota e dia em que foi criada ou editada.
        cur.execute(
            f"""
            SELECT dia::text AS dia, COUNT(*) AS n FROM (
                SELECT DISTINCT n.id, {_DIA % 'n.created_at'} AS dia FROM kurisu_notes n WHERE {_ESCRITA}{_in('n', fl)}
                UNION
                SELECT DISTINCT n.id, {_DIA % 'n.updated_at'} AS dia FROM kurisu_notes n WHERE {_ESCRITA}{_in('n', fl)}
            ) t WHERE dia BETWEEN %(a)s AND %(b)s GROUP BY dia ORDER BY dia
            """,
            {"a": date(year, 1, 1), "b": date(year, 12, 31), **sp},
        )
        daily = [{"date": r["dia"], "value": int(r["n"])} for r in cur.fetchall()]

        # Retrato de hoje: totais, ligações e órfãs (sem ligação nenhuma, nem entrando nem saindo).
        cur.execute(f"SELECT COUNT(*) AS n FROM kurisu_notes n WHERE n.deleted_at IS NULL{_in('n', fl)}", sp)
        total = int(cur.fetchone()["n"])
        cur.execute(
            f"""
            SELECT COUNT(*) AS n FROM kurisu_note_links l
            JOIN kurisu_notes s ON s.id = l.source_id AND s.deleted_at IS NULL{_in('s', fl)}
            JOIN kurisu_notes t ON t.id = l.target_id AND t.deleted_at IS NULL{_in('t', fl)}
            WHERE l.source_id <> l.target_id
            """,
            sp,
        )
        ligacoes = int(cur.fetchone()["n"])
        # Trecho SQL reaproveitado para contar e listar as órfãs: nota viva, fora da pasta do dia,
        # sem ligação entrando nem saindo (ligação para si mesma não conta).
        orfas_sql = f"""
            FROM kurisu_notes n
            WHERE n.deleted_at IS NULL AND n.folder NOT LIKE %(daily)s{_in('n', fl)}
              AND NOT EXISTS (SELECT 1 FROM kurisu_note_links l JOIN kurisu_notes s ON s.id = l.source_id AND s.deleted_at IS NULL{_in('s', fl)}
                              WHERE l.target_id = n.id AND l.source_id <> n.id)
              AND NOT EXISTS (SELECT 1 FROM kurisu_note_links l JOIN kurisu_notes t ON t.id = l.target_id AND t.deleted_at IS NULL{_in('t', fl)}
                              WHERE l.source_id = n.id AND l.target_id <> n.id)
        """
        cur.execute(f"SELECT COUNT(*) AS n {orfas_sql}", {"daily": daily_folder + "%", **sp})
        orfas = int(cur.fetchone()["n"])
        cur.execute(
            f"SELECT n.title, {_DIA % 'NOW()'} - {_DIA % 'n.updated_at'} AS dias {orfas_sql} ORDER BY n.updated_at, n.title LIMIT %(k)s",
            {"daily": daily_folder + "%", "k": RANK_SIZE, **sp},
        )
        # "Parada há N dias" = hoje − dia da última edição, ambos no dia local.
        mais_paradas = [{"label": r["title"], "count": int(r["dias"])} for r in cur.fetchall()]

        cur.execute(
            f"""
            SELECT t.title AS label, COUNT(DISTINCT l.source_id) AS count
            FROM kurisu_note_links l
            JOIN kurisu_notes t ON t.id = l.target_id AND t.deleted_at IS NULL{_in('t', fl)}
            JOIN kurisu_notes s ON s.id = l.source_id AND s.deleted_at IS NULL{_in('s', fl)}
            WHERE l.source_id <> l.target_id
            GROUP BY t.id, t.title ORDER BY count DESC, t.title LIMIT %(k)s
            """,
            {"k": RANK_SIZE, **sp},
        )
        mais_linkadas = [dict(r) for r in cur.fetchall()]

        cur.execute(
            f"""
            SELECT g.tag AS label, COUNT(*) AS count FROM kurisu_note_tags g
            JOIN kurisu_notes n ON n.id = g.note_id AND n.deleted_at IS NULL{_in('n', fl)}
            GROUP BY g.tag ORDER BY count DESC, g.tag LIMIT %(k)s
            """,
            {"k": RANK_SIZE, **sp},
        )
        tags = [{"label": "#" + r["label"], "count": r["count"]} for r in cur.fetchall()]

        cur.execute(
            f"SELECT n.folder AS label, COUNT(*) AS count FROM kurisu_notes n WHERE n.deleted_at IS NULL{_in('n', fl)} "
            "GROUP BY n.folder ORDER BY count DESC, n.folder LIMIT %(k)s",
            {"k": RANK_SIZE, **sp},
        )
        pastas = [{"label": r["label"] or "Raiz", "count": r["count"]} for r in cur.fetchall()]

        cur.execute(f"SELECT n.title, n.word_count FROM kurisu_notes n WHERE n.deleted_at IS NULL{_in('n', fl)} ORDER BY n.word_count DESC, n.title LIMIT 1", sp)
        r = cur.fetchone()
        # Nota sem palavras não vira "mais longa".
        longest = {"title": r["title"], "words": int(r["word_count"])} if r and r["word_count"] else None

        cur.execute(f"SELECT MIN(EXTRACT(YEAR FROM {_DIA % 'created_at'}))::int AS ano FROM kurisu_notes n WHERE {_ESCRITA}{_in('n', fl)}", sp)
        # Ano da primeira nota escrita: limite inferior do seletor de ano da tela.
        primeiro = cur.fetchone()["ano"]

    payload = build_stats_payload(
        year=year, month=month, today=hoje, totals=totals, prev_totals=prev_totals, daily=daily,
        snapshot={"notes": total, "orphans": orfas, "links": ligacoes},
        rankings={
            "linked": {"title": "Notas mais linkadas (notas que apontam para elas)", "items": mais_linkadas},
            "stale_orphans": {"title": "Órfãs paradas há mais tempo (dias)", "items": mais_paradas},
            "tags": {"title": "Tags mais usadas", "items": tags},
            "folders": {"title": "Pastas com mais notas", "items": pastas},
        },
        longest=longest, first_year=primeiro,
    )
    return {"status": "ok", **payload}


# ── grafo ────────────────────────────────────────────────────────────────────────────────────────────────────


def build_graph(notes: list[dict], edges: list[tuple[str, str]], *, center: str | None = None, depth: int = 1,
                limit: int = GRAPH_MAX_NODES, mode: str = "notes",
                tags: tuple[tuple[str, str], ...] = (), tag: str | None = None,
                include_isolated: bool = False) -> dict:
    """Montar o grafo (função pura): nós com grau, arestas únicas e o recorte pedido.

    Sem ``center``: as ``limit`` notas mais ligadas (empate: título). Com ``center``: a nota e os vizinhos até
    ``depth`` saltos (qualquer direção), cortado em ``limit`` pelos mais ligados.

    Args:
        notes: ``[{id, title, folder}]`` das notas ativas.
        edges: ``[(origem, destino)]``; pares repetidos, autoligações e pontas desconhecidas são ignorados.
        center: Id da nota central (grafo local).
        depth: Saltos a partir do centro (1 a ``GRAPH_MAX_DEPTH``).
        include_isolated: Inclui notas sem ligações no recorte global de uma pasta.
        limit: Máximo de notas. Tags têm orçamento próprio.
        mode: notes (citações), tags (associações) ou all (ambas).
        tags: Pares (nota, tag sem cerquilha).
        tag: Tag central, alternativa a center. Junta as notas das subtags, como a lista.

    Returns:
        ``{nodes: [{id, title, folder, degree, center}], edges: [{source, target}], truncated}``.

    Example:
        >>> g = build_graph([{"id": "a", "title": "A", "folder": ""}, {"id": "b", "title": "B", "folder": ""}], [("a", "b"), ("a", "b")])
        >>> len(g["edges"]), g["nodes"][0]["degree"]
        (1, 1)
    """
    # Índice por id para achar a nota de cada ponta da aresta rapidamente.
    por_id = {n["id"]: n for n in notes}
    vistas: set[tuple[str, str]] = set()
    arestas: list[tuple[str, str]] = []
    # Limpa as arestas: ignora autoligação, ponta desconhecida e par repetido.
    for a, b in (edges if mode != "tags" else ()):
        if a == b or a not in por_id or b not in por_id or (a, b) in vistas:
            continue
        vistas.add((a, b))
        arestas.append((a, b))
    # Grau = quantas ligações a nota tem (nos dois sentidos); `vizinhos` serve ao grafo local.
    grau: dict[str, int] = {}
    vizinhos: dict[str, set[str]] = {}
    for a, b in arestas:
        grau[a] = grau.get(a, 0) + 1
        grau[b] = grau.get(b, 0) + 1
        vizinhos.setdefault(a, set()).add(b)
        vizinhos.setdefault(b, set()).add(a)

    # Índice bipartido. Uma tag popular não precisa gerar N² pares de notas.
    membros: dict[str, set[str]] = {}
    assuntos: dict[str, set[str]] = {}
    if mode != "notes":
        for nid, nome in tags:
            if nid not in por_id:
                continue
            # A tag central vale também para quem só tem uma subtag dela (#curso junta #curso/calculo), igual ao filtro
            # da lista (`tools._where_notes`). A barra no fim evita confundir "curso" com "cursorio".
            for t in ({nome, tag} if tag and nome.startswith(tag + "/") else {nome}):
                membros.setdefault(t, set()).add(nid)
                assuntos.setdefault(nid, set()).add(t)
        for nid, nomes in assuntos.items():
            grau[nid] = grau.get(nid, 0) + len(nomes)

    # Uma tag compartilhada equivale a um salto entre notas. Expandir cada tag uma vez.
    dist = {}
    if center is not None or tag is not None:
        fronteira = {center} if center is not None else membros.get(tag, set())
        inicio = 0 if center is not None else 1
        expandidas = set()
        for nivel in range(inicio, max(1, min(depth, GRAPH_MAX_DEPTH)) + 1):
            dist.update(dict.fromkeys(fronteira, nivel))
            seguintes = {v for n in fronteira for v in vizinhos.get(n, ())}
            novas = {t for n in fronteira for t in assuntos.get(n, ())} - expandidas
            for t in novas:
                seguintes.update(membros[t])
            expandidas.update(novas)
            fronteira = seguintes - dist.keys()
        escolhidos = set(dist)
    else:
        escolhidos = set(por_id if include_isolated else grau)

    ordem = sorted(escolhidos, key=lambda i: (dist.get(i, 0), -grau.get(i, 0), por_id[i]["title"].lower(), i))
    manter = set(ordem[:limit])
    nomes = {t for n in manter for t in assuntos.get(n, ())}
    ranking = sorted(nomes, key=lambda t: (t != tag, center not in membros[t], -len(membros[t] & manter), t))
    visiveis = ranking[:GRAPH_MAX_TAGS]
    nodes = [{"id": i, "title": por_id[i]["title"], "folder": por_id[i]["folder"], "degree": grau.get(i, 0),
              "center": i == center, "kind": "note"} for i in ordem[:limit]]
    links = [{"source": a, "target": b, "kind": "link"} for a, b in arestas if a in manter and b in manter]
    for t in visiveis:
        nodes.append({"id": "tag:" + t, "title": "#" + t, "folder": "", "degree": len(membros[t]),
                      "center": t == tag, "kind": "tag"})
        links.extend({"source": n, "target": "tag:" + t, "kind": "tag"} for n in sorted(membros[t] & manter))
    return {"nodes": nodes, "edges": links, "truncated": len(ordem) > limit or len(ranking) > GRAPH_MAX_TAGS}


def get_graph(note_id: str | None = None, depth: int = 1, space: str | None = None,
              mode: str = "notes", tag: str | None = None, folder: str | None = None) -> dict:
    """Grafo de notas: global (as mais ligadas) ou local (em volta de ``note_id``).

    Args:
        folder: Pasta e descendentes. String vazia seleciona só a raiz.
        note_id: Nota central opcional.
        mode: notes, tags ou all.
        tag: Nome da tag central sem cerquilha; inclui as notas das subtags.
        depth: Saltos a partir da nota central (1 a 3).
        space: ``'personal'``/``'work'`` desenha só as notas (e ligações entre elas) daquele espaço. A nota central
            entra sempre, mesmo de outro espaço.

    Returns:
        ``{"status": "ok", nodes, edges, truncated, scope}`` ou erro se a nota não existe.
    """
    with _cursor() as cur:
        if tag is not None and (note_id is not None or mode == "notes"):
            return _err("Escolha uma tag sem nota central no modo Tudo ou Tags.")
        fl = _space_folders(cur, space)
        cur.execute("SELECT id, title, folder FROM kurisu_notes WHERE deleted_at IS NULL")
        notas = [dict(r) for r in cur.fetchall()]
        # Filtro de espaço: a nota central entra sempre, mesmo de outro espaço.
        if fl is not None:
            keep = set(fl)
            notas = [n for n in notas if n["folder"] in keep or n["id"] == note_id]
        if folder is not None:
            # Mesma abrangência do contador da árvore, sem confundir "Videos" com "Videos 2".
            notas = [n for n in notas if n["id"] == note_id or n["folder"] == folder
                     or (folder and n["folder"].startswith(folder + "/"))]
        if note_id is not None and not any(n["id"] == note_id for n in notas):
            return _err("Nota não encontrada.")
        arestas = []
        if mode != "tags":
            # build_graph descarta pontas fora das notas ativas do espaço.
            if folder is None:
                cur.execute("SELECT DISTINCT source_id, target_id FROM kurisu_note_links WHERE target_id IS NOT NULL")
            else:
                cur.execute("SELECT DISTINCT source_id, target_id FROM kurisu_note_links "
                            "WHERE source_id = ANY(%s) AND target_id IS NOT NULL", ([n["id"] for n in notas],))
            arestas = [(r["source_id"], r["target_id"]) for r in cur.fetchall()]
        tags = ()
        if mode != "notes":
            cur.execute("SELECT note_id, tag FROM kurisu_note_tags WHERE note_id = ANY(%s)", ([n["id"] for n in notas],))
            tags = tuple((r["note_id"], r["tag"]) for r in cur.fetchall())
    grafo = build_graph(notas, arestas, center=note_id, depth=depth, mode=mode, tags=tags, tag=tag,
                        include_isolated=folder is not None)
    return {"status": "ok", "scope": "local" if note_id or tag else "global", **grafo}
