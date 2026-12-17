"""Orquestração das sessões de cinema: junta cinemas favoritos, fontes, cache e filtros.

É a única porta de entrada usada pelas tools MCP, pela rota do webapp e pelo CLI.
Todas as funções devolvem dicionários prontos para virar JSON: `{"ok": True, ...}` ou
`{"ok": False, "erro": "...", "hint": "..."}` (nunca levantam exceção para o chat).

Usage:
    from agents.akane.showtimes.service import buscar_sessoes
    buscar_sessoes("duna", hora_minima="18:00")
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from agents.akane.showtimes import cinemas as cinemas_db
from agents.akane.showtimes.cache import CACHE
from agents.akane.showtimes.filters import filtrar, validar_hora
from agents.akane.showtimes.models import Sessao
from agents.akane.showtimes.sources import FonteIndisponivel, get_source
from agents.akane.showtimes.text import normalizar
from agents.db import run_select

# Fuso do usuário. NUNCA usar date.today(): o servidor roda em UTC.
_TZ = ZoneInfo("America/Sao_Paulo")

# Quantas sessões no máximo vão para o chat (evita estourar o contexto do agente).
LIMITE_SESSOES = 80
# Máximo de cinemas consultados ao mesmo tempo.
_PARALELISMO = 6


def _agora() -> datetime:
    """Instante atual no fuso de São Paulo."""
    return datetime.now(_TZ)


def _erro(erro: str, hint: str) -> dict:
    """Montar o retorno de erro padrão."""
    return {"ok": False, "erro": erro, "hint": hint}


def _validar_data(data: str | None, hoje: date) -> date:
    """Converter `AAAA-MM-DD` em data (vazio = hoje).

    Raises:
        ValueError: Se o formato for inválido.
    """
    if not data:
        return hoje
    try:
        return datetime.strptime(data.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Data inválida: {data!r}. Use AAAA-MM-DD (ex.: 2026-12-20).") from None


def _programacao(favoritos: list[dict], datas: list[date], usar_cache: bool) -> tuple[list[Sessao], list[str]]:
    """Buscar a programação de vários cinemas em várias datas, em paralelo.

    Uma falha isolada (cinema fora do ar, formato estranho) vira aviso e não derruba o resto.

    Returns:
        `(sessoes, avisos)`.
    """
    # Produto cartesiano (cinema × dia) executado em paralelo com limite de concorrência.
    tarefas = [(c, d) for c in favoritos for d in datas]

    def _uma(par: tuple[dict, date]):
        """Busca a programação de UM cinema em UM dia (usa o cache antes de ir à fonte)."""
        cinema, dia = par
        chave = (cinema["source"], cinema["external_id"], dia.isoformat())
        if usar_cache:
            em_cache = CACHE.obter(chave)
            if em_cache is not None:
                return em_cache, None
        try:
            sessoes = get_source(cinema["source"]).buscar(cinema, dia.isoformat())
        except FonteIndisponivel as exc:
            return [], f"{cinema['name']}: {exc}"
        except Exception as exc:  # noqa: BLE001 — qualquer bug de parser fica isolado neste cinema
            return [], f"{cinema['name']}: erro inesperado ({type(exc).__name__})."
        CACHE.guardar(chave, sessoes)
        return sessoes, None

    sessoes: list[Sessao] = []
    avisos: list[str] = []
    with ThreadPoolExecutor(max_workers=_PARALELISMO) as pool:
        for lista, aviso in pool.map(_uma, tarefas):
            sessoes.extend(lista)
            if aviso and aviso not in avisos:
                avisos.append(aviso)
    return sessoes, avisos


def _watchlist() -> list[dict]:
    """Filmes do "Quero ver" (`id`, `title`, `year`). Vazio se o banco falhar."""
    try:
        return run_select(
            "SELECT id, title, year FROM movies WHERE deleted = FALSE AND status = 'watchlist'"
        )
    except Exception:  # noqa: BLE001 — a watchlist é um extra; a busca principal segue sem ela
        return []


def casar_com_watchlist(sessao: Sessao, watchlist: list[dict]) -> dict | None:
    """Achar o filme da watchlist que corresponde a uma sessão.

    O catálogo guarda o título em inglês (TMDB), então comparamos com o título local E com o
    original da Ingresso.com. Exige título igual (normalizado); se os dois anos são conhecidos,
    aceita no máximo 1 ano de diferença (lançamento ≠ estreia no Brasil).

    Returns:
        A linha da watchlist, ou None.
    """
    # Compara tanto o título localizado quanto o original (TMDB geralmente usa o título em inglês).
    nomes = {normalizar(sessao.filme), normalizar(sessao.filme_original)} - {""}
    for filme in watchlist:
        if normalizar(filme["title"]) not in nomes:
            continue
        # Tolerância de 1 ano cobre filmes lançados em festival/EUA no fim do ano e estreados aqui no seguinte.
        if filme.get("year") and sessao.ano and abs(int(filme["year"]) - int(sessao.ano)) > 1:
            continue
        return filme
    return None


def buscar_sessoes(
    filme: str | None = None,
    data: str | None = None,
    hora_minima: str | None = None,
    cinemas: list[str] | None = None,
    *,
    perto_de: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    raio_km: float = 3.0,
    usar_cache: bool = True,
    agora: datetime | None = None,
) -> dict:
    """Buscar sessões de cinema nos cinemas favoritos.

    Args:
        filme: Trecho do título (sem acento/caixa); vazio = todos os filmes em cartaz.
        data: `AAAA-MM-DD`; vazio = hoje (fuso de São Paulo).
        hora_minima: `HH:MM`; só sessões desse horário em diante.
        cinemas: Nomes/apelidos/ids dos favoritos; vazio = todos os ativos.
        perto_de: Lugar em texto ("região da Paulista"). Troca os favoritos pelos cinemas
            (favoritos ou não) dentro do raio — veja `cinemas.perto`.
        latitude: Latitude de quem pergunta (alternativa ao `perto_de`).
        longitude: Longitude de quem pergunta.
        raio_km: Raio da busca por proximidade, em km (1 a 15).
        usar_cache: False força dados frescos.
        agora: Instante atual (só para testes).

    Returns:
        `{"ok", "data", "total", "sessoes": [...], "na_watchlist": [títulos], "avisos": [...]}`
        (com `perto` = centro, raio e cinemas próximos quando a busca é por proximidade) ou `{"ok": False, "erro", "hint"}`.
    """
    # 1. Valida entrada e decide o conjunto de cinemas (proximidade vs. favoritos cadastrados).
    agora = agora or _agora()
    try:
        dia = _validar_data(data, agora.date())
        hora_minima = validar_hora(hora_minima)
    except ValueError as exc:
        return _erro(str(exc), "Datas são AAAA-MM-DD e horários HH:MM.")

    perto = None
    distancias: dict[str, float] = {}
    if perto_de or (latitude is not None and longitude is not None):
        # Busca por proximidade: vale qualquer cinema da cidade dentro do raio, não só os favoritos.
        achado = cinemas_db.perto(perto_de, latitude, longitude, raio_km)
        if not achado["ok"]:
            return _erro(achado["erro"], achado["hint"])
        favoritos = [{"source": "ingresso", "external_id": c["external_id"], "city_id": c["city_id"], "name": c["name"]}
                     for c in achado["cinemas"]]
        distancias = {c["external_id"]: c["distancia_km"] for c in achado["cinemas"]}
        perto = {"centro": achado["centro"], "raio_km": achado["raio_km"],
                 "cinemas": [{"nome": c["name"], "distancia_km": c["distancia_km"], "favorito": c["favorito"]}
                             for c in achado["cinemas"]]}
    else:
        try:
            favoritos = cinemas_db.resolver(cinemas)
        except Exception as exc:  # noqa: BLE001
            return _erro(f"Não consegui ler os cinemas favoritos ({type(exc).__name__}).", "Tente de novo.")
        if not favoritos:
            if cinemas:
                return _erro(f"Nenhum cinema favorito casa com {cinemas}.", "Veja listar_cinemas_favoritos.")
            return _erro("Você ainda não tem cinemas favoritos.", "Use descobrir_cinemas e adicionar_cinema_favorito.")

    sessoes, avisos = _programacao(favoritos, [dia], usar_cache)
    # Só aplicamos "esconder as que já passaram" quando a data pedida é hoje.
    resultado = filtrar(sessoes, filme=filme, hora_minima=hora_minima, agora=agora if dia == agora.date() else None)

    # 2. Cruza com a watchlist e limita a saída a LIMITE_SESSOES para não estourar o contexto do chat.
    watchlist = _watchlist()
    na_watchlist = sorted({f["title"] for s in resultado if (f := casar_com_watchlist(s, watchlist))})
    sessoes_json = []
    for s in resultado[:LIMITE_SESSOES]:
        d = s.para_dict()
        if s.cinema_id in distancias:
            d["distancia_km"] = distancias[s.cinema_id]
        sessoes_json.append(d)
    retorno = {
        "ok": True,
        "data": dia.isoformat(),
        "total": len(resultado),
        "truncado": len(resultado) > LIMITE_SESSOES,
        "sessoes": sessoes_json,
        "na_watchlist": na_watchlist,
        "avisos": avisos,
    }
    if perto:
        retorno["perto"] = perto
    return retorno


def filmes_da_watchlist_em_cartaz(dias: int = 1, a_partir_de: str | None = None, *,
                                  usar_cache: bool = True, agora: datetime | None = None) -> dict:
    """Cruzar a programação dos favoritos com os filmes do "Quero ver".

    Args:
        dias: Quantos dias olhar (1 a 7), contando da data inicial.
        a_partir_de: `AAAA-MM-DD` inicial; vazio = hoje.
        usar_cache: False força dados frescos.
        agora: Instante atual (só para testes).

    Returns:
        `{"ok", "filmes": [{"movie_id", "titulo", "sessoes": [...]}], "avisos"}` ou erro.
    """
    # 1. Valida entrada e decide o conjunto de cinemas (proximidade vs. favoritos cadastrados).
    agora = agora or _agora()
    try:
        inicio = _validar_data(a_partir_de, agora.date())
    except ValueError as exc:
        return _erro(str(exc), "Use AAAA-MM-DD.")
    # Limita a janela a 1..7 dias para não multiplicar chamadas às fontes externas.
    dias = max(1, min(int(dias), 7))
    favoritos = cinemas_db.resolver(None)
    if not favoritos:
        return _erro("Você ainda não tem cinemas favoritos.", "Use descobrir_cinemas e adicionar_cinema_favorito.")
    # 2. Cruza com a watchlist e limita a saída a LIMITE_SESSOES para não estourar o contexto do chat.
    watchlist = _watchlist()
    if not watchlist:
        return {"ok": True, "filmes": [], "avisos": ["Sua watchlist está vazia."]}

    datas = [inicio + timedelta(days=i) for i in range(dias)]
    sessoes, avisos = _programacao(favoritos, datas, usar_cache)
    # Sessões de hoje que já passaram não contam como "em cartaz para ir".
    sessoes = filtrar(sessoes, agora=agora)

    por_filme: dict[str, dict] = {}
    for s in sessoes:
        achado = casar_com_watchlist(s, watchlist)
        if not achado:
            continue
        item = por_filme.setdefault(achado["id"], {"movie_id": achado["id"], "titulo": achado["title"], "sessoes": []})
        item["sessoes"].append(s.para_dict())
    filmes = sorted(por_filme.values(), key=lambda f: f["titulo"])
    for f in filmes:
        f["total_sessoes"] = len(f["sessoes"])
        f["sessoes"] = f["sessoes"][:10]  # amostra: o resto se busca com buscar_sessoes
    return {"ok": True, "filmes": filmes, "avisos": avisos}


def agendar_sessao(sessao_ref: str, avisar_minutos_antes: int = 60) -> dict:
    """Criar na Kaguya um evento para a sessão escolhida.

    Args:
        sessao_ref: Id devolvido por `buscar_sessoes` (vale enquanto a busca está no cache, ~30 min).
        avisar_minutos_antes: Quantos minutos antes o app avisa por push (-1 = não avisar).

    Returns:
        `{"ok": True, "tarefa_id", "quando"}` ou erro com `hint`.
    """
    # A sessão precisa estar viva no cache em memória; se expirou, pede uma nova busca ao usuário.
    sessao = CACHE.achar_sessao((sessao_ref or "").strip())
    if not sessao:
        return _erro("Não achei essa sessão (a busca pode ter expirado).", "Busque as sessões de novo e use o sessao_ref novo.")
    try:
        from agents.kaguya.tools_tasks import create_task  # import tardio: evita ciclo entre agentes
        descricao = (
            f"Cinema: {sessao.cinema} · {sessao.sala}\n"
            f"Formato: {sessao.idioma_formato or '—'}\n"
            f"Comprar: {sessao.link_compra}"
        )
        res = create_task(
            title=f"🎬 {sessao.filme} — {sessao.cinema}",
            type="event", due_date=sessao.data, due_time=sessao.horario,
            description=descricao, reminder_lead_min=avisar_minutos_antes,
        )
    except Exception as exc:  # noqa: BLE001
        return _erro(f"Não consegui falar com a Kaguya ({type(exc).__name__}).", "Tente de novo.")
    if res.get("status") != "ok":
        return _erro(res.get("message", "A Kaguya recusou o evento."), "Confira a data e o horário.")
    return {"ok": True, "tarefa_id": res.get("id"), "quando": f"{sessao.data} {sessao.horario}",
            "filme": sessao.filme, "cinema": sessao.cinema}
