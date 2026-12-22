"""Scheduler v3 puro (sem banco) dos Flashcards da Kurisu — spec 089.

Este módulo decide **o que estudar agora** e **o que acontece com o card depois de uma resposta**.
Ele não conhece Postgres, HTTP nem relógio global: recebe dados simples (``CardState``,
``DeckNode``) e o instante atual (``now``) e devolve decisões. Isso o torna 100% testável e
permite espelhá-lo em TypeScript (``scheduler.ts``) para o modo offline.

O que ele cobre:
    * Filas do Anki v3: ``learn`` (aprendendo, em minutos), ``day_learn`` (aprendendo com
      passo de 1 dia ou mais), ``review`` (revisão) e ``new`` (novos), mais o ``learn_ahead``
      (antecipar cards em aprendizado que vencem em poucos minutos).
    * Virada do dia de estudo configurável (padrão 04:00 em ``America/Sao_Paulo``).
    * Hierarquia ``Pai::Filho``: o limite diário do pai governa a soma de todos os filhos.
    * Enterrar irmãos (siblings burying) e detecção de leeches (cards que "sangram" erros).
    * Ordenações da fila de revisão e mix de novos (antes / misturado / depois).
    * Modo 2 botões (``Errei`` / ``Lembrei``), Modo Baixa Energia e Retomada Acolhedora.

Regra de ouro do projeto: **zero streaks, zero culpa**. Nada aqui conta "dias perdidos" nem
produz texto de cobrança; mudanças em massa (espalhar backlog) só viram *plano* — quem aplica
é a camada de cima, após aprovação explícita.

Usage:
    >>> from datetime import datetime, timezone
    >>> from agents.kurisu.cards.scheduler import study_day
    >>> study_day(datetime(2026, 12, 21, 5, 30, tzinfo=timezone.utc))  # 02:30 em São Paulo
    datetime.date(2026, 12, 20)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from agents.kurisu.cards import fsrs
from agents.kurisu.cards.fsrs import MemoryState, Rating

# Fuso horário oficial de todo o projeto (UTC-3). Nunca usar UTC puro para "dia de estudo".
SP = ZoneInfo("America/Sao_Paulo")

# Hora em que o "dia de estudo" vira (igual ao Anki). Configurável na coleção.
DEFAULT_ROLLOVER_HOUR = 4

# Quantos minutos adiante olhamos para antecipar cards que ainda estão "aprendendo".
DEFAULT_LEARN_AHEAD_MIN = 20

# Segundos em um dia (usado para decidir se um passo vira "aprendizado de vários dias").
DAY_SECONDS = 86_400

# Tamanho padrão do bloco leve (Modo Baixa Energia e Retomada).
DEFAULT_LOW_ENERGY_BATCH = 5

# Tipos de fila de entrada na sessão de estudo.
KIND_LEARN = "learn"
KIND_DAY_LEARN = "day_learn"
KIND_REVIEW = "review"
KIND_NEW = "new"
KIND_LEARN_AHEAD = "learn_ahead"

# Modos de montagem de fila aceitos.
MODE_NORMAL = "normal"
MODE_LOW_ENERGY = "low_energy"
MODE_RECOVERY = "recovery"
VALID_MODES = (MODE_NORMAL, MODE_LOW_ENERGY, MODE_RECOVERY)

# Ordenações aceitas para a fila de revisão (mesmas do CHECK do banco).
SORT_ORDERS = (
    "due_asc",
    "retrievability_desc",
    "retrievability_asc",
    "difficulty_asc",
    "interval_asc",
    "random",
)

# Modo 2 botões: o que cada botão significa para o FSRS-6 (Errei = Again, Lembrei = Good).
TWO_BUTTON_MAP: dict[str, int] = {"errei": int(Rating.AGAIN), "lembrei": int(Rating.GOOD)}


# ─────────────────────────────────────────────────────────────────────────────
# MODELOS DE DADOS (simples, imutáveis, sem banco)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PresetConfig:
    """Configuração de agendamento de um preset (espelha ``anki_deck_presets``).

    Attributes:
        new_per_day: Limite diário de cards novos.
        reviews_per_day: Limite diário de revisões.
        learning_steps_sec: Passos de aprendizado de cards novos, em segundos.
        relearning_steps_sec: Passos após um erro (lapso), em segundos.
        desired_retention: Retenção desejada do FSRS-6 (0.70 a 0.99).
        weights: Os 21 pesos do FSRS-6 deste preset.
        max_interval_days: Intervalo máximo em dias.
        easy_days: Peso por dia da semana (segunda=0 ... domingo=6), cada um em 0..1.
        bury_new_siblings: Enterrar irmãos que ainda são novos.
        bury_review_siblings: Enterrar irmãos que estão em revisão.
        bury_interday_learning_siblings: Enterrar irmãos em aprendizado de vários dias.
        leech_threshold: Número de lapsos que transforma o card em leech.
        leech_action: ``tag_only`` (só etiqueta) ou ``suspend`` (etiqueta e suspende).
        review_sort_order: Ordenação da fila de revisão.
        new_mix_mode: ``before``, ``mix`` ou ``after`` (novos antes/misturados/depois).
    """

    new_per_day: int = 15
    reviews_per_day: int = 200
    learning_steps_sec: tuple[int, ...] = (60, 600)
    relearning_steps_sec: tuple[int, ...] = (600,)
    desired_retention: float = 0.90
    weights: tuple[float, ...] = fsrs.DEFAULT_FSRS6_WEIGHTS
    max_interval_days: int = 36500
    easy_days: tuple[float, ...] = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
    bury_new_siblings: bool = True
    bury_review_siblings: bool = True
    bury_interday_learning_siblings: bool = True
    leech_threshold: int = 8
    leech_action: str = "tag_only"
    review_sort_order: str = "due_asc"
    new_mix_mode: str = "after"

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "PresetConfig":
        """Cria a configuração a partir de uma linha de ``anki_deck_presets``.

        Args:
            row: Dicionário com as colunas do preset (chaves ausentes usam o padrão).

        Returns:
            Um ``PresetConfig`` com listas convertidas em tuplas imutáveis.
        """
        base = cls()
        easy = row.get("easy_days")
        weights = row.get("fsrs_weights")
        return cls(
            new_per_day=int(row.get("new_per_day", base.new_per_day)),
            reviews_per_day=int(row.get("reviews_per_day", base.reviews_per_day)),
            learning_steps_sec=tuple(int(x) for x in row.get("learning_steps_sec", base.learning_steps_sec)),
            relearning_steps_sec=tuple(int(x) for x in row.get("relearning_steps_sec", base.relearning_steps_sec)),
            desired_retention=float(row.get("desired_retention", base.desired_retention)),
            weights=tuple(float(x) for x in weights) if weights else base.weights,
            max_interval_days=int(row.get("max_interval_days", base.max_interval_days)),
            easy_days=tuple(float(x) for x in easy) if easy and len(easy) == 7 else base.easy_days,
            bury_new_siblings=bool(row.get("bury_new_siblings", base.bury_new_siblings)),
            bury_review_siblings=bool(row.get("bury_review_siblings", base.bury_review_siblings)),
            bury_interday_learning_siblings=bool(
                row.get("bury_interday_learning_siblings", base.bury_interday_learning_siblings)
            ),
            leech_threshold=int(row.get("leech_threshold", base.leech_threshold)),
            leech_action=str(row.get("leech_action", base.leech_action)),
            review_sort_order=str(row.get("review_sort_order", base.review_sort_order)),
            new_mix_mode=str(row.get("new_mix_mode", base.new_mix_mode)),
        )


@dataclass(frozen=True)
class DeckNode:
    """Um baralho na árvore ``Pai::Filho``, já com o preset resolvido.

    Attributes:
        id: ID do baralho.
        parent_id: ID do pai (``None`` para baralhos de topo).
        preset: Configuração de agendamento do baralho.
        today_new_override: Limite "só hoje" de novos (vale se ``override_date`` for hoje).
        today_rev_override: Limite "só hoje" de revisões.
        override_date: Dia de estudo em que os overrides valem.
        name: Nome completo do baralho (``Pai::Filho``), do mesmo snapshot usado na fila.
        autoplay_audio: Se o preset do baralho toca o áudio sozinho.
        filtered: Baralho filtrado em estudo: revisões entram mesmo antes da data.
    """

    id: int
    parent_id: int | None
    preset: PresetConfig = field(default_factory=PresetConfig)
    today_new_override: int | None = None
    today_rev_override: int | None = None
    override_date: date | None = None
    name: str = ""
    autoplay_audio: bool = True
    filtered: bool = False


@dataclass(frozen=True)
class CardState:
    """Estado de agendamento de um card (espelha as colunas de ``anki_cards``).

    Attributes:
        id: ID do card.
        note_id: ID da nota (irmãos compartilham o mesmo ``note_id``).
        deck_id: Baralho onde o card está agora.
        queue: ``new``, ``learn``, ``review``, ``day_learn``, ``suspended``,
            ``user_buried`` ou ``sched_buried``.
        step_index: Posição atual nos passos de aprendizado.
        due_at: Quando vence (``None`` para cards novos).
        due_order: Ordem de introdução dos cards novos.
        interval_days: Último intervalo agendado, em dias.
        stability: Estabilidade FSRS (``None`` se nunca foi estudado).
        difficulty: Dificuldade FSRS (``None`` se nunca foi estudado).
        last_review_at: Instante da última resposta.
        reps: Quantas vezes já foi respondido.
        lapses: Quantas vezes foi esquecido depois de aprendido.
        flag: Bandeira de cor (0 a 7).
        prev_queue: Fila antes de ser enterrado/suspenso.
        buried_until_day: Dia de estudo em que o enterro termina.
    """

    id: int
    note_id: int
    deck_id: int
    queue: str = "new"
    step_index: int = 0
    due_at: datetime | None = None
    due_order: int = 0
    interval_days: float = 0.0
    stability: float | None = None
    difficulty: float | None = None
    last_review_at: datetime | None = None
    reps: int = 0
    lapses: int = 0
    flag: int = 0
    prev_queue: str | None = None
    buried_until_day: date | None = None

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "CardState":
        """Cria o estado a partir de uma linha de ``anki_cards``.

        Args:
            row: Dicionário com as colunas do card.

        Returns:
            Um ``CardState`` imutável.
        """
        return cls(
            id=int(row["id"]),
            note_id=int(row["note_id"]),
            deck_id=int(row["deck_id"]),
            queue=str(row.get("queue", "new")),
            step_index=int(row.get("step_index") or 0),
            due_at=row.get("due_at"),
            due_order=int(row.get("due_order") or 0),
            interval_days=float(row.get("interval_days") or 0.0),
            stability=None if row.get("stability") is None else float(row["stability"]),
            difficulty=None if row.get("difficulty") is None else float(row["difficulty"]),
            last_review_at=row.get("last_review_at"),
            reps=int(row.get("reps") or 0),
            lapses=int(row.get("lapses") or 0),
            flag=int(row.get("flag") or 0),
            prev_queue=row.get("prev_queue"),
            buried_until_day=row.get("buried_until_day"),
        )


@dataclass(frozen=True)
class StudiedToday:
    """Quanto já foi estudado hoje em um baralho (para descontar do limite diário).

    Attributes:
        new: Cards novos introduzidos hoje.
        reviews: Revisões feitas hoje.
    """

    new: int = 0
    reviews: int = 0


@dataclass(frozen=True)
class QueueEntry:
    """Um item da fila de estudo.

    Attributes:
        card_id: Card a mostrar.
        note_id: Nota do card.
        deck_id: Baralho do card.
        kind: ``learn``, ``day_learn``, ``review``, ``new`` ou ``learn_ahead``.
    """

    card_id: int
    note_id: int
    deck_id: int
    kind: str


@dataclass(frozen=True)
class QueueResult:
    """Fila montada e contagens por tipo.

    Attributes:
        entries: Itens na ordem em que devem ser estudados.
        counts: Quantidade por ``kind`` dentro de ``entries``.
        mode: Modo usado para montar a fila.
        total_available: Quantos itens existiam antes de aplicar ``limit``.
    """

    entries: tuple[QueueEntry, ...]
    counts: dict[str, int]
    mode: str
    total_available: int


@dataclass(frozen=True)
class AnswerResult:
    """O que muda no card depois de uma resposta.

    Attributes:
        queue: Nova fila do card.
        step_index: Novo passo de aprendizado.
        due_at: Novo vencimento.
        interval_days: Novo intervalo em dias (0 enquanto aprende em minutos).
        stability: Nova estabilidade FSRS.
        difficulty: Nova dificuldade FSRS.
        last_review_at: Instante da resposta.
        reps: Contador de respostas atualizado.
        lapses: Contador de lapsos atualizado.
        review_type: ``learn``, ``review`` ou ``relearn`` (vai para o revlog).
        rating: Nota usada (1 a 4), já depois do mapeamento do Modo 2 botões.
        elapsed_days: Dias desde a última resposta.
        last_interval_days: Intervalo que o card tinha antes da resposta.
        retrievability_before: Chance de lembrar no momento da resposta.
        leech: ``True`` se o card acabou de virar leech.
        delay_seconds: Espera até reaparecer (aprendizado) ou até o vencimento.
    """

    queue: str
    step_index: int
    due_at: datetime
    interval_days: float
    stability: float
    difficulty: float
    last_review_at: datetime
    reps: int
    lapses: int
    review_type: str
    rating: int
    elapsed_days: float
    last_interval_days: float
    retrievability_before: float
    leech: bool
    delay_seconds: float


# ─────────────────────────────────────────────────────────────────────────────
# TEMPO: VIRADA DO DIA DE ESTUDO
# ─────────────────────────────────────────────────────────────────────────────


def _as_aware(moment: datetime) -> datetime:
    """Garante que o instante tenha fuso (assume UTC se vier sem fuso)."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=ZoneInfo("UTC"))
    return moment


