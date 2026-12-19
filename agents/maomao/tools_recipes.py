"""Tools da Maomao — Fatia 2 (spec 084): receitas, freezer, sugestões e lista de compras.

Reaproveita os helpers de ``agents.maomao.tools`` (``_ok``, ``_err``, ``_fetch``, ``_one``,
``_cursor``) e é re-exportado por ele, então quem já usa ``T.*`` enxerga estas funções também.

Convenções: SQL sempre parametrizado (só fragmentos fixos são concatenados), datas no fuso
America/Sao_Paulo, mensagens acolhedoras, nenhuma função pública com ``*args``/``**kwargs``.

Usage:
    >>> from agents.maomao.tools_recipes import suggest_safe_meal
    >>> suggest_safe_meal("sensivel")  # doctest: +SKIP
    {'status': 'ok', 'gut_state': 'sensivel', ...}
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta
from typing import Any

import psycopg2.extras

from agents.maomao import bridges
from agents.maomao import models_pure as M
from agents.maomao import tools as T  # import circular seguro: só usado em tempo de chamada
from agents.maomao.seed_data import NUTRITIONIST_BASE_RECIPES

logger = logging.getLogger(__name__)

# Limites simples contra payloads absurdos (a regra de negócio, não segurança de SQL).
_MAX_INGREDIENTS = 60
_MAX_STEPS = 40
_MAX_NAME = 120


# ─────────────────────────────────────────────────────────────────────────────
# RECEITAS (US6)
# ─────────────────────────────────────────────────────────────────────────────

def _clean_steps(steps: list[str] | None) -> list[str]:
    """Limpar os passos do Modo Cozinha (sem vazios, com limite de tamanho e quantidade)."""
    return [str(s).strip()[:500] for s in (steps or []) if str(s).strip()][:_MAX_STEPS]


def _validate_servings(value: float | None) -> float:
    """Validar o número de porções base (de 0,5 a 100)."""
    try:
        servings = 1.0 if value is None else float(value)
    except (TypeError, ValueError) as exc:
        raise M.ValidationError("Porções deve ser um número.") from exc
    if not 0.5 <= servings <= 100:
        raise M.ValidationError("Porções deve estar entre 0,5 e 100.")
    return servings


def _recipe_columns(
    name: str | None, category: str | None, digestibility_tags: list[str] | None, prep_energy: str | None,
    flavor_pref: str | None, texture_note: str | None, thaw_acceptance: str | None,
    sensitive_adaptation: str | None, is_safe_food: bool | None, is_lifesaver_kit: bool | None,
    ingredients: list[dict] | None, steps: list[str] | None, servings_base: float | None,
) -> dict[str, Any]:
    """Validar só os campos informados (``None`` = não mexer) e devolver ``coluna -> valor``.

    As chaves do dicionário são fixas (nunca vêm do usuário), então podem virar nomes de
    coluna no UPDATE com segurança.
    """
    cols: dict[str, Any] = {}
    if name is not None:
        clean = " ".join(name.split())
        if not clean:
            raise M.ValidationError("Dê um nome para a receita.")
        cols["name"] = clean[:_MAX_NAME]
    if category is not None:
        cols["category"] = M.validate_recipe_category(category)
    if digestibility_tags is not None:
        cols["digestibility_tags"] = M.clean_tags(digestibility_tags)
    if prep_energy is not None:
        cols["prep_energy"] = M.validate_prep_energy(prep_energy)
    if flavor_pref is not None:
        cols["flavor_pref"] = flavor_pref.strip()[:300]
    if texture_note is not None:
        cols["texture_note"] = texture_note.strip()[:300]
    if thaw_acceptance is not None:
        cols["thaw_acceptance"] = M.validate_thaw(thaw_acceptance)
    if sensitive_adaptation is not None:
        cols["sensitive_adaptation"] = sensitive_adaptation.strip()[:500]
    if is_safe_food is not None:
        cols["is_safe_food"] = bool(is_safe_food)
    if is_lifesaver_kit is not None:
        cols["is_lifesaver_kit"] = bool(is_lifesaver_kit)
    if ingredients is not None:
        cols["ingredients"] = psycopg2.extras.Json(M.clean_ingredients(ingredients)[:_MAX_INGREDIENTS])
    if steps is not None:
        cols["steps"] = _clean_steps(steps)
    if servings_base is not None:
        cols["servings_base"] = _validate_servings(servings_base)
    return cols


def list_recipes(category: str = "", digestibility: str = "", safe_only: bool = False,
                 gut_state: str = "") -> dict[str, Any]:
    """Listar receitas ativas com quantas porções há no freezer.

    Args:
        category: Filtra por categoria (vazio = todas).
        digestibility: Filtra por uma tag de digestibilidade (vazio = todas).
        safe_only: ``True`` mostra só Comidas Seguras.
        gut_state: ``estavel``/``sensivel``/``crise`` filtra o que combina com a fase (vazio = tudo).

    Returns:
        ``{"status": "ok", "recipes": [...]}`` com ``freezer_portions`` em cada receita.
    """
    try:
        cat = M.validate_recipe_category(category) if category else ""
        tag = digestibility if digestibility in M.DIGESTIBILITY_TAGS else ""
        if digestibility and not tag:
            raise M.ValidationError("Tag de digestibilidade desconhecida.")
        state = M.validate_gut_state(gut_state) if gut_state else ""
    except M.ValidationError as exc:
        return T._err(str(exc))

    # Só fragmentos fixos entram no SQL; os valores vão sempre como parâmetros.
    where = ["NOT r.deleted"]
    params: list[Any] = []
    if cat:
        where.append("r.category = %s")
        params.append(cat)
    if tag:
        where.append("%s = ANY(r.digestibility_tags)")
        params.append(tag)
    if safe_only:
        where.append("r.is_safe_food")
    rows = T._fetch(
        f"""
        SELECT r.*, COALESCE(SUM(f.portions_available), 0)::int AS freezer_portions
          FROM maomao_recipes r
          LEFT JOIN maomao_freezer_stock f ON f.recipe_id = r.id
         WHERE {' AND '.join(where)}
         GROUP BY r.id
         ORDER BY r.category, r.name
        """,
        tuple(params),
    )
    if state:
        rows = [r for r in rows if M.recipe_matches_gut_state(r, state)]
    return T._ok(recipes=rows)


def get_recipe(recipe_id: int) -> dict[str, Any]:
    """Buscar uma receita ativa pelo ID.

    Args:
        recipe_id: ID da receita.
    """
    row = T._one("SELECT * FROM maomao_recipes WHERE id = %s AND NOT deleted", (recipe_id,))
    return T._ok(recipe=row) if row else T._err("Não encontrei essa receita.")


def create_recipe(
    name: str, category: str, digestibility_tags: list[str] | None = None, prep_energy: str = "rapida",
    flavor_pref: str = "", texture_note: str = "", thaw_acceptance: str = "nao_testado",
    sensitive_adaptation: str = "", is_safe_food: bool = False, is_lifesaver_kit: bool = False,
    ingredients: list[dict] | None = None, steps: list[str] | None = None, servings_base: float = 1.0,
) -> dict[str, Any]:
    """Cadastrar uma receita ou preparo modular.

    Args:
        name: Nome (ex.: "Carne de panela com cenoura").
        category: ``carboidrato``, ``proteina``, ``legume_complemento``, ``prato_completo`` ou ``resgate``.
        digestibility_tags: Entre ``segura_crise``, ``macia``, ``alta_densidade``, ``dias_estaveis``.
        prep_energy: ``zero_esforco``, ``rapida`` ou ``fim_de_semana``.
        flavor_pref: Preferência de sabor (retorno da nutricionista).
        texture_note: Textura percebida.
        thaw_acceptance: ``otima``, ``boa``, ``melhor_fresco`` ou ``nao_testado``.
        sensitive_adaptation: Nota do Modo Sensível.
        is_safe_food: Entra na prateleira de Comida Segura.
        is_lifesaver_kit: Entra no Kit Salva-Vidas.
        ingredients: Lista ``[{"name", "qty", "unit"}]``.
        steps: Passos para o Modo Cozinha.
        servings_base: Porções que a receita rende.

    Returns:
        ``{"status": "ok", "recipe": {...}}``.
    """
    try:
        cols = _recipe_columns(name, category, digestibility_tags, prep_energy, flavor_pref, texture_note,
                               thaw_acceptance, sensitive_adaptation, is_safe_food, is_lifesaver_kit,
                               ingredients, steps, servings_base)
    except M.ValidationError as exc:
        return T._err(str(exc))
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    row = T._one(f"INSERT INTO maomao_recipes ({names}) VALUES ({marks}) RETURNING *", tuple(cols.values()))
    return T._ok(recipe=row, message="Receita guardada.")


def update_recipe(
    recipe_id: int, name: str | None = None, category: str | None = None,
    digestibility_tags: list[str] | None = None, prep_energy: str | None = None,
    flavor_pref: str | None = None, texture_note: str | None = None, thaw_acceptance: str | None = None,
    sensitive_adaptation: str | None = None, is_safe_food: bool | None = None,
    is_lifesaver_kit: bool | None = None, ingredients: list[dict] | None = None,
    steps: list[str] | None = None, servings_base: float | None = None,
) -> dict[str, Any]:
    """Editar uma receita (só os campos informados mudam; texto vazio limpa o campo).

    Args:
        recipe_id: ID da receita.
        name: Novo nome (opcional).
        category: Nova categoria (opcional).
        digestibility_tags: Novas tags (opcional).
        prep_energy: Novo esforço (opcional).
        flavor_pref: Novo sabor (opcional).
        texture_note: Nova textura (opcional).
        thaw_acceptance: Nova aceitação pós-descongelamento (opcional).
        sensitive_adaptation: Nova nota do Modo Sensível (opcional).
        is_safe_food: Comida Segura (opcional).
        is_lifesaver_kit: Kit Salva-Vidas (opcional).
        ingredients: Novos ingredientes (opcional).
        steps: Novos passos (opcional).
        servings_base: Novas porções base (opcional).
    """
    try:
        cols = _recipe_columns(name, category, digestibility_tags, prep_energy, flavor_pref, texture_note,
                               thaw_acceptance, sensitive_adaptation, is_safe_food, is_lifesaver_kit,
                               ingredients, steps, servings_base)
    except M.ValidationError as exc:
        return T._err(str(exc))
    if not cols:
        return T._err("Nada para atualizar.")
    # Nomes de coluna vêm do dicionário fixo acima; valores seguem como parâmetros.
    assignments = ", ".join(f"{col} = %s" for col in cols)
    row = T._one(f"UPDATE maomao_recipes SET {assignments} WHERE id = %s AND NOT deleted RETURNING *",
                 (*cols.values(), recipe_id))
    return T._ok(recipe=row) if row else T._err("Não encontrei essa receita.")


def delete_recipe(recipe_id: int) -> dict[str, Any]:
    """Arquivar uma receita (soft delete; o histórico das refeições continua intacto).

    Args:
        recipe_id: ID da receita.
    """
    row = T._one("UPDATE maomao_recipes SET deleted = TRUE WHERE id = %s AND NOT deleted RETURNING id", (recipe_id,))
    return T._ok(deleted=True) if row else T._err("Não encontrei essa receita.")


def import_recipe(text_or_url: str) -> dict[str, Any]:
    """Transformar o texto de uma receita colada em um rascunho para revisão (nada é salvo).

    Links não são abertos (evita que o servidor busque páginas arbitrárias): cole o texto.

    Args:
        text_or_url: Texto da receita.

    Returns:
        ``{"status": "ok", "draft_recipe": {...}}`` ou erro em português.
    """
    from agents.maomao import recipe_import  # noqa: PLC0415 — evita carregar a IA sem necessidade

    try:
        return T._ok(draft_recipe=recipe_import.import_recipe_text(text_or_url))
    except recipe_import.RecipeImportError as exc:
        return T._err(str(exc))


def seed_nutritionist_recipes() -> dict[str, Any]:
    """Carregar a base modular da nutricionista (idempotente: só insere o que ainda não existe).

    Returns:
        ``{"status": "ok", "inserted": n, "skipped": m, "total": t}``.
    """
    with T._cursor() as cur:
        # Trava da transação: duas chamadas ao mesmo tempo esperam uma pela outra (sem receita duplicada).
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('maomao_seed_recipes'))")
        cur.execute("SELECT LOWER(name) AS name FROM maomao_recipes WHERE NOT deleted")
        existing = {r["name"] for r in cur.fetchall()}
        inserted = 0
        for rec in NUTRITIONIST_BASE_RECIPES:
            if rec["name"].lower() in existing:
                continue
            cols = _recipe_columns(**{k: rec[k] for k in (
                "name", "category", "digestibility_tags", "prep_energy", "thaw_acceptance", "sensitive_adaptation",
                "is_safe_food", "is_lifesaver_kit", "ingredients", "steps", "servings_base")},
                flavor_pref="", texture_note="")
            cur.execute(f"INSERT INTO maomao_recipes ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                        tuple(cols.values()))
            existing.add(rec["name"].lower())
            inserted += 1
    total = len(NUTRITIONIST_BASE_RECIPES)
    return T._ok(inserted=inserted, skipped=total - inserted, total=total,
                 message="Base carregada." if inserted else "A base já estava carregada.")


def _find_recipe_by_name(name: str) -> dict[str, Any] | None:
    """Achar receita ativa por nome, começo do nome ou abreviação (mesma lógica dos suplementos).

    Cada palavra digitada precisa ser o começo de alguma palavra do nome; em empate vence o
    nome mais curto (o mais específico).
    """
    tokens = (name or "").strip().lower().split()
    if not tokens:
        return None
    best: list[dict[str, Any]] = []
    for rec in T._fetch("SELECT * FROM maomao_recipes WHERE NOT deleted ORDER BY id"):
        words = rec["name"].lower().split()
        if all(any(w.startswith(t) for w in words) for t in tokens):
            best.append(rec)
    return min(best, key=lambda r: len(r["name"])) if best else None


# ─────────────────────────────────────────────────────────────────────────────
# FREEZER (US5)
# ─────────────────────────────────────────────────────────────────────────────

_FREEZER_SELECT = """
    SELECT f.*, r.name, r.category, r.is_safe_food, r.thaw_acceptance, r.prep_energy
      FROM maomao_freezer_stock f
      JOIN maomao_recipes r ON r.id = f.recipe_id
     WHERE NOT r.deleted
