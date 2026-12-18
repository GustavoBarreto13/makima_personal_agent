"""Motor de agenda do digest organizador (spec 088, Fase 1) — função pura, sem banco nem rede.

O digest da manhã precisa **encaixar o dia**: separar o que é do trabalho do que é do tempo livre,
escolher poucas prioridades e dizer o que ficou de fora. Quem faz essa conta é este módulo (o
código calcula); o Hermes só decide o tom e escreve o aviso (o modelo escreve). Assim o digest
gasta poucos tokens e o resultado é testável sem chamar nenhuma IA.

Regras (vêm de ``AGENTS.md`` § Acessibilidade cognitiva — o usuário tem TDAH e depressão):

- no máximo **3 prioridades** por dia, somando trabalho e tempo livre;
- planejar por **energia** (esforço), não por relógio: o plano devolve a *janela* (trabalho ou
  livre) onde cada item cabe, sem marcar hora exata;
- começar por algo **leve** (o item de menor esforço vem primeiro);
- dia de **baixa energia**: só tarefas rápidas, no máximo 2;
- tarefa **vencida nunca entra** sozinha no plano: vira uma *proposta* de reagendar em lote,
  que só vale com a aprovação do usuário;
- tarefa que a **IA** faz (``executor = 'ai'``) não disputa as prioridades nem a capacidade:
  aparece à parte, em "a IA pode adiantar";
- nenhum texto de cobrança, contagem de adiamentos ou sequência.

Usage:
    >>> j = janelas_do_dia({"work": (600, 1140), "lunch": (720, 840), "lunch_is_free": False,
    ...                     "awake": (420, 1380)}, eventos=[])
    >>> j["work"], j["livre"]
    ([(600, 720), (840, 1140)], [(420, 600), (1140, 1380)])
"""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Optional, Sequence

# Funções de intervalos que já existem no motor de capacidade do Meu Dia (mesma matemática de janelas).
from agents.kaguya.capacity import Interval, _clip, _subtract, merge_intervals

# Máximo de prioridades por dia (decisão do usuário — AGENTS.md § 3).
MAX_PRIORIDADES = 3
# Em dia de baixa energia o mínimo viável é menor ainda.
MAX_PRIORIDADES_BAIXA_ENERGIA = 2
# Quantas propostas de reagendar mostrar de uma vez (o resto fica recolhido, para não pesar).
MAX_REAGENDAR = 5

# Menor bloco útil de tempo, em minutos (planejamento em blocos de 15 min).
BLOCO_MINIMO = 15

# Quanto tempo uma tarefa de cada esforço costuma pedir, em minutos, só para saber se ela CABE numa
# janela. São valores de partida e podem ser ajustados com o uso. Esforço vazio ("ainda não sei")
# conta como médio para não subestimar.
MINUTOS_POR_ESFORCO = {1: 15, 2: 45, 3: 90, None: 45}


def _data(valor: Any) -> Optional[date]:
    """Converter ``'AAAA-MM-DD'`` (ou ``date``) em ``date``; vazio ou inválido vira ``None``.

    Example:
        >>> _data("2026-12-17")
        datetime.date(2026, 12, 17)
        >>> _data(None) is None
        True
    """
    if valor is None or valor == "":
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def janelas_do_dia(
    schedule: Mapping,
    eventos: Sequence[Interval] = (),
    a_partir_de: Optional[int] = None,
) -> dict[str, list[Interval]]:
    """Calcular as janelas de TRABALHO e de TEMPO LIVRE de um dia, já sem compromissos nem almoço.

    - **Trabalho** = expediente. O almoço sai do expediente, a não ser que o usuário o considere
      tempo livre (``lunch_is_free``).
    - **Livre** = acordado menos o expediente (e o almoço, quando é tempo livre, fica aqui).
    - Compromissos do calendário descontam das duas janelas onde caírem.
    - Em dia sem trabalho (fim de semana, folga, exceção), ``work`` vem vazio e todo o dia
      acordado é ``livre``.

    Args:
        schedule: Resultado de ``capacity.resolve_day_schedule`` (``work``, ``lunch``,
            ``lunch_is_free``, ``awake``, em minutos desde a meia-noite).
        eventos: Compromissos do dia como ``(inicio_min, fim_min)``.
        a_partir_de: Se informado, ignora o que já passou (minutos desde a meia-noite).

    Returns:
        ``{"work": [(ini, fim), ...], "livre": [(ini, fim), ...]}`` — só blocos de pelo menos
        :data:`BLOCO_MINIMO` minutos.

    Example:
        >>> j = janelas_do_dia({"work": None, "lunch": None, "lunch_is_free": False, "awake": (420, 1380)})
        >>> j["work"], j["livre"]
        ([], [(420, 1380)])
    """
    ocupado = merge_intervals(eventos)

    # Janela de trabalho: o expediente, sem o almoço quando o almoço não é livre.
    trabalho: list[Interval] = []
    if schedule.get("work"):
        trabalho = [tuple(schedule["work"])]
        if schedule.get("lunch") and not schedule.get("lunch_is_free"):
            trabalho = _subtract(trabalho, [tuple(schedule["lunch"])])

    # Janela livre: acordado menos o expediente (o almoço livre fica de fora do expediente, logo cai aqui).
    expediente = [tuple(schedule["work"])] if schedule.get("work") else []
    if schedule.get("lunch") and schedule.get("lunch_is_free") and expediente:
        # Almoço livre: devolve o intervalo do almoço ao tempo livre.
        livre = _subtract([tuple(schedule["awake"])], _subtract(expediente, [tuple(schedule["lunch"])]))
    else:
        livre = _subtract([tuple(schedule["awake"])], expediente)

    if a_partir_de is not None:
        trabalho = _clip(trabalho, a_partir_de, 10 * 1440)
        livre = _clip(livre, a_partir_de, 10 * 1440)

    # Compromissos tiram tempo das duas janelas; blocos menores que o mínimo não servem para nada.
    trabalho = [b for b in _subtract(trabalho, ocupado) if b[1] - b[0] >= BLOCO_MINIMO]
    livre = [b for b in _subtract(livre, ocupado) if b[1] - b[0] >= BLOCO_MINIMO]
    return {"work": trabalho, "livre": livre}


