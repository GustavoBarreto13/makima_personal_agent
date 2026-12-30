"""Motor PURO da Futaba (sem acesso a banco de dados ou rede).

Centraliza:
- Fuso horário local obrigatório (``America/Sao_Paulo``);
- Normalização de títulos e tags;
- Cálculo híbrido de minutos (``GREATEST(steam + xbox, manual)``);
- Cálculo de custo por hora (``R$/h``);
- Validação de nota (``0.5–5.0`` passo ``0.5``), status, plataformas e marcos;
- Regras de transição de status / ``completed_100`` / datas;
- Filtro e sorteio da Roleta de Backlog.
"""

from __future__ import annotations

import random
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

TZ_LOCAL = ZoneInfo("America/Sao_Paulo")

VALID_STATUSES: tuple[str, ...] = (
    "jogando",
    "backlog",
    "zerado",
    "continuo",
    "pausado",
    "abandonado",
    "wishlist",
    "biblioteca",
)

VALID_PLATFORMS: tuple[str, ...] = (
    "steam",
    "xbox",
    "pc_gamepass",
    "pc",
    "ambos",
    "outro",
)

VALID_MILESTONES: tuple[str, ...] = (
    "started",
    "beaten",
    "100_percent",
    "abandoned",
)

VALID_VAULT_KINDS: tuple[str, ...] = (
    "build",
    "guia",
    "wiki",
    "video",
    "mod",
    "outro",
)


def now_local() -> datetime:
    """Retorna o datetime atual no fuso ``America/Sao_Paulo``."""
    return datetime.now(TZ_LOCAL)


def today_local() -> date:
    """Retorna a data local (``America/Sao_Paulo``), nunca ``date.today()``."""
    return now_local().date()


# Janela (em dias) em que um jogo ainda conta como "jogando agora" na importação das lojas.
RECENT_WINDOW_DAYS = 14


def _momento_local(value: int | float | str | datetime | None) -> datetime | None:
    """Converte o horário informado por uma loja em data e hora de São Paulo.

    A Steam informa um número (segundos desde 1970, ``rtime_last_played``) e a Xbox um texto ISO
    (``lastTimePlayed``). Valores vazios, zero ou inválidos viram ``None`` (= "não sei").

    Args:
        value: Número da Steam, texto da Xbox, ``datetime`` ou vazio.

    Returns:
        O momento no fuso ``America/Sao_Paulo``, ou ``None``.
    """
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, datetime):
            moment = value
        elif isinstance(value, (int, float)):
            moment = datetime.fromtimestamp(float(value), tz=ZoneInfo("UTC"))
        else:
            moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo("UTC"))
    # Converte para o fuso local antes de pegar o dia (jogou às 23h? ainda é o mesmo dia local).
    return moment.astimezone(TZ_LOCAL)


def last_played_date(value: int | float | str | datetime | None) -> date | None:
    """Converte a "última vez jogado" de uma loja em data local.

    Example:
        >>> last_played_date(0) is None
        True
        >>> last_played_date("2026-11-15T23:30:00Z")
        datetime.date(2026, 11, 15)
    """
    moment = _momento_local(value)
    return moment.date() if moment else None


def session_day(
    value: int | float | str | datetime | None,
    today: date,
    *,
    minutes_before: int = 0,
) -> date:
    """Diz em que dia uma sessão sincronizada foi jogada.

    A sincronização roda de 6 em 6 horas, muitas vezes de madrugada. Por isso o dia vem do horário
    informado pela loja, e não do dia em que a sincronização rodou. A sessão pertence ao dia em que
    COMEÇOU: jogar das 23h à 1h conta como o primeiro dia.

    Args:
        value: Horário informado pela loja (ver ``last_played_date``).
        today: Data local de hoje, usada se a loja não informou nada.
        minutes_before: Minutos a voltar para achar o começo. A Xbox já informa o começo (use 0);
            a Steam informa o fim (use a duração da sessão).

    Returns:
        O dia local da sessão, nunca no futuro.

    Example:
        >>> session_day("2026-12-29T22:47:36Z", date(2026, 12, 30))
        datetime.date(2026, 12, 29)
        >>> session_day("2026-11-10T03:20:00Z", date(2026, 11, 10), minutes_before=60)
        datetime.date(2026, 11, 9)
        >>> session_day(None, date(2026, 12, 30))
        datetime.date(2026, 12, 30)
    """
    moment = _momento_local(value)
    if moment is None:
        return today
    return min((moment - timedelta(minutes=minutes_before)).date(), today)


