"""Router do Makima Hub — endpoint agregador de stats dos 8 agentes.

Expõe `GET /api/hub/summary` (registrado em main.py sob o prefixo `/api/hub`),
que calcula 2 stats reais por agente para os 8 domínios da "Sala de Controle":
Nami, Frieren, Komi, Violet, Kaguya, Mai, Marin e Akane.

Princípios (spec 023 — REQ-11 a REQ-14):
- Cada agente é calculado em um `try/except` **isolado**: a falha de um agente
  retorna `None` para aquela chave, sem derrubar os outros 7 — a resposta é
  sempre HTTP 200 com as 8 chaves presentes.
- Todos os valores `stat.v` / `stat2.v` já vêm **formatados como string** — o
  frontend não faz nenhuma formatação de número (saldo "+R$ X.XXX", percentuais,
  "X.X★", "X.X/sem", contagens).
- Este router **só lê**: nenhuma tool de `agents/*` é modificada. As stats vêm de
  SQL direto via `run_select` ou de chamadas a tools já existentes (Violet, Kaguya, Mai).

Usage:
    # Em main.py:
    from webapp.backend.routers import hub as hub_router
    app.include_router(hub_router.router, prefix="/api/hub", tags=["hub"])
"""

from datetime import date, datetime
from typing import Literal

# APIRouter agrupa as rotas; Depends injeta a dependência de autenticação; Header lê o cabeçalho Idempotency-Key.
from fastapi import APIRouter, Depends, Header, HTTPException, Query

from pydantic import BaseModel, Field

# A base dos cálculos de período (mês/ano corrente) é a data de São Paulo (`today_sp`), nunca `date.today()`:
# o servidor roda em UTC e, depois das 21h locais, `date.today()` já apontaria para o dia seguinte.
from agents.kaguya.tz import today_sp

# require_user valida o cookie de sessão e bloqueia rotas não autenticadas (401).
from webapp.backend.deps import require_user

# run_select executa SELECT no PostgreSQL compartilhado e retorna lista de dicts.
from agents.db import run_select
# Progresso descontando o capítulo/volume inicial dos mangás (módulo puro da Frieren).
from agents.frieren.units import progress_fraction

# O prefixo "/api/hub" é adicionado em main.py quando este router é incluído.
router = APIRouter()


# ═════════════════════════════════════════════════════════════════════════════
# HELPERS INTERNOS — formato de stat, formato de agente, truncamento e moeda
# ═════════════════════════════════════════════════════════════════════════════

def _stat(v: str, k: str) -> dict:
    """Montar o dicionário de um stat no formato padrão do hub.

    Centraliza o formato `{"v": valor, "k": rótulo}` usado em todos os cards,
    garantindo consistência entre os 8 agentes.

    Args:
        v: Valor já formatado como string (ex.: "+R$ 2.480", "47%", "12").
        k: Rótulo descritivo do stat (ex.: "saldo do mês", "lendo agora").

    Returns:
        Dicionário `{"v": v, "k": k}`.

    Example:
        >>> _stat("12", "pessoas")
        {"v": "12", "k": "pessoas"}
    """
    # Sempre devolve o mesmo formato — o frontend lê apenas .v e .k.
    return {"v": v, "k": k}


def _agent(stat: dict, stat2: dict) -> dict:
    """Montar o dicionário de um agente com seus dois stats (REQ-11).

    Args:
        stat: Primeiro stat (resultado de `_stat`).
        stat2: Segundo stat (resultado de `_stat`).

    Returns:
        Dicionário `{"stat": stat, "stat2": stat2}` — o formato que cada chave
        de agente assume na resposta do hub.

    Example:
        >>> _agent(_stat("12", "pessoas"), _stat("3", "aniversários este mês"))
        {"stat": {"v": "12", "k": "pessoas"}, "stat2": {"v": "3", "k": "aniversários este mês"}}
    """
    # Formato fixo de um agente: dois stats nomeados.
    return {"stat": stat, "stat2": stat2}


def _trunc(title: str, n: int = 14) -> str:
    """Truncar um título longo adicionando reticências (Frieren / Mai).

    Se o título tem mais que `n` caracteres, corta nos primeiros `n` e acrescenta
    o caractere de reticências "…". Caso contrário, devolve o título intacto.

    Args:
        title: Título a ser truncado.
        n: Comprimento máximo antes de truncar. Default 14.

    Returns:
        Título truncado (até `n` chars + "…") ou o original se já couber.

    Example:
        >>> _trunc("Duna")
        'Duna'
        >>> _trunc("Um Título Muito Longo Demais")
        'Um Título Muit…'
    """
    # Só trunca se ultrapassar o limite — evita reticências desnecessárias.
    if len(title) > n:
        return title[:n] + "…"
    return title


def _fmt_brl(v: float) -> str:
    """Formatar um valor em reais com sinal explícito e separador de milhar PONTO.

    Padrão exigido pelo SPEC: sinal "+" para positivos e o caractere unicode
    "−" (U+2212, MINUS SIGN — não o hífen comum) para negativos, sem casas
    decimais e com ponto como separador de milhar.

    Args:
        v: Valor numérico em reais (pode ser negativo).

    Returns:
        String formatada (ex.: "+R$ 2.480", "−R$ 2.480", "+R$ 0").

    Example:
        >>> _fmt_brl(2480.0)
        '+R$ 2.480'
        >>> _fmt_brl(-2480.0)
        '−R$ 2.480'
    """
    # Sinal: "+" para zero ou positivo; "−" (U+2212) para negativo, conforme o SPEC.
    sinal = "−" if v < 0 else "+"
    # Arredonda o valor absoluto para inteiro (sem casas decimais) e formata com
    # vírgula como separador de milhar; depois troca a vírgula por ponto (padrão pt-BR).
    numero = f"{int(round(abs(v))):,}".replace(",", ".")
    # Concatena sinal + prefixo "R$ " + número formatado.
    return f"{sinal}R$ {numero}"


def _brl(v: float) -> str:
    """Formatar valor em reais sem '+' para positivos, mantendo '−' (U+2212) nos negativos.

    Args:
        v: Valor numérico em reais.

    Returns:
        String formatada em BRL (ex.: "R$ 450", "−R$ 200", "R$ 0").
    """
    t = _fmt_brl(v)
    return t[1:] if t.startswith("+") else t


# ═════════════════════════════════════════════════════════════════════════════
# CÁLCULO POR AGENTE — cada função pode levantar exceção livremente
# (capturada no endpoint, virando None para aquela chave)
# ═════════════════════════════════════════════════════════════════════════════

