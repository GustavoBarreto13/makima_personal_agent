"""Tools da Maomao — Fatia 1 (spec 084): dia, refeições, sintomas, suplementos, hidratação e peso.

Convenções (iguais às da Futaba):
- SQL sempre parametrizado (nunca junta texto do usuário dentro do SQL);
- datas "do dia" no fuso America/Sao_Paulo (``today_local``);
- toda função devolve ``{"status": "ok", ...}`` ou ``{"status": "error", "message": ...}``;
- mensagens em português acolhedor, sem culpa, sem formatação de canal;
- nenhuma função pública usa ``*args``/``**kwargs`` (regra do host MCP).

Usage:
    >>> from agents.maomao.tools import set_daily_state
    >>> set_daily_state("sensivel")  # doctest: +SKIP
    {'status': 'ok', 'daily_state': {...}}
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Iterator

import psycopg2.extras

from agents.db import get_conn
from agents.maomao import models_pure as M
from agents.maomao import bridges
from agents.maomao.bridges import get_violet_day_context
from agents.maomao.schema import ensure_schema

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS INTERNOS
# ─────────────────────────────────────────────────────────────────────────────


def _ok(**kwargs: Any) -> dict[str, Any]:
    """Montar a resposta de sucesso padrão."""
    return {"status": "ok", **kwargs}


def _err(message: str, hint: str | None = None) -> dict[str, Any]:
    """Montar a resposta de erro padrão (mensagem curta, sem stacktrace)."""
    res: dict[str, Any] = {"status": "error", "message": message}
    if hint:
        res["hint"] = hint
    return res


def _ser(value: Any) -> Any:
    """Converter tipos do banco (Decimal, datas, UUID, TIME) em valores simples para JSON."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, list):
        return [_ser(v) for v in value]
    return value


def _row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Serializar uma linha do banco (ou devolver ``None``)."""
    return None if row is None else {k: _ser(v) for k, v in row.items()}


@contextmanager
def _cursor() -> Iterator[Any]:
    """Abrir um cursor que devolve linhas como dicionário, com commit automático ao sair."""
    ensure_schema()
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur


def _fetch(sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
    """Rodar um SELECT e devolver todas as linhas serializadas."""
    with _cursor() as cur:
        cur.execute(sql, params)
        return [_row(dict(r)) for r in cur.fetchall()]


def _one(sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
    """Rodar um INSERT/UPDATE/SELECT com RETURNING e devolver a primeira linha."""
    with _cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return _row(dict(row)) if row else None


def _recipes_mod() -> Any:
    """Carregar ``tools_recipes`` só quando preciso (os dois módulos se usam; isso evita ciclo)."""
    from agents.maomao import tools_recipes  # noqa: PLC0415

    return tools_recipes


def _existing_recipe_ids(recipe_ids: list[int] | None) -> list[int]:
    """Manter só IDs de receitas que existem e estão ativas (preserva ordem e repetição)."""
    ids = M.clean_recipe_ids(recipe_ids)
    if not ids:
        return []
    valid = {r["id"] for r in _fetch("SELECT id FROM maomao_recipes WHERE id = ANY(%s) AND NOT deleted", (ids,))}
    return [i for i in ids if i in valid]


# ─────────────────────────────────────────────────────────────────────────────
# ESTADO DO DIA E VISÃO GERAL (US1, US3)
# ─────────────────────────────────────────────────────────────────────────────


def set_daily_state(
    gut_state: str,
    sleep_quality: int | None = None,
    stress_level: int | None = None,
    fatigue_level: int | None = None,
    notes: str = "",
    day: str = "",
) -> dict[str, Any]:
    """Definir como está o intestino hoje (estável, sensível ou crise).

    Args:
        gut_state: ``estavel``, ``sensivel`` ou ``crise``.
        sleep_quality: Opcional, 1=ruim, 2=ok, 3=bom (use só se a Violet não tem o dado).
        stress_level: Opcional, 1=baixo a 3=alto.
        fatigue_level: Opcional, 1=baixo a 3=alto.
        notes: Observação livre opcional.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).

    Returns:
        ``{"status": "ok", "daily_state": {...}, "suggestions": {...}}``.
    """
    try:
        d = M.parse_day(day)
        state = M.validate_gut_state(gut_state)
        sleep = M.validate_scale(sleep_quality, 1, 3, "Sono")
        stress = M.validate_scale(stress_level, 1, 3, "Estresse")
        fatigue = M.validate_scale(fatigue_level, 1, 3, "Cansaço")
    except M.ValidationError as exc:
        return _err(str(exc))

    # UPSERT: cria o dia ou atualiza; campos opcionais não informados mantêm o valor anterior.
    row = _one(
        """
        INSERT INTO maomao_daily_state (day, gut_state, sleep_quality, stress_level, fatigue_level, notes)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (day) DO UPDATE SET
            gut_state = EXCLUDED.gut_state,
            sleep_quality = COALESCE(EXCLUDED.sleep_quality, maomao_daily_state.sleep_quality),
            stress_level = COALESCE(EXCLUDED.stress_level, maomao_daily_state.stress_level),
            fatigue_level = COALESCE(EXCLUDED.fatigue_level, maomao_daily_state.fatigue_level),
            notes = CASE WHEN EXCLUDED.notes <> '' THEN EXCLUDED.notes ELSE maomao_daily_state.notes END,
            updated_at = NOW()
        RETURNING *
        """,
        (d, state, sleep, stress, fatigue, notes or ""),
    )
    return _ok(daily_state=row, suggestions=M.suggestion_filter(state))


def get_day_overview(day: str = "") -> dict[str, Any]:
    """Resumo do dia: estado, contexto da Violet, refeições, sintomas, suplementos e hidratação.

    Args:
        day: Data ``AAAA-MM-DD`` (vazio = hoje).

    Returns:
        Dicionário com tudo do dia. Sem registro, o estado vem como ``estavel`` (padrão leve).
    """
    try:
        d = M.parse_day(day)
    except M.ValidationError as exc:
        return _err(str(exc))

    state = _fetch("SELECT * FROM maomao_daily_state WHERE day = %s", (d,))
    daily_state = state[0] if state else {"day": d.isoformat(), "gut_state": "estavel"}
    meals = _fetch(
        "SELECT * FROM maomao_meals WHERE day = %s AND NOT deleted ORDER BY eaten_at NULLS LAST, id", (d,))
    symptoms = _fetch(
        "SELECT * FROM maomao_symptoms WHERE day = %s AND NOT deleted ORDER BY recorded_at", (d,))
    supplements = list_supplements(day=d.isoformat()).get("supplements", [])
    hydration = _hydration_summary(d)
    return _ok(
        day=d.isoformat(),
        daily_state=daily_state,
        violet_context=get_violet_day_context(d),
        suggestions=M.suggestion_filter(daily_state["gut_state"]),
        meals=meals,
        blocks_nourished=M.count_nourished_blocks(meals),
        symptoms=symptoms,
        supplements=supplements,
        hydration=hydration,
        hydration_total_ml=hydration["total_ml"],
    )


def get_today_summary(date_text: str = "") -> dict[str, Any]:
    """Resumo do dia para o Hermes (mesmo conteúdo de ``get_day_overview``).

    Args:
        date_text: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    return get_day_overview(day=date_text)