"""


def list_freezer() -> dict[str, Any]:
    """Listar os lotes do freezer e os avisos suaves de Comida Segura acabando.

    Returns:
        ``{"status": "ok", "items": [...], "low_safe_alerts": [...]}``.
    """
    items = T._fetch(_FREEZER_SELECT + " ORDER BY r.category, r.name, f.prepared_at, f.id")
    return T._ok(items=items, low_safe_alerts=M.low_safe_alerts(items))


def _freezer_item(stock_id: int) -> dict[str, Any] | None:
    """Ler um lote já com os dados da receita."""
    return T._one(_FREEZER_SELECT + " AND f.id = %s", (stock_id,))


def _validate_portions(value: int, label: str, high: int) -> int:
    """Validar um número inteiro de porções entre 0 e ``high``."""
    number = M.validate_scale(value, 0, high, label)
    if number is None:
        raise M.ValidationError(f"{label} é obrigatório.")
    return number


def add_freezer_stock(recipe_id: int, portions_available: int, low_threshold: int = 2,
                      prepared_at: str = "") -> dict[str, Any]:
    """Guardar um lote novo no freezer.

    Args:
        recipe_id: Receita congelada.
        portions_available: Quantas porções/cubos foram congelados.
        low_threshold: A partir de quantas porções avisar com suavidade (só Comida Segura).
        prepared_at: Data do preparo ``AAAA-MM-DD`` (vazio = hoje).
    """
    try:
        portions = _validate_portions(portions_available, "Porções", 500)
        threshold = _validate_portions(low_threshold, "Aviso", 50)
        day = M.parse_day(prepared_at)
    except M.ValidationError as exc:
        return T._err(str(exc))
    if not T._one("SELECT id FROM maomao_recipes WHERE id = %s AND NOT deleted", (recipe_id,)):
        return T._err("Não encontrei essa receita.")
    row = T._one(
        "INSERT INTO maomao_freezer_stock (recipe_id, portions_available, low_threshold, prepared_at) "
        "VALUES (%s, %s, %s, %s) RETURNING id", (recipe_id, portions, threshold, day))
    return T._ok(item=_freezer_item(row["id"]), message="Freezer atualizado.")


def update_freezer_stock_by_id(stock_id: int, delta: int | None = None, portions_available: int | None = None,
                               low_threshold: int | None = None) -> dict[str, Any]:
    """Ajustar um lote: somar/subtrair (``delta``) ou fixar a quantidade (piso 0).

    Args:
        stock_id: ID do lote.
        delta: Quanto somar (positivo) ou tirar (negativo).
        portions_available: Quantidade exata (usada se ``delta`` não vier).
        low_threshold: Novo limite do aviso suave.
    """
    if delta is not None and portions_available is not None:
        return T._err("Envie só o ajuste (delta) ou a quantidade exata, não os dois.")
    try:
        sets: dict[str, Any] = {}
        if delta is not None:
            sets["portions_available"] = None  # tratado abaixo com GREATEST, atômico no banco
        elif portions_available is not None:
            sets["portions_available"] = _validate_portions(portions_available, "Porções", 500)
        if low_threshold is not None:
            sets["low_threshold"] = _validate_portions(low_threshold, "Aviso", 50)
        if delta is not None:
            step = M.validate_scale(delta, -500, 500, "Ajuste")
    except M.ValidationError as exc:
        return T._err(str(exc))
    if not sets:
        return T._err("Nada para atualizar.")

    params: list[Any] = []
    parts: list[str] = []
    for col, val in sets.items():
        if col == "portions_available" and val is None:
            # Soma com piso 0 feita no próprio UPDATE (duas pessoas tocando juntas não se atropelam).
            parts.append("portions_available = GREATEST(0, portions_available + %s)")
            params.append(step)
        else:
            parts.append(f"{col} = %s")
            params.append(val)
    row = T._one(f"UPDATE maomao_freezer_stock SET {', '.join(parts)}, updated_at = NOW() WHERE id = %s RETURNING id",
                 (*params, stock_id))
    if not row:
        return T._err("Não encontrei esse lote.")
    return T._ok(item=_freezer_item(stock_id))


def _consume_one(recipe_id: int) -> dict[str, Any] | None:
    """Tirar 1 porção do lote mais antigo com estoque (FIFO por data e ID); ``None`` se não há."""
    return T._one(
        """
        UPDATE maomao_freezer_stock SET portions_available = portions_available - 1, updated_at = NOW()
         WHERE id = (SELECT id FROM maomao_freezer_stock
                      WHERE recipe_id = %s AND portions_available > 0
                      ORDER BY prepared_at, id LIMIT 1 FOR UPDATE)
        RETURNING id, recipe_id, portions_available
        """, (recipe_id,))


def decrement_freezer_for_recipes_on_cursor(cur: Any, recipe_ids: list[int]) -> list[dict[str, Any]]:
    """Dar baixa de 1 porção por receita usando o cursor (e a transação) de quem chamou.

    Mesma regra de ``decrement_freezer_for_recipes`` (lote mais antigo primeiro, piso 0, sem estoque
    não faz nada), mas sem abrir transação própria: assim a refeição e a baixa gravam juntas.

    Args:
        cur: Cursor aberto (``RealDictCursor``).
        recipe_ids: IDs das receitas usadas.
    """
    changed: list[dict[str, Any]] = []
    # Ordem crescente: todas as transações travam as linhas na mesma ordem (evita deadlock).
    for rid in sorted(M.clean_recipe_ids(recipe_ids)):
        cur.execute(
            """
            UPDATE maomao_freezer_stock SET portions_available = portions_available - 1, updated_at = NOW()
             WHERE id = (SELECT id FROM maomao_freezer_stock
                          WHERE recipe_id = %s AND portions_available > 0
                          ORDER BY prepared_at, id LIMIT 1 FOR UPDATE)
            RETURNING id, recipe_id, portions_available
            """, (rid,))
        row = cur.fetchone()
        if row:
            changed.append(dict(row))
    return changed


def decrement_freezer_for_recipes(recipe_ids: list[int]) -> list[dict[str, Any]]:
    """Dar baixa de 1 porção por receita no freezer (lote mais antigo primeiro, piso 0).

    Nunca bloqueia nem levanta erro: receita sem estoque cadastrado simplesmente não muda nada.

    Args:
        recipe_ids: IDs das receitas usadas (um ID repetido baixa uma porção por repetição).

    Returns:
        Lista dos lotes que de fato baixaram: ``[{"id", "recipe_id", "portions_available"}]``.
    """
    changed: list[dict[str, Any]] = []
    for rid in M.clean_recipe_ids(recipe_ids):
        try:
            row = _consume_one(rid)
        except Exception:  # noqa: BLE001 — registrar a refeição é mais importante que a baixa
            logger.warning("Maomao: não consegui dar baixa no freezer (receita %s).", rid, exc_info=True)
            continue
        if row:
            changed.append(row)
    return changed


def update_freezer_stock(recipe_name: str, delta: int) -> dict[str, Any]:
    """Somar ou tirar porções congeladas de uma receita, pelo nome (uso do Hermes).

    Com ``delta`` positivo soma no lote mais recente (ou cria o primeiro lote); com negativo
    tira dos lotes mais antigos, sem passar de zero.

    Args:
        recipe_name: Nome ou começo do nome (ex.: "carne de panela").
        delta: Quantas porções somar (positivo) ou tirar (negativo).

    Returns:
        ``{"status": "ok", "recipe", "portions", "low_safe_alerts", "message"}``.
    """
    try:
        step = M.validate_scale(delta, -500, 500, "Ajuste")
    except M.ValidationError as exc:
        return T._err(str(exc))
    if not step:
        return T._err("Diga quantas porções somar ou tirar.")
    recipe = _find_recipe_by_name(recipe_name)
    if not recipe:
        return T._err(f"Não encontrei uma receita parecida com '{recipe_name}'.")

    rid = recipe["id"]
    if step > 0:
        latest = T._one("SELECT id FROM maomao_freezer_stock WHERE recipe_id = %s ORDER BY prepared_at DESC, id DESC LIMIT 1", (rid,))
        if latest:
            T._one("UPDATE maomao_freezer_stock SET portions_available = portions_available + %s, updated_at = NOW() "
                   "WHERE id = %s RETURNING id", (step, latest["id"]))
        else:
            T._one("INSERT INTO maomao_freezer_stock (recipe_id, portions_available) VALUES (%s, %s) RETURNING id", (rid, step))
    else:
        for _ in range(-step):
            if not _consume_one(rid):
                break  # acabou o estoque: piso 0, sem erro

    stock = list_freezer()
    total = sum(i["portions_available"] for i in stock["items"] if i["recipe_id"] == rid)
    alerts = [a for a in stock["low_safe_alerts"] if a["recipe_id"] == rid]
    return T._ok(recipe=recipe["name"], portions=total, low_safe_alerts=alerts,
                 message=f"{recipe['name']}: {total} porç{'ão' if total == 1 else 'ões'} no freezer.")


# ─────────────────────────────────────────────────────────────────────────────
# SUGESTÃO DE REFEIÇÃO SEGURA
# ─────────────────────────────────────────────────────────────────────────────

def _slim(recipe: dict[str, Any]) -> dict[str, Any]:
    """Reduzir uma receita aos campos úteis numa sugestão."""
    keys = ("id", "name", "category", "freezer_portions", "is_safe_food", "prep_energy",
            "thaw_acceptance", "sensitive_adaptation")
    return {k: recipe.get(k) for k in keys}


def suggest_safe_meal(gut_state: str = "", from_freezer_only: bool = False) -> dict[str, Any]:
    """Sugerir opções seguras para agora, priorizando o que já está no freezer.

    Args:
        gut_state: ``estavel``, ``sensivel`` ou ``crise`` (vazio = a fase de hoje, ou estável).
        from_freezer_only: ``True`` sugere só o que tem porção no freezer.

    Returns:
        ``{"status": "ok", "gut_state", "combo", "rescue", "options", "message"}`` — ``combo`` é
        carboidrato + proteína + legume prontos para montar o prato.
    """
    try:
        state = M.validate_gut_state(gut_state) if gut_state else ""
    except M.ValidationError as exc:
        return T._err(str(exc))
    if not state:
        today = T._fetch("SELECT gut_state FROM maomao_daily_state WHERE day = %s", (M.today_local(),))
        state = today[0]["gut_state"] if today else "estavel"

    recipes = list_recipes(gut_state=state)["recipes"]
    if from_freezer_only:
        recipes = [r for r in recipes if r["freezer_portions"] > 0]
    # Do que está pronto no freezer para o mais trabalhoso; Comida Segura primeiro.
    recipes.sort(key=lambda r: (-(r["freezer_portions"] > 0), not r["is_safe_food"], r["name"]))

    def first(cat: str) -> dict[str, Any] | None:
        return next((_slim(r) for r in recipes if r["category"] == cat), None)

    combo = {cat: first(cat) for cat in ("carboidrato", "proteina", "legume_complemento")}
    rescue = [_slim(r) for r in recipes if r["category"] == "resgate"][:5]
    options = [_slim(r) for r in recipes if r["category"] != "resgate"][:8]

    if not recipes:
        message = ("Ainda não há opções cadastradas para isso. Carregar a base da nutri ajuda a começar."
                   if not from_freezer_only else "O freezer está sem porções agora. Um resgate leve também cuida.")
    elif state == "crise":
        message = "Hoje, algo leve e macio já é cuidado. Qualquer quantidade conta."
    elif state == "sensivel":
        message = "Dia sensível: opções macias primeiro, no seu ritmo."
    else:
        message = "Aqui vão algumas ideias para montar o prato."
    return T._ok(gut_state=state, combo=combo, rescue=rescue, options=options, message=message)


# ─────────────────────────────────────────────────────────────────────────────
# COMPRAS E NAMI (US6)
# ─────────────────────────────────────────────────────────────────────────────

def preview_shopping_list(start_date: str = "", end_date: str = "", include_lifesaver_kit: bool = False,
                          recipe_ids: list[int] | None = None, have_at_home: list[str] | None = None,
                          include_planned: bool = True) -> dict[str, Any]:
    """Montar a prévia consolidada da lista de compras (sem duplicar ingredientes).

    Soma os ingredientes das refeições planejadas no período (cada refeição conta as porções
    que usa, em proporção às porções base da receita), das receitas avulsas (uma receita
    inteira cada, ex.: repor Comida Segura) e, se pedido, do Kit Salva-Vidas.

    Args:
        start_date: Início ``AAAA-MM-DD`` (vazio = hoje).
        end_date: Fim ``AAAA-MM-DD`` (vazio = início + 6 dias).
        include_lifesaver_kit: Inclui as receitas marcadas como Kit Salva-Vidas.
        recipe_ids: Receitas avulsas (uma receita inteira cada).
        have_at_home: Nomes de ingredientes que já tem em casa (ficam de fora).
        include_planned: ``False`` ignora as refeições planejadas (útil para só repor receitas avulsas).

    Returns:
        ``{"status": "ok", "items": [{"name", "qty", "unit", "source_recipes", "line"}], ...}``.
    """
    try:
        start = M.parse_day(start_date)
        end = M.parse_day(end_date) if end_date else start + timedelta(days=6)
        if end < start:
            raise M.ValidationError("A data final precisa ser depois da inicial.")
        if (end - start).days > 31:
            raise M.ValidationError("Escolha um período de até 31 dias.")
    except M.ValidationError as exc:
        return T._err(str(exc))

    # Porções planejadas por receita no período (cada ocorrência de ID = 1 porção).
    planned: Counter[int] = Counter()
    if include_planned:
        for meal in T._fetch(
            "SELECT recipe_ids FROM maomao_meals WHERE day BETWEEN %s AND %s AND status = 'planejado' "
            "AND NOT deleted AND cardinality(recipe_ids) > 0", (start, end)):
            planned.update(meal["recipe_ids"])
    whole: Counter[int] = Counter(set(M.clean_recipe_ids(recipe_ids, limit=100)))
    if include_lifesaver_kit:
        for rec in T._fetch("SELECT id FROM maomao_recipes WHERE is_lifesaver_kit AND NOT deleted"):
            whole[rec["id"]] = 1

    wanted = sorted(set(planned) | set(whole))
    recipes = {}
    if wanted:
        recipes = {r["id"]: r for r in T._fetch(
            "SELECT id, name, ingredients, servings_base FROM maomao_recipes WHERE id = ANY(%s) AND NOT deleted", (wanted,))}

    batches: list[tuple[list[dict], float, str]] = []
    for rid, count in planned.items():
        rec = recipes.get(rid)
        if rec:
            batches.append((rec["ingredients"], count / max(float(rec["servings_base"]), 0.5), rec["name"]))
    for rid in whole:
        rec = recipes.get(rid)
        if rec:
            batches.append((rec["ingredients"], 1.0, rec["name"]))

    items = M.consolidate_shopping(batches, have_at_home)
    for item in items:
        item["line"] = M.shopping_line(item)
    return T._ok(items=items, start_date=start.isoformat(), end_date=end.isoformat(), recipe_count=len(recipes))


def send_shopping_to_nami(items: list[dict | str], list_name: str = "Mercado") -> dict[str, Any]:
    """Enviar a lista de compras para a lista da Nami (padrão "Mercado").

    Args:
        items: Itens como ``{"name", "qty", "unit"}`` ou texto simples.
        list_name: Nome da lista na Nami.
    """
    return bridges.send_shopping_to_nami(items, list_name=list_name)