def _nami_primary_stat(plano: dict) -> dict:
    """Montar o stat principal da Nami no Hub com os mesmos rótulos do Início (spec 092, FR-027).

    Args:
        plano: Resposta bem-sucedida de ``get_month_plan("")``.

    Returns:
        Dicionário ``{"v": valor, "k": rótulo}`` coerente com o Início da Nami:
        - Mês estourado sem renda: valor sem sinal + ``"já saiu ou vai sair"``
        - Mês estourado com renda: valor sem sinal + ``"passou do que entra"``
        - Mês no azul com semanal: ``livre_semana`` + ``"livre esta semana"``
        - Fallback sem semanal: ``livre`` + ``"livre no mês"`` (ou ``"—"`` se indisponível)
    """
    livre_mes = plano.get("livre")
    if livre_mes is not None and float(livre_mes) < 0:
        # Mesmo número e tom do Início: valor sem sinal + rótulo que distingue quando ainda não há renda.
        rotulo = "já saiu ou vai sair" if plano.get("renda_total") == 0 else "passou do que entra"
        return _stat(_brl(abs(float(livre_mes))), rotulo)

    livre_semana = plano.get("livre_semana")
    if livre_semana is not None:
        return _stat(_brl(float(livre_semana)), "livre esta semana")
    if livre_mes is not None:
        return _stat(_brl(float(livre_mes)), "livre no mês")
    return _stat("—", "livre esta semana")


def _nami() -> dict:
    """Calcular os 2 stats da Nami: livre esta semana + livre no mês (spec 092, FR-027).

    Reusa `get_month_plan("")` para exibir o mesmo número do Início da Nami,
    sem duplicar a conta e sem mostrar o score de 0 a 100 na tela inicial.
    No mês estourado (`livre < 0`), mostra quanto passou no mês inteiro (`livre`, sem sinal)
    com o mesmo rótulo do Início ("passou do que entra" ou "já saiu ou vai sair" sem renda).

    Returns:
        Dicionário de agente com:
        - stat: livre esta semana em BRL (ou excesso do mês inteiro / fallback "livre no mês" / "—").
        - stat2: livre no mês em BRL (ou o mesmo stat no estouro / "—").
    """
    from agents.nami.tools_plan import get_month_plan

    plano = get_month_plan("")
    if plano.get("status") != "ok":
        return _agent(_stat("—", "livre esta semana"), _stat("—", "livre no mês"))

    stat = _nami_primary_stat(plano)
    livre_mes = plano.get("livre")
    if livre_mes is not None and float(livre_mes) < 0:
        return _agent(stat, stat)

    stat2 = (
        _stat(_brl(float(livre_mes)), "livre no mês")
        if livre_mes is not None
        else _stat("—", "livre no mês")
    )
    return _agent(stat, stat2)


def _frieren() -> dict:
    """Calcular os 2 stats da Frieren: livro lendo agora + livros lidos no ano (REQ-13).

    Returns:
        Dicionário de agente com:
        - stat: título truncado + percentual do livro com status 'lendo', ou "—".
        - stat2: contagem de livros 'lido' com updated_at no ano corrente.
    """
    # Query 1 — livro "lendo agora": pega o mais recentemente atualizado.
    # NÃO existe coluna current_page; o progresso vem de MAX(page_end) dos reading_logs.
    rows = run_select(
        """
        SELECT b.title,
               b.total_pages,
               b.progress_unit,
               b.first_unit,
               COALESCE(MAX(rl.page_end), 0) AS current_page
        FROM books b
        LEFT JOIN reading_logs rl ON rl.book_id = b.id
        WHERE b.status = 'lendo'
          AND b.deleted = FALSE
        GROUP BY b.id, b.title, b.total_pages, b.progress_unit, b.first_unit
        ORDER BY b.updated_at DESC
        LIMIT 1
        """
    )
    if not rows:
        # Sem livro em leitura → travessão vazio (fallback do SPEC).
        stat = _stat("—", "lendo agora")
    else:
        livro = rows[0]
        total = livro["total_pages"]
        atual = int(livro["current_page"] or 0)
        # Percentual só faz sentido se total_pages for truthy (evita divisão por zero).
        # Descontando o capítulo/volume inicial (mangá que começa no cap. 24).
        pct = round((progress_fraction(atual, total, livro.get("first_unit"), livro.get("progress_unit") or "pages") or 0) * 100) if total else 0
        # Formato: "Título · 47%" (título truncado a 14 chars).
        stat = _stat(f"{_trunc(livro['title'])} · {pct}%", "lendo agora")

    # Query 2 — livros concluídos ('lido') com updated_at no ano corrente.
    rows2 = run_select(
        """
        SELECT COUNT(*) AS n
        FROM books
        WHERE status = 'lido'
          AND deleted = FALSE
          AND EXTRACT(YEAR FROM updated_at) = EXTRACT(YEAR FROM (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)
        """
    )
    n = int(rows2[0]["n"]) if rows2 else 0
    stat2 = _stat(str(n), "livros este ano")

    return _agent(stat, stat2)


def _komi() -> dict:
    """Calcular os 2 stats da Komi: pessoas ativas + aniversários do mês (REQ-14).

    Returns:
        Dicionário de agente com:
        - stat: contagem de pessoas não deletadas.
        - stat2: contagem de pessoas com aniversário no mês corrente.
    """
    # Query 1 — pessoas ativas (não soft-deletadas).
    rows = run_select(
        """
        SELECT COUNT(*) AS n
        FROM people
        WHERE deleted = FALSE
        """
    )
    n = int(rows[0]["n"]) if rows else 0
    stat = _stat(str(n), "pessoas")

    # Query 2 — datas do tipo "aniversário" (label começa com "aniver") cujo mês
    # da data é o mês corrente; apenas de pessoas vivas.
    rows2 = run_select(
        """
        SELECT COUNT(*) AS n
        FROM person_dates pd
        JOIN people p ON p.id = pd.person_id
        WHERE p.deleted = FALSE
          AND lower(pd.label) LIKE '%aniver%'
          AND EXTRACT(MONTH FROM pd.date) = EXTRACT(MONTH FROM (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)
        """
    )
    n2 = int(rows2[0]["n"]) if rows2 else 0
    stat2 = _stat(str(n2), "aniversários este mês")

    return _agent(stat, stat2)


def _violet() -> dict:
    """Calcular os 2 stats do Violet via tools do journal (REQ-14).

    Atenção: NÃO existe agente "violet" — os stats vêm diretamente das tools de
    `agents/journal`. O import é lazy (dentro da função) para evitar carregar o
    módulo do journal no import do router.

    Returns:
        Dicionário de agente com:
        - stat: dias escritos no ano (days_written).
        - stat2: frequência média por semana (freq_per_week) formatada "X.X/sem".
    """
    # Import lazy — só carrega o journal quando este agente é efetivamente calculado.
    from agents.journal.tools import get_stats as _journal_stats

    # get_stats devolve um dict com days_written e freq_per_week para o ano dado.
    s = _journal_stats(year=today_sp().year)
    stat = _stat(str(s["days_written"]), "dias escritos")
    # Formata a frequência semanal com 1 casa decimal (ex.: "4.2/sem").
    stat2 = _stat(f'{s["freq_per_week"]:.1f}/sem', "por semana")

    return _agent(stat, stat2)