def get_week_plan(start: str = "", days: int = 7) -> dict[str, Any]:
    """Resumir ``days`` dias seguidos (padrão: 7, terminando hoje quando ``start`` é vazio)

    Args:
        start: Primeiro dia ``AAAA-MM-DD``. Vazio = os últimos ``days`` dias, terminando hoje.
        days: Quantidade de dias a devolver, de 1 a 30 (padrão 7, igual ao comportamento antigo).

    Returns:
        ``{"days": [{"day", "gut_state", "blocks_nourished", "meals": [...]}]}``.
    """
    # Faixa de 1 a 30 evita consultas enormes; bool é int em Python, então barramos explicitamente.
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 30:
        return _err("A quantidade de dias precisa estar entre 1 e 30.")
    try:
        if start:
            first = M.parse_day(start)
        else:
            first = date.fromordinal(M.today_local().toordinal() - (days - 1))
    except M.ValidationError as exc:
        return _err(str(exc))
    try:
        last = date.fromordinal(first.toordinal() + days - 1)
    except (ValueError, OverflowError):
        # start perto de 9999-12-31 estoura o calendário; vira erro amigável em vez de 500.
        return _err("Essa data está longe demais para montar a semana.")

    meals = _fetch(
        "SELECT * FROM maomao_meals WHERE day BETWEEN %s AND %s AND NOT deleted ORDER BY day, id", (first, last))
    states = {s["day"]: s["gut_state"] for s in
              _fetch("SELECT day, gut_state FROM maomao_daily_state WHERE day BETWEEN %s AND %s", (first, last))}
    result_days = []
    for offset in range(days):
        cur_day = date.fromordinal(first.toordinal() + offset).isoformat()
        day_meals = [m for m in meals if m["day"] == cur_day]
        result_days.append({"day": cur_day, "gut_state": states.get(cur_day, "estavel"),
                            "blocks_nourished": M.count_nourished_blocks(day_meals), "meals": day_meals})
    return _ok(days=result_days)


# ─────────────────────────────────────────────────────────────────────────────
# REFEIÇÕES (US1)
# ─────────────────────────────────────────────────────────────────────────────


def _json_seguro(valor: Any, _nivel: int = 0) -> bool:
    """Dizer se ``valor`` é um objeto JSON que o JSONB do Postgres aceita

    O JSONB recusa o caractere nulo (U+0000) e textos que não viram UTF-8 (substitutos isolados),
    e só entende tipos básicos.
    Esta checagem recursiva evita que isso vire erro 500 no banco.

    Args:
        valor: Objeto a verificar (a raiz precisa ser um dicionário).
        _nivel: Profundidade atual (uso interno; limita aninhamento absurdo).

    Returns:
        ``True`` quando pode ser gravado com segurança.
    """
    if _nivel == 0 and not isinstance(valor, dict):
        return False
    if _nivel > 20:
        return False
    if isinstance(valor, str):
        if "\x00" in valor:
            return False
        try:
            # Substituto isolado (U+D800..U+DFFF) não vira UTF-8; emojis válidos passam normalmente.
            valor.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
    if isinstance(valor, bool) or valor is None or isinstance(valor, int):
        return True
    if isinstance(valor, float):
        return valor == valor and valor not in (float("inf"), float("-inf"))  # NaN/Infinity não são JSON
    if isinstance(valor, dict):
        return all(isinstance(k, str) and _json_seguro(k, _nivel + 1) and _json_seguro(v, _nivel + 1)
                   for k, v in valor.items())
    if isinstance(valor, (list, tuple)):
        return all(_json_seguro(v, _nivel + 1) for v in valor)
    return False


