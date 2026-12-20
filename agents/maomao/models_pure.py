"""Lógica pura da Maomao (spec 084): validações, regras de fase e guardas de tom.

"Pura" quer dizer: sem banco, sem rede, sem relógio escondido — só entra dado e sai resultado.
Isso deixa tudo fácil de testar e reaproveitar (tools, rotas e relatório usam as mesmas regras).

Usage:
    >>> from agents.maomao.models_pure import is_nourished
    >>> is_nourished("consumido", "poucas_garfadas")
    True
"""

from __future__ import annotations

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

# Fuso do projeto: toda data "do dia" é calculada em São Paulo (convenção do AGENTS.md).
TZ = ZoneInfo("America/Sao_Paulo")

# Valores aceitos (espelham os CHECK do schema_pg.sql).
GUT_STATES = ("estavel", "sensivel", "crise")
BLOCKS = ("cafe_manha", "almoco", "cafe_tarde", "janta", "pequena_dose")
STATUSES = ("planejado", "consumido", "resgate", "pulado")
PORTIONS = ("tudo", "metade", "poucas_garfadas", "nao_consegui")
DIGESTIVE_FEEDBACK = ("caiu_bem", "desconforto_leve", "dor")
CONSISTENCIAS = ("dura", "normal", "pastosa", "liquida")
SOURCES = ("webapp", "hermes")
SUPPLEMENT_BLOCKS = ("cafe_manha", "almoco", "cafe_tarde", "janta", "qualquer")
HYDRATION_KINDS = ("agua", "caldo", "shake", "cha", "outro")
# Chips opcionais de apetite/emoção (todos recolhíveis na interface).
EMOTION_CHIPS = ("tranquilo", "sem_fome_mas_me_cuidei", "tenso", "enjoado", "exausto", "com_prazer")

# Porções que contam como "bloco nutrido": qualquer quantidade já é sucesso.
_NOURISHING_PORTIONS = ("tudo", "metade", "poucas_garfadas")

# Palavras que NUNCA devem aparecer em texto gerado (culpa, cobrança, sequência, proibição).
# A guarda é usada nos testes e antes de devolver mensagens ao usuário.
_FORBIDDEN_COPY = re.compile(
    r"\b(streak|sequ[eê]ncia de dias|voc[eê] esqueceu|voc[eê] adiou|falhou|falha|proibid[oa]|"
    r"culpa|fracasso|meta n[aã]o atingida|dias seguidos)\b",
    re.IGNORECASE,
)


class ValidationError(ValueError):
    """Erro de validação com mensagem já pronta em português para o usuário."""


def today_local() -> date:
    """Devolver a data de hoje em São Paulo (nunca ``date.today()``, que usa o fuso do servidor)."""
    return datetime.now(TZ).date()


def parse_day(value: str | date | None) -> date:
    """Converter ``'AAAA-MM-DD'`` (ou vazio) em data; vazio vira hoje.

    Args:
        value: Texto ISO, data ou ``None``/``""``.

    Returns:
        A data pedida, ou hoje (local) se vier vazio.

    Raises:
        ValidationError: Quando o texto não é uma data válida.

    Example:
        >>> parse_day("2026-12-18").isoformat()
        '2026-12-18'
    """
    if isinstance(value, date):
        return value
    if not value:
        return today_local()
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise ValidationError("Data inválida. Use o formato AAAA-MM-DD.") from exc


def _check_choice(value: str | None, allowed: tuple[str, ...], label: str) -> str:
    """Validar que ``value`` está entre os permitidos (aceita maiúsculas/espaços)."""
    norm = (value or "").strip().lower()
    if norm not in allowed:
        raise ValidationError(f"{label} inválido. Opções: {', '.join(allowed)}.")
    return norm


def validate_gut_state(value: str | None) -> str:
    """Validar a fase do intestino (``estavel``, ``sensivel`` ou ``crise``)."""
    return _check_choice(value, GUT_STATES, "Estado do dia")


def validate_block(value: str | None) -> str:
    """Validar o bloco do dia (café da manhã, almoço, café da tarde, janta ou pequena dose)."""
    return _check_choice(value, BLOCKS, "Bloco")


def validate_status(value: str | None) -> str:
    """Validar o status do bloco (planejado, consumido, resgate ou pulado)."""
    return _check_choice(value, STATUSES, "Status")


def validate_portion(value: str | None) -> str | None:
    """Validar a proporção consumida; vazio significa "não informado"."""
    if not value:
        return None
    return _check_choice(value, PORTIONS, "Proporção")


def validate_feedback(value: str | None) -> str:
    """Validar o retorno digestivo posterior (caiu bem, desconforto leve, dor)."""
    return _check_choice(value, DIGESTIVE_FEEDBACK, "Retorno digestivo")


def validate_scale(value: int | None, low: int, high: int, label: str) -> int | None:
    """Validar um número dentro de uma escala; ``None`` significa "não informado"."""
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label} deve ser um número entre {low} e {high}.") from exc
    if not low <= number <= high:
        raise ValidationError(f"{label} deve estar entre {low} e {high}.")
    return number


def clean_chips(chips: list[str] | None) -> list[str]:
    """Filtrar chips de emoção/apetite deixando só os conhecidos (sem repetir)."""
    out: list[str] = []
    for chip in chips or []:
        norm = str(chip).strip().lower()
        if norm in EMOTION_CHIPS and norm not in out:
            out.append(norm)
    return out