def study_day(now: datetime, rollover_hour: int = DEFAULT_ROLLOVER_HOUR) -> date:
    """Retorna o dia de estudo de um instante (virada às ``rollover_hour`` em São Paulo).

    Revisões entre 00:00 e 03:59 ainda pertencem ao dia de estudo anterior.

    Args:
        now: Instante qualquer (de preferência com fuso).
        rollover_hour: Hora local em que o dia de estudo vira.

    Returns:
        A data do dia de estudo.

    Example:
        >>> from datetime import datetime, timezone
        >>> study_day(datetime(2026, 12, 21, 5, 30, tzinfo=timezone.utc))
        datetime.date(2026, 12, 20)
        >>> study_day(datetime(2026, 12, 21, 7, 30, tzinfo=timezone.utc))
        datetime.date(2026, 12, 21)
    """
    local = _as_aware(now).astimezone(SP)
    return (local - timedelta(hours=rollover_hour)).date()


def study_day_start(day: date, rollover_hour: int = DEFAULT_ROLLOVER_HOUR) -> datetime:
    """Retorna o instante em que um dia de estudo começa (``rollover_hour`` local).

    Args:
        day: Dia de estudo.
        rollover_hour: Hora local da virada.

    Returns:
        Um ``datetime`` com fuso de São Paulo.
    """
    return datetime.combine(day, time(hour=rollover_hour), tzinfo=SP)


