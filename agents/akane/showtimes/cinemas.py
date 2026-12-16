"""Cinemas favoritos da Akane (tabela `akane_cinemas`) e descoberta de novos cinemas.

Usage:
    from agents.akane.showtimes import cinemas
    cinemas.descobrir("cinemark")            # lista da Ingresso.com
    cinemas.adicionar("409", alias="eldorado")
    cinemas.listar()
"""

import os

from agents.akane.showtimes.geo import centro_por_texto, proximos
from agents.akane.showtimes.sources import FonteIndisponivel, get_source
from agents.akane.showtimes.text import normalizar
from agents.db import run_dml, run_select

# Colunas lidas em todo SELECT: uma lista só evita que as consultas fiquem diferentes entre si.
_COLUNAS = "id, source, external_id, city_id, name, alias, chain, active"


def cidade_padrao() -> str:
    """Id da cidade usada por padrão (env `AKANE_CITY_ID`, padrão "1" = São Paulo)."""
    # Lê a variável a cada chamada (não no import) para que mudar o env valha sem reiniciar.
    return os.environ.get("AKANE_CITY_ID", "1")


def listar(somente_ativos: bool = True) -> list[dict]:
    """Listar os cinemas favoritos.

    Args:
        somente_ativos: Se True, esconde os desativados.
    """
    # O filtro vira texto fixo (nunca vem do usuário), então é seguro montar o SQL assim.
    filtro = "WHERE active" if somente_ativos else ""
    return run_select(f"SELECT {_COLUNAS} FROM akane_cinemas {filtro} ORDER BY name")


def resolver(nomes: list[str] | None) -> list[dict]:
    """Transformar nomes/apelidos/ids digitados nos cinemas favoritos correspondentes.

    Args:
        nomes: Textos como "eldorado", "cinemark" ou "409". Vazio/None = todos os ativos.

    Returns:
        Cinemas ativos que casam com ALGUM dos textos (casamento parcial, sem acento/caixa).
    """
    ativos = listar()
    # Normaliza (sem acento/caixa) e descarta textos vazios, que casariam com tudo.
    termos = [normalizar(n) for n in (nomes or []) if normalizar(n)]
    if not termos:
        # Sem filtro útil = todos os favoritos ativos.
        return ativos
    achados = []
    for c in ativos:
        # Um texto só com nome + apelido + rede: o termo pode casar com qualquer um deles.
        alvo = " ".join([normalizar(c["name"]), normalizar(c["alias"]), normalizar(c["chain"])])
        if any(t in alvo or t == c["external_id"] for t in termos):
            achados.append(c)
    return achados


def descobrir(busca: str = "", cidade: str | None = None, source: str = "ingresso") -> list[dict]:
    """Procurar cinemas na fonte (para escolher quais favoritar).

    Args:
        busca: Trecho do nome, rede ou bairro (vazio = todos).
        cidade: Id da cidade na fonte.
        source: Nome da fonte.

    Returns:
        Cinemas com `favorito=True/False` indicando se já estão cadastrados.

    Raises:
        FonteIndisponivel: Se a fonte não responder.
    """
    fonte = get_source(source)
    # Nem toda fonte sabe listar cinemas (a SerpApi desligada, por exemplo).
    if not hasattr(fonte, "listar_cinemas"):
        raise FonteIndisponivel(f"A fonte {source} não sabe listar cinemas.")
    termo = normalizar(busca)
    # Conjunto de ids já favoritados, para marcar `favorito` em cada resultado.
    try:
        ja = {c["external_id"] for c in listar(somente_ativos=False) if c["source"] == source}
    except Exception:  # noqa: BLE001 — marcar "favorito" é um extra; sem banco a busca na fonte continua valendo
        ja = set()
    saida = []
    # `or` cai na cidade padrão quando nenhuma foi informada.
    for c in fonte.listar_cinemas(cidade or cidade_padrao()):
        texto = " ".join(normalizar(c[k]) for k in ("name", "chain", "bairro"))
        # Busca vazia traz tudo; com busca, pula quem não contém o trecho.
        if termo and termo not in texto:
            continue
        saida.append({**c, "favorito": c["external_id"] in ja})
    return saida