def is_nourished(status: str, portion_eaten: str | None) -> bool:
    """Dizer se um bloco conta como "nutrido" (qualquer porção, inclusive poucas garfadas).

    Args:
        status: Status do bloco.
        portion_eaten: Proporção consumida (ou ``None``).

    Returns:
        ``True`` para consumido/resgate com tudo, metade ou poucas garfadas.

    Example:
        >>> is_nourished("resgate", "poucas_garfadas")
        True
        >>> is_nourished("pulado", None)
        False
    """
    if status not in ("consumido", "resgate"):
        return False
    # Sem proporção informada, quem marcou "consumido" comeu o planejado.
    return portion_eaten is None or portion_eaten in _NOURISHING_PORTIONS


def count_nourished_blocks(meals: list[dict]) -> int:
    """Contar blocos nutridos do dia, sem contar o mesmo bloco duas vezes (pequena dose conta à parte)."""
    seen: set[str] = set()
    total = 0
    for meal in meals:
        if not is_nourished(meal.get("status", ""), meal.get("portion_eaten")):
            continue
        block = meal.get("block", "")
        # Os 4 blocos principais contam uma vez cada; pequenas doses contam todas.
        if block != "pequena_dose":
            if block in seen:
                continue
            seen.add(block)
        total += 1
    return total


def suggestion_filter(gut_state: str) -> dict:
    """Dizer o que mostrar nas sugestões conforme a fase do intestino.

    Em dia sensível ou de crise, esconde opções pesadas/fibrosas e destaca o
    Resgate de Apetite Zero e preparos macios.

    Args:
        gut_state: ``estavel``, ``sensivel`` ou ``crise``.

    Returns:
        Dicionário com ``hide_heavy``, ``highlight_rescue`` e ``digestibility_any``
        (tags de digestibilidade aceitas; vazio = todas).

    Example:
        >>> suggestion_filter("crise")["hide_heavy"]
        True
    """
    state = validate_gut_state(gut_state)
    if state == "estavel":
        return {"hide_heavy": False, "highlight_rescue": False, "digestibility_any": []}
    if state == "sensivel":
        return {"hide_heavy": True, "highlight_rescue": True,
                "digestibility_any": ["macia", "segura_crise", "alta_densidade"]}
    # Crise: só o mais seguro, e o resgate vem em destaque.
    return {"hide_heavy": True, "highlight_rescue": True, "digestibility_any": ["segura_crise", "macia"]}


def is_confounded_day(gut_state: str | None, sleep_quality: int | None,
                      stress_level: int | None, fatigue_level: int | None) -> bool:
    """Dizer se um dia tem fatores que explicam sintomas sem culpar comida (anti-fobia alimentar).

    Args:
        gut_state: Fase do intestino do dia.
        sleep_quality: 1=ruim, 2=ok, 3=bom (Violet ou fallback).
        stress_level: 1=baixo a 3=alto.
        fatigue_level: 1=baixo a 3=alto.

    Returns:
        ``True`` em dia de crise/sensível, sono ruim, estresse alto ou cansaço alto.

    Example:
        >>> is_confounded_day("estavel", 1, None, None)
        True
    """
    return (gut_state in ("sensivel", "crise") or sleep_quality == 1
            or stress_level == 3 or fatigue_level == 3)


def bottle_volume(bottle_ml: int | None, quantity: float | None, free_ml: int | None) -> int:
    """Calcular o volume (ml) de um registro de hidratação por garrafa ou volume livre.

    Args:
        bottle_ml: Tamanho da garrafa escolhida (``None`` se for volume livre).
        quantity: Quantas garrafas (1, 0.5, 2...). Vazio vale 1.
        free_ml: Volume livre em ml, usado quando não há garrafa.

    Returns:
        Volume em ml, arredondado.

    Raises:
        ValidationError: Quando não dá para calcular um volume válido.

    Example:
        >>> bottle_volume(1000, 0.5, None)
        500
    """
    qty = 1.0 if quantity in (None, "") else float(quantity)
    if not 0 < qty <= 5:
        raise ValidationError("A quantidade de garrafas deve ficar entre 0 e 5.")
    if bottle_ml:
        volume = round(bottle_ml * qty)
    elif free_ml:
        volume = int(free_ml)
    else:
        raise ValidationError("Informe uma garrafa ou um volume em ml.")
    if not 1 <= volume <= 5000:
        raise ValidationError("O volume deve ficar entre 1 e 5000 ml.")
    return volume


def format_liters(total_ml: int) -> str:
    """Formatar o total do dia de forma neutra (ex.: ``1,6 L``), sem meta nem comparação.

    Example:
        >>> format_liters(1600)
        '1,6 L'
        >>> format_liters(450)
        '450 ml'
    """
    if total_ml < 1000:
        return f"{total_ml} ml"
    return f"{total_ml / 1000:.1f}".replace(".", ",") + " L"


def has_forbidden_copy(text: str) -> bool:
    """Dizer se um texto tem linguagem de culpa, cobrança, sequência ou "proibido".

    Example:
        >>> has_forbidden_copy("Você adiou 3 vezes")
        True
        >>> has_forbidden_copy("Que bom que você se cuidou hoje")
        False
    """
    return bool(_FORBIDDEN_COPY.search(text or ""))


