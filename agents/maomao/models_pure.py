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