def next_rollover(now: datetime, rollover_hour: int = DEFAULT_ROLLOVER_HOUR) -> datetime:
    """Retorna o próximo instante de virada do dia de estudo.

    Args:
        now: Instante atual.
        rollover_hour: Hora local da virada.

    Returns:
        O começo do próximo dia de estudo.
    """
    return study_day_start(study_day(now, rollover_hour) + timedelta(days=1), rollover_hour)


def format_interval(seconds: float) -> str:
    """Formata uma espera em texto curto e acolhedor (``10 min``, ``3 d``...).

    Args:
        seconds: Espera em segundos.

    Returns:
        Texto curto em português para o rótulo do botão.

    Example:
        >>> format_interval(600)
        '10 min'
        >>> format_interval(3 * 86400)
        '3 d'
    """
    if seconds < 60:
        return "<1 min"
    if seconds < 3600:
        return f"{int(round(seconds / 60))} min"
    if seconds < DAY_SECONDS:
        return f"{int(round(seconds / 3600))} h"
    days = seconds / DAY_SECONDS
    if days < 30:
        return f"{int(round(days))} d"
    if days < 365:
        return f"{int(round(days / 30))} mes"
    return f"{days / 365:.1f} a".replace(".", ",")


# ─────────────────────────────────────────────────────────────────────────────
# HIERARQUIA E LIMITES DIÁRIOS
# ─────────────────────────────────────────────────────────────────────────────


def deck_chain(deck_id: int, decks: Mapping[int, DeckNode]) -> list[int]:
    """Lista o baralho e todos os seus ancestrais, do filho até a raiz.

    Args:
        deck_id: Baralho de partida.
        decks: Mapa ``id -> DeckNode``.

    Returns:
        IDs do baralho até o topo (protegido contra ciclos).
    """
    chain: list[int] = []
    current: int | None = deck_id
    while current is not None and current in decks and current not in chain:
        chain.append(current)
        current = decks[current].parent_id
    return chain


def _limit(deck: DeckNode, today: date, *, kind: str) -> int:
    """Limite diário efetivo de um baralho (override "só hoje" vence o preset)."""
    if kind == KIND_NEW:
        override, base = deck.today_new_override, deck.preset.new_per_day
    else:
        override, base = deck.today_rev_override, deck.preset.reviews_per_day
    if override is not None and deck.override_date == today:
        return max(0, override)
    return max(0, base)


def remaining_budgets(
    decks: Mapping[int, DeckNode],
    studied: Mapping[int, StudiedToday] | None,
    today: date,
) -> tuple[dict[int, int], dict[int, int]]:
    """Calcula quanto ainda cabe hoje em cada baralho (novos e revisões).

    O que foi estudado em qualquer filho é descontado do pai: o limite do pai governa a
    soma de toda a sua subárvore.

    Args:
        decks: Mapa ``id -> DeckNode``.
        studied: O que já foi estudado hoje, por baralho.
        today: Dia de estudo atual.

    Returns:
        ``(novos_restantes, revisoes_restantes)``, ambos ``{deck_id: quantidade}``.
    """
    studied = studied or {}
    new_left: dict[int, int] = {}
    rev_left: dict[int, int] = {}
    for deck_id, deck in decks.items():
        new_done = rev_done = 0
        # Soma o estudo de todo baralho cuja cadeia de ancestrais passa por este.
        for other_id, stat in studied.items():
            if deck_id in deck_chain(other_id, decks):
                new_done += stat.new
                rev_done += stat.reviews
        new_left[deck_id] = max(0, _limit(deck, today, kind=KIND_NEW) - new_done)
        rev_left[deck_id] = max(0, _limit(deck, today, kind=KIND_REVIEW) - rev_done)
    return new_left, rev_left