def due_supplement_reminders(
    now: datetime,
    supplements: list[dict],
    taken_ids: set[int],
    reminded_ids: set[int],
    grace_minutes: int = 15,
) -> list[dict]:
    """Escolher os suplementos cujo lembrete deve sair agora.

    Um suplemento entra na lista quando tem horário, já passou desse horário (até
    ``grace_minutes`` depois, para tolerar atraso do scheduler), ainda não foi tomado hoje
    e ainda não foi lembrado hoje. Nunca há "lembrete de atraso": passou da janela, passou.

    Args:
        now: Momento atual (com fuso).
        supplements: Suplementos ativos, cada um com ``id`` e ``reminder_time`` (``time`` ou ``None``).
        taken_ids: IDs já marcados como tomados hoje.
        reminded_ids: IDs já lembrados hoje.
        grace_minutes: Janela de tolerância depois do horário.

    Returns:
        Os suplementos que devem ser lembrados agora.

    Example:
        >>> from datetime import time as t
        >>> agora = datetime(2026, 12, 18, 9, 5, tzinfo=TZ)
        >>> due_supplement_reminders(agora, [{"id": 1, "reminder_time": t(9, 0)}], set(), set())[0]["id"]
        1
    """
    minutes_now = now.hour * 60 + now.minute
    due = []
    for sup in supplements:
        when = sup.get("reminder_time")
        if when is None or sup["id"] in taken_ids or sup["id"] in reminded_ids:
            continue
        minutes_at = when.hour * 60 + when.minute
        if 0 <= minutes_now - minutes_at <= grace_minutes:
            due.append(sup)
    return due


def reminder_text(name: str, dose_note: str = "") -> str:
    """Montar o texto do lembrete: leve, sem cobrança e sem contagem de dias.

    Example:
        >>> reminder_text("Vitamina D", "1 cápsula")
        'Quando puder: Vitamina D (1 cápsula). Se hoje não der, tudo bem.'
    """
    dose = f" ({dose_note})" if dose_note else ""
    return f"Quando puder: {name}{dose}. Se hoje não der, tudo bem."


def block_for_hour(hour: int) -> str:
    """Sugerir o bloco do dia pelo horário (quando o usuário manda a foto sem dizer qual é).

    Example:
        >>> block_for_hour(8), block_for_hour(13), block_for_hour(16), block_for_hour(20)
        ('cafe_manha', 'almoco', 'cafe_tarde', 'janta')
    """
    if hour < 11:
        return "cafe_manha"
    if hour < 15:
        return "almoco"
    if hour < 18:
        return "cafe_tarde"
    return "janta"


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 2: receitas, freezer e lista de compras (regras puras, sem banco)
# ─────────────────────────────────────────────────────────────────────────────

RECIPE_CATEGORIES = ("carboidrato", "proteina", "legume_complemento", "prato_completo", "resgate")
PREP_ENERGIES = ("zero_esforco", "rapida", "fim_de_semana")
THAW_ACCEPTANCE = ("otima", "boa", "melhor_fresco", "nao_testado")
DIGESTIBILITY_TAGS = ("segura_crise", "macia", "alta_densidade", "dias_estaveis")
# Modo Cozinha: multiplicadores da spec (meia receita até 4x).
COOK_SCALES = (0.5, 1.0, 2.0, 4.0)


def validate_recipe_category(value: str | None) -> str:
    """Validar a categoria da receita (as 5 da spec)."""
    return _check_choice(value, RECIPE_CATEGORIES, "Categoria")


def validate_prep_energy(value: str | None) -> str:
    """Validar o esforço de preparo (planejar por energia, não por relógio)."""
    return _check_choice(value or "rapida", PREP_ENERGIES, "Esforço de preparo")


def validate_thaw(value: str | None) -> str:
    """Validar a aceitação após descongelar (vazio = ainda não testado)."""
    return _check_choice(value or "nao_testado", THAW_ACCEPTANCE, "Aceitação pós-descongelamento")


def clean_tags(tags: list[str] | None) -> list[str]:
    """Manter só tags de digestibilidade conhecidas, sem repetir e na ordem recebida."""
    out: list[str] = []
    for tag in tags or []:
        if tag in DIGESTIBILITY_TAGS and tag not in out:
            out.append(tag)
    return out


def clean_ingredients(items: list[dict] | None) -> list[dict]:
    """Normalizar ingredientes para ``{"name", "qty", "unit"}`` (nome obrigatório, qty número ou ``None``).

    Example:
        >>> clean_ingredients([{"name": " Arroz ", "qty": "2", "unit": "xíc"}, {"name": ""}])
        [{'name': 'Arroz', 'qty': 2.0, 'unit': 'xíc'}]
    """
    out: list[dict] = []
    for raw in items or []:
        name = str(raw.get("name", "")).replace(",", " ").strip()
        if not name:
            continue
        try:
            qty = float(raw["qty"]) if raw.get("qty") not in (None, "") else None
        except (TypeError, ValueError):
            qty = None
        if qty is not None and qty <= 0:
            qty = None
        out.append({"name": name, "qty": qty, "unit": str(raw.get("unit", "") or "").strip()})
    return out