def _maomao() -> dict:
    """Calcular os 2 stats discretos da Maomao (spec 084): cuidados de hoje e dos últimos 7 dias.

    Privacidade: o resumo do Hub é geral, então NÃO leva a fase clínica do intestino, sintomas nem
    peso; só contagens neutras de blocos nutridos.

    Returns:
        Dicionário de agente com:
        - stat: blocos nutridos hoje (qualquer porção conta).
        - stat2: blocos nutridos nos últimos 7 dias.
    """
    # Import lazy — não carrega a Maomao (nem cria tabelas) até o Hub realmente pedir.
    from agents.maomao import models_pure as _m
    from agents.maomao import tools as _maomao_tools
    from datetime import timedelta

    end = _m.today_local()
    meals = _maomao_tools._fetch(
        "SELECT day, block, status, portion_eaten FROM maomao_meals "
        "WHERE day BETWEEN %(start)s AND %(end)s AND NOT deleted",
        {"start": end - timedelta(days=6), "end": end},
    )
    per_day: dict[str, list] = {}
    for m in meals:
        per_day.setdefault(str(m["day"])[:10], []).append(m)
    counts = {d: _m.count_nourished_blocks(v) for d, v in per_day.items()}
    stat = _stat(str(counts.get(end.isoformat(), 0)), "cuidados hoje")
    stat2 = _stat(str(sum(counts.values())), "nos últimos 7 dias")

    return _agent(stat, stat2)


def _kaguya() -> dict:
    """Calcular os 2 stats da Kaguya: tarefas de hoje + atrasadas (REQ-14).

    Returns:
        Dicionário de agente com:
        - stat: quantidade de tarefas com vencimento hoje.
        - stat2: quantidade de tarefas atrasadas (overdue).
    """
    # Import lazy — evita carregar a camada de tarefas no import do router.
    from agents.kaguya.tools_tasks import list_tasks_today

    # list_tasks_today() retorna {"today": [...], "overdue": [...]}.
    # only_chargeable: homologação/bloqueadas/delegadas/algum dia não contam como atrasadas.
    t = list_tasks_today(only_chargeable=True)
    stat = _stat(str(len(t["today"])), "tarefas hoje")
    stat2 = _stat(str(len(t["overdue"])), "atrasadas")

    return _agent(stat, stat2)


def _mai() -> dict:
    """Calcular os 2 stats da Mai: série assistindo agora + total de séries (REQ-14).

    Returns:
        Dicionário de agente com:
        - stat: título truncado + "· Ep X" da 1ª série assistindo, ou "—".
        - stat2: contagem total de séries não deletadas.
    """
    # Import lazy — evita carregar as tools da Mai no import do router.
    from agents.mai.tools import get_currently_watching

    # get_currently_watching() retorna {"status": "ok", "series": [...]}.
    cw = get_currently_watching()
    lista = cw.get("series", [])
    if not lista:
        # Nenhuma série assistindo → travessão vazio (fallback do SPEC).
        stat = _stat("—", "assistindo")
    else:
        s0 = lista[0]
        # Formato: "Título · Ep N" (título truncado a 14 chars).
        stat = _stat(
            f'{_trunc(s0["title"])} · Ep {s0.get("episodes_watched", 0)}',
            "assistindo",
        )

    # Query 2 — total de séries no catálogo (não deletadas).
    rows = run_select(
        """
        SELECT COUNT(*) AS n
        FROM series
        WHERE deleted = FALSE
        """
    )
    n = int(rows[0]["n"]) if rows else 0
    stat2 = _stat(str(n), "séries")

    return _agent(stat, stat2)


def _marin() -> dict:
    """Calcular os 2 stats da Marin: animes assistindo + sessões na semana (REQ-14).

    Returns:
        Dicionário de agente com:
        - stat: contagem de animes com status 'assistindo'.
        - stat2: contagem de linhas em watch_logs nos últimos 7 dias.
    """
    # Query 1 — animes em progresso (status 'assistindo', não deletados).
    rows = run_select(
        """
        SELECT COUNT(*) AS n
        FROM anime
        WHERE status = 'assistindo'
          AND deleted = FALSE
        """
    )
    n = int(rows[0]["n"]) if rows else 0
    stat = _stat(str(n), "assistindo")

    # Query 2 — sessões de episódios na última semana. O SPEC pede COUNT de LINHAS
    # em watch_logs (cada linha é uma sessão, que pode cobrir vários eps);
    # seguimos o SPEC literalmente com COUNT(*).
    rows2 = run_select(
        """
        SELECT COUNT(*) AS n
        FROM watch_logs
        WHERE watched_date >= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date - 7
        """
    )
    n2 = int(rows2[0]["n"]) if rows2 else 0
    stat2 = _stat(str(n2), "episódios esta semana")

    return _agent(stat, stat2)


def _yato() -> dict:
    """Calcular os 2 stats do Yato: próxima viagem + prontidão do dossiê (spec 066).

    Returns:
        Dicionário de agente com:
        - stat: "Cidade/UF · DD/MM" da próxima viagem não cancelada/concluída, ou "—".
        - stat2: `readiness_pct` (get_trip_readiness) dessa viagem formatado "N%", ou "—".
    """
    rows = run_select(
        """
        SELECT id, city, state_uf, start_date
        FROM trips
        WHERE deleted = FALSE
          AND status IN ('planejando', 'confirmada', 'em_curso')
        ORDER BY start_date ASC
        LIMIT 1
        """
    )
    if not rows:
        return _agent(_stat("—", "próxima viagem"), _stat("—", "prontidão"))

    trip = rows[0]
    stat = _stat(f"{_trunc(trip['city'])}/{trip['state_uf']} · {trip['start_date'].strftime('%d/%m')}", "próxima viagem")

    # Prontidão isolada em try/except próprio — falha aqui não apaga o stat da
    # próxima viagem, mesmo princípio de isolamento por stat da Nami acima.
    try:
        from agents.yato.tools import get_trip_readiness
        readiness = get_trip_readiness(trip["id"])
        pct = readiness.get("readiness_pct", 0) if readiness.get("status") == "ok" else 0
        stat2 = _stat(f"{pct}%", "prontidão")
    except Exception:
        stat2 = _stat("—", "prontidão")

    return _agent(stat, stat2)