def today_counts(
    decks: Mapping[int, DeckNode],
    new_left: Mapping[int, int],
    rev_left: Mapping[int, int],
    waiting: Mapping[int, tuple[int, int, int]],
) -> dict[int, int]:
    """Contar quantos cards cada baralho (com os filhos) tem para hoje.

    Um filho nunca mostra mais do que ainda cabe nos baralhos acima dele, como na fila.
    É só uma conta, sem montar a fila: irmãos que a fila esconderia (mesma nota) ainda entram no número.

    Args:
        decks: Mapa ``id -> DeckNode``.
        new_left: Novos que ainda cabem hoje, de :func:`remaining_budgets`.
        rev_left: Revisões que ainda cabem hoje, de :func:`remaining_budgets`.
        waiting: Cards de cada baralho, sem os filhos: ``(novos, aprendendo, revisões)``.

    Returns:
        ``{deck_id: quantidade}``.
    """
    children: dict[int | None, list[int]] = {}
    for deck in decks.values():
        children.setdefault(deck.parent_id, []).append(deck.id)

    def total(deck_id: int) -> tuple[int, int, int]:
        """Soma o baralho e os filhos; o limite dele corta novos e revisões, nunca o aprendizado."""
        new, learn, review = waiting.get(deck_id, (0, 0, 0))
        for child in children.get(deck_id, []):
            more = total(child)
            new, learn, review = new + more[0], learn + more[1], review + more[2]
        return min(new, new_left.get(deck_id, 0)), learn, min(review, rev_left.get(deck_id, 0))

    def shown(deck_id: int) -> int:
        """O que aparece na linha do baralho: a soma dele, cortada também pelo que sobrou nos baralhos acima."""
        new, learn, review = total(deck_id)
        chain = deck_chain(deck_id, decks)
        return min([new, *(new_left.get(d, 0) for d in chain)]) + learn + min([review, *(rev_left.get(d, 0) for d in chain)])

    return {deck_id: shown(deck_id) for deck_id in decks}


# ─────────────────────────────────────────────────────────────────────────────
# FILA DE ESTUDO
# ─────────────────────────────────────────────────────────────────────────────


def _elapsed_days(card: CardState, now: datetime) -> float:
    """Dias (fracionados) desde a última resposta; 0 se nunca foi respondido."""
    if card.last_review_at is None:
        return 0.0
    return max(0.0, (_as_aware(now) - _as_aware(card.last_review_at)).total_seconds() / DAY_SECONDS)


def fsrs_elapsed_days(card: CardState, now: datetime, rollover_hour: int = DEFAULT_ROLLOVER_HOUR) -> float:
    """Tempo (em dias) que o FSRS-6 deve usar, decidido pelo **dia de estudo** e não pelas 24 h.

    * Mesmo dia de estudo da última resposta → "same-day": devolve um valor ``< 1`` (o tempo real,
      limitado a 0,999999), então o FSRS usa a fórmula de revisão no mesmo dia.
    * Dia de estudo diferente → "inter-day": devolve ``>= 1`` (o tempo real, no mínimo 1). Assim,
      responder às 03:55 e de novo às 04:05 (viradas de dia) conta como outro dia, mesmo com só
      10 minutos de diferença real.

    Args:
        card: Estado do card.
        now: Instante da resposta.
        rollover_hour: Hora da virada do dia de estudo.

    Returns:
        Dias para passar ao ``fsrs.step_memory``. O tempo real continua sendo gravado à parte.
    """
    if card.last_review_at is None:
        return 0.0
    real = _elapsed_days(card, now)
    if study_day(now, rollover_hour) == study_day(card.last_review_at, rollover_hour):
        return min(real, 0.999999)
    return max(real, 1.0)


def card_retrievability(card: CardState, now: datetime, weights: Sequence[float]) -> float:
    """Chance estimada de lembrar o card agora (0 se ainda não há memória FSRS).

    Args:
        card: Estado do card.
        now: Instante atual.
        weights: Pesos FSRS-6 do preset.

    Returns:
        Valor entre 0 e 1.
    """
    if card.stability is None:
        return 0.0
    return fsrs.retrievability(_elapsed_days(card, now), card.stability, weights)


def _is_due_today(card: CardState, today: date, rollover_hour: int) -> bool:
    """Diz se um card de revisão / aprendizado de vários dias já venceu no dia de estudo."""
    return card.due_at is not None and study_day(card.due_at, rollover_hour) <= today


def cards_to_unbury(cards: Iterable[CardState], today: date) -> list[int]:
    """Lista cards enterrados pelo agendador cujo enterro já terminou.

    Args:
        cards: Cards candidatos.
        today: Dia de estudo atual.

    Returns:
        IDs que devem voltar para ``prev_queue``.
    """
    return [
        c.id
        for c in cards
        if c.queue == "sched_buried" and (c.buried_until_day is None or c.buried_until_day <= today)
    ]


def _sort_reviews(
    cards: list[CardState],
    order: str,
    now: datetime,
    decks: Mapping[int, DeckNode],
    rng: random.Random,
) -> list[CardState]:
    """Ordena a fila de revisão conforme a ordenação escolhida."""
    if order not in SORT_ORDERS:
        order = "due_asc"

    def weights_of(card: CardState) -> Sequence[float]:
        node = decks.get(card.deck_id)
        return node.preset.weights if node else fsrs.DEFAULT_FSRS6_WEIGHTS

    far_future = datetime.max.replace(tzinfo=SP)
    if order == "random":
        shuffled = list(cards)
        rng.shuffle(shuffled)
        return shuffled
    if order == "retrievability_desc":
        return sorted(cards, key=lambda c: (-card_retrievability(c, now, weights_of(c)), c.id))
    if order == "retrievability_asc":
        return sorted(cards, key=lambda c: (card_retrievability(c, now, weights_of(c)), c.id))
    if order == "difficulty_asc":
        return sorted(cards, key=lambda c: (c.difficulty if c.difficulty is not None else 10.0, c.id))
    if order == "interval_asc":
        return sorted(cards, key=lambda c: (c.interval_days, c.id))
    return sorted(cards, key=lambda c: (c.due_at or far_future, c.id))