def clean_recipe_ids(ids: list | None, limit: int = 10) -> list[int]:
    """Normalizar a lista de receitas de uma refeição (inteiros positivos, no máximo ``limit``).

    Repetir um ID é permitido (duas porções da mesma receita); valores inválidos são ignorados.

    Example:
        >>> clean_recipe_ids([3, "4", 0, "x", -1, 3])
        [3, 4, 3]
    """
    out: list[int] = []
    for raw in ids or []:
        try:
            number = int(raw)
        except (TypeError, ValueError):
            continue
        if number > 0:
            out.append(number)
    return out[:limit]


def validate_cook_scale(value: float | None) -> float:
    """Validar o multiplicador do Modo Cozinha (0,5x a 4x).

    O nome é diferente de ``validate_scale`` (escalas inteiras de sono/dor) para não
    sobrescrevê-la por engano.
    """
    scale = 1.0 if value is None else float(value)
    if scale not in COOK_SCALES:
        raise ValidationError("Escolha entre 0,5x, 1x, 2x ou 4x.")
    return scale


def recipe_matches_gut_state(recipe: dict, gut_state: str) -> bool:
    """Dizer se uma receita combina com a fase do intestino do dia.

    Regras: ``estavel`` aceita tudo; ``sensivel`` aceita resgate, tags suaves
    (``segura_crise``/``macia``/``alta_densidade``) ou Comida Segura sem ``dias_estaveis``;
    ``crise`` aceita só resgate ou ``segura_crise``/``macia``.

    Example:
        >>> recipe_matches_gut_state({"category": "resgate", "digestibility_tags": []}, "crise")
        True
        >>> recipe_matches_gut_state({"category": "proteina", "digestibility_tags": ["dias_estaveis"]}, "crise")
        False
    """
    state = validate_gut_state(gut_state or "estavel")
    if state == "estavel":
        return True
    tags = set(recipe.get("digestibility_tags") or [])
    if recipe.get("category") == "resgate":
        return True
    if state == "crise":
        return bool(tags & {"segura_crise", "macia"})
    soft = tags & {"segura_crise", "macia", "alta_densidade"}
    return bool(soft) or (bool(recipe.get("is_safe_food")) and "dias_estaveis" not in tags)


def scale_ingredients(ingredients: list[dict], factor: float) -> list[dict]:
    """Multiplicar as quantidades de uma receita (itens sem quantidade ficam como estão).

    Example:
        >>> scale_ingredients([{"name": "Arroz", "qty": 2.0, "unit": "xíc"}], 2)
        [{'name': 'Arroz', 'qty': 4.0, 'unit': 'xíc'}]
    """
    return [{**i, "qty": None if i.get("qty") is None else round(i["qty"] * factor, 2)} for i in ingredients]


def _norm_name(name: str) -> str:
    """Chave de comparação de nomes de ingredientes (minúsculas, espaços únicos)."""
    return " ".join(name.lower().split())


def consolidate_shopping(batches: list[tuple[list[dict], float, str]], have_at_home: list[str] | None = None) -> list[dict]:
    """Somar ingredientes de várias receitas numa lista sem duplicados.

    Args:
        batches: Lista de ``(ingredientes, multiplicador, nome_da_receita)``.
        have_at_home: Nomes que a pessoa já tem em casa (ficam de fora).

    Returns:
        ``[{"name", "qty", "unit", "source_recipes"}]`` ordenado por nome. Mesmo nome e
        mesma unidade somam; unidades diferentes ficam em linhas separadas.

    Example:
        >>> r = consolidate_shopping([([{"name": "Arroz", "qty": 1.0, "unit": "xíc"}], 2, "A"),
        ...                           ([{"name": "arroz", "qty": 1.0, "unit": "xíc"}], 1, "B")])
        >>> r[0]["qty"], r[0]["source_recipes"]
        (3.0, ['A', 'B'])
    """
    skip = {_norm_name(n) for n in (have_at_home or [])}
    acc: dict[tuple[str, str], dict] = {}
    for ingredients, factor, recipe in batches:
        for item in scale_ingredients(clean_ingredients(ingredients), factor):
            key = (_norm_name(item["name"]), item["unit"].lower())
            if key[0] in skip:
                continue
            row = acc.setdefault(key, {"name": item["name"], "qty": None, "unit": item["unit"], "source_recipes": []})
            if item["qty"] is not None:
                row["qty"] = round((row["qty"] or 0.0) + item["qty"], 2)
            if recipe not in row["source_recipes"]:
                row["source_recipes"].append(recipe)
    return sorted(acc.values(), key=lambda r: _norm_name(r["name"]))


def shopping_line(item: dict) -> str:
    """Texto de um item para a lista da Nami (sem vírgula, que separa os itens lá).

    Example:
        >>> shopping_line({"name": "Arroz", "qty": 2.0, "unit": "kg"})
        'Arroz 2kg'
        >>> shopping_line({"name": "Sal", "qty": None, "unit": ""})
        'Sal'
    """
    name = str(item.get("name", "")).replace(",", " ").strip()
    qty = item.get("qty")
    if qty in (None, ""):
        return name
    number = f"{float(qty):g}"
    unit = str(item.get("unit", "") or "").strip()
    # Unidade curta cola no número ("2kg"); palavra longa fica separada ("2 xícaras").
    glue = "" if len(unit) <= 2 else " "
    return f"{name} {number}{glue}{unit}".strip()