def initial_import_status(
    has_activity: bool,
    last_played: date | None,
    today: date,
    *,
    assume_recent: bool = False,
    window_days: int = RECENT_WINDOW_DAYS,
) -> str:
    """Escolhe o status de um jogo recém-importado de uma loja.

    Só vira ``jogando`` o que foi jogado de fato nos últimos ``window_days`` dias; o resto entra
    em ``biblioteca``. Assim a tela "Jogando" não enche de jogos antigos (poucas escolhas).

    Args:
        has_activity: O jogo tem horas ou conquistas (senão é só da biblioteca).
        last_played: Dia da última jogada, ou ``None`` se a loja não informou.
        today: Data local de hoje.
        assume_recent: Usar ``True`` quando a própria consulta já é "jogados recentemente".
        window_days: Tamanho da janela de recência.

    Returns:
        ``"jogando"`` ou ``"biblioteca"``.

    Example:
        >>> initial_import_status(True, date(2026, 11, 15), date(2026, 12, 18))
        'biblioteca'
        >>> initial_import_status(True, date(2026, 12, 10), date(2026, 12, 18))
        'jogando'
    """
    if not has_activity:
        return "biblioteca"
    if last_played is None:
        return "jogando" if assume_recent else "biblioteca"
    return "jogando" if (today - last_played).days <= window_days else "biblioteca"


def parse_local_date(value: str | date | datetime | None) -> date | None:
    """Converte string ISO ``YYYY-MM-DD`` ou ``date``/``datetime`` para ``date`` local."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(TZ_LOCAL).date()
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    return date.fromisoformat(s[:10])


def _norm(text: str | None) -> str:
    """Normaliza título para fuzzy match: lowercase, sem acentos e sem pontuação."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    limpo = re.sub(r"[^a-z0-9]+", " ", sem_acento.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def _norm_tag(tag: str | None) -> str:
    """Normaliza tag: lowercase, sem acentos, espaços viram hífen, sem ``#`` inicial."""
    if not tag:
        return ""
    s = tag.strip().lstrip("#")
    nfkd = unicodedata.normalize("NFKD", s)
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    limpo = re.sub(r"[^a-z0-9_-]+", "-", sem_acento.lower())
    return limpo.strip("-_")


def compute_total_minutes(
    steam_minutes: int | None = 0,
    xbox_minutes: int | None = 0,
    manual_minutes: int | None = 0,
) -> int:
    """Calcula minutos totais híbridos: ``max(steam + xbox, manual)``."""
    s = max(0, int(steam_minutes or 0))
    x = max(0, int(xbox_minutes or 0))
    m = max(0, int(manual_minutes or 0))
    return max(s + x, m)


def compute_cost_per_hour(
    price_paid: float | Decimal | None,
    total_minutes: int,
    via_gamepass: bool = False,
) -> float | None:
    """Calcula ``R$/h`` arredondado em 2 casas. Retorna ``None`` se Game Pass, sem preço ou 0 min."""
    if via_gamepass or price_paid is None:
        return None
    price = float(price_paid)
    if price < 0 or total_minutes <= 0:
        return None
    hours = total_minutes / 60.0
    if hours <= 0:
        return None
    return round(price / hours, 2)


def validate_rating(rating: float | int | Decimal | None) -> float | None:
    """Valida nota ``0.5–5.0`` com passo ``0.5``. ``0`` ou ``None`` remove a nota."""
    if rating is None:
        return None
    val = float(rating)
    if val == 0.0:
        return None
    if val < 0.5 or val > 5.0:
        raise ValueError("Nota deve estar entre 0.5 e 5.0 (ou 0 para remover).")
    if round(val * 2) != val * 2:
        raise ValueError("Nota deve seguir o passo de 0.5 (ex.: 3.5, 4.0, 4.5).")
    return round(val, 1)


def validate_status(status: str) -> str:
    """Valida status do jogo."""
    s = (status or "").strip().lower()
    if s not in VALID_STATUSES:
        raise ValueError(
            f"Status inválido '{status}'. Use um de: {', '.join(VALID_STATUSES)}."
        )
    return s