def _interleave(first: list[Any], second: list[Any]) -> list[Any]:
    """Espalha ``second`` uniformemente no meio de ``first`` (mix de novos e revisões)."""
    if not first:
        return list(second)
    if not second:
        return list(first)
    result: list[Any] = []
    step = len(first) / (len(second) + 1)
    next_slot = step
    j = 0
    for i, item in enumerate(first):
        result.append(item)
        while j < len(second) and (i + 1) >= next_slot:
            result.append(second[j])
            j += 1
            next_slot += step
    result.extend(second[j:])
    return result


def build_queue(
    cards: Iterable[CardState],
    decks: Mapping[int, DeckNode],
    *,
    now: datetime,
    studied: Mapping[int, StudiedToday] | None = None,
    root_deck_id: int | None = None,
    mode: str = MODE_NORMAL,
    limit: int | None = None,
    learn_ahead_min: int = DEFAULT_LEARN_AHEAD_MIN,
    rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
    low_energy_batch_size: int = DEFAULT_LOW_ENERGY_BATCH,
    sort_order: str | None = None,
    seed: int = 0,
) -> QueueResult:
    """Monta a fila de estudo (Scheduler v3).

    Ordem de prioridade: 1) aprendizado já vencido; 2) aprendizado de vários dias vencido;
    3) revisões e novos (conforme ``new_mix_mode``); 4) ``learn_ahead`` — cards ainda em
    aprendizado que vencem dentro de ``learn_ahead_min`` minutos.

    Args:
        cards: Todos os cards candidatos (suspensos/enterrados são ignorados).
        decks: Mapa ``id -> DeckNode`` da coleção inteira (a hierarquia precisa estar completa).
        now: Instante atual.
        studied: O que já foi estudado hoje por baralho (desconta dos limites diários).
        root_deck_id: Baralho (e subárvore) a estudar; ``None`` estuda tudo.
        mode: ``normal``, ``low_energy`` (bloco curto, cards mais fáceis primeiro) ou
            ``recovery`` (retomada leve: cards que você mais lembra primeiro).
        limit: Máximo de itens devolvidos.
        learn_ahead_min: Minutos de antecipação do aprendizado.
        rollover_hour: Hora da virada do dia de estudo.
        low_energy_batch_size: Tamanho do bloco nos modos leves.
        sort_order: Força uma ordenação de revisão (senão usa a do preset do baralho raiz).
        seed: Semente do embaralhamento (ordenação ``random``).

    Returns:
        Um ``QueueResult`` com os itens e as contagens.

    Raises:
        ValueError: Se ``mode`` não for um dos modos suportados.
    """
    if mode not in VALID_MODES:
        raise ValueError(f"Modo de fila inválido: {mode!r}.")

    now = _as_aware(now)
    today = study_day(now, rollover_hour)
    rng = random.Random(seed)
    light = mode in (MODE_LOW_ENERGY, MODE_RECOVERY)
    batch = max(1, int(low_energy_batch_size))

    # Só cards ativos dentro da subárvore escolhida entram na disputa.
    pool: list[CardState] = []
    for card in cards:
        if card.queue in ("suspended", "user_buried", "sched_buried"):
            continue
        chain = deck_chain(card.deck_id, decks)
        if not chain or (root_deck_id is not None and root_deck_id not in chain):
            continue
        pool.append(card)

    new_left, rev_left = remaining_budgets(decks, studied, today)
    # Sem baralho raiz explícito, vale o preset do primeiro baralho de topo (menor id).
    if root_deck_id in decks:
        root_preset = decks[root_deck_id].preset
    else:
        tops = sorted(d.id for d in decks.values() if d.parent_id is None)
        root_preset = decks[tops[0]].preset if tops else PresetConfig()
    order = sort_order or root_preset.review_sort_order
    if mode == MODE_LOW_ENERGY and sort_order is None:
        order = "difficulty_asc"  # começar pelo mais leve (cards fáceis de acertar)
    elif mode == MODE_RECOVERY and sort_order is None:
        order = "retrievability_desc"  # retomada: o que ainda está fresco na memória vem primeiro

    seen_notes: set[int] = set()

    def sibling_blocked(card: CardState, bury_flag: bool) -> bool:
        """Irmão do mesmo note já está na fila e o preset manda enterrar."""
        return bury_flag and card.note_id in seen_notes

    def can_take(card: CardState, kind: str) -> bool:
        """Confere o orçamento do baralho e de todos os ancestrais dele."""
        budget = new_left if kind == KIND_NEW else rev_left
        return all(budget.get(d, 0) > 0 for d in deck_chain(card.deck_id, decks))

    def consume(card: CardState, kind: str) -> None:
        """Desconta 1 do orçamento do baralho e dos ancestrais."""
        budget = new_left if kind == KIND_NEW else rev_left
        for d in deck_chain(card.deck_id, decks):
            budget[d] -= 1

    entries: list[QueueEntry] = []

    def add(card: CardState, kind: str) -> None:
        entries.append(QueueEntry(card.id, card.note_id, card.deck_id, kind))
        seen_notes.add(card.note_id)

    # 1) Aprendizado em minutos que já venceu (sem limite diário, ordenado por vencimento).
    learn_due = sorted(
        (c for c in pool if c.queue == "learn" and c.due_at is not None and _as_aware(c.due_at) <= now),
        key=lambda c: (c.due_at, c.id),
    )
    for c in learn_due:
        add(c, KIND_LEARN)

    # 2) Aprendizado de vários dias que venceu hoje.
    day_learn_due = sorted(
        (c for c in pool if c.queue == "day_learn"
         and (decks[c.deck_id].filtered or _is_due_today(c, today, rollover_hour))),
        key=lambda c: (c.due_at, c.id),
    )
    for c in day_learn_due:
        node = decks.get(c.deck_id)
        if node and sibling_blocked(c, node.preset.bury_interday_learning_siblings):
            continue
        add(c, KIND_DAY_LEARN)

    # 3) Revisões (respeitando limite e irmãos) e novos.
    review_pool = [c for c in pool if c.queue == "review"
                   and (decks[c.deck_id].filtered or _is_due_today(c, today, rollover_hour))]
    review_cards: list[CardState] = []
    for c in _sort_reviews(review_pool, order, now, decks, rng):
        node = decks[c.deck_id]
        if sibling_blocked(c, node.preset.bury_review_siblings) or not can_take(c, KIND_REVIEW):
            continue
        consume(c, KIND_REVIEW)
        seen_notes.add(c.note_id)
        review_cards.append(c)

    new_cards: list[CardState] = []
    # Modos leves só trazem novos se não houver nada vencido (nunca empilham carga nova).
    allow_new = (not light) or (not entries and not review_cards)
    if allow_new:
        for c in sorted((c for c in pool if c.queue == "new"), key=lambda c: (c.due_order, c.id)):
            node = decks[c.deck_id]
            if sibling_blocked(c, node.preset.bury_new_siblings) or not can_take(c, KIND_NEW):
                continue
            consume(c, KIND_NEW)
            seen_notes.add(c.note_id)
            new_cards.append(c)

    mix = root_preset.new_mix_mode
    reviews_tagged = [(c, KIND_REVIEW) for c in review_cards]
    news_tagged = [(c, KIND_NEW) for c in new_cards]
    if mix == "before":
        body = news_tagged + reviews_tagged
    elif mix == "mix":
        body = _interleave(reviews_tagged, news_tagged)
    else:
        body = reviews_tagged + news_tagged
    for c, kind in body:
        entries.append(QueueEntry(c.id, c.note_id, c.deck_id, kind))

    # 4) Learn-ahead: aprendizado que vence logo, só quando o resto da fila acabou.
    horizon = now + timedelta(minutes=max(0, learn_ahead_min))
    ahead = sorted(
        (
            c
            for c in pool
            if c.queue == "learn" and c.due_at is not None and now < _as_aware(c.due_at) <= horizon
        ),
        key=lambda c: (c.due_at, c.id),
    )
    for c in ahead:
        entries.append(QueueEntry(c.id, c.note_id, c.deck_id, KIND_LEARN_AHEAD))

    total_available = len(entries)
    cap = limit
    if light:
        cap = batch if limit is None else min(limit, batch)
    if cap is not None:
        entries = entries[: max(0, cap)]

    counts = {k: 0 for k in (KIND_LEARN, KIND_DAY_LEARN, KIND_REVIEW, KIND_NEW, KIND_LEARN_AHEAD)}
    for e in entries:
        counts[e.kind] += 1
    return QueueResult(entries=tuple(entries), counts=counts, mode=mode, total_available=total_available)