def low_safe_alerts(stock: list[dict]) -> list[dict]:
    """Avisar com suavidade quando uma Comida Segura está acabando no freezer.

    Args:
        stock: Linhas com ``recipe_id``, ``name``, ``is_safe_food``, ``portions_available``
            e ``low_threshold``. Várias linhas da mesma receita somam.

    Returns:
        ``[{"recipe_id", "name", "portions", "message"}]`` só das receitas seguras no limite
        (ou abaixo). A mensagem convida a repor; nunca cobra.

    Example:
        >>> low_safe_alerts([{"recipe_id": 1, "name": "Caldo", "is_safe_food": True,
        ...                   "portions_available": 1, "low_threshold": 2}])[0]["portions"]
        1
    """
    totals: dict[int, dict] = {}
    for row in stock:
        if not row.get("is_safe_food"):
            continue
        cur = totals.setdefault(row["recipe_id"], {"recipe_id": row["recipe_id"], "name": row["name"],
                                                   "portions": 0, "threshold": row["low_threshold"]})
        cur["portions"] += int(row["portions_available"])
        cur["threshold"] = max(cur["threshold"], int(row["low_threshold"]))
    alerts = []
    for cur in totals.values():
        if cur["portions"] <= cur["threshold"]:
            left = "só uma porção" if cur["portions"] == 1 else ("acabou" if cur["portions"] == 0 else f"{cur['portions']} porções")
            alerts.append({"recipe_id": cur["recipe_id"], "name": cur["name"], "portions": cur["portions"],
                           "message": f"{cur['name']}: {left}. Quando der, vale repor."})
    return sorted(alerts, key=lambda a: a["portions"])


def apply_freezer_delta(current: int, delta: int) -> int:
    """Somar/subtrair porções sem nunca passar de zero (piso 0).

    Example:
        >>> apply_freezer_delta(1, -3), apply_freezer_delta(2, 4)
        (0, 6)
    """
    return max(0, int(current) + int(delta))


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 3: apoio psicogastro, estatísticas gentis e relatório de consulta (regras puras)
# ─────────────────────────────────────────────────────────────────────────────
# Princípios: zero sequência (streak), zero culpa, zero percentual punitivo, nenhum alimento
# "proibido" e nenhum sintoma atribuído automaticamente a um alimento isolado.

DIFFICULT_SITUATIONS = ("bloqueio", "comi_algo_que_fez_mal", "nao_consegui_comer")

# Guia de respiração de 60 segundos (4 ciclos de 15s: inspira 4, segura 2, solta 6, pausa 3).
BREATHING_STEPS = (
    {"seconds": 4, "text": "Inspire devagar pelo nariz"},
    {"seconds": 2, "text": "Segure um instante"},
    {"seconds": 6, "text": "Solte o ar pela boca, bem lento"},
    {"seconds": 3, "text": "Relaxe os ombros e repita (4 ciclos = 1 minuto)"},
)

THREE_BITES_PROMPT = (
    "Regra das 3 colheradas: experimente só 3 colheradas pequenas, sem pressa. "
    "Se quiser parar depois, tudo bem: já foi cuidado."
)

# Opções acolhedoras usadas quando o catálogo de resgates ainda está vazio.
_FALLBACK_RESCUE = (
    {"id": None, "name": "Caldo morno coado", "texture_note": "Líquido e leve, em golinhos."},
    {"id": None, "name": "Fruta macia amassada ou purê simples", "texture_note": "Macio, em pequenas porções."},
)

# Plano suave das próximas 24h (hidratação, caldos, comida macia), sem metas.
_RECOVERY_24H = (
    {"when": "Agora", "text": "Pequenos goles de água, chá morno ou soro caseiro, no seu ritmo."},
    {"when": "Próximas horas", "text": "Caldo morno coado ou uma sopa batida, quando der vontade."},
    {"when": "Quando o apetite voltar", "text": "Comida macia e simples: arroz, purê, ovo mexido, fruta cozida."},
    {"when": "Até amanhã", "text": "Descansar também faz parte. Qualquer quantidade que você aceitar já ajuda."},
)

_WELCOME_MESSAGES = {
    "comi_algo_que_fez_mal": ("Que chato passar por isso. Seu corpo está reagindo e isso acontece; "
                              "vamos cuidar de você com calma."),
    "nao_consegui_comer": ("Tudo bem não ter conseguido comer. Hoje foi um dia mais difícil, e "
                           "recomeçar com algo leve já é cuidar de você."),
}