def _akane() -> dict:
    """Calcular os 2 stats da Akane: última nota + filmes vistos (REQ-14).

    Returns:
        Dicionário de agente com:
        - stat: última nota não-nula do diário formatada "X.X★", ou "—".
        - stat2: contagem de filmes com status 'watched'.
    """
    # Query 1 — última nota lançada no diário (sessão mais recente com rating).
    rows = run_select(
        """
        SELECT rating
        FROM diary_entries
        WHERE rating IS NOT NULL
        ORDER BY watched_date DESC
        LIMIT 1
        """
    )
    if not rows:
        # Nenhuma nota registrada → travessão vazio (fallback do SPEC).
        stat = _stat("—", "última nota")
    else:
        # Formata a nota com 1 casa decimal seguida da estrela (ex.: "4.5★").
        stat = _stat(f"{float(rows[0]['rating']):.1f}★", "última nota")

    # Query 2 — filmes já assistidos (status 'watched').
    # A tabela movies TEM coluna deleted, então filtramos os soft-deletados.
    rows2 = run_select(
        """
        SELECT COUNT(*) AS n
        FROM movies
        WHERE status = 'watched'
          AND deleted = FALSE
        """
    )
    n = int(rows2[0]["n"]) if rows2 else 0
    stat2 = _stat(str(n), "filmes vistos")

    return _agent(stat, stat2)