# ─────────────────────────────────────────────────────────────────────────────
# RESPONDER UM CARD
# ─────────────────────────────────────────────────────────────────────────────


def rating_from_two_button(answer: str | bool) -> int:
    """Converte a resposta do Modo 2 botões em nota FSRS-6.

    Args:
        answer: ``"errei"``/``"lembrei"`` ou um booleano (``True`` = lembrei).

    Returns:
        1 (Again) para "errei" e 3 (Good) para "lembrei".

    Raises:
        ValueError: Se o texto não for ``errei`` nem ``lembrei``.

    Example:
        >>> rating_from_two_button("errei"), rating_from_two_button(True)
        (1, 3)
    """
    if isinstance(answer, bool):
        return int(Rating.GOOD) if answer else int(Rating.AGAIN)
    key = str(answer).strip().lower()
    if key not in TWO_BUTTON_MAP:
        raise ValueError("Resposta inválida: use 'errei' ou 'lembrei'.")
    return TWO_BUTTON_MAP[key]


def _fuzz_seed(card: CardState) -> int:
    """Semente determinística do fuzzing (mesmo card + mesma contagem = mesmo resultado)."""
    return (card.id * 2_654_435_761 + card.reps * 40_503 + 1) & 0xFFFFFFFF


def _is_relearning(card: CardState) -> bool:
    """Card em aprendizado que já foi aprendido antes (tem lapsos) está reaprendendo."""
    return card.queue in ("learn", "day_learn") and card.lapses > 0


def _learning_delay(steps: Sequence[int], index: int, rating: int) -> tuple[int, float] | None:
    """Decide o próximo passo de aprendizado.

    Args:
        steps: Passos em segundos.
        index: Passo atual.
        rating: Nota (1 a 3; Easy graduação é tratada fora).

    Returns:
        ``(novo_indice, espera_em_segundos)`` ou ``None`` quando o card gradua.
    """
    if rating == int(Rating.AGAIN):
        return 0, float(steps[0])
    if rating == int(Rating.HARD):
        if index == 0 and len(steps) > 1:
            return 0, (steps[0] + steps[1]) / 2.0  # média dos dois primeiros passos
        if index == 0:
            return 0, float(min(steps[0] * 1.5, steps[0] + DAY_SECONDS))
        return index, float(steps[min(index, len(steps) - 1)])
    if index + 1 < len(steps):  # Good e ainda há passos
        return index + 1, float(steps[index + 1])
    return None


def _review_intervals(
    state: MemoryState, elapsed: float, preset: PresetConfig
) -> dict[int, fsrs.ReviewOutcome]:
    """Resultados FSRS de Hard/Good/Easy sem fuzzing (base para a ordem entre botões)."""
    return {
        r: fsrs.step_memory(
            state,
            elapsed,
            r,
            weights=preset.weights,
            desired_retention=preset.desired_retention,
            max_interval=preset.max_interval_days,
        )
        for r in (int(Rating.HARD), int(Rating.GOOD), int(Rating.EASY))
    }


def _ordered_review_interval(
    outcomes: Mapping[int, fsrs.ReviewOutcome], rating: int
) -> int:
    """Garante Hard < Good < Easy nos intervalos base, antes do fuzzing (como o Anki faz)."""
    hard = outcomes[int(Rating.HARD)].interval_days
    good = max(outcomes[int(Rating.GOOD)].interval_days, hard + 1)
    easy = max(outcomes[int(Rating.EASY)].interval_days, good + 1)
    if rating == int(Rating.HARD):
        return min(hard, good)
    if rating == int(Rating.GOOD):
        return good
    return easy