def build_difficult_meal_support(gut_state: str, situacao: str, rescue_options: list[dict] | None) -> dict:
    """Montar o apoio guiado do "Tá difícil comer agora".

    Args:
        gut_state: Fase do intestino (``estavel``/``sensivel``/``crise``); vazio vira ``estavel``.
        situacao: ``bloqueio``, ``comi_algo_que_fez_mal`` ou ``nao_consegui_comer``.
        rescue_options: Receitas de resgate já filtradas pela fase (pode vir vazia).

    Returns:
        ``breathing_steps``, ``three_bites_prompt`` e até 2 ``rescue_options`` (com opções
        acolhedoras de reserva se o catálogo está vazio). Nas situações ``comi_algo_que_fez_mal`` e
        ``nao_consegui_comer`` também vêm ``welcome_message`` e ``recovery_24h``.

    Raises:
        ValidationError: Se a fase ou a situação não existem.

    Example:
        >>> out = build_difficult_meal_support("crise", "bloqueio", [])
        >>> len(out["rescue_options"]), "recovery_24h" in out
        (2, False)
    """
    state = validate_gut_state(gut_state or "estavel")
    situation = _check_choice(situacao or "bloqueio", DIFFICULT_SITUATIONS, "Situação")
    options = [dict(r) for r in (rescue_options or [])][:2]
    # Completa com as opções de reserva até chegar a 2 (nunca deixa a pessoa sem caminho).
    for fallback in _FALLBACK_RESCUE:
        if len(options) >= 2:
            break
        options.append(dict(fallback))
    out: dict = {
        "gut_state": state,
        "situacao": situation,
        "breathing_steps": [dict(s) for s in BREATHING_STEPS],
        "breathing_total_seconds": 60,
        "three_bites_prompt": THREE_BITES_PROMPT,
        "rescue_options": options,
    }
    if situation in _WELCOME_MESSAGES:
        out["welcome_message"] = _WELCOME_MESSAGES[situation]
        out["recovery_24h"] = [dict(s) for s in _RECOVERY_24H]
    return out