def _hhmm(minutos: int) -> str:
    """Formatar minutos desde a meia-noite como ``HH:MM`` (passa de 24h volta para o dia seguinte).

    Example:
        >>> _hhmm(600), _hhmm(1500)
        ('10:00', '01:00')
    """
    minutos %= 1440
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def formatar_janelas(janelas: Mapping[str, Sequence[Interval]]) -> dict[str, list[str]]:
    """Mostrar as janelas como texto curto (``'10:00-12:00'``) para o Hermes.

    Example:
        >>> formatar_janelas({"work": [(600, 720)], "livre": []})
        {'work': ['10:00-12:00'], 'livre': []}
    """
    return {k: [f"{_hhmm(i)}-{_hhmm(f)}" for i, f in v] for k, v in janelas.items()}


def _espaco(tarefa: Mapping) -> str:
    """Dizer se a tarefa é de trabalho (``'work'``) ou pessoal (``'personal'``); sem informação = pessoal."""
    return "work" if (tarefa.get("espaco") or tarefa.get("context")) == "work" else "personal"


def _bloco(tarefa: Mapping) -> int:
    """Estimar quantos minutos a tarefa pede, só pelo esforço (a duração não é usada em tarefas)."""
    return MINUTOS_POR_ESFORCO.get(tarefa.get("effort"), MINUTOS_POR_ESFORCO[None])


def _situacao(tarefa: Mapping, hoje: date) -> str:
    """Classificar a data da tarefa: ``'atrasada'`` | ``'hoje'`` | ``'futura'`` | ``'sem_data'``.

    A data que vale é a do prazo (``deadline``), se existir, senão a planejada (``due_date``) — a
    mesma regra que o app usa para "atrasada". A hora da Data fim não entra.

    Example:
        >>> _situacao({"due_date": "2026-12-10"}, date(2026, 12, 17))
        'atrasada'
        >>> _situacao({"due_date": "2026-12-10", "deadline": "2026-12-20"}, date(2026, 12, 17))
        'futura'
    """
    fim = _data(tarefa.get("deadline")) or _data(tarefa.get("due_date"))
    if fim is None:
        return "sem_data"
    if fim < hoje:
        return "atrasada"
    if fim == hoje:
        return "hoje"
    return "futura"


def _nota(tarefa: Mapping, hoje: date) -> int:
    """Dar uma nota de importância para ordenar os candidatos (quanto maior, mais cedo entra).

    Pesos: vence/planejada para hoje é o que mais pesa; depois a prioridade, estar no Meu Dia e ser
    a próxima ação do GTD. Atrasada não ganha nota alguma por estar atrasada (sem cobrança).
    """
    nota = 0
    situacao = _situacao(tarefa, hoje)
    if situacao == "hoje":
        nota += 100
    elif situacao == "futura":
        # Prazo chegando (até 2 dias) pesa um pouco, para não ser pego de surpresa.
        fim = _data(tarefa.get("deadline")) or _data(tarefa.get("due_date"))
        if fim and (fim - hoje).days <= 2:
            nota += 20
    nota += 10 * int(tarefa.get("priority") or 0)
    if tarefa.get("my_day_date") and _data(tarefa.get("my_day_date")) == hoje:
        nota += 8
    if tarefa.get("gtd_status") == "next_action":
        nota += 5
    return nota


def _resumo(tarefa: Mapping, janela: Optional[str], motivo: str) -> dict:
    """Montar o item que vai para o Hermes: id, título, janela, esforço e o motivo em poucas palavras."""
    return {
        "id": tarefa.get("id"),
        "titulo": tarefa.get("title"),
        "janela": janela,                      # 'work' | 'livre' | None (não coube / à parte)
        "esforco": tarefa.get("effort"),
        "motivo": motivo,
    }