def validate_platform(platform: str | None) -> str:
    """Valida plataforma jogada, aceitando aliases comuns."""
    if not platform:
        return "pc"
    p = platform.strip().lower()
    aliases = {
        "gamepass": "pc_gamepass",
        "game pass": "pc_gamepass",
        "pc gamepass": "pc_gamepass",
        "pc game pass": "pc_gamepass",
        "xbox_gamepass": "pc_gamepass",
        "xcloud": "xbox",
        "windows": "pc",
    }
    p = aliases.get(p, p)
    if p not in VALID_PLATFORMS:
        raise ValueError(
            f"Plataforma inválida '{platform}'. Use uma de: {', '.join(VALID_PLATFORMS)}."
        )
    return p


def compute_status_transition(
    current: dict[str, Any],
    new_status: str,
    today: date | None = None,
    abandon_reason: str | None = None,
    now_ts: datetime | None = None,
) -> dict[str, Any]:
    """Calcula os campos derivados ao mudar ``status`` de um jogo.

    Regras:
    - ``backlog``: preenche ``backlog_added_at`` se ainda vazio.
    - ``jogando``: preenche ``date_started`` se vazio; limpa ``date_abandoned``.
    - ``zerado``: preenche ``date_finished`` na 1ª conclusão (preserva se já existir);
      limpa ``date_abandoned``; encerra ``is_replaying`` se estava em replay.
    - ``abandonado``: preenche ``date_abandoned`` e ``abandon_reason`` (se informado).
    - Sair de ``abandonado`` para outro status limpa ``date_abandoned``.
    - ``completed_100`` é ortogonal e nunca é alterado por transição de status.
    """
    st = validate_status(new_status)
    hoje = today or today_local()
    agora = now_ts or now_local()

    updates: dict[str, Any] = {"status": st}

    if st == "backlog":
        if not current.get("backlog_added_at"):
            updates["backlog_added_at"] = agora
    elif st == "jogando":
        if not current.get("date_started"):
            updates["date_started"] = hoje
    elif st == "zerado":
        if not current.get("date_started"):
            updates["date_started"] = hoje
        if not current.get("date_finished"):
            updates["date_finished"] = hoje
        if current.get("is_replaying"):
            updates["is_replaying"] = False
            updates["replay_count"] = int(current.get("replay_count") or 0) + 1
            replay_dates = list(current.get("replay_dates") or [])
            replay_dates.append(hoje)
            updates["replay_dates"] = replay_dates
    elif st == "abandonado":
        updates["date_abandoned"] = hoje
        if abandon_reason is not None:
            updates["abandon_reason"] = abandon_reason.strip() or None

    if st != "abandonado" and current.get("date_abandoned") is not None:
        updates["date_abandoned"] = None

    return updates


def filter_backlog_candidates(
    games: list[dict[str, Any]],
    max_hours: float | None = None,
    min_hours: float | None = None,
    platform: str | None = None,
    via_gamepass: bool | None = None,
    exclude_id: str | None = None,
) -> list[dict[str, Any]]:
    """Filtra candidatos elegíveis para a Roleta do Backlog (``status == 'backlog'``)."""
    plat_norm = validate_platform(platform) if platform else None
    result: list[dict[str, Any]] = []
    for g in games:
        if g.get("deleted"):
            continue
        if g.get("status") != "backlog":
            continue
        if exclude_id and g.get("id") == exclude_id:
            continue
        if plat_norm and g.get("platform_played") != plat_norm:
            continue
        if via_gamepass is not None and bool(g.get("via_gamepass")) != bool(via_gamepass):
            continue
        hltb = g.get("hltb_main_hours")
        if max_hours is not None:
            if hltb is None or float(hltb) > float(max_hours):
                continue
        if min_hours is not None:
            if hltb is None or float(hltb) < float(min_hours):
                continue
        result.append(g)
    return result


def pick_random_backlog(
    games: list[dict[str, Any]],
    max_hours: float | None = None,
    min_hours: float | None = None,
    platform: str | None = None,
    via_gamepass: bool | None = None,
    exclude_id: str | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any] | None, int]:
    """Sorteia um candidato do Backlog e retorna ``(escolhido, total_elegiveis)``."""
    candidates = filter_backlog_candidates(
        games,
        max_hours=max_hours,
        min_hours=min_hours,
        platform=platform,
        via_gamepass=via_gamepass,
        exclude_id=exclude_id,
    )
    if not candidates:
        return None, 0
    chooser = rng or random
    return chooser.choice(candidates), len(candidates)