def final_review_intervals(
    memory: MemoryState,
    fsrs_elapsed: float,
    preset: PresetConfig,
    today: date,
    fuzz_seed: int | None,
) -> dict[int, int]:
    """Intervalos finais de Hard/Good/Easy **depois** do fuzzing e dos Easy Days.

    O fuzzing pode embaralhar a ordem (ex.: Hard sorteado acima do Good). Por isso a
    monotonicidade ``Hard < Good < Easy`` é imposta no valor já fuzzado; o único empate
    aceito é no teto ``max_interval_days`` (não há como subir além dele).

    Args:
        memory: Memória DSR atual do card.
        fsrs_elapsed: Dias a usar no FSRS (ver ``fsrs_elapsed_days``).
        preset: Configuração do baralho.
        today: Dia de estudo atual.
        fuzz_seed: Semente do fuzzing (``None`` desliga).

    Returns:
        ``{2: hard, 3: good, 4: easy}`` em dias inteiros.
    """
    cap = max(1, int(preset.max_interval_days))
    outcomes = _review_intervals(memory, fsrs_elapsed, preset)
    fuzzed: dict[int, int] = {}
    for r in (int(Rating.HARD), int(Rating.GOOD), int(Rating.EASY)):
        base = int(fsrs.clamp(_ordered_review_interval(outcomes, r), 1, cap))
        fuzzed[r] = fsrs.apply_fuzz_and_easy_days(
            base, study_day=today, easy_days=preset.easy_days, max_interval=cap, fuzz_seed=fuzz_seed
        )
    hard = min(fuzzed[2], cap)
    good = min(max(fuzzed[3], hard + 1), cap)
    easy = min(max(fuzzed[4], good + 1), cap)
    return {2: hard, 3: good, 4: easy}