def planejar_dia(
    candidatos: Sequence[Mapping],
    janelas: Mapping[str, Sequence[Interval]],
    hoje: date,
    baixa_energia: bool = False,
) -> dict:
    """Escolher as prioridades do dia e encaixá-las nas janelas de trabalho e de tempo livre.

    Não marca hora exata: diz em qual janela (``work`` ou ``livre``) cada item cabe, para o
    usuário escolher o momento pela energia que tiver.

    Args:
        candidatos: Tarefas abertas e cobráveis. Campos lidos: ``id``, ``title``, ``priority``,
            ``due_date``, ``deadline``, ``effort``, ``executor``, ``espaco`` (``work``/``personal``),
            ``gtd_status``, ``my_day_date``.
        janelas: Resultado de :func:`janelas_do_dia`.
        hoje: Data de hoje (fuso de São Paulo).
        baixa_energia: ``True`` no "dia de baixa energia": só tarefas rápidas, até 2 itens.

    Returns:
        Dicionário com ``modo``, ``prioridades`` (até 3, o mais leve primeiro), ``ia_pode_adiantar``
        (tarefas que a IA faz, fora das prioridades), ``reagendar_proposta`` (vencidas; só propostas),
        ``ficou_de_fora`` (quantidade e motivos) e ``janelas_livres_min`` (minutos por janela).

    Example:
        >>> j = {"work": [(600, 1140)], "livre": [(1140, 1380)]}
        >>> t = [{"id": 1, "title": "Ligar", "effort": 1, "due_date": "2026-12-17", "espaco": "personal"}]
        >>> planejar_dia(t, j, date(2026, 12, 17))["prioridades"][0]["janela"]
        'livre'
    """
    limite = MAX_PRIORIDADES_BAIXA_ENERGIA if baixa_energia else MAX_PRIORIDADES

    # Minutos que ainda sobram em cada janela (vai diminuindo conforme encaixamos tarefas).
    sobra = {k: sum(f - i for i, f in v) for k, v in janelas.items()}

    prioridades: list[dict] = []
    ia: list[dict] = []
    reagendar: list[dict] = []
    fora: dict[str, int] = {}

    def _deixar_de_fora(motivo: str) -> None:
        """Contar uma tarefa que ficou de fora e por quê."""
        fora[motivo] = fora.get(motivo, 0) + 1

    # 1) Separa o que a IA faz e as vencidas; o resto vira candidato a prioridade.
    elegiveis: list[Mapping] = []
    for t in candidatos:
        if t.get("executor") == "ai":
            # A IA executa e o usuário só aprova: não disputa as prioridades nem o tempo do dia.
            ia.append(_resumo(t, None, "a IA pode adiantar"))
            continue
        if _situacao(t, hoje) == "atrasada":
            # Vencida nunca entra sozinha: só a proposta de reagendar, que depende da aprovação.
            reagendar.append(t)
            continue
        elegiveis.append(t)

    # 2) Ordena por importância (empate: o mais leve primeiro, depois o id, para o resultado ser estável).
    elegiveis.sort(key=lambda t: (-_nota(t, hoje), t.get("effort") or 2, t.get("id") or 0))

    # 3) Encaixa nas janelas, respeitando o limite e a regra do dia de baixa energia.
    for t in elegiveis:
        if len(prioridades) >= limite:
            _deixar_de_fora("já tem as prioridades do dia")
            continue
        if baixa_energia and t.get("effort") != 1:
            _deixar_de_fora("pede mais energia do que hoje")
            continue
        janela = "work" if _espaco(t) == "work" else "livre"
        if not janelas.get(janela):
            # Sem janela desse tipo hoje (ex.: tarefa de trabalho num fim de semana).
            _deixar_de_fora("trabalho só em dia útil" if janela == "work" else "sem tempo livre hoje")
            continue
        minutos = _bloco(t)
        if sobra[janela] < minutos:
            _deixar_de_fora("não coube na janela")
            continue
        sobra[janela] -= minutos
        situacao = _situacao(t, hoje)
        motivo = "é para hoje" if situacao == "hoje" else "próxima ação"
        prioridades.append(_resumo(t, janela, motivo))

    # 4) Começar por algo leve (decisão do usuário: nada de "comer o sapo"). Ordenação estável.
    prioridades.sort(key=lambda p: p["esforco"] or 2)

    # 5) Vencidas: só propostas, as mais importantes primeiro, poucas por vez.
    reagendar.sort(key=lambda t: (-int(t.get("priority") or 0), t.get("id") or 0))
    propostas = [_resumo(t, None, "reagendar com a sua aprovação") for t in reagendar[:MAX_REAGENDAR]]

    return {
        "modo": "baixa_energia" if baixa_energia else "normal",
        "prioridades": prioridades,
        "ia_pode_adiantar": ia[:MAX_REAGENDAR],
        "reagendar_proposta": propostas,
        "reagendar_total": len(reagendar),
        "ficou_de_fora": {"total": sum(fora.values()), "motivos": fora},
        "janelas_livres_min": {k: v for k, v in sobra.items()},
    }