def _futaba() -> dict:
    """Calcular os 2 stats da Futaba: jogos em andamento + horas jogadas no mês.

    Returns:
        Dicionário de agente com ``stat`` (jogos em andamento) e ``stat2`` (horas do mês,
        em ``America/Sao_Paulo``, somando as sessões não apagadas).
    """
    rows = run_select("SELECT COUNT(*) AS n FROM games WHERE deleted = FALSE AND status IN ('jogando', 'continuo')")
    stat = _stat(str(int(rows[0]["n"])), "em andamento")
    mins = run_select(
        """
        SELECT COALESCE(SUM(duration_minutes), 0) AS m FROM play_logs
        WHERE deleted = FALSE
          AND date_trunc('month', played_date::timestamp) = date_trunc('month', (NOW() AT TIME ZONE 'America/Sao_Paulo'))
        """
    )
    hours = float(mins[0]["m"]) / 60 if mins else 0.0
    return _agent(stat, _stat(f"{hours:.1f}".rstrip("0").rstrip(".") + " h" if hours else "0 h", "no mês"))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINT — GET /api/hub/summary
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/summary")
def hub_summary(hide: str = "", user: dict = Depends(require_user)) -> dict:
    """Agregar os 2 stats reais de cada um dos 8 agentes do Makima Hub.

    Calcula, para cada domínio (Nami, Frieren, Komi, Violet, Kaguya, Mai, Marin,
    Akane), um dicionário `{stat: {v, k}, stat2: {v, k}}` com valores já
    formatados como string. Cada agente roda em um `try/except` **isolado**: se
    a coleta de um agente falhar (tabela ausente, erro de query, etc.), aquela
    chave vira `None` e os demais 7 continuam preenchidos — a resposta é sempre
    HTTP 200 com as 8 chaves (REQ-11 / REQ-15).

    Args:
        hide: Agentes trancados no aparelho (spec 100), separados por vírgula: vêm como `None`, sem consulta.
        user: Dados do usuário autenticado (injetado por Depends(require_user)).
              A ausência de cookie válido resulta em HTTP 401 antes deste corpo.

    Returns:
        Dicionário com EXATAMENTE as 8 chaves de agente. Cada valor é um
        `{"stat": {...}, "stat2": {...}}` ou `None` se o agente falhou.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Mapeia cada chave de agente à sua função de cálculo. A ordem segue o handoff
    # da "Sala de Controle" (Nami → Akane).
    agentes = {
        "nami": _nami,
        "frieren": _frieren,
        "komi": _komi,
        "violet": _violet,
        "kaguya": _kaguya,
        "mai": _mai,
        "marin": _marin,
        "akane": _akane,
        "yato": _yato,
        "futaba": _futaba,
        "maomao": _maomao,
    }

    out: dict = {}
    locked = _values(hide) or set()
    for chave, fn in agentes.items():
        try:
            # Calcula os stats do agente; em caso de sucesso, popula a chave.
            out[chave] = None if chave in locked else fn()
        except Exception:
            # Isolamento de falha: NUNCA propaga — a chave do agente que falhou
            # vira None e os demais agentes permanecem intactos (resposta ainda 200).
            out[chave] = None

    # Dicionário final com exatamente as 8 chaves de agente.
    return out


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINT — GET /api/hub/today  (nova home "Hoje")
# ═════════════════════════════════════════════════════════════════════════════
# Cada bloco roda isolado: se falhar, a chave vira None/[] e o resto segue (sempre HTTP 200).
# "Hoje" e "agora" SEMPRE no fuso America/Sao_Paulo (agents.kaguya.tz), nunca date.today().


def _now_block() -> dict:
    """Foco ativo. O próximo compromisso é preenchido por `hub_today` a partir da agenda semanal."""
    from agents.kaguya.tools_focus import get_active_session

    focus = None
    s = get_active_session()
    if s:
        focus = {
            "id": s["id"],
            "task_id": s.get("task_id"),
            "title": s.get("task_title") or s.get("habit_name") or (s.get("activity") or {}).get("name") or ("Cronômetro" if s.get("count_up") else "Foco livre"),
            "phase": s.get("phase"),
            "paused": bool(s.get("paused_at")),
            "remaining_sec": s.get("remaining_sec"),
            "elapsed_sec": s.get("elapsed_sec"),
            "count_up": bool(s.get("count_up")),
            "href": "/foco",
        }

    return {"focus": focus, "next": None}


def _attention_block(errors: list[str] | None = None, hide: set[str] | None = None) -> list[dict]:
    """O que pede ação: tarefas de outros dias, contas a pagar, aniversários próximos.

    Args:
        errors: Lista que recebe o nome de cada fonte que falhou, para a tela avisar só no bloco dela.
        hide: Agentes trancados no aparelho, que não são consultados.
    """
    hide = hide or set()
    items: list[dict] = []
    failed = errors if errors is not None else []

    try:
        from agents.kaguya.tools_tasks import list_tasks_today

        n = 0 if "kaguya" in hide else len(list_tasks_today(only_chargeable=True)["overdue"])
        if n:
            items.append({"id": "overdue", "agent": "kaguya", "tone": "danger",
                          "label": "Tarefas de outros dias para rever",
                          "icon": "task", "action": "Ver", "href": "/kaguya/hoje"})
    except Exception:
        failed.append("revisão")

    try:
        from agents.nami.tools_plan import get_month_plan

        plano = {} if "nami" in hide else get_month_plan("")
        if plano.get("status") == "ok":
            from agents.nami.boleto import sugere_saude

            for c in plano.get("a_pagar") or []:
                atrasada = c.get("status") == "atrasada"
                # Conta de saúde continua avisando, mas sem dizer de quem é (spec 097, FR-035).
                nome = "Uma conta" if sugere_saude(c["name"]) else c["name"]
                items.append({"id": f"pay-{c['kind']}-{c['id']}", "agent": "nami",
                              "tone": "danger" if atrasada else "warn", "day": c["due"],
                              "label": f"{nome} · {_brl(float(c['valor']))} · {c['due'][8:10]}/{c['due'][5:7]}",
                              "icon": "money", "action": "Ver", "href": "/nami/recorrentes"})
    except Exception:
        failed.append("contas")

    try:
        from agents.komi.tools import upcoming_birthdays

        r = {} if "komi" in hide else upcoming_birthdays(days=6)
        if r.get("status") == "ok":
            for b in r["birthdays"]:
                if b["in_days"] > 6:
                    continue
                quando = "hoje" if b["in_days"] == 0 else "amanhã" if b["in_days"] == 1 else f"em {b['in_days']} dias"
                items.append({"id": f"bday-{b['person_id']}", "agent": "komi", "tone": "info",
                              "label": f"Aniversário de {b['name']} · {quando}",
                              "icon": "cake", "action": "Abrir", "href": f"/komi/pessoa/{b['person_id']}"})
    except Exception:
        failed.append("aniversários")

    return items


def _numbers_block(hide: set[str] | None = None) -> dict:
    """Números dos widgets (cada um None se falhar). Valores já formatados. Os agentes em `hide` não são consultados."""
    out: dict = {}
    hide = hide or set()

    try:
        from agents.nami.tools_plan import get_month_plan

        p = {} if "nami" in hide else get_month_plan("")
        if p.get("status") == "ok":
            # Mesmo stat principal do card da Nami (no azul semanal, no estouro total do mês, fallback "livre no mês").
            out["nami_livre"] = {**_nami_primary_stat(p), "href": "/nami"}
    except Exception:
        out["nami_livre"] = None

    try:
        from agents.kaguya.tools_tasks import list_tasks_today

        if "kaguya" not in hide:
            t = list_tasks_today(only_chargeable=True)
            out["kaguya_hoje"] = {"v": str(len(t["today"])), "k": "tarefas hoje", "href": "/kaguya/hoje"}
    except Exception:
        out["kaguya_hoje"] = None

    try:
        from agents.kaguya.tools_habits import list_habits

        hs = [] if "kaguya" in hide else list_habits()
        feitos = sum(1 for h in hs if h.get("done_today"))
        out["habitos"] = {"v": f"{feitos} de {len(hs)}", "k": "hábitos feitos hoje", "href": "/kaguya/habitos"} if hs else None
    except Exception:
        out["habitos"] = None

    try:
        # Jogos em andamento (Futaba): só a contagem; o detalhe fica na ficha do jogo.
        if "futaba" not in hide:
            n = run_select("SELECT COUNT(*) AS n FROM games WHERE deleted = FALSE AND status IN ('jogando', 'continuo')")
            out["futaba_jogando"] = {"v": str(int(n[0]["n"])), "k": "jogos em andamento", "href": "/futaba"}
    except Exception:
        out["futaba_jogando"] = None

    try:
        from agents.journal.tools import get_stats as _journal_stats
        from agents.kaguya.tz import today_sp

        if "violet" not in hide:
            s = _journal_stats(year=today_sp().year)
            out["violet_dias"] = {"v": str(s["days_written"]), "k": "dias escritos no ano", "href": "/violet"}
    except Exception:
        out["violet_dias"] = None

    return out


@router.get("/today")
def hub_today(light: bool = False, hide: str = "", user: dict = Depends(require_user)) -> dict:
    """Painel "Hoje" da home: primeiro passo, prioridades, agenda, continuar, precisa de você e números.

    Cada bloco é calculado em `try/except` isolado — falha vira `None`/`[]`, nunca 500.
    Os cards dos agentes continuam vindo de `GET /api/hub/summary`.

    Args:
        light: Baixa energia ligada pela pessoa: uma ação pequena e uma alternativa. Não muda nenhuma tarefa.
        hide: Agentes trancados no aparelho (spec 100), separados por vírgula: nada deles volta, nem a quantidade.
        user: Usuário autenticado.
    """
    from agents.kaguya.tz import today_sp

    def seguro(fn, vazio):
        """Roda um bloco do hub; se falhar, devolve o valor vazio em vez de derrubar a resposta."""
        try:
            return fn()
        except Exception:
            return vazio

    from datetime import timedelta
    from agents.kaguya.tz import now_sp
    from webapp.backend.hub_focus import plan
    from webapp.backend.hub_week import day_tasks, week
    from webapp.backend.hub_widgets import mark_private, task_details

    today = today_sp()
    # Agenda de hoje + 6 dias e "Continue de onde parou" (spec 087); se tudo falhar, a tela mostra "agenda" indisponível.
    hidden = _values(hide) or set()
    details = seguro(lambda: week(hidden) if hidden else week(), {"events": [], "resume": [], "errors": ["agenda"]})
    visible = details.pop("visible", None)
    # "Precisa de atenção": só agentes visíveis no Calendar Hub, só dentro dos 7 dias locais, e sem repetir o
    # aviso genérico de "tarefas vencidas" quando a agenda já lista cada vencida com seus botões.
    failed: list[str] = []
    attention = [item for item in seguro(lambda: _attention_block(failed, hidden), [])
                 if (visible is None or item["agent"] in visible)
                 and item.get("day", "") <= (today + timedelta(days=6)).isoformat()
                 and not (item["id"] == "overdue" and any(e.get("overdue") for e in details["events"]))]
    # Vencidos primeiro (tom "danger"), depois pelo vencimento mais próximo (FR-002).
    attention.sort(key=lambda a: (a["tone"] != "danger", a.get("day", "9999")))
    details["errors"] = sorted({*details["errors"], *failed})
    now = {"focus": None, "next": None} if "kaguya" in hidden else seguro(_now_block, {"focus": None, "next": None})
    # Próximo compromisso de hoje que ainda não passou (a agenda já vem ordenada por dia e hora). Tarefa com horário
    # não conta: senão ela "caberia antes" dela mesma.
    for event in details["events"]:
        if not event.get("task") and event["time"] and event["day"] == today.isoformat() and event["time"] >= now_sp().strftime("%H:%M"):
            now["next"] = dict(title=event["title"], time=event["time"], href=event["href"], id=event["id"])
            break

    def steps() -> dict:
        """Primeiro passo e prioridades; a falha é avisada em `errors`, e o resto da tela continua."""
        if "kaguya" in hidden or (visible is not None and "kaguya" not in visible):
            return plan([], today.isoformat())
        try:
            clock, free = now_sp(), None
            if now["next"]:
                hour, minute = map(int, now["next"]["time"].split(":"))
                free = hour * 60 + minute - clock.hour * 60 - clock.minute
            return plan(day_tasks(), today.isoformat(), free, now["next"] and now["next"]["time"], light, now["focus"])
        except Exception:
            details["errors"] = sorted({*details["errors"], "prioridades"})
            return plan([], today.isoformat())

    first = steps()
    lists = {key: first.get(key) or [] for key in ("first_steps", "priorities", "more")}
    ids = {i.get("task_id") or i.get("ref") for i in [*details["events"], *(i for items in lists.values() for i in items)]} - {None}
    # Lista, prioridade e etiquetas de cada tarefa. Se falhar, as linhas aparecem sem esses detalhes.
    extra = seguro(lambda: task_details(sorted(ids)), {})

    def mark(items: list[dict]) -> list[dict]:
        """Junta os detalhes da tarefa e marca com `private` o que parece saúde."""
        return mark_private([{**i, **extra.get(i.get("task_id") or i.get("ref"), {})} for i in items])

    first.update({key: mark(items) for key, items in lists.items()})
    details["events"] = mark(details["events"])
    return {"date": today.isoformat(), "now": now, "attention": attention,
            "numbers": seguro(lambda: _numbers_block(hidden), {}), **first, **details}


# ── Widgets da área de trabalho (spec 093) ───────────────────────────────────

@router.get("/widget/tasks")
def hub_widget_tasks(
    when: str = Query("hoje", pattern="^(hoje|amanha|semana|sem-data|todas)$"),
    list_id: int | None = None,
    tag: str | None = Query(None, max_length=100),
    priority: str | None = Query(None, pattern="^[0-3](,[0-3])*$", description="uma ou mais, separadas por vírgula"),
    space: str | None = Query(None, pattern="^(work|personal)$"),
    saved: int | None = Query(None, description="filtro salvo da Kaguya"),
    user: dict = Depends(require_user),
) -> dict:
    """Tarefas abertas que passam em todos os filtros escolhidos no widget."""
    from webapp.backend.hub_widgets import find_tasks

    return find_tasks(when, list_id, tag, {int(p) for p in priority.split(",")} if priority else None, space, saved)


@router.get("/leisure")
def hub_leisure(minutes: Literal["30", "60", "120"] = "30", light: bool = False, skip: str = Query("", max_length=4000),
                user: dict = Depends(require_user)) -> dict:
    """Até três itens do próprio catálogo que cabem no tempo (modo Lazer, spec 101). `skip` traz os já mostrados."""
    from webapp.backend.leisure_pick import suggest

    return suggest(int(minutes), light, {s for s in skip.split(",") if s})


@router.get("/project/{list_id}")
def hub_project(list_id: int, user: dict = Depends(require_user)) -> dict:
    """Tarefas e notas de uma lista (modo Trabalho). `found: false` = a lista não existe mais e o modo pede outra."""
    from webapp.backend.hub_modes import project

    return {"found": True, **data} if (data := project(list_id)) else {"found": False}


@router.get("/study")
def hub_study(folder: str = Query("", max_length=500), user: dict = Depends(require_user)) -> dict:
    """Material recente de um caderno (modo Estudos). `found: false` = o caderno não existe mais."""
    from webapp.backend.hub_modes import study

    return {"found": True, **data} if (data := study(folder)) else {"found": False}


@router.get("/notebooks")
def hub_notebooks(user: dict = Depends(require_user)) -> dict:
    """Cadernos que o modo Estudos pode usar."""
    from webapp.backend.hub_modes import notebooks

    return {"items": notebooks()}


@router.get("/widget/filters")
def hub_widget_filters(user: dict = Depends(require_user)) -> dict:
    """Listas, etiquetas e filtros salvos que o widget oferece."""
    from webapp.backend.hub_widgets import filter_options

    return filter_options()


@router.get("/widget/habits")
def hub_widget_habits(user: dict = Depends(require_user)) -> dict:
    """Hábitos ativos com o estado de hoje, feitos ou não."""
    from webapp.backend.hub_widgets import habits_today

    return habits_today()


# ═════════════════════════════════════════════════════════════════════════════
# CAPTURA UNIVERSAL — POST /api/hub/capture/{parse,commit,undo}
# ═════════════════════════════════════════════════════════════════════════════
# parse NÃO grava: só classifica e devolve a prévia (e resolve @Nome pela regra 0/1/2+ da Komi).
# commit grava via as tools de sempre (Nami/Kaguya) e devolve o que precisa para o Desfazer.
# Pessoa ambígua ou desconhecida nunca é vinculada sem confirmação: vira aviso na prévia.

class CaptureParseBody(BaseModel):
    """Corpo para interpretar a captura rápida (texto livre; o limite folgado é para notas)."""
    text: str = Field(default="", max_length=5000)


class CaptureCommitBody(BaseModel):
    """Corpo para confirmar a captura: tipo (despesa, receita, tarefa ou nota), campos e pessoas."""
    kind: str = Field(pattern="^(expense|income|task|note)$")
    fields: dict
    person_ids: list[str] = Field(default_factory=list)


class CaptureUndoBody(BaseModel):
    """Corpo para desfazer uma captura já gravada (tipo + id)."""
    kind: str = Field(pattern="^(expense|income|task)$")
    id: str


class CaptureEditBody(BaseModel):
    """Corpo para corrigir um registro; `force` só depois de a pessoa revisar o que mudou."""
    fields: dict
    force: bool = False


class CaptureForceBody(BaseModel):
    """Corpo do Desfazer: `force` só depois de a pessoa revisar o que mudou."""
    force: bool = False


def _resolve_mentions(names: list[str]) -> tuple[list[dict], list[str]]:
    """@Nome → pessoa (1 match), ou aviso (0/2+). Falha da Komi nunca derruba a prévia."""
    people: list[dict] = []
    warnings: list[str] = []
    if not names:
        return people, warnings
    try:
        from agents.komi.integration import resolve_person

        for n in names:
            r = resolve_person(n)
            if r.get("status") != "ok":
                warnings.append(f"Não consegui procurar @{n} agora; não vinculei.")
            elif r["match"] == "one":
                people.append({"id": r["person"]["id"], "name": r["person"]["name"], "mention": n})
            elif r["match"] == "none":
                warnings.append(f"Não achei @{n} nas suas pessoas; não vinculei.")
            else:
                warnings.append(f"Mais de uma pessoa combina com @{n}; não vinculei. Use o nome completo.")
    except Exception:  # noqa: BLE001
        warnings.append("Não consegui procurar as pessoas agora; não vinculei ninguém.")
    return people, warnings


@router.post("/capture/parse")
def capture_parse(body: CaptureParseBody, user: dict = Depends(require_user)) -> dict:
    """Prévia da captura universal: o que a Makima entendeu, sem gravar nada."""
    from agents.kaguya.tz import today_sp

    from webapp.backend.universal_capture import split_requests

    today = today_sp()
    preview = capture_preview(body.text, today)
    parts = split_requests(body.text, today)
    # `items` só existe com dois pedidos ou mais; `rest` continua para quem ainda não o conhece.
    if len(parts) > 1:
        preview["items"] = [{**capture_preview(part, today), "text": part, "rest": ""} for part in parts]
    return preview


def capture_preview(text: str, today: date) -> dict:
    """Ler um texto e completar com pessoas, contas e sugestões (usada também pela Captura dos widgets, spec 098).

    Args:
        text: O que a pessoa escreveu.
        today: O que conta como "hoje" para entender "amanhã".
    """
    from webapp.backend.universal_capture import parse_line

    r = parse_line(text, today)
    r["people"], r["warnings"] = _resolve_mentions(r.pop("mentions", []))
    r["contacts"] = _contacts(r.pop("contact"))
    if r["kind"] == "action":
        try:
            r["choices"] = _action_choices(r["fields"])
        except Exception:  # noqa: BLE001 — sem as opções, a tela oferece abrir o agente
            r["choices"] = []
    # Categorias e contas para os seletores da prévia; sem elas o front só esconde o campo.
    try:
        from agents.nami.tools import CATEGORIES

        r["options"] = {"categories": list(CATEGORIES), "accounts": _capture_accounts()}
    except Exception:  # noqa: BLE001
        r["options"] = {"categories": [], "accounts": []}
    if r["kind"] in ("expense", "income"):
        try:
            _suggest_money(r)
        except Exception:  # noqa: BLE001 — a sugestão é um extra: sem ela a prévia continua valendo
            pass
    return r


def _like(q: str) -> str:
    """Termo seguro para ILIKE: escapa barra invertida, ``%`` e ``_`` digitados pelo usuário."""
    esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def _contacts(name: str) -> list[dict]:
    """Pessoas que a tarefa parece citar sem `@` (até 3). É só uma pergunta: nada é vinculado sem o toque da pessoa."""
    if not name:
        return []
    try:
        from agents.komi.integration import resolve_person

        r = resolve_person(name)
        found = [r["person"]] if r.get("match") == "one" else r.get("people") or []
        return [{"id": p["id"], "name": p["name"]} for p in found[:3]]
    except Exception:  # noqa: BLE001 — a sugestão é um extra
        return []


def _action_choices(f: dict) -> list[dict]:
    """Opções de uma ação direta (até 3): qual livro, qual jogo. Escolher é o que confirma.

    Args:
        f: Campos da ação, com o nome dela em `do` (ver `universal_capture.parse_line`).

    Returns:
        `[{"kind": "do", "label", "do", "args"}]`; vazio = nada encontrado, ou ação que a tela resolve sozinha.
    """
    def pick(label: str, **args) -> dict:
        """Uma opção pronta para executar"""
        return {"kind": "do", "label": label, "do": f["do"], "args": args}

    if f["do"] == "diary":
        return [pick("Guardar no diário", content=f["content"])] if f["content"] else []
    if f["do"] == "focus":
        from agents.kaguya.tools_focus import get_active_session

        if get_active_session():
            return [{"kind": "open", "agent": "kaguya", "label": "Ver o foco em andamento", "href": "/foco"}]
        return [pick(f"Começar {f['focus_min']} min", focus_min=f["focus_min"])]
    if f["do"] == "watch":
        # O nome do filme só vai para a busca externa depois deste toque.
        return [pick(f"Procurar “{f['title']}”", title=f["title"])]
    if f["do"] == "reading":
        # Sem título, só o que está sendo lido; com título, qualquer livro que combine, começando pelos abertos.
        rows = run_select(
            "SELECT id::text AS id, title FROM books WHERE deleted = FALSE AND (status = 'lendo' OR %(t)s <> '') "
            "AND title ILIKE %(q)s ORDER BY (status = 'lendo') DESC, updated_at DESC NULLS LAST LIMIT 3",
            {"t": f["title"], "q": _like(f["title"])})
        return [pick(r["title"], id=r["id"], current_page=f["current_page"]) for r in rows]
    if f["do"] == "play":
        rows = run_select(
            "SELECT id::text AS id, title FROM games WHERE deleted = FALSE AND (title ILIKE %(q)s OR normalizado ILIKE %(q)s) "
            "ORDER BY (status = 'jogando') DESC, title LIMIT 3", {"q": _like(f["title"])})
        return [pick(r["title"], game_id=r["id"], duration_minutes=f["duration_minutes"]) for r in rows]
    return []


def _capture_accounts() -> list[dict]:
    """Contas e cartões ativos num formato só: `[{"id", "name", "type": "account"|"card"}]`."""
    from agents.nami.tools import _load_accounts, _load_cards

    return [{"id": a["id"], "name": a["name"], "type": "account"} for a in _load_accounts()] + \
           [{"id": c["id"], "name": c["name"], "type": "card"} for c in _load_cards()]


def _last_account(tipo: str, active: set[str]) -> tuple[str, str] | None:
    """Conta ou cartão do último lançamento do mesmo tipo, se ainda estiver ativo: `("card_id"|"account_id", id)`."""
    from agents.db import run_select

    rows = run_select(
        "SELECT account_id, card_id FROM transactions WHERE deleted = FALSE AND tipo = %(tipo)s "
        "AND COALESCE(card_id, account_id) IS NOT NULL ORDER BY created_at DESC LIMIT 1", {"tipo": tipo})
    if not rows:
        return None
    key = "card_id" if rows[0]["card_id"] else "account_id"
    return (key, rows[0][key]) if rows[0][key] in active else None


def _suggest_money(r: dict) -> None:
    """Completar conta e categoria da prévia: primeiro o que a frase diz, depois o último lançamento parecido."""
    from agents.nami.tools import suggest_entry
    from webapp.backend.universal_capture import _norm, match_account

    f = r["fields"]
    name, found = match_account(f["name"], r["options"]["accounts"])
    if found:
        f["name"] = r["title"] = name or f["tipo"]
    # Histórico: só vale quando a descrição aparece como palavra inteira ("bar" não puxa "barbearia").
    wanted = f" {_norm(f['name'])} "
    past = next((s for s in suggest_entry(f["name"]).get("suggestions", [])
                 if s["tipo"] == f["tipo"] and wanted in f" {_norm(s['name'])} "), None)
    if past and r["kind"] == "expense":
        f["categoria"] = past["categoria"]
    past_id = past and (past["card_id"] or past["account_id"])
    if not found and past_id:
        found = [a for a in r["options"]["accounts"] if a["id"] == past_id]
    # "Nubank" pode ser a conta e o cartão: o último uso desempata; sem ele, a pessoa escolhe.
    if len(found) > 1:
        found = [a for a in found if a["id"] == past_id] or found
    if len(found) == 1:
        f["card_id" if found[0]["type"] == "card" else "account_id"] = found[0]["id"]
    elif not found:
        # Nada na frase nem no histórico: a última conta usada entra como sugestão, para corrigir com um toque.
        last = _last_account(f["tipo"], {a["id"] for a in r["options"]["accounts"]})
        if last:
            f[last[0]] = last[1]
    else:
        r["warnings"].append(f"Achei mais de uma opção para {found[0]['name'].split()[0]}. Escolha a conta.")
    # Reconhecer a conta ou o histórico tira a dúvida de "é gasto ou tarefa?".
    if found or past:
        r["confidence"], r["choices"] = "high", []


def _capture_run(fn, *args):
    """Rodar uma operação do histórico e traduzir a recusa para resposta HTTP."""
    from webapp.backend.capture_store import CaptureError

    try:
        return fn(*args)
    except CaptureError as e:
        raise HTTPException(status_code=e.status, detail=e.detail)


@router.post("/capture/commit", status_code=201)
def capture_commit(
    body: CaptureCommitBody, user: dict = Depends(require_user), key: str | None = Header(None, alias="Idempotency-Key", max_length=100),
) -> dict:
    """Grava o que a prévia mostrou, uma única vez por `Idempotency-Key`, e guarda no histórico (spec 097).

    Returns:
        `{status, summary, undo: {kind, id}, capture_id, href}`. `undo` é o formato antigo, mantido para apps já abertos.
    """
    from uuid import uuid4

    from webapp.backend import capture_store

    item = _capture_run(capture_store.create, user["email"], key or str(uuid4()), body.kind, body.fields, body.person_ids or None)
    done = {"expense": "Gasto salvo", "income": "Receita salva", "task": "Tarefa criada", "note": "Nota criada"}[item["kind"]]
    summary = f"{done}: " + " · ".join(x for x in (item["label"], item["amount"]) if x)
    return {"status": "ok", "summary": summary, "undo": {"kind": item["kind"], "id": item["ref_id"]},
            "capture_id": item["id"], "href": item["href"]}


@router.get("/capture/history")
def capture_history(limit: int = 20, before: datetime | None = None, hide: str = "", user: dict = Depends(require_user)) -> dict:
    """Registros rápidos dos últimos 30 dias, do mais novo para o mais antigo, sem os dos agentes em `hide`."""
    from webapp.backend import capture_store

    return capture_store.history(user["email"], limit, before.isoformat() if before else None, _values(hide))


@router.get("/capture/{capture_id}")
def capture_get(capture_id: str, user: dict = Depends(require_user)) -> dict:
    """Um registro: o aparelho usa para conferir se uma resposta perdida chegou a gravar."""
    from webapp.backend import capture_store

    item = capture_store.get(user["email"], capture_id)
    if not item:
        raise HTTPException(status_code=404, detail="Registro não encontrado.")
    return item


@router.patch("/capture/{capture_id}")
def capture_edit(capture_id: str, body: CaptureEditBody, user: dict = Depends(require_user)) -> dict:
    """Corrige um registro. 409 se o item mudou no agente depois."""
    from webapp.backend import capture_store

    return _capture_run(capture_store.edit, user["email"], capture_id, body.fields, body.force)


@router.post("/capture/{capture_id}/undo")
def capture_undo_by_id(capture_id: str, body: CaptureForceBody | None = None, user: dict = Depends(require_user)) -> dict:
    """Desfaz um registro do histórico. `found: false` = nunca chegou ao servidor. 409 se o item mudou depois."""
    from webapp.backend import capture_store

    return {"status": "ok", "found": _capture_run(capture_store.undo, user["email"], capture_id, bool(body and body.force))}


@router.post("/capture/{capture_id}/redo")
def capture_redo(capture_id: str, user: dict = Depends(require_user)) -> dict:
    """Refaz um registro desfeito, trazendo o item da lixeira."""
    from webapp.backend import capture_store

    return {"status": "ok", "found": _capture_run(capture_store.redo, user["email"], capture_id)}


@router.post("/capture/undo")
def capture_undo(body: CaptureUndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfaz uma captura recém-gravada (transação → lixeira; tarefa → lixeira)."""
    if body.kind in ("expense", "income"):
        from agents.nami.tools import delete_transaction

        r = delete_transaction(body.id)
    else:
        from agents.kaguya.tools_tasks import delete_task

        try:
            r = delete_task(int(body.id))
        except ValueError:
            raise HTTPException(status_code=400, detail="Identificador inválido.")
    if isinstance(r, dict) and r.get("status") == "error":
        raise HTTPException(status_code=400, detail=r.get("message"))
    return {"status": "ok"}


