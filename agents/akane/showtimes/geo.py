"""Geografia PURA (sem rede e sem banco): distância entre pontos e "perto de um lugar".

O pedido "estou na região da Paulista" vira um ponto (latitude/longitude) e uma lista dos cinemas
dentro de um raio. O ponto vem de duas formas, ambas SEM serviço externo de mapas:
    1. coordenadas enviadas por quem chama (ex.: o WhatsApp permite compartilhar localização);
    2. o texto do lugar casado com nome/bairro/endereço dos próprios cinemas da cidade
       ("paulista" casa com "Cinemark Paulista", bairro Bela Vista, "Av. Paulista"...).

Usage:
    from agents.akane.showtimes.geo import centro_por_texto, proximos
    centro = centro_por_texto("região da Paulista", cinemas)   # (lat, lng, ["Cinemark Paulista"])
    proximos(cinemas, centro[0], centro[1], raio_km=3)
"""

import math

from agents.akane.showtimes.text import normalizar

# Palavras que só "enfeitam" o pedido e não ajudam a achar o lugar.
_ENFEITES = {
    "regiao", "perto", "proximo", "proxima", "da", "de", "do", "das", "dos", "na", "no", "nas", "nos",
    "aqui", "por", "em", "ali", "la", "avenida", "av", "rua", "r", "estou", "to", "ta", "pela", "pelo", "a", "o",
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distância em linha reta (km) entre dois pontos da Terra.

    Example:
        >>> round(haversine_km(-23.5614, -46.6559, -23.5614, -46.6559), 2)
        0.0
        >>> 0.9 < haversine_km(-23.5614, -46.6559, -23.5614, -46.6459) < 1.2
        True
    """
    r = 6371.0088  # raio médio da Terra em km
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def centro_por_texto(texto: str, cinemas: list[dict]) -> tuple[float, float, list[str]] | None:
    """Achar o ponto central de um lugar descrito em texto, usando os próprios cinemas.

    Todas as palavras úteis do texto precisam aparecer no nome, bairro, rede ou endereço do cinema.
    O centro é a média das coordenadas dos cinemas que casam.

    Args:
        texto: Ex.: "região da Paulista", "Pinheiros", "shopping eldorado".
        cinemas: Cinemas com `name`, `bairro`, `chain`, `endereco`, `lat`, `lng`.

    Returns:
        `(lat, lng, nomes_dos_cinemas_que_casaram)` ou None se nada casar.

    Example:
        >>> c = [{"name": "Cinemark Paulista", "bairro": "Bela Vista", "chain": "Cinemark", "endereco": "R Treze de maio 1947", "lat": -23.57, "lng": -46.64}]
        >>> centro_por_texto("região da Paulista", c)[2]
        ['Cinemark Paulista']
        >>> centro_por_texto("lugar nenhum", c) is None
        True
    """
    # Remove palavras genéricas ("região", "perto", "av") para exigir match apenas nos termos úteis.
    palavras = [p for p in normalizar(texto).split() if p not in _ENFEITES]
    if not palavras:
        return None
    com_coord = [c for c in cinemas if c.get("lat") is not None and c.get("lng") is not None]

    def _casam(campos: tuple[str, ...]) -> list[dict]:
        """Cinemas em que TODAS as palavras úteis aparecem nos campos dados."""
        achados_ = []
        for c in com_coord:
            alvo = " ".join(normalizar(str(c.get(k) or "")) for k in campos)
            if all(p in alvo for p in palavras):
                achados_.append(c)
        return achados_

    # Nível 1: nome ou rua ("Paulista" → Av. Paulista e Cinemark Paulista). Só se nada casar,
    # nível 2: bairro/rede ("Pinheiros", "Cinemark") — bairro é impreciso e "Jardim Paulista" não é a Paulista.
    achados = _casam(("name", "endereco")) or _casam(("bairro", "chain"))
    if not achados:
        return None
    # Centróide simples (média aritmética): suficiente para raios urbanos de poucos km.
    lat = sum(c["lat"] for c in achados) / len(achados)
    lng = sum(c["lng"] for c in achados) / len(achados)
    return lat, lng, [c["name"] for c in achados]


def proximos(cinemas: list[dict], lat: float, lng: float, raio_km: float = 3.0, limite: int = 8) -> list[dict]:
    """Cinemas dentro de um raio, do mais perto ao mais longe.

    Args:
        cinemas: Cinemas com `lat` e `lng` (os sem coordenadas são ignorados).
        lat: Latitude do ponto.
        lng: Longitude do ponto.
        raio_km: Raio máximo em km.
        limite: Quantos cinemas devolver, no máximo.

    Returns:
        Cópias dos cinemas com `distancia_km` (1 casa decimal), ordenadas por distância.
    """
    # Copia o dict para não mutar a lista original e arredonda para exibição no chat.
    saida = []
    for c in cinemas:
        if c.get("lat") is None or c.get("lng") is None:
            continue
        d = haversine_km(lat, lng, c["lat"], c["lng"])
        if d <= raio_km:
            saida.append({**c, "distancia_km": round(d, 1)})
    return sorted(saida, key=lambda c: c["distancia_km"])[:limite]


def sanear_coordenadas(cinemas: list[dict], max_km_do_centro: float = 120.0) -> list[dict]:
    """Corrigir ou descartar coordenadas obviamente erradas vindas da fonte.

    A API da Ingresso.com às vezes traz longitude sem o sinal negativo ou latitude de outra
    cidade. Regras: (1) no Brasil toda longitude é negativa, então `+46.6` vira `-46.6`;
    (2) coordenadas fora do Brasil ou a mais de `max_km_do_centro` km da mediana da cidade
    são descartadas (viram None — o cinema continua existindo, só não entra na busca por distância).

    Args:
        cinemas: Cinemas com `lat`/`lng` (podem ser None).
        max_km_do_centro: Distância máxima aceita até o centro (mediana) da cidade.

    Returns:
        Nova lista, com `lat`/`lng` corrigidos ou None.

    Example:
        >>> cs = [{"lat": -23.5, "lng": -46.6}, {"lat": -23.6, "lng": 46.7}, {"lat": -21.1, "lng": -47.8}, {"lat": -23.55, "lng": -46.65}]
        >>> [(round(c["lat"], 1) if c["lat"] else None, c["lng"]) for c in sanear_coordenadas(cs)]
        [(-23.5, -46.6), (-23.6, -46.7), (None, None), (-23.6, -46.65)]
    """
    corrigidos = []
    for c in cinemas:
        lat, lng = c.get("lat"), c.get("lng")
        if lat is not None and lng is not None and lng > 0:
            lng = -lng  # sinal esquecido (Brasil = hemisfério oeste)
        # Caixa aproximada do território brasileiro; coordenadas fora disso são lixo da API.
        if lat is None or lng is None or not (-34.0 <= lat <= 6.0 and -74.0 <= lng <= -34.0):
            lat = lng = None
        corrigidos.append({**c, "lat": lat, "lng": lng})

    # Usa a mediana (robusta a outliers) como centro da cidade para descartar cinemas de outra região.
    validos = [c for c in corrigidos if c["lat"] is not None]
    if len(validos) >= 3:
        mediana_lat = sorted(c["lat"] for c in validos)[len(validos) // 2]
        mediana_lng = sorted(c["lng"] for c in validos)[len(validos) // 2]
        for c in corrigidos:
            if c["lat"] is not None and haversine_km(mediana_lat, mediana_lng, c["lat"], c["lng"]) > max_km_do_centro:
                c["lat"] = c["lng"] = None
    return corrigidos
