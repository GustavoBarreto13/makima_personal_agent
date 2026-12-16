"""Tools da Akane para sessões de cinema (spec 086) — fachada fina sobre `showtimes/`.

Cada função devolve `{"ok": True, ...}` ou `{"ok": False, "erro", "hint"}` e nunca levanta
exceção. A lógica mora em `agents/akane/showtimes/`; aqui só ficam os nomes e as docstrings que
o modelo de IA lê para decidir quando usar cada tool.
"""

from agents.akane.showtimes import cinemas, service
from agents.akane.showtimes.sources import FonteIndisponivel


def buscar_sessoes(
    filme: str = "",
    data: str = "",
    hora_minima: str = "",
    cinemas_filtro: list[str] | None = None,
    perto_de: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
    raio_km: float = 3.0,
) -> dict:
    """Buscar sessões de cinema ("quais sessões de Duna hoje?", "o que passa perto da Paulista?").

    Sem localização, procura nos cinemas favoritos. Com `perto_de` ou latitude/longitude, procura
    em QUALQUER cinema da cidade dentro do raio e ordena a resposta por horário (cada sessão traz
    `distancia_km`).

    Args:
        filme: Parte do título, sem se preocupar com acento ou maiúsculas. Vazio = tudo em cartaz.
        data: AAAA-MM-DD. Vazio = hoje.
        hora_minima: HH:MM — só sessões a partir desse horário (ex.: "18:00").
        cinemas_filtro: Nomes ou apelidos dos favoritos (ex.: ["eldorado"]). Vazio = todos.
        perto_de: Onde a pessoa está, em texto ("região da Paulista", "Pinheiros", "shopping Iguatemi").
        latitude: Latitude, se a pessoa compartilhou a localização (use junto com longitude).
        longitude: Longitude, se a pessoa compartilhou a localização.
        raio_km: Raio da busca por proximidade (1 a 15 km; padrão 3).

    Returns:
        ok, data, total, sessoes (cinema, filme, horario, sala, idioma_formato, link_compra,
        disponivel, sessao_ref), na_watchlist, avisos e, na busca por proximidade, `perto` (centro, raio e
        cinemas próximos com distância). Use sessao_ref em agendar_sessao.
    """
    # O modelo de IA manda string vazia quando o usuário não disse o campo; a lógica espera None para "sem filtro".
    return service.buscar_sessoes(
        filme or None, data or None, hora_minima or None, cinemas_filtro or None,
        perto_de=perto_de or None, latitude=latitude, longitude=longitude, raio_km=raio_km,
    )


def em_cartaz_da_watchlist(dias: int = 3, a_partir_de: str = "") -> dict:
    """Dizer quais filmes da watchlist ("Quero ver") têm sessão nos cinemas favoritos.

    Args:
        dias: Quantos dias olhar (1 a 7).
        a_partir_de: AAAA-MM-DD inicial. Vazio = hoje.

    Returns:
        ok e filmes (movie_id, titulo, total_sessoes, sessoes de amostra).
    """
    # Cruza a watchlist ("Quero ver") com as sessões dos cinemas favoritos.
    return service.filmes_da_watchlist_em_cartaz(dias, a_partir_de or None)


def agendar_sessao(sessao_ref: str, avisar_minutos_antes: int = 60) -> dict:
    """Criar na Kaguya um evento para uma sessão de cinema escolhida.

    Args:
        sessao_ref: Id devolvido por buscar_sessoes (vale por ~30 min; senão busque de novo).
        avisar_minutos_antes: Minutos antes para o aviso no app (-1 = sem aviso).

    Returns:
        ok, tarefa_id e quando.
    """
    # A sessão é achada pelo sessao_ref guardado em cache pela busca (~30 min); o evento nasce na Kaguya com aviso no app.
    return service.agendar_sessao(sessao_ref, avisar_minutos_antes)


def listar_cinemas_favoritos() -> dict:
    """Listar os cinemas favoritos onde a Akane procura sessões.

    Returns:
        ok e cinemas (id, nome, apelido, rede).
    """
    try:
        favoritos = cinemas.listar()
    # Tool nunca levanta exceção: o erro volta como dado para o modelo explicar ao usuário.
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "erro": f"Não consegui ler os favoritos ({type(exc).__name__}).", "hint": "Tente de novo."}
    return {"ok": True, "cinemas": [{k: c[k] for k in ("id", "external_id", "name", "alias", "chain")} for c in favoritos]}


def descobrir_cinemas(busca: str = "") -> dict:
    """Procurar cinemas da cidade para favoritar (por nome, rede ou bairro).

    Args:
        busca: Ex.: "cinemark", "paulista", "belas artes". Vazio = todos.

    Returns:
        ok e cinemas (external_id, name, chain, bairro, tem_sessao, favorito).
    """
    try:
        achados = cinemas.descobrir(busca)
    except FonteIndisponivel as exc:
        return {"ok": False, "erro": str(exc), "hint": "Tente de novo em alguns minutos."}
    # Limita a 40 para a resposta caber no contexto do modelo; `total` diz quantos existem.
    return {"ok": True, "total": len(achados), "cinemas": achados[:40]}


def adicionar_cinema_favorito(external_id: str, apelido: str = "") -> dict:
    """Favoritar um cinema (use o external_id de descobrir_cinemas).

    Args:
        external_id: Id do cinema (ex.: "409").
        apelido: Nome curto opcional para filtrar depois (ex.: "eldorado").

    Returns:
        ok e o cinema cadastrado.
    """
    return cinemas.adicionar(external_id, apelido or None)


def remover_cinema_favorito(referencia: str) -> dict:
    """Tirar um cinema dos favoritos.

    Args:
        referencia: Apelido, nome ou id do cinema.

    Returns:
        ok e removidos.
    """
    return cinemas.remover(referencia)