def _is_leech(lapses_after: int, threshold: int) -> bool:
    """Regra do Anki: vira leech no limite e depois a cada metade do limite."""
    if lapses_after < threshold:
        return False
    return (lapses_after - threshold) % max(1, threshold // 2) == 0


def answer_card(
    card: CardState,
    rating: int,
    now: datetime,
    preset: PresetConfig,
    *,
    rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
    fuzz: bool = True,
) -> AnswerResult:
    """Calcula o novo estado de um card depois de uma resposta (sem gravar nada).

    Combina os passos de aprendizado (minutos) com o FSRS-6 (intervalos em dias): cards
    novos e em reaprendizado seguem os passos; ao graduar, o intervalo vem do FSRS-6 com
    fuzzing e Easy Days.

    Args:
        card: Estado atual do card.
        rating: Nota 1 (Again), 2 (Hard), 3 (Good) ou 4 (Easy). No Modo 2 botões use
            ``rating_from_two_button`` antes.
        now: Instante da resposta.
        preset: Configuração do baralho.
        rollover_hour: Hora da virada do dia de estudo.
        fuzz: ``False`` desliga o fuzzing (usado na previsão dos botões).

    Returns:
        O ``AnswerResult`` com o novo estado.

    Raises:
        ValueError: Se ``rating`` não estiver entre 1 e 4.
    """
    if rating not in (1, 2, 3, 4):
        raise ValueError("A nota precisa ser 1, 2, 3 ou 4.")

    now = _as_aware(now)
    today = study_day(now, rollover_hour)
    elapsed = _elapsed_days(card, now)  # tempo real: é o que vai para o histórico
    t_fsrs = fsrs_elapsed_days(card, now, rollover_hour)  # tempo "por dia de estudo": é o que o FSRS usa
    memory = MemoryState(card.stability, card.difficulty) if card.stability is not None and card.difficulty is not None else None
    seed = _fuzz_seed(card) if fuzz else None

    in_review = card.queue == "review"
    relearning = _is_relearning(card)
    review_type = "review" if in_review else ("relearn" if relearning else "learn")
    # Reaprendizado usa os passos pós-erro; card novo usa os passos de aprendizado.
    steps = preset.relearning_steps_sec if relearning else preset.learning_steps_sec

    lapses = card.lapses
    queue = card.queue
    step_index = card.step_index
    delay_seconds = 0.0
    graduate = False

    outcome = fsrs.step_memory(
        memory,
        t_fsrs,
        rating,
        weights=preset.weights,
        desired_retention=preset.desired_retention,
        max_interval=preset.max_interval_days,
        study_day=today,
        easy_days=preset.easy_days,
        fuzz_seed=seed,
    )
    interval = float(outcome.interval_days)

    if in_review:
        if rating == int(Rating.AGAIN):
            lapses += 1
            if preset.relearning_steps_sec:
                step_index, delay_seconds = 0, float(preset.relearning_steps_sec[0])
                queue = "day_learn" if delay_seconds >= DAY_SECONDS else "learn"
            else:
                graduate = True
        else:
            graduate = True
            if memory:
                interval = float(final_review_intervals(memory, t_fsrs, preset, today, seed)[rating])
    else:
        # Cards novos ou em (re)aprendizado seguem os passos configurados.
        if not steps or rating == int(Rating.EASY):
            graduate = True
        else:
            decision = _learning_delay(steps, card.step_index if card.queue != "new" else 0, rating)
            if decision is None:
                graduate = True
            else:
                step_index, delay_seconds = decision
                queue = "day_learn" if delay_seconds >= DAY_SECONDS else "learn"

    if graduate:
        queue = "review"
        step_index = 0
        interval = max(1.0, interval)
        due_at = study_day_start(today + timedelta(days=int(interval)), rollover_hour)
        delay_seconds = (due_at - now).total_seconds()
        stored_interval = interval
    else:
        due_at = now + timedelta(seconds=delay_seconds)
        if queue == "day_learn":
            # Passos de 1 dia ou mais vencem na virada do dia de estudo correspondente.
            due_at = study_day_start(study_day(due_at, rollover_hour), rollover_hour)
        stored_interval = 0.0 if not in_review else float(card.interval_days)

    leech = rating == int(Rating.AGAIN) and in_review and _is_leech(lapses, preset.leech_threshold)
    return AnswerResult(
        queue=queue,
        step_index=step_index,
        due_at=due_at,
        interval_days=stored_interval,
        stability=outcome.stability,
        difficulty=outcome.difficulty,
        last_review_at=now,
        reps=card.reps + 1,
        lapses=lapses,
        review_type=review_type,
        rating=rating,
        elapsed_days=elapsed,
        last_interval_days=card.interval_days,
        retrievability_before=outcome.retrievability_before,
        leech=leech,
        delay_seconds=delay_seconds,
    )


def preview_buttons(
    card: CardState,
    now: datetime,
    preset: PresetConfig,
    *,
    two_button_mode: bool = False,
    rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
) -> dict[int, dict[str, Any]]:
    """Previsão do que cada botão fará (para mostrar no rótulo, se o usuário quiser).

    Args:
        card: Estado atual do card.
        now: Instante atual.
        preset: Configuração do baralho.
        two_button_mode: ``True`` mostra só Errei (1) e Lembrei (3).
        rollover_hour: Hora da virada do dia de estudo.

    Returns:
        ``{nota: {"queue", "delay_seconds", "interval_days", "label"}}``.
    """
    ratings = (1, 3) if two_button_mode else (1, 2, 3, 4)
    preview: dict[int, dict[str, Any]] = {}
    for r in ratings:
        res = answer_card(card, r, now, preset, rollover_hour=rollover_hour, fuzz=False)
        preview[r] = {
            "queue": res.queue,
            "delay_seconds": res.delay_seconds,
            "interval_days": res.interval_days,
            "label": format_interval(res.delay_seconds),
        }
    return preview


def siblings_to_bury(
    answered: CardState, siblings: Iterable[CardState], preset: PresetConfig
) -> list[int]:
    """Decide quais irmãos enterrar depois de responder um card.

    Args:
        answered: Card que acabou de ser respondido.
        siblings: Todos os cards da mesma nota (inclusive o respondido; ele é ignorado).
        preset: Configuração do baralho do card respondido.

    Returns:
        IDs dos irmãos que devem ficar enterrados até a próxima virada do dia.
    """
    flags = {
        "new": preset.bury_new_siblings,
        "review": preset.bury_review_siblings,
        "day_learn": preset.bury_interday_learning_siblings,
    }
    return [
        s.id
        for s in siblings
        if s.id != answered.id and s.note_id == answered.note_id and flags.get(s.queue, False)
    ]


# ─────────────────────────────────────────────────────────────────────────────
# RETOMADA ACOLHEDORA E BACKLOG
# ─────────────────────────────────────────────────────────────────────────────


def recovery_options(low_energy_batch_size: int = DEFAULT_LOW_ENERGY_BATCH) -> list[dict[str, str]]:
    """Opções oferecidas ao voltar depois de uns dias, sem contar nem cobrar nada.

    Args:
        low_energy_batch_size: Tamanho do bloco da retomada leve.

    Returns:
        Três opções com ``id``, ``label`` e ``description``. Nenhuma altera dados sozinha.
    """
    return [
        {
            "id": "resume_light",
            "label": f"Retomar leve ({low_energy_batch_size})",
            "description": "Um bloco curto com os cards que ainda estão mais frescos na memória.",
        },
        {
            "id": "spread_backlog",
            "label": "Espalhar os acumulados",
            "description": "Distribui as revisões acumuladas pelos próximos dias. Só muda algo se você aprovar.",
        },
        {
            "id": "normal_queue",
            "label": "Fila normal",
            "description": "Seguir como de costume, no seu ritmo.",
        },
    ]


def plan_backlog_smoothing(
    cards: Iterable[CardState],
    *,
    now: datetime,
    horizon_days: int = 7,
    daily_cap: int | None = None,
    easy_days: Sequence[float] | None = None,
    weights: Sequence[float] = fsrs.DEFAULT_FSRS6_WEIGHTS,
    rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
) -> list[dict[str, Any]]:
    """Planeja como espalhar revisões acumuladas pelos próximos dias (só calcula, não grava).

    Os cards que você ainda lembra melhor (maior retenção) vêm primeiro, para os primeiros
    dias serem leves. Dias com peso 0 em ``easy_days`` não recebem cards.

    Args:
        cards: Candidatos (só os que estão em ``review`` e já venceram entram no plano).
        now: Instante atual.
        horizon_days: Em quantos dias espalhar (mínimo 1).
        daily_cap: Máximo de cards por dia (padrão: divide igualmente pelo horizonte).
        easy_days: Pesos de segunda a domingo (0 = dia de folga, 1 = normal).
        weights: Pesos FSRS-6 para calcular a retenção.
        rollover_hour: Hora da virada do dia de estudo.

    Returns:
        Lista ordenada de ``{"card_id", "day_offset", "due_at"}``.
    """
    now = _as_aware(now)
    today = study_day(now, rollover_hour)
    overdue = [
        c
        for c in cards
        if c.queue == "review" and c.due_at is not None and study_day(c.due_at, rollover_hour) < today
    ]
    overdue.sort(key=lambda c: (-card_retrievability(c, now, weights), c.id))
    if not overdue:
        return []

    horizon = max(1, int(horizon_days))
    cap = max(1, daily_cap if daily_cap is not None else math.ceil(len(overdue) / horizon))
    day_weights = list(easy_days) if easy_days and len(easy_days) == 7 else [1.0] * 7

    plan: list[dict[str, Any]] = []
    offset = 0
    placed_today = 0
    for card in overdue:
        # Avança até um dia com capacidade (dias de folga têm capacidade 0).
        while True:
            weekday = (today + timedelta(days=offset)).weekday()
            capacity = int(math.floor(cap * max(0.0, min(1.0, float(day_weights[weekday])))))
            if placed_today < capacity:
                break
            offset += 1
            placed_today = 0
            if offset > 3650:  # proteção: calendário todo de folga não pode travar o laço
                capacity = cap
                break
        plan.append(
            {
                "card_id": card.id,
                "day_offset": offset,
                "due_at": study_day_start(today + timedelta(days=offset), rollover_hour),
            }
        )
        placed_today += 1
    return plan