def log_meal(
    block: str,
    title: str = "",
    portion_eaten: str = "tudo",
    status: str = "consumido",
    emotion_chips: list[str] | None = None,
    notes: str = "",
    day: str = "",
    source: str = "hermes",
    recipe_ids: list[int] | None = None,
    photo_id: str | None = None,
    vision_json: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Registrar um bloco do dia (qualquer porção conta como cuidado).

    Args:
        block: ``cafe_manha``, ``almoco``, ``cafe_tarde``, ``janta`` ou ``pequena_dose``.
        title: Nome curto do prato (opcional).
        portion_eaten: ``tudo``, ``metade``, ``poucas_garfadas`` ou ``nao_consegui``.
        status: ``planejado``, ``consumido``, ``resgate`` ou ``pulado``.
        emotion_chips: Chips opcionais de apetite/emoção.
        notes: Nota livre.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        source: ``webapp`` ou ``hermes``.
        recipe_ids: Receitas/porções do freezer usadas (opcional). Se o bloco já nasce como
            ``consumido`` ou ``resgate``, cada uma dá baixa de 1 porção no freezer.
        photo_id: UUID de uma foto já enviada (``maomao_photos``), para ligar à refeição (opcional).
        vision_json: Leitura da foto (objeto JSON) para guardar junto (opcional; padrão ``{}``).
        at: Instante em que a pessoa registrou (vazio = agora). O widget sem internet envia depois.

    Returns:
        ``{"status": "ok", "meal": {...}, "message": "...", "freezer_updates": [...]}``.
    """
    try:
        d = M.parse_day(day)
        blk = M.validate_block(block)
        st = M.validate_status(status)
        portion = M.validate_portion(portion_eaten) if st in ("consumido", "resgate") else None
        src = M._check_choice(source, M.SOURCES, "Origem")  # noqa: SLF001
    except M.ValidationError as exc:
        return _err(str(exc))

    # A foto precisa existir de verdade: um UUID solto não pode virar vínculo quebrado.
    photo_value: str | None = None
    # `is not None` (e não truthy): string vazia também é validada e não passa em silêncio.
    if photo_id is not None:
        try:
            photo_value = str(uuid.UUID(str(photo_id)))
        except ValueError:
            return _err("O identificador da foto não é válido.")
        if not _one("SELECT id FROM maomao_photos WHERE id = %s", (photo_value,)):
            return _err("Não encontrei essa foto.", hint="Envie a foto de novo pelo registro do prato.")
    if vision_json is not None and not _json_seguro(vision_json):
        return _err("A leitura da foto precisa ser um objeto JSON válido, sem caracteres nulos.")

    ids = _existing_recipe_ids(recipe_ids)
    # Registro e baixa do freezer na MESMA transação: ou os dois acontecem, ou nenhum.
    updates: list[dict[str, Any]] = []
    with _cursor() as cur:
        cur.execute(
            """
            INSERT INTO maomao_meals (day, block, status, title, portion_eaten, source, emotion_chips, notes, recipe_ids,
                                      photo_id, vision_json, eaten_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::int[], %s, %s, COALESCE(%s, NOW()))
            RETURNING *
            """,
            (d, blk, st, title or "", portion, src, M.clean_chips(emotion_chips), notes or "", ids,
             photo_value, psycopg2.extras.Json(vision_json or {}), at),
        )
        meal = dict(cur.fetchone())
        # Só conta como comida de verdade se alguma porção desceu (nao_consegui não dá baixa).
        if ids and M.is_nourished(st, portion):
            updates = _recipes_mod().decrement_freezer_for_recipes_on_cursor(cur, ids)
            cur.execute("UPDATE maomao_meals SET freezer_decremented = TRUE WHERE id = %s RETURNING *", (meal["id"],))
            meal = dict(cur.fetchone())
    meal = _row(meal)
    return _ok(meal=meal, message="Anotado. Cada pedacinho conta como cuidado.", freezer_updates=updates)


def analyze_meal_photo(data: bytes, day: str = "", block: str = "", save_meal: bool = False,
                       portion_eaten: str = "tudo", notes: str = "", source: str = "webapp") -> dict[str, Any]:
    """Guardar a foto do prato, ler com o Gemini Vision e (opcionalmente) registrar a refeição.

    Se a IA falhar, a foto continua guardada e a refeição ainda pode ser salva: a leitura
    vem vazia, sem bloquear nada.

    Args:
        data: Bytes da imagem.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        block: Bloco do dia; obrigatório só se ``save_meal`` for verdadeiro.
        save_meal: ``True`` já cria a refeição com a leitura.
        portion_eaten: Proporção consumida ao salvar.
        notes: Nota livre ao salvar.
        source: ``webapp`` ou ``hermes``.

    Returns:
        ``{"photo_id", "vision", "meal"?}`` ou erro em português.
    """
    from agents.maomao import attachments, vision  # noqa: PLC0415 — evita ciclo e custo de import

    try:
        d = M.parse_day(day)
        blk = M.validate_block(block) if save_meal else None
        portion = M.validate_portion(portion_eaten) if save_meal else None
        src = M._check_choice(source, M.SOURCES, "Origem")  # noqa: SLF001
    except M.ValidationError as exc:
        return _err(str(exc))

    stored = attachments.store(data)
    if stored.get("status") == "error":
        return stored
    photo = stored["photo"]

    # A leitura é "melhor esforço": sem ela, o usuário edita a mão e segue.
    try:
        reading = vision.analyze_photo(data, photo["mime_type"])
        reading_failed = False
    except vision.VisionError:
        reading = {"foods": [], "texture_prep": "", "nutrient_groups": [], "confidence": "baixa", "summary": ""}
        reading_failed = True

    result: dict[str, Any] = {"photo_id": photo["id"], "vision": reading, "vision_failed": reading_failed}
    if save_meal:
        title = ", ".join(reading["foods"][:4])
        meal = _one(
            """
            INSERT INTO maomao_meals (day, block, status, title, portion_eaten, source, photo_id, vision_json, notes, eaten_at)
            VALUES (%s, %s, 'consumido', %s, %s, %s, %s, %s, %s, NOW()) RETURNING *
            """,
            (d, blk, title, portion, src, photo["id"], psycopg2.extras.Json(reading), notes or ""),
        )
        result["meal"] = meal
        result["message"] = "Foto guardada. Obrigada por se cuidar."
    return _ok(**result)


def log_meal_from_photo(image_path_or_base64: str, block: str = "", portion_eaten: str = "tudo",
                        notes: str = "", day: str = "") -> dict[str, Any]:
    """Registrar refeição a partir de uma foto enviada ao Hermes (caminho de arquivo ou base64).

    Args:
        image_path_or_base64: Caminho local da imagem (``/caminho/foto.jpg``) ou conteúdo em base64.
        block: Bloco do dia (vazio = escolhido pelo horário).
        portion_eaten: ``tudo``, ``metade`` ou ``poucas_garfadas``.
        notes: Nota livre.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    import base64  # noqa: PLC0415
    import os  # noqa: PLC0415

    ref = (image_path_or_base64 or "").strip()
    try:
        if ref and os.path.isfile(ref):
            with open(ref, "rb") as fh:
                data = fh.read()
        else:
            # Aceita "data:image/jpeg;base64,...." e base64 puro.
            data = base64.b64decode(ref.split(",", 1)[-1], validate=False)
    except (OSError, ValueError):
        return _err("Não consegui abrir a foto. Mande de novo, por favor.")
    return analyze_meal_photo(data, day=day, block=block or M.block_for_hour(datetime.now(M.TZ).hour),
                              save_meal=True, portion_eaten=portion_eaten, notes=notes, source="hermes")


def update_meal(
    meal_id: int,
    status: str = "",
    portion_eaten: str = "",
    title: str | None = None,
    digestive_feedback: str = "",
    notes: str | None = None,
    emotion_chips: list[str] | None = None,
    recipe_ids: list[int] | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Atualizar uma refeição (status, proporção, título, retorno digestivo, notas, chips).

    Só os campos informados (não vazios) mudam. Retorno digestivo nunca rotula alimento
    como proibido; é só um registro para o relatório de consulta.

    Args:
        meal_id: ID da refeição.
        status: Novo status (opcional).
        portion_eaten: Nova proporção (opcional).
        title: Novo título (``None`` mantém; ``""`` limpa).
        digestive_feedback: ``caiu_bem``, ``desconforto_leve`` ou ``dor`` (opcional).
        notes: Nova nota (``None`` mantém; ``""`` limpa).
        emotion_chips: Novos chips (``None`` mantém os atuais).
        recipe_ids: Novas receitas usadas (``None`` mantém as atuais). Quando o bloco passa de
            ``planejado`` para ``consumido``/``resgate``, cada receita dá baixa de 1 porção no
            freezer — só nessa transição, então nunca baixa duas vezes.
        at: Instante em que a refeição aconteceu (``None`` mantém o que já está anotado).
    """
    try:
        sets: dict[str, Any] = {}
        if at is not None:
            sets["eaten_at"] = at
        if status:
            sets["status"] = M.validate_status(status)
        if portion_eaten:
            sets["portion_eaten"] = M.validate_portion(portion_eaten)
        if title is not None:
            sets["title"] = title
        if digestive_feedback:
            sets["digestive_feedback"] = M.validate_feedback(digestive_feedback)
        if notes is not None:
            sets["notes"] = notes
        if emotion_chips is not None:
            sets["emotion_chips"] = M.clean_chips(emotion_chips)
        if recipe_ids is not None:
            sets["recipe_ids"] = _existing_recipe_ids(recipe_ids)
    except M.ValidationError as exc:
        return _err(str(exc))
    if not sets:
        return _err("Nada para atualizar.")

    # Os nomes das colunas vêm de chaves fixas acima (nunca do usuário), então é seguro montar o SET.
    assignments = ", ".join(f"{col} = %s::int[]" if col == "recipe_ids" else f"{col} = %s" for col in sets)
    # O UPDATE trava a linha (FOR UPDATE); a baixa só roda se algo desceu (M.is_nourished)
    # e a coluna freezer_decremented ainda é falsa, então dois toques nunca baixam duas vezes.
    updates: list[dict[str, Any]] = []
    with _cursor() as cur:
        # A linha fica travada (FOR UPDATE) até o fim: dois toques seguidos não baixam duas vezes.
        cur.execute(
            f"""
            UPDATE maomao_meals m SET {assignments}, updated_at = NOW()
              FROM (SELECT id FROM maomao_meals WHERE id = %s AND NOT deleted FOR UPDATE) o
             WHERE m.id = o.id
            RETURNING m.*
            """,
            (*sets.values(), meal_id),
        )
        found = cur.fetchone()
        if not found:
            return _err("Não encontrei essa refeição.")
        row = dict(found)
        # Baixa uma única vez: só quando algo desceu (nao_consegui não conta) e ainda não houve baixa.
        if row["recipe_ids"] and not row["freezer_decremented"] and M.is_nourished(row["status"], row["portion_eaten"]):
            updates = _recipes_mod().decrement_freezer_for_recipes_on_cursor(cur, row["recipe_ids"])
            cur.execute("UPDATE maomao_meals SET freezer_decremented = TRUE WHERE id = %s RETURNING *", (meal_id,))
            row = dict(cur.fetchone())
    row = _row(row)
    return _ok(meal=row, freezer_updates=updates)


def set_meal_digestive_feedback(meal_id: int, feedback: str) -> dict[str, Any]:
    """Registrar, horas depois, como a refeição caiu (caiu_bem, desconforto_leve, dor).

    Args:
        meal_id: ID da refeição.
        feedback: ``caiu_bem``, ``desconforto_leve`` ou ``dor``.
    """
    return update_meal(meal_id=meal_id, digestive_feedback=feedback)


def delete_meal(meal_id: int) -> dict[str, Any]:
    """Apagar uma refeição (soft delete: dá para recuperar pelo banco).

    Args:
        meal_id: ID da refeição.
    """
    row = _one("UPDATE maomao_meals SET deleted = TRUE, updated_at = NOW() WHERE id = %s AND NOT deleted RETURNING id",
               (meal_id,))
    return _ok(deleted=True) if row else _err("Não encontrei essa refeição.")


# ─────────────────────────────────────────────────────────────────────────────
# SINTOMAS INDEPENDENTES (US3)
# ─────────────────────────────────────────────────────────────────────────────


def log_symptom(
    gases: int | None = None,
    distensao: int | None = None,
    dor: int | None = None,
    frequencia: int | None = None,
    consistencia: str | None = None,
    notes: str = "",
    day: str = "",
    source: str = "hermes",
) -> dict[str, Any]:
    """Registrar sintoma intestinal avulso (sem vínculo com refeição).

    Args:
        gases: 0=ausente a 3=intenso (opcional).
        distensao: 0 a 3 (opcional).
        dor: 0 a 3 (opcional).
        frequencia: Número de idas ao banheiro (opcional).
        consistencia: ``dura``, ``normal``, ``pastosa`` ou ``liquida`` (opcional).
        notes: Observação livre.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        source: ``webapp`` ou ``hermes``.
    """
    try:
        d = M.parse_day(day)
        g = M.validate_scale(gases, 0, 3, "Gases")
        di = M.validate_scale(distensao, 0, 3, "Distensão")
        do = M.validate_scale(dor, 0, 3, "Dor")
        fr = M.validate_scale(frequencia, 0, 50, "Frequência")
        co = M._check_choice(consistencia, M.CONSISTENCIAS, "Consistência") if consistencia else None  # noqa: SLF001
        src = M._check_choice(source, M.SOURCES, "Origem")  # noqa: SLF001
    except M.ValidationError as exc:
        return _err(str(exc))
    # Precisa ter pelo menos uma informação para valer como registro.
    if all(v is None for v in (g, di, do, fr, co)) and not notes:
        return _err("Marque pelo menos um sintoma ou escreva uma observação.")

    row = _one(
        """
        INSERT INTO maomao_symptoms (day, gases, distensao, dor, frequencia, consistencia, notes, source)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *
        """,
        (d, g, di, do, fr, co, notes or "", src),
    )
    return _ok(symptom=row, message="Anotado, obrigada por avisar. Isso entra no quadro do dia, sem culpar nenhuma comida.")


def list_symptoms(days: int = 7) -> dict[str, Any]:
    """Listar sintomas dos últimos ``days`` dias (padrão 7).

    Args:
        days: Quantos dias olhar para trás (1 a 90).
    """
    span = max(1, min(int(days), 90))
    since = date.fromordinal(M.today_local().toordinal() - (span - 1))
    return _ok(symptoms=_fetch(
        "SELECT * FROM maomao_symptoms WHERE day >= %s AND NOT deleted ORDER BY recorded_at DESC", (since,)))


def delete_symptom(symptom_id: int) -> dict[str, Any]:
    """Apagar um registro de sintoma (soft delete).

    Args:
        symptom_id: ID do sintoma.
    """
    row = _one("UPDATE maomao_symptoms SET deleted = TRUE WHERE id = %s AND NOT deleted RETURNING id", (symptom_id,))
    return _ok(deleted=True) if row else _err("Não encontrei esse registro.")


# ─────────────────────────────────────────────────────────────────────────────
# SUPLEMENTOS (US4)
# ─────────────────────────────────────────────────────────────────────────────


def list_supplements(day: str = "") -> dict[str, Any]:
    """Listar suplementos ativos e se já foram tomados no dia.

    Args:
        day: Data ``AAAA-MM-DD`` (vazio = hoje).

    Returns:
        ``{"supplements": [{..., "taken": bool}]}`` — sem contagem de dias, sem "esqueceu".
    """
    try:
        d = M.parse_day(day)
    except M.ValidationError as exc:
        return _err(str(exc))
    rows = _fetch(
        """
        SELECT s.*, (l.id IS NOT NULL) AS taken
          FROM maomao_supplements s
          LEFT JOIN maomao_supplement_logs l ON l.supplement_id = s.id AND l.day = %s
         WHERE s.active
         ORDER BY s.reminder_time NULLS LAST, s.id
        """,
        (d,),
    )
    return _ok(supplements=rows)


def create_supplement(
    name: str,
    dose_note: str = "",
    suggested_block: str = "qualquer",
    reminder_time: str = "",
) -> dict[str, Any]:
    """Cadastrar um suplemento.

    Args:
        name: Nome (ex.: "Vitamina D").
        dose_note: Dose ou observação (opcional).
        suggested_block: Bloco sugerido ou ``qualquer``.
        reminder_time: Horário do lembrete ``HH:MM`` (opcional).
    """
    if not (name or "").strip():
        return _err("Diga o nome do suplemento.")
    try:
        block = M._check_choice(suggested_block or "qualquer", M.SUPPLEMENT_BLOCKS, "Bloco")  # noqa: SLF001
        rtime = time.fromisoformat(reminder_time) if reminder_time else None
    except (M.ValidationError, ValueError) as exc:
        return _err(str(exc) if isinstance(exc, M.ValidationError) else "Horário inválido. Use HH:MM.")
    row = _one(
        "INSERT INTO maomao_supplements (name, dose_note, suggested_block, reminder_time) VALUES (%s, %s, %s, %s) RETURNING *",
        (name.strip(), dose_note or "", block, rtime),
    )
    return _ok(supplement=row)


def update_supplement(
    supplement_id: int,
    name: str = "",
    dose_note: str = "",
    suggested_block: str = "",
    reminder_time: str = "",
    active: bool | None = None,
) -> dict[str, Any]:
    """Editar ou arquivar um suplemento (só os campos informados mudam).

    Args:
        supplement_id: ID do suplemento.
        name: Novo nome (opcional).
        dose_note: Nova dose/observação (opcional).
        suggested_block: Novo bloco sugerido (opcional).
        reminder_time: Novo horário ``HH:MM`` (opcional; ``"-"`` remove o lembrete).
        active: ``False`` arquiva, ``True`` reativa (opcional).
    """
    sets: dict[str, Any] = {}
    try:
        if name:
            sets["name"] = name.strip()
        if dose_note:
            sets["dose_note"] = dose_note
        if suggested_block:
            sets["suggested_block"] = M._check_choice(suggested_block, M.SUPPLEMENT_BLOCKS, "Bloco")  # noqa: SLF001
        if reminder_time:
            sets["reminder_time"] = None if reminder_time == "-" else time.fromisoformat(reminder_time)
        if active is not None:
            sets["active"] = bool(active)
    except (M.ValidationError, ValueError) as exc:
        return _err(str(exc) if isinstance(exc, M.ValidationError) else "Horário inválido. Use HH:MM.")
    if not sets:
        return _err("Nada para atualizar.")
    assignments = ", ".join(f"{col} = %s" for col in sets)  # colunas fixas acima, nunca do usuário
    row = _one(f"UPDATE maomao_supplements SET {assignments} WHERE id = %s RETURNING *", (*sets.values(), supplement_id))
    return _ok(supplement=row) if row else _err("Não encontrei esse suplemento.")


def toggle_supplement(supplement_id: int, day: str = "") -> dict[str, Any]:
    """Alternar "tomei" do dia: marca se não estava, desmarca se estava (1 toque, idempotente).

    Args:
        supplement_id: ID do suplemento.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).

    Returns:
        ``{"taken": bool}``. Desmarcar não registra falha nenhuma.
    """
    try:
        d = M.parse_day(day)
    except M.ValidationError as exc:
        return _err(str(exc))
    if not _fetch("SELECT 1 AS x FROM maomao_supplements WHERE id = %s", (supplement_id,)):
        return _err("Não encontrei esse suplemento.")
    removed = _one(
        "DELETE FROM maomao_supplement_logs WHERE supplement_id = %s AND day = %s RETURNING id", (supplement_id, d))
    if removed:
        return _ok(taken=False)
    log = _one(
        "INSERT INTO maomao_supplement_logs (supplement_id, day) VALUES (%s, %s) RETURNING *", (supplement_id, d))
    return _ok(taken=True, log=log)


def _find_supplement_by_name(name: str) -> dict[str, Any] | None:
    """Achar suplemento ativo por nome, começo do nome ou abreviação ("vit d" acha "Vitamina D").

    Cada palavra digitada precisa ser o começo de alguma palavra do nome; em empate vence o
    nome mais curto (o mais específico).
    """
    tokens = (name or "").strip().lower().split()
    if not tokens:
        return None
    candidatos = []
    for sup in _fetch("SELECT * FROM maomao_supplements WHERE active ORDER BY id"):
        palavras = sup["name"].lower().split()
        # Todas as palavras digitadas precisam "casar" com o começo de uma palavra do nome.
        if all(any(p.startswith(t) for p in palavras) for t in tokens):
            candidatos.append(sup)
    return min(candidatos, key=lambda s: len(s["name"])) if candidatos else None


def log_supplement_by_name(name: str, day: str = "") -> dict[str, Any]:
    """Marcar suplemento como tomado pelo nome (ou começo do nome).

    Args:
        name: Nome ou prefixo (ex.: "vit d").
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    sup = _find_supplement_by_name(name)
    if not sup:
        return _err(f"Não achei um suplemento chamado '{name}'.", hint="Cadastre primeiro ou confira o nome.")
    try:
        d = M.parse_day(day)
    except M.ValidationError as exc:
        return _err(str(exc))
    # ON CONFLICT: marcar duas vezes não duplica nem dá erro.
    _one("INSERT INTO maomao_supplement_logs (supplement_id, day) VALUES (%s, %s) "
         "ON CONFLICT (supplement_id, day) DO NOTHING RETURNING id", (sup["id"], d))
    return _ok(supplement=sup["name"], taken=True, message=f"{sup['name']} marcado. Obrigada por se cuidar.")


def unlog_supplement_by_name(name: str, day: str = "") -> dict[str, Any]:
    """Desfazer o "tomei" de um suplemento (toque errado), sem registrar falha.

    Args:
        name: Nome ou prefixo.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    sup = _find_supplement_by_name(name)
    if not sup:
        return _err(f"Não achei um suplemento chamado '{name}'.")
    try:
        d = M.parse_day(day)
    except M.ValidationError as exc:
        return _err(str(exc))
    _one("DELETE FROM maomao_supplement_logs WHERE supplement_id = %s AND day = %s RETURNING id", (sup["id"], d))
    return _ok(supplement=sup["name"], taken=False)


# ─────────────────────────────────────────────────────────────────────────────
# HIDRATAÇÃO POR GARRAFA E PESO (US9) — sem meta, sem alerta
# ─────────────────────────────────────────────────────────────────────────────


def list_bottles() -> dict[str, Any]:
    """Listar as garrafas ativas cadastradas (nome opcional e tamanho em ml)."""
    return _ok(bottles=_fetch("SELECT * FROM maomao_bottles WHERE active ORDER BY volume_ml DESC, id"))


def create_bottle(volume_ml: int, name: str = "") -> dict[str, Any]:
    """Cadastrar uma garrafa.

    Args:
        volume_ml: Tamanho em ml (ex.: 1000, 600).
        name: Nome opcional (ex.: "Grande").
    """
    try:
        vol = M.validate_scale(volume_ml, 50, 5000, "Tamanho da garrafa")
    except M.ValidationError as exc:
        return _err(str(exc))
    return _ok(bottle=_one("INSERT INTO maomao_bottles (name, volume_ml) VALUES (%s, %s) RETURNING *",
                           ((name or "").strip(), vol)))


def update_bottle(bottle_id: int, volume_ml: int | None = None, name: str = "", active: bool | None = None) -> dict[str, Any]:
    """Editar ou arquivar uma garrafa (registros antigos mantêm o volume gravado na hora).

    Args:
        bottle_id: ID da garrafa.
        volume_ml: Novo tamanho (opcional).
        name: Novo nome (opcional).
        active: ``False`` arquiva (opcional).
    """
    sets: dict[str, Any] = {}
    try:
        if volume_ml is not None:
            sets["volume_ml"] = M.validate_scale(volume_ml, 50, 5000, "Tamanho da garrafa")
    except M.ValidationError as exc:
        return _err(str(exc))
    if name:
        sets["name"] = name.strip()
    if active is not None:
        sets["active"] = bool(active)
    if not sets:
        return _err("Nada para atualizar.")
    assignments = ", ".join(f"{col} = %s" for col in sets)  # colunas fixas, nunca do usuário
    row = _one(f"UPDATE maomao_bottles SET {assignments} WHERE id = %s RETURNING *", (*sets.values(), bottle_id))
    return _ok(bottle=row) if row else _err("Não encontrei essa garrafa.")


def _hydration_summary(d: date) -> dict[str, Any]:
    """Somar o dia de hidratação: total em ml, nº de garrafas, texto neutro (sem meta) e os registros."""
    # Mais recentes primeiro: a tela usa a lista para desfazer um toque errado (DELETE por id).
    rows = _fetch(
        "SELECT id, bottle_id, quantity, volume_ml, kind, recorded_at FROM maomao_hydration_logs "
        "WHERE day = %s AND NOT deleted ORDER BY recorded_at DESC, id DESC", (d,))
    total = sum(int(r["volume_ml"]) for r in rows)
    bottles = round(sum(float(r["quantity"]) for r in rows if r["bottle_id"]), 2)
    label = M.format_liters(total) if total else "nada registrado"
    return {"total_ml": total, "bottles": bottles, "label": label, "logs": rows}


def log_hydration(
    bottle: str = "",
    quantity: float = 1,
    volume_ml: int | None = None,
    kind: str = "agua",
    day: str = "",
    source: str = "hermes",
    bottle_id: int | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Somar líquido ao dia, por garrafa (inteira ou fração) ou volume livre. Sem meta.

    Args:
        bottle: Nome ou tamanho da garrafa (ex.: "grande", "1L", "600"). Vazio usa ``bottle_id``/volume livre.
        quantity: Quantas garrafas (1, 0.5, 2...).
        volume_ml: Volume livre em ml, quando não há garrafa.
        kind: ``agua``, ``caldo``, ``shake``, ``cha`` ou ``outro``.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        source: ``webapp`` ou ``hermes``.
        bottle_id: ID da garrafa (usado pela interface web).
        at: Instante em que a pessoa registrou (vazio = agora).
    """
    try:
        d = M.parse_day(day)
        k = M._check_choice(kind or "agua", M.HYDRATION_KINDS, "Tipo")  # noqa: SLF001
        src = M._check_choice(source, M.SOURCES, "Origem")  # noqa: SLF001
    except M.ValidationError as exc:
        return _err(str(exc))

    chosen = None
    if bottle_id:
        found = _fetch("SELECT * FROM maomao_bottles WHERE id = %s AND active", (bottle_id,))
        chosen = found[0] if found else None
    elif bottle:
        chosen = _match_bottle(bottle)
    if (bottle or bottle_id) and not chosen:
        return _err("Não achei essa garrafa.", hint="Cadastre a garrafa (ex.: 'minha garrafa tem 600ml') ou informe o volume em ml.")

    try:
        volume = M.bottle_volume(chosen["volume_ml"] if chosen else None, quantity, volume_ml)
    except M.ValidationError as exc:
        return _err(str(exc))
    qty = float(quantity or 1) if chosen else 1
    row = _one(
        """
        INSERT INTO maomao_hydration_logs (day, bottle_id, quantity, volume_ml, kind, source, recorded_at)
        VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s, NOW())) RETURNING *
        """,
        (d, chosen["id"] if chosen else None, qty, volume, k, src, at),
    )
    summary = _hydration_summary(d)
    return _ok(log=row, day_total_ml=summary["total_ml"], day_bottles=summary["bottles"], day_label=summary["label"])


def _match_bottle(text: str) -> dict[str, Any] | None:
    """Achar garrafa por nome ou por tamanho ("1L", "600", "600ml")."""
    bottles = _fetch("SELECT * FROM maomao_bottles WHERE active")
    norm = text.strip().lower().replace(" ", "")
    # Primeiro tenta o tamanho: aceita "1l", "600", "600ml".
    digits = norm.replace("ml", "").replace("l", "")
    if digits.replace(",", ".").replace(".", "", 1).isdigit():
        number = float(digits.replace(",", "."))
        target = round(number * 1000) if norm.endswith("l") and not norm.endswith("ml") else round(number)
        for b in bottles:
            if int(b["volume_ml"]) == target:
                return b
    # Depois tenta o nome (contém o texto).
    for b in bottles:
        if norm and norm in (b["name"] or "").lower().replace(" ", ""):
            return b
    # Só uma garrafa cadastrada e o texto é genérico ("garrafa"): usa ela.
    if len(bottles) == 1 and norm in ("garrafa", "minhagarrafa"):
        return bottles[0]
    return None


def delete_hydration(log_id: int) -> dict[str, Any]:
    """Desfazer um registro de hidratação (toque errado).

    Args:
        log_id: ID do registro.
    """
    row = _one("UPDATE maomao_hydration_logs SET deleted = TRUE WHERE id = %s AND NOT deleted RETURNING day", (log_id,))
    if not row:
        return _err("Não encontrei esse registro.")
    summary = _hydration_summary(date.fromisoformat(row["day"]))
    return _ok(deleted=True, day_total_ml=summary["total_ml"], day_bottles=summary["bottles"])


def log_weight(weight_kg: float, notes: str = "", day: str = "", source: str = "hermes") -> dict[str, Any]:
    """Registrar peso avulso (opcional, sem meta nem lembrete).

    Args:
        weight_kg: Peso em kg (ex.: 52.3).
        notes: Observação livre.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        source: ``webapp`` ou ``hermes``.
    """
    try:
        d = M.parse_day(day)
        kg = float(weight_kg)
        src = M._check_choice(source, M.SOURCES, "Origem")  # noqa: SLF001
    except (M.ValidationError, TypeError, ValueError) as exc:
        return _err(str(exc) if isinstance(exc, M.ValidationError) else "Peso inválido.")
    if not 20 <= kg <= 400:
        return _err("O peso deve ficar entre 20 e 400 kg.")
    row = _one("INSERT INTO maomao_weight_logs (day, weight_kg, notes, source) VALUES (%s, %s, %s, %s) RETURNING *",
               (d, round(kg, 2), notes or "", src))
    # Sem comentário sobre subir ou descer: só confirma que anotou.
    return _ok(weight=row, message="Peso anotado para levar à consulta.")


def delete_weight(weight_id: int) -> dict[str, Any]:
    """Apagar um registro de peso (soft delete).

    Args:
        weight_id: ID do registro.
    """
    row = _one("UPDATE maomao_weight_logs SET deleted = TRUE WHERE id = %s AND NOT deleted RETURNING id", (weight_id,))
    return _ok(deleted=True) if row else _err("Não encontrei esse registro.")


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 2: re-exporta tools_recipes, mantendo ``T.*`` como fachada única
# ─────────────────────────────────────────────────────────────────────────────

_RECIPES_EXPORTS = (
    "list_recipes", "get_recipe", "create_recipe", "update_recipe", "delete_recipe", "import_recipe",
    "seed_nutritionist_recipes", "list_freezer", "add_freezer_stock", "update_freezer_stock_by_id",
    "update_freezer_stock", "decrement_freezer_for_recipes", "suggest_safe_meal", "preview_shopping_list",
    "send_shopping_to_nami",
)


# ─────────────────────────────────────────────────────────────────────────────
# APOIO PSICOGASTRO — "Tá difícil comer agora" (US8)
# ─────────────────────────────────────────────────────────────────────────────


def difficult_meal_support(gut_state: str = "", situacao: str = "bloqueio") -> dict[str, Any]:
    """Oferecer apoio guiado quando está difícil comer: respiração, 3 colheradas e 2 resgates.

    Nas situações ``comi_algo_que_fez_mal`` e ``nao_consegui_comer`` também devolve uma mensagem
    acolhedora e um plano suave de 24h (hidratação, caldos e comida macia). Nada é gravado.

    Args:
        gut_state: ``estavel``, ``sensivel`` ou ``crise`` (vazio = a fase de hoje, ou estável).
        situacao: ``bloqueio``, ``comi_algo_que_fez_mal`` ou ``nao_consegui_comer``.

    Returns:
        ``{"status": "ok", "breathing_steps", "three_bites_prompt", "rescue_options", ...}``.
    """
    try:
        state = M.validate_gut_state(gut_state) if gut_state else ""
        if not state:
            today = _fetch("SELECT gut_state FROM maomao_daily_state WHERE day = %s", (M.today_local(),))
            state = today[0]["gut_state"] if today else "estavel"
        # Resgates já filtrados pela fase; se o catálogo falhar, o apoio ainda funciona com reservas.
        try:
            rescue = [r for r in _recipes_mod().suggest_safe_meal(gut_state=state).get("rescue", [])]
        except Exception:  # noqa: BLE001
            logger.info("Maomao: sem catálogo de resgates no apoio.", exc_info=True)
            rescue = []
        return _ok(**M.build_difficult_meal_support(state, situacao, rescue))
    except M.ValidationError as exc:
        return _err(str(exc))


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 3 SOB DEMANDA (estatísticas e experimentos), sem ciclo de import
# ─────────────────────────────────────────────────────────────────────────────

_STATS_EXPORTS = ("get_stats", "get_consultation_report")
_BRIDGE_EXPORTS = ("list_nutrition_experiments", "create_nutrition_experiment",
                   "log_nutrition_experiment", "review_nutrition_experiment")


def __getattr__(name: str) -> Any:
    """Entregar as funções da Fatia 2 sob demanda (``T.list_recipes`` etc.), sem import circular."""
    if name in _RECIPES_EXPORTS:
        return getattr(_recipes_mod(), name)
    if name in _STATS_EXPORTS:
        from agents.maomao import tools_stats  # noqa: PLC0415

        return getattr(tools_stats, name)
    if name in _BRIDGE_EXPORTS:
        return getattr(bridges, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