def adicionar(external_id: str, alias: str | None = None, source: str = "ingresso", cidade: str | None = None) -> dict:
    """Favoritar um cinema (cria ou reativa) e garantir o "local de sessão" dele no diário.

    Args:
        external_id: Id do cinema na fonte (ex.: "409").
        alias: Apelido curto opcional.
        source: Nome da fonte.
        cidade: Id da cidade na fonte.

    Returns:
        `{"ok": True, "cinema": {...}}` ou `{"ok": False, "erro": ..., "hint": ...}`.
    """
    # O id pode chegar como número (vindo do JSON); a tabela guarda texto.
    external_id = str(external_id).strip()
    # Só dá para favoritar um cinema que a fonte realmente lista (valida o id e traz nome/rede).
    try:
        achado = next((c for c in descobrir("", cidade, source) if c["external_id"] == external_id), None)
    except FonteIndisponivel as exc:
        return {"ok": False, "erro": str(exc), "hint": "Tente de novo em alguns minutos."}
    if not achado:
        return {"ok": False, "erro": f"Cinema {external_id} não encontrado nessa cidade.",
                "hint": "Use descobrir_cinemas para ver os ids."}
    # Upsert: favoritar de novo um cinema removido/desativado o reativa e atualiza nome e rede;
    # o apelido antigo é mantido quando nenhum novo foi informado (COALESCE).
    run_dml(
        """
        INSERT INTO akane_cinemas (source, external_id, city_id, name, alias, chain)
        VALUES (%(source)s, %(ext)s, %(city)s, %(name)s, %(alias)s, %(chain)s)
        ON CONFLICT (source, external_id) DO UPDATE
            SET active = TRUE, name = EXCLUDED.name, chain = EXCLUDED.chain,
                alias = COALESCE(EXCLUDED.alias, akane_cinemas.alias)
        """,
        {"source": source, "ext": external_id, "city": achado["city_id"], "name": achado["name"],
         "alias": (alias or "").strip() or None, "chain": achado["chain"] or None},
    )
    # O diário de filmes tem "onde assisti": o cinema favorito já vira uma opção lá.
    try:
        from agents.akane.tools import create_watch_location
        create_watch_location(achado["name"], "cinema")
    except Exception:  # noqa: BLE001 — é um extra; nunca deve impedir o cadastro
        pass
    # Relê a linha gravada para devolver o estado final (com id e active).
    cinema = run_select(f"SELECT {_COLUNAS} FROM akane_cinemas WHERE source = %(s)s AND external_id = %(e)s",
                        {"s": source, "e": external_id})[0]
    return {"ok": True, "cinema": cinema}


def remover(referencia: str) -> dict:
    """Tirar um cinema dos favoritos (por id, apelido ou nome).

    Returns:
        `{"ok": True, "removidos": [nomes]}` ou erro com `hint`.
    """
    achados = resolver([referencia]) if referencia else []
    # Nenhum casamento: nada a apagar.
    if not achados:
        return {"ok": False, "erro": f"Nenhum favorito casa com {referencia!r}.", "hint": "Veja listar_cinemas_favoritos."}
    # Ambíguo: apagar às cegas poderia remover o cinema errado, então pede mais precisão.
    if len(achados) > 1:
        return {"ok": False, "erro": "Mais de um cinema casa com esse texto: " + ", ".join(c["name"] for c in achados),
                "hint": "Seja mais específico (apelido ou id)."}
    run_dml("DELETE FROM akane_cinemas WHERE id = %(id)s", {"id": achados[0]["id"]})
    return {"ok": True, "removidos": [achados[0]["name"]]}


def perto(texto: str | None = None, lat: float | None = None, lng: float | None = None,
          raio_km: float = 3.0, limite: int = 8, cidade: str | None = None, source: str = "ingresso") -> dict:
    """Achar cinemas (favoritos ou não) perto de um lugar.

    Use `lat`+`lng` (ex.: localização compartilhada no WhatsApp) ou `texto` ("região da Paulista").

    Args:
        texto: Lugar em texto; casado com nome/bairro/endereço dos cinemas da cidade.
        lat: Latitude do ponto.
        lng: Longitude do ponto.
        raio_km: Raio de busca em km (1 a 15).
        limite: Máximo de cinemas.
        cidade: Id da cidade na fonte.
        source: Nome da fonte.

    Returns:
        `{"ok": True, "centro": "...", "raio_km", "cinemas": [{..., "distancia_km", "favorito"}]}`
        ou `{"ok": False, "erro", "hint"}`.
    """
    # Limita o raio entre 1 e 15 km para a busca não ficar inútil nem pesada.
    raio_km = max(1.0, min(float(raio_km or 3.0), 15.0))
    try:
        # Só cinemas com sessão: um cinema sem programação não ajuda quem quer ir ao cinema.
        todos = [c for c in descobrir("", cidade, source) if c["tem_sessao"]]
    except FonteIndisponivel as exc:
        return {"ok": False, "erro": str(exc), "hint": "Tente de novo em alguns minutos."}

    # Coordenadas explícitas têm prioridade sobre o texto (são mais precisas).
    if lat is not None and lng is not None:
        ponto, descricao = (float(lat), float(lng)), "sua localização"
    elif texto and texto.strip():
        centro = centro_por_texto(texto, todos)
        if not centro:
            return {"ok": False, "erro": f"Não consegui situar {texto!r} no mapa dos cinemas.",
                    "hint": "Diga um bairro/shopping/avenida que tenha cinema, ou compartilhe a localização (latitude e longitude)."}
        ponto, descricao = (centro[0], centro[1]), f"{texto.strip()} (perto de {', '.join(centro[2][:2])})"
    else:
        return {"ok": False, "erro": "Informe onde você está.", "hint": "Passe perto_de (texto) ou latitude e longitude."}

    # Ordena por distância e corta no limite pedido.
    achados = proximos(todos, ponto[0], ponto[1], raio_km, limite)
    if not achados:
        return {"ok": False, "erro": f"Nenhum cinema a até {raio_km:g} km de {descricao}.", "hint": "Aumente o raio (até 15 km)."}
    return {"ok": True, "centro": descricao, "raio_km": raio_km, "cinemas": achados}