# ═════════════════════════════════════════════════════════════════════════════
# BUSCA GLOBAL E FIXADOS (spec 097) — a regra vive em hub_search.py e hub_pins.py
# ═════════════════════════════════════════════════════════════════════════════

def _values(text: str) -> set[str] | None:
    """Separar uma lista vinda no endereço ("a,b"); vazia = None"""
    return {v.strip() for v in text.split(",") if v.strip()} or None


class PinBody(BaseModel):
    """Item a fixar: tipo e id no agente dono."""
    kind: str = Field(max_length=30)
    ref_id: str = Field(min_length=1, max_length=500)


class PinOrderBody(BaseModel):
    """Ordem nova dos fixados."""
    ids: list[int] = Field(max_length=200)


@router.get("/search")
def hub_search(q: str = "", agent: str = "", kind: str = "", since: date | None = None, limit: int = Query(5, ge=1, le=20), hide: str = "",
               user: dict = Depends(require_user)) -> dict:
    """Busca em todos os agentes, com filtros. Cada fonte é isolada, e diário e saúde nunca entram.

    Args:
        q: Texto; com menos de 2 caracteres a resposta vem vazia.
        agent: Agentes separados por vírgula (vazio = todos).
        kind: Tipos separados por vírgula (vazio = todos).
        since: Só itens deste dia em diante.
        limit: Máximo por grupo.
        hide: Agentes trancados no aparelho, separados por vírgula (não são consultados).
        user: Usuário autenticado.
    """
    from webapp.backend.hub_search import search

    return search(q, _values(agent), _values(kind), since.isoformat() if since else None, limit, _values(hide))


