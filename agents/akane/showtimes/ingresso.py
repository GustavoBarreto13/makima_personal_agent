"""Fonte de dados: API pública da Ingresso.com (sem login).

Endpoints usados (confirmados em 15/12/2026, ver `specs/086-akane-sessoes-cinema/spec.md`):
    GET /v0/states                                           → cidades (`id` da cidade)
    GET /v0/theaters/city/{cidade}?partnership=home          → cinemas da cidade
    GET /v0/sessions/city/{cidade}/theater/{cinema}?date=…   → sessões de UM dia

Cuidados:
    - Sempre enviar `date`: sem ele a API devolve ~23 dias (1 MB).
    - Sessão de madrugada aparece no dia anterior; o horário/data REAIS vêm em `realDate`.

Usage:
    from agents.akane.showtimes.ingresso import IngressoSource
    IngressoSource().buscar({"external_id": "409", "name": "Cinemark Eldorado", "city_id": "1"}, "2026-12-15")
"""

import os    # Lê a URL base (permite trocar em testes)
import time  # Pausa entre tentativas

import requests  # Cliente HTTP (já usado pela Akane com o TMDB)

from agents.akane.showtimes.geo import sanear_coordenadas
from agents.akane.showtimes.models import Sessao
from agents.akane.showtimes.sources import FonteIndisponivel

# Endereço da API; pode ser trocado por variável de ambiente (útil em testes).
BASE_URL = os.environ.get("INGRESSO_API_BASE", "https://api-content.ingresso.com/v0")

# Cabeçalhos de navegador de verdade: alguns servidores recusam clientes "sem cara de browser".
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "pt-BR,pt;q=0.9",
}

# Lista de cinemas por cidade: {cidade: (quando, lista)} — validade de 1 dia.
_CINEMAS_CACHE: dict[str, tuple[float, list[dict]]] = {}

TIMEOUT_SEGUNDOS = 10
TENTATIVAS = 3  # 1 tentativa + 2 repetições


def _get_json(caminho: str, params: dict | None = None):
    """Fazer um GET e devolver o JSON, repetindo com pausa crescente se falhar.

    Args:
        caminho: Parte do endereço depois de `BASE_URL` (ex.: "/states").
        params: Parâmetros da query string.

    Raises:
        FonteIndisponivel: Se todas as tentativas falharem ou o corpo não for JSON.
    """
    ultimo_erro = ""
    for tentativa in range(TENTATIVAS):
        try:
            resposta = requests.get(f"{BASE_URL}{caminho}", params=params, headers=HEADERS, timeout=TIMEOUT_SEGUNDOS)
            # 4xx (exceto 429) não melhora tentando de novo
            if resposta.status_code == 200:
                return resposta.json()
            ultimo_erro = f"HTTP {resposta.status_code}"
            if 400 <= resposta.status_code < 500 and resposta.status_code != 429:
                break
        except (requests.RequestException, ValueError) as exc:
            ultimo_erro = str(exc)
        if tentativa < TENTATIVAS - 1:
            time.sleep(0.5 * (2 ** tentativa))  # 0,5 s, depois 1 s
    raise FonteIndisponivel(f"Ingresso.com não respondeu ({ultimo_erro}).")


def _data_hora_reais(sessao: dict) -> tuple[str, str] | None:
    """Descobrir a data e a hora REAIS de uma sessão.

    Sessão de madrugada vem listada no dia anterior, mas `realDate.localDate` traz o instante
    certo (ex.: "2026-12-16T00:01:00-03:00"). Sem ele, usamos `date.localDate`/`time`.

    Returns:
        `("AAAA-MM-DD", "HH:MM")` ou None se não há como saber o horário.
    """
    # Prioriza `realDate` (instante real de sessões da madrugada) antes de cair em `date` ou `time`.
    for campo in ("realDate", "date"):
        local = (sessao.get(campo) or {}).get("localDate")
        if isinstance(local, str) and len(local) >= 16 and local[10] == "T":
            return local[:10], local[11:16]
    # Fallback quando a API só devolve o horário curto ("9:30" → "09:30") sem data.
    hora = sessao.get("time")
    if isinstance(hora, str) and len(hora) >= 4:
        return "", hora[:5].zfill(5)
    return None