def _local_dt(value: object) -> datetime | None:
    """Converter texto ISO/datetime em datetime no fuso de São Paulo (``None`` se não der)."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    # Sem fuso informado, assume que já é horário local.
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)


def compute_top_safe_foods(meals: list[dict], limit: int = 5) -> list[dict]:
    """Listar os pratos mais bem tolerados (nunca uma lista de "evitar").

    Refeições com retorno ``desconforto_leve`` ou ``dor`` não entram. ``confirmed_count`` conta os
    ``caiu_bem`` (tolerância confirmada); ``consumed_count`` conta o que foi comido sem avaliação,
    que NÃO é chamado de "caiu bem".

    Args:
        meals: Refeições do período (``title``, ``status``, ``portion_eaten``, ``digestive_feedback``).
        limit: Quantos pratos devolver.

    Returns:
        ``[{"title", "confirmed_count", "consumed_count", "times"}]``, confirmados primeiro.

    Example:
        >>> compute_top_safe_foods([{"title": "Arroz", "status": "consumido", "digestive_feedback": "caiu_bem"}])
        [{'title': 'Arroz', 'confirmed_count': 1, 'consumed_count': 0, 'times': 1}]
    """
    tally: dict[str, dict] = {}
    for meal in meals:
        title = " ".join(str(meal.get("title") or "").split())
        feedback = meal.get("digestive_feedback")
        if not title or feedback in ("desconforto_leve", "dor"):
            continue
        confirmed = feedback == "caiu_bem"
        eaten = is_nourished(meal.get("status", ""), meal.get("portion_eaten"))
        if not (confirmed or eaten):
            continue
        entry = tally.setdefault(title.lower(), {"title": title, "confirmed_count": 0, "consumed_count": 0, "times": 0})
        entry["confirmed_count" if confirmed else "consumed_count"] += 1
        entry["times"] += 1
    ranked = sorted(tally.values(), key=lambda e: (-e["confirmed_count"], -e["consumed_count"], e["title"].lower()))
    return ranked[: max(0, limit)]


def compute_gentle_thermometer(days_data: list[dict]) -> dict:
    """Resumir o período em dias com cuidado e blocos nutridos (sem % e sem sequência).

    Args:
        days_data: Um item por dia do período, com ``blocks_nourished`` (int).

    Returns:
        ``{"days_in_period", "days_with_care", "blocks_nourished", "message"}``.

    Example:
        >>> compute_gentle_thermometer([{"blocks_nourished": 2}, {"blocks_nourished": 0}])["days_with_care"]
        1
    """
    counts = [int(d.get("blocks_nourished") or 0) for d in days_data]
    with_care = sum(1 for c in counts if c > 0)
    total_blocks = sum(counts)
    if with_care:
        message = (f"Você se cuidou com alimento em {with_care} dos últimos {len(counts)} dias, "
                   f"somando {total_blocks} blocos nutridos. Qualquer porção conta.")
    else:
        message = "Ainda não há blocos registrados neste período. Quando quiser, é só começar por um pequeno."
    return {"days_in_period": len(counts), "days_with_care": with_care,
            "blocks_nourished": total_blocks, "message": message}


# Faixas do dia para a "janela de apetite", em horário local.
_APPETITE_WINDOWS = (("Manhã", 0, 11), ("Almoço", 11, 15), ("Tarde", 15, 18), ("Noite", 18, 24))
_BLOCK_HOUR = {"cafe_manha": 8, "almoco": 13, "cafe_tarde": 16, "janta": 20}


def compute_appetite_windows(meals: list[dict]) -> list[dict]:
    """Contar em que faixa do dia os blocos nutridos acontecem (Manhã, Almoço, Tarde, Noite).

    Usa a hora local de ``eaten_at``; sem ela, usa o bloco da refeição.

    Returns:
        Sempre as 4 faixas: ``[{"window", "count"}]``.
    """
    counts = {name: 0 for name, _, _ in _APPETITE_WINDOWS}
    for meal in meals:
        if not is_nourished(meal.get("status", ""), meal.get("portion_eaten")):
            continue
        dt = _local_dt(meal.get("eaten_at"))
        hour = dt.hour if dt else _BLOCK_HOUR.get(meal.get("block", ""))
        if hour is None:
            continue
        for name, low, high in _APPETITE_WINDOWS:
            if low <= hour < high:
                counts[name] += 1
                break
    return [{"window": name, "count": counts[name]} for name, _, _ in _APPETITE_WINDOWS]


def _day_key(value: object) -> str:
    """Padronizar uma data (date/texto) como ``AAAA-MM-DD``."""
    return value.isoformat() if isinstance(value, date) else str(value)[:10]


def build_multifactor_timeline(days: list, states_by_day: dict, meals_by_day: dict,
                               symptoms_by_day: dict, violet_by_day: dict) -> list[dict]:
    """Cruzar sintomas com fase, sono/estresse/cansaço, Violet e regularidade alimentar.

    Cada dia traz ``confounded`` (``is_confounded_day``): quando verdadeiro, há outros fatores que
    explicam o dia. A linha do tempo NUNCA liga sintomas a um alimento isolado.

    Args:
        days: Dias do período (``date`` ou ``AAAA-MM-DD``), em ordem.
        states_by_day: ``{dia: {gut_state, sleep_quality, stress_level, fatigue_level}}``.
        meals_by_day: ``{dia: [refeições]}``.
        symptoms_by_day: ``{dia: [sintomas]}``.
        violet_by_day: ``{dia: [{"name", "intensity"}]}`` (pode ser vazio).

    Returns:
        Um item por dia com fase, contexto, sintomas (máximos), blocos nutridos e ``note``.
    """
    timeline: list[dict] = []
    for raw in days:
        key = _day_key(raw)
        state = states_by_day.get(key) or {}
        # Dia sem registro fica "não registrado" (None): nunca presumimos "estável".
        gut = state.get("gut_state")
        meals = meals_by_day.get(key) or []
        symptoms = symptoms_by_day.get(key) or []
        emotions = violet_by_day.get(key) or []
        confounded = is_confounded_day(gut, state.get("sleep_quality"), state.get("stress_level"),
                                       state.get("fatigue_level"))
        peaks = {f: max([int(s.get(f) or 0) for s in symptoms], default=0) for f in ("gases", "distensao", "dor")}
        has_symptoms = bool(symptoms)
        freqs = [int(s["frequencia"]) for s in symptoms if s.get("frequencia") is not None]
        consistencies = sorted({s["consistencia"] for s in symptoms if s.get("consistencia")})
        if has_symptoms and confounded:
            note = "Dia com outros fatores (fase, sono, estresse ou cansaço): os sintomas não apontam para um alimento."
        elif has_symptoms:
            note = "Sintomas anotados de forma independente das refeições; não indicam uma causa única."
        else:
            note = ""
        timeline.append({
            "day": key,
            "gut_state": gut,
            "sleep_quality": state.get("sleep_quality"),
            "stress_level": state.get("stress_level"),
            "fatigue_level": state.get("fatigue_level"),
            "violet_emotions": [e.get("name") for e in emotions if e.get("name")],
            "violet": [{"name": e.get("name"), "intensity": e.get("intensity")} for e in emotions if e.get("name")],
            "symptoms_peak": peaks,
            "frequencia_max": max(freqs) if freqs else None,
            "consistencias": consistencies,
            "has_symptoms": has_symptoms,
            "blocks_nourished": count_nourished_blocks(meals),
            "confounded": confounded,
            "note": note,
        })
    return timeline


def format_supplement_summary(taken_days: int, total_days: int, active_count: int) -> str:
    """Descrever a suplementação do período em uma frase neutra (sem % e sem sequência).

    Args:
        taken_days: Dias com ao menos um suplemento registrado.
        total_days: Tamanho do período em dias.
        active_count: Quantos suplementos ativos existem.

    Example:
        >>> format_supplement_summary(12, 30, 2)
        'Suplementos registrados em 12 dos últimos 30 dias.'
    """
    if active_count <= 0 or total_days <= 0:
        return "Nenhum suplemento ativo no momento."
    taken = max(0, min(int(taken_days), int(total_days)))
    return f"Suplementos registrados em {taken} dos últimos {total_days} dias."


_PHASE_LABELS = {"estavel": "Estável", "sensivel": "Sensível", "crise": "Crise"}
_SLEEP_WORDS = ("", "ruim", "ok", "bom")
_LEVEL_WORDS = ("", "baixo", "médio", "alto")


def _fmt_day(iso: str) -> str:
    """``2026-12-18`` -> ``18/12``."""
    return f"{iso[8:10]}/{iso[5:7]}"


def render_consultation_report_markdown(report_data: dict) -> str:
    """Montar o relatório limpo (Markdown) de consulta com gastro ou nutricionista.

    Args:
        report_data: Dados do período: ``start``, ``end``, ``days``, ``gut_phases``,
            ``gentle_thermometer``, ``appetite_windows``, ``symptom_summary``,
            ``multifactor_timeline``, ``hydration_daily_ml``, ``weight_series``,
            ``top_safe_foods``, ``supplement_summary`` e ``experiments``.

    Returns:
        Texto Markdown em português, sem linguagem de culpa, cobrança ou sequência.
    """
    d = report_data
    lines = [f"# Relatório para consulta — últimos {d.get('days', 30)} dias",
             f"Período: {_fmt_day(str(d.get('start', '')))} a {_fmt_day(str(d.get('end', '')))}", ""]

    # 1. Fases do intestino
    phases = d.get("gut_phases") or {}
    lines += ["## Fases do intestino",
              "Dias por fase registrada: " + ", ".join(
                  f"{label} {phases.get(key, 0)}" for key, label in _PHASE_LABELS.items())
              + f"; sem registro {phases.get('sem_registro', 0)}.", ""]

    # 2. Regularidade
    thermo = d.get("gentle_thermometer") or {}
    lines += ["## Regularidade alimentar (Termômetro Gentil)", thermo.get("message", "Sem registros no período."), ""]
    windows = d.get("appetite_windows") or []
    if windows:
        lines.append("Janela de apetite (blocos nutridos por faixa do dia): "
                     + ", ".join(f"{w['window']} {w['count']}" for w in windows) + ".")
        lines.append("")

    # 3. Sintomas + contexto anti-fobia
    sym = d.get("symptom_summary") or {}
    lines.append("## Sintomas (registrados de forma independente das refeições)")
    if sym.get("records"):
        peaks = sym.get("peaks") or {}
        lines.append(f"Registros: {sym['records']} em {sym.get('days_with_symptoms', 0)} dias. "
                     f"Maior intensidade anotada (0 a 3): gases {peaks.get('gases', 0)}, "
                     f"distensão {peaks.get('distensao', 0)}, dor {peaks.get('dor', 0)}.")
        lines.append(f"Em {sym.get('confounded_days', 0)} desses dias havia outros fatores "
                     "(fase, sono, estresse ou cansaço).")
    else:
        lines.append("Nenhum sintoma registrado no período.")
    lines += ["Este relatório não atribui sintomas a alimentos isolados: o contexto de cada dia vem abaixo.", ""]
    context_days = [t for t in d.get("multifactor_timeline") or [] if t.get("has_symptoms")]
    if context_days:
        lines.append("Contexto dos dias com sintomas:")
        for t in context_days[-14:]:
            gut = _PHASE_LABELS.get(t.get("gut_state") or "", "não registrada")
            extras = [f"fase {gut.lower()}"]
            for key, label, words in (("sleep_quality", "sono", _SLEEP_WORDS), ("stress_level", "estresse", _LEVEL_WORDS),
                                      ("fatigue_level", "cansaço", _LEVEL_WORDS)):
                if t.get(key):
                    extras.append(f"{label} {words[t[key]]}")
            peaks = t.get("symptoms_peak") or {}
            extras.append(f"sintomas (0 a 3): gases {peaks.get('gases', 0)}, distensão {peaks.get('distensao', 0)}, dor {peaks.get('dor', 0)}")
            if t.get("frequencia_max") is not None:
                extras.append(f"{t['frequencia_max']}x ao banheiro")
            if t.get("consistencias"):
                extras.append("consistência " + "/".join(t["consistencias"]))
            if t.get("violet"):
                extras.append("emoções no diário: " + ", ".join(
                    f"{e['name']} ({e['intensity']})" if e.get("intensity") is not None else e["name"] for e in t["violet"][:3]))
            extras.append(f"{t.get('blocks_nourished', 0)} blocos nutridos")
            lines.append(f"- {_fmt_day(t['day'])}: " + "; ".join(extras))
        lines.append("")

    # 4. Hidratação (neutra)
    hydration = d.get("hydration_daily_ml") or []
    lines.append("## Hidratação")
    if hydration:
        avg = round(sum(h["total_ml"] for h in hydration) / len(hydration))
        lines.append(f"Registros em {len(hydration)} dias; média de {format_liters(avg)} nos dias com registro.")
    else:
        lines.append("Sem registros de hidratação no período.")
    lines.append("")

    # 5. Peso (só se houver)
    weights = d.get("weight_series") or []
    if weights:
        lines.append("## Peso")
        lines.append("Registros: " + "; ".join(
            f"{_fmt_day(w['day'])} {str(w['weight_kg']).replace('.', ',')} kg" for w in weights[-8:]) + ".")
        lines.append("")

    # 6. Top Safe Foods
    lines.append("## Top Safe Foods (pratos que caíram bem)")
    foods = d.get("top_safe_foods") or []
    if foods:
        lines += [f"- {f['title']} (caiu bem {f['confirmed_count']}x; comido sem avaliação {f['consumed_count']}x)" for f in foods]
    else:
        lines.append("Ainda sem dados suficientes.")
    lines.append("")

    # 7. Suplementação
    lines += ["## Suplementação", d.get("supplement_summary") or "Nenhum suplemento ativo no momento.", ""]

    # 8. Experimentos
    lines.append("## Experimentos semanais")
    experiments = d.get("experiments") or []
    if experiments:
        for e in experiments:
            verdict = {"persist": "manter", "pause": "pausar", "pivot": "adaptar"}.get(e.get("verdict") or "", "")
            status = "em andamento" if e.get("status") != "completed" else "concluído"
            tail = f" — decisão: {verdict}" if verdict else ""
            learned = f". Aprendizado: {e['review']}" if e.get("review") else ""
            lines.append(f"- {e.get('title', '')} ({status}{tail}){learned}")
    else:
        lines.append("Nenhum experimento no período.")
    return "\n".join(lines).strip() + "\n"