@router.get("/pins")
def pins_list(hide: str = "", user: dict = Depends(require_user)) -> list[dict]:
    """Itens fixados, na ordem escolhida, sem os dos agentes em `hide`."""
    from webapp.backend import hub_pins

    return hub_pins.items(user["email"], _values(hide))


@router.post("/pins", status_code=201)
def pins_add(body: PinBody, user: dict = Depends(require_user)) -> dict:
    """Fixa um item; repetir devolve o mesmo."""
    from webapp.backend import hub_pins

    try:
        return hub_pins.add(user["email"], body.kind, body.ref_id)
    except hub_pins.PinError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/pins/order")
def pins_order(body: PinOrderBody, user: dict = Depends(require_user)) -> dict:
    """Grava a ordem dos fixados."""
    from webapp.backend import hub_pins

    hub_pins.reorder(user["email"], body.ids)
    return {"status": "ok"}


@router.delete("/pins/{pin_id}")
def pins_remove(pin_id: int, user: dict = Depends(require_user)) -> dict:
    """Retira um atalho. O item continua no agente, e `/restore` desfaz."""
    from webapp.backend import hub_pins

    if not hub_pins.remove(user["email"], pin_id):
        raise HTTPException(status_code=404, detail="Esse atalho não existe mais.")
    return {"status": "ok"}


@router.post("/pins/{pin_id}/restore")
def pins_restore(pin_id: int, user: dict = Depends(require_user)) -> dict:
    """Desfaz a retirada, na mesma posição."""
    from webapp.backend import hub_pins

    if not hub_pins.restore(user["email"], pin_id):
        raise HTTPException(status_code=404, detail="Esse atalho não existe mais.")
    return {"status": "ok"}