def parse_sessoes(payload, cinema_id: str, cinema_nome: str, data_pedida: str) -> list[Sessao]:
    """Converter a resposta da API em sessões padronizadas (parser tolerante).

    Campos faltando não derrubam nada: a sessão sem horário é descartada e o resto segue.

    Args:
        payload: JSON devolvido pela API (lista de dias).
        cinema_id: Id do cinema.
        cinema_nome: Nome do cinema.
        data_pedida: `AAAA-MM-DD` pedida (usada se a sessão não trouxer data).

    Returns:
        Lista de `Sessao`.

    Raises:
        FonteIndisponivel: Se o formato geral não for o esperado (não é uma lista).
    """
    if not isinstance(payload, list):
        raise FonteIndisponivel(f"{cinema_nome}: resposta em formato inesperado.")

    # Estrutura aninhada da API: lista de dias → movies → rooms → sessions.
    sessoes: list[Sessao] = []
    for dia in payload:
        if not isinstance(dia, dict):
            continue
        for filme in dia.get("movies") or []:
            for sala in filme.get("rooms") or []:
                for s in sala.get("sessions") or []:
                    quando = _data_hora_reais(s)
                    if not quando:
                        continue
                    data, hora = quando
                    # A API alterna entre `type` (lista de strings) e `types` (lista de dicts com `name`).
                    tipos = s.get("type") or [t.get("name") for t in (s.get("types") or []) if isinstance(t, dict)]
                    preco = s.get("price")
                    sessoes.append(Sessao(
                        cinema=cinema_nome,
                        cinema_id=str(cinema_id),
                        filme=filme.get("title") or "",
                        filme_original=filme.get("originalTitle") or "",
                        ano=filme.get("releaseYear") if isinstance(filme.get("releaseYear"), int) else None,
                        data=data or dia.get("date") or data_pedida,
                        horario=hora,
                        sala=s.get("room") or sala.get("name") or "",
                        idioma_formato=" · ".join(str(t) for t in tipos if t),
                        link_compra=s.get("siteURL") or "",
                        disponivel=bool(s.get("enabled", True)),
                        preco=float(preco) if isinstance(preco, (int, float)) else None,
                        fonte="ingresso",
                    ))
    return sessoes


class IngressoSource:
    """Fonte `ingresso`: sessões e cinemas da Ingresso.com."""

    nome = "ingresso"

    def buscar(self, cinema: dict, data: str) -> list[Sessao]:
        """Buscar as sessões de um cinema numa data (ver `ShowtimeSource.buscar`)."""
        cidade = cinema.get("city_id") or os.environ.get("AKANE_CITY_ID", "1")
        payload = _get_json(
            f"/sessions/city/{cidade}/theater/{cinema['external_id']}",
            {"partnership": "home", "date": data},
        )
        return parse_sessoes(payload, cinema["external_id"], cinema.get("name") or cinema["external_id"], data)

    def listar_cinemas(self, cidade: str | None = None) -> list[dict]:
        """Listar os cinemas de uma cidade (para o "descobrir").

        Returns:
            `[{"external_id", "name", "chain", "bairro", "tem_sessao", "city_id"}]`.

        Raises:
            FonteIndisponivel: Se a API não responder.
        """
        cidade = str(cidade or os.environ.get("AKANE_CITY_ID", "1"))
        # A lista de cinemas quase não muda: guardamos por 1 dia para a busca "perto de" não repetir a chamada.
        guardado = _CINEMAS_CACHE.get(cidade)
        # Devolve cópias rasas dos dicts para que o chamador não mute o cache compartilhado.
        if guardado and time.monotonic() - guardado[0] < 24 * 3600:
            return [dict(c) for c in guardado[1]]
        payload = _get_json(f"/theaters/city/{cidade}", {"partnership": "home"})
        if not isinstance(payload, list):
            raise FonteIndisponivel("Lista de cinemas em formato inesperado.")
        lista = []
        for t in payload:
            if not isinstance(t, dict) or not t.get("id"):
                continue
            geo = t.get("geolocation") or {}
            lat, lng = geo.get("lat"), geo.get("lng")
            lista.append({
                "external_id": str(t.get("id")),
                "name": t.get("name") or "",
                "chain": t.get("corporation") or "",
                "bairro": t.get("neighborhood") or "",
                "endereco": " ".join(str(x) for x in (t.get("address"), t.get("number")) if x),
                "lat": float(lat) if isinstance(lat, (int, float)) else None,
                "lng": float(lng) if isinstance(lng, (int, float)) else None,
                "tem_sessao": bool((t.get("properties") or {}).get("hasSession")),
                "city_id": cidade,
            })
        lista = sanear_coordenadas(lista)  # a API às vezes erra sinal/cidade das coordenadas
        _CINEMAS_CACHE[cidade] = (time.monotonic(), lista)
        return [dict(c) for c in lista]
