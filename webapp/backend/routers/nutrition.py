"""Router FastAPI da Maomao (`/api/maomao/*` — spec 084).

Fachada fina sobre ``agents.maomao.tools``: toda a regra vive no agente; aqui só
validamos o formato do corpo (pydantic) e traduzimos erro em HTTP 400.
Todas as rotas exigem ``Depends(require_user)`` (dados de saúde: nada público).
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from agents.maomao import attachments
from agents.maomao import tools as T
from webapp.backend.deps import require_user

router = APIRouter(dependencies=[Depends(require_user)])


def _unwrap(result: dict[str, Any]) -> dict[str, Any]:
    """Devolver o resultado da tool ou levantar 400 com a mensagem em português."""
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Algo não deu certo."))
    return result


# ── corpos das requisições ───────────────────────────────────────────────────

class DayStateBody(BaseModel):
    """Corpo de ``PUT /day/state``."""
    date: Optional[str] = None
    gut_state: str
    sleep_quality: Optional[int] = None
    stress_level: Optional[int] = None
    fatigue_level: Optional[int] = None
    notes: str = ""


class MealBody(BaseModel):
    """Corpo de ``POST /meals``."""
    day: str = ""
    block: str
    status: str = "consumido"
    title: str = ""
    portion_eaten: str = "tudo"
    emotion_chips: Optional[list[str]] = None
    notes: str = ""
    recipe_ids: Optional[list[int]] = Field(default=None, max_length=10)
    photo_id: Optional[str] = None
    vision_json: Optional[dict[str, Any]] = None


class MealPatch(BaseModel):
    """Corpo de ``PATCH /meals/{id}`` (só o que vier preenchido muda)."""
    status: str = ""
    portion_eaten: str = ""
    title: Optional[str] = None  # None = omitido (mantém); "" = limpar
    digestive_feedback: str = ""
    notes: Optional[str] = None  # None = omitido (mantém); "" = limpar
    emotion_chips: Optional[list[str]] = None
    recipe_ids: Optional[list[int]] = Field(default=None, max_length=10)


class SymptomBody(BaseModel):
    """Corpo de ``POST /symptoms``."""
    day: str = ""
    gases: Optional[int] = None
    distensao: Optional[int] = None
    dor: Optional[int] = None
    frequencia: Optional[int] = None
    consistencia: Optional[str] = None
    notes: str = ""


class SupplementBody(BaseModel):
    """Corpo de ``POST /supplements``."""
    name: str
    dose_note: str = ""
    suggested_block: str = "qualquer"
    reminder_time: str = ""


class SupplementPatch(BaseModel):
    """Corpo de ``PATCH /supplements/{id}``."""
    name: str = ""
    dose_note: str = ""
    suggested_block: str = ""
    reminder_time: str = ""
    active: Optional[bool] = None


class DayOnly(BaseModel):
    """Corpo com só a data opcional (toggle de suplemento)."""
    day: str = ""


class BottleBody(BaseModel):
    """Corpo de ``POST /bottles``."""
    name: str = ""
    volume_ml: int


class BottlePatch(BaseModel):
    """Corpo de ``PATCH /bottles/{id}``."""
    name: str = ""
    volume_ml: Optional[int] = None
    active: Optional[bool] = None


class HydrationBody(BaseModel):
    """Corpo de ``POST /hydration`` (garrafa × quantidade, ou volume livre)."""
    day: str = ""
    bottle_id: Optional[int] = None
    quantity: float = 1
    volume_ml: Optional[int] = None
    kind: str = "agua"


class WeightBody(BaseModel):
    """Corpo de ``POST /weight``."""
    day: str = ""
    weight_kg: float
    notes: str = ""


class ExperimentBody(BaseModel):
    """Corpo de ``POST /experiments``."""
    title: str = Field(max_length=200)
    hypothesis: str = Field(default="", max_length=600)
    action: str = Field(default="", max_length=200)
    days: int = Field(default=7, ge=1, le=30)


class ExperimentLogBody(BaseModel):
    """Corpo de ``POST /experiments/{id}/log``."""
    day: str = ""
    outcome: str = Field(max_length=30)
    note: str = Field(default="", max_length=600)


class ExperimentReviewBody(BaseModel):
    """Corpo de ``POST /experiments/{id}/review``."""
    verdict: str = Field(max_length=30)
    review: str = Field(default="", max_length=1000)


class IngredientBody(BaseModel):
    """Um ingrediente de receita."""
    name: str = Field(max_length=120)
    qty: Optional[float] = None
    unit: str = Field(default="", max_length=30)


class RecipeBody(BaseModel):
    """Corpo de ``POST /recipes``."""
    name: str = Field(max_length=200)
    category: str
    digestibility_tags: list[str] = Field(default_factory=list, max_length=8)
    prep_energy: str = "rapida"
    flavor_pref: str = Field(default="", max_length=600)
    texture_note: str = Field(default="", max_length=600)
    thaw_acceptance: str = "nao_testado"
    sensitive_adaptation: str = Field(default="", max_length=1000)
    is_safe_food: bool = False
    is_lifesaver_kit: bool = False
    ingredients: list[IngredientBody] = Field(default_factory=list, max_length=60)
    steps: list[str] = Field(default_factory=list, max_length=40)
    servings_base: float = 1.0


class RecipePatch(BaseModel):
    """Corpo de ``PATCH /recipes/{id}`` (só o que vier no corpo muda)."""
    name: Optional[str] = Field(default=None, max_length=200)
    category: Optional[str] = None
    digestibility_tags: Optional[list[str]] = Field(default=None, max_length=8)
    prep_energy: Optional[str] = None
    flavor_pref: Optional[str] = Field(default=None, max_length=600)
    texture_note: Optional[str] = Field(default=None, max_length=600)
    thaw_acceptance: Optional[str] = None
    sensitive_adaptation: Optional[str] = Field(default=None, max_length=1000)
    is_safe_food: Optional[bool] = None
    is_lifesaver_kit: Optional[bool] = None
    ingredients: Optional[list[IngredientBody]] = Field(default=None, max_length=60)
    steps: Optional[list[str]] = Field(default=None, max_length=40)
    servings_base: Optional[float] = None


class RecipeImportBody(BaseModel):
    """Corpo de ``POST /recipes/import`` (texto colado; links são recusados pela tool)."""
    text_or_url: str = Field(max_length=30000)


class FreezerBody(BaseModel):
    """Corpo de ``POST /freezer``."""
    recipe_id: int
    portions_available: int
    low_threshold: int = 2
    prepared_at: str = ""


class FreezerPatch(BaseModel):
    """Corpo de ``PATCH /freezer/{id}`` (``delta`` soma/subtrai; ou quantidade exata)."""
    delta: Optional[int] = None
    portions_available: Optional[int] = None
    low_threshold: Optional[int] = None


class ShoppingPreviewBody(BaseModel):
    """Corpo de ``POST /shopping/preview``."""
    start_date: str = ""
    end_date: str = ""
    include_lifesaver_kit: bool = False
    recipe_ids: Optional[list[int]] = Field(default=None, max_length=100)
    have_at_home: Optional[list[str]] = Field(default=None, max_length=300)
    include_planned: bool = True


class ShoppingItemBody(BaseModel):
    """Um item da lista de compras."""
    name: str = Field(max_length=120)
    qty: Optional[float] = None
    unit: str = Field(default="", max_length=30)


class ShoppingSendBody(BaseModel):
    """Corpo de ``POST /shopping/send-nami``."""
    items: list[ShoppingItemBody] = Field(max_length=300)
    list_name: str = Field(default="Mercado", max_length=60)


# ── dia, semana, refeições ───────────────────────────────────────────────────

@router.get("/day")
def get_day(date: str = Query("", description="AAAA-MM-DD (vazio = hoje)")) -> dict[str, Any]:
    """Resumo do dia (estado, contexto da Violet, refeições, sintomas, suplementos, hidratação)."""
    return _unwrap(T.get_day_overview(day=date))


@router.put("/day/state")
def put_day_state(body: DayStateBody) -> dict[str, Any]:
    """Definir a fase do intestino do dia (e o contexto opcional)."""
    return _unwrap(T.set_daily_state(
        gut_state=body.gut_state, sleep_quality=body.sleep_quality, stress_level=body.stress_level,
        fatigue_level=body.fatigue_level, notes=body.notes, day=body.date or ""))


@router.get("/week")
def get_week(start: str = Query(""), days: int = Query(7, ge=1, le=30)) -> dict[str, Any]:
    """Resumo de ``days`` dias (padrão 7: os últimos 7 terminando hoje, ou a partir de ``start``)."""
    return _unwrap(T.get_week_plan(start=start, days=days))


@router.post("/meals")
def post_meal(body: MealBody) -> dict[str, Any]:
    """Registrar um bloco do dia."""
    return _unwrap(T.log_meal(
        block=body.block, title=body.title, portion_eaten=body.portion_eaten, status=body.status,
        emotion_chips=body.emotion_chips, notes=body.notes, day=body.day, source="webapp",
        recipe_ids=body.recipe_ids, photo_id=body.photo_id, vision_json=body.vision_json))


@router.post("/meals/photo")
async def post_meal_photo(file: UploadFile = File(...)) -> dict[str, Any]:
    """Guardar a foto do prato sem ler: nada vai para uma IA (spec 099, FR-029)."""
    data = await file.read(attachments.MAX_BYTES + 1)
    return _unwrap(attachments.store(data))


@router.post("/meals/analyze-photo")
async def post_analyze_photo(
    file: UploadFile = File(...),
    day: str = Form(""),
    block: str = Form(""),
    save_meal: bool = Form(False),
    portion_eaten: str = Form("tudo"),
) -> dict[str, Any]:
    """Enviar a foto do prato: guarda no GCS privado, lê com o Gemini Vision e (opcional) já registra."""
    # Lê um byte além do limite só para detectar excesso sem carregar um arquivo gigante inteiro.
    data = await file.read(attachments.MAX_BYTES + 1)
    return _unwrap(T.analyze_meal_photo(data, day=day, block=block, save_meal=save_meal,
                                        portion_eaten=portion_eaten, source="webapp"))


@router.get("/photos/{photo_id}")
def get_photo(photo_id: str) -> Response:
    """Entregar a foto (só com sessão; nunca URL pública)."""
    res = attachments.read(photo_id)
    if res.get("status") == "error":
        raise HTTPException(status_code=404, detail=res["message"])
    return Response(content=res["data"], media_type=res["mime"], headers={"Cache-Control": "private, max-age=3600"})


@router.patch("/meals/{meal_id}")
def patch_meal(meal_id: int, body: MealPatch) -> dict[str, Any]:
    """Atualizar uma refeição."""
    return _unwrap(T.update_meal(meal_id=meal_id, **body.model_dump(exclude_unset=True)))


@router.delete("/meals/{meal_id}")
def remove_meal(meal_id: int) -> dict[str, Any]:
    """Apagar uma refeição (soft delete)."""
    _unwrap(T.delete_meal(meal_id))
    return {"ok": True}


# ── sintomas ─────────────────────────────────────────────────────────────────

@router.get("/symptoms")
def get_symptoms(days: int = Query(7, ge=1, le=90)) -> dict[str, Any]:
    """Listar sintomas dos últimos dias (Diário Visual)."""
    return _unwrap(T.list_symptoms(days=days))


@router.post("/symptoms")
def post_symptom(body: SymptomBody) -> dict[str, Any]:
    """Registrar sintoma avulso."""
    return _unwrap(T.log_symptom(**body.model_dump(), source="webapp"))


@router.delete("/symptoms/{symptom_id}")
def remove_symptom(symptom_id: int) -> dict[str, Any]:
    """Apagar um registro de sintoma."""
    _unwrap(T.delete_symptom(symptom_id))
    return {"ok": True}


# ── suplementos ──────────────────────────────────────────────────────────────

@router.get("/supplements")
def get_supplements(day: str = Query("")) -> dict[str, Any]:
    """Listar suplementos ativos e se foram tomados no dia."""
    return _unwrap(T.list_supplements(day=day))


@router.post("/supplements")
def post_supplement(body: SupplementBody) -> dict[str, Any]:
    """Cadastrar suplemento."""
    return _unwrap(T.create_supplement(**body.model_dump()))


@router.patch("/supplements/{supplement_id}")
def patch_supplement(supplement_id: int, body: SupplementPatch) -> dict[str, Any]:
    """Editar ou arquivar suplemento."""
    return _unwrap(T.update_supplement(supplement_id=supplement_id, **body.model_dump()))


@router.post("/supplements/{supplement_id}/toggle")
def toggle_supplement(supplement_id: int, body: DayOnly = DayOnly()) -> dict[str, Any]:
    """Alternar "tomei" do dia."""
    return _unwrap(T.toggle_supplement(supplement_id=supplement_id, day=body.day))


# ── garrafas, hidratação, peso ───────────────────────────────────────────────

@router.get("/bottles")
def get_bottles() -> dict[str, Any]:
    """Listar garrafas ativas."""
    return _unwrap(T.list_bottles())


@router.post("/bottles")
def post_bottle(body: BottleBody) -> dict[str, Any]:
    """Cadastrar garrafa."""
    return _unwrap(T.create_bottle(volume_ml=body.volume_ml, name=body.name))


@router.patch("/bottles/{bottle_id}")
def patch_bottle(bottle_id: int, body: BottlePatch) -> dict[str, Any]:
    """Editar ou arquivar garrafa."""
    return _unwrap(T.update_bottle(bottle_id=bottle_id, **body.model_dump()))


@router.post("/hydration")
def post_hydration(body: HydrationBody) -> dict[str, Any]:
    """Somar garrafas (ou volume livre) ao dia."""
    return _unwrap(T.log_hydration(
        bottle_id=body.bottle_id, quantity=body.quantity, volume_ml=body.volume_ml,
        kind=body.kind, day=body.day, source="webapp"))


@router.delete("/hydration/{log_id}")
def remove_hydration(log_id: int) -> dict[str, Any]:
    """Desfazer um registro de hidratação."""
    return _unwrap(T.delete_hydration(log_id))


@router.post("/weight")
def post_weight(body: WeightBody) -> dict[str, Any]:
    """Registrar peso avulso."""
    return _unwrap(T.log_weight(weight_kg=body.weight_kg, notes=body.notes, day=body.day, source="webapp"))


@router.delete("/weight/{weight_id}")
def remove_weight(weight_id: int) -> dict[str, Any]:
    """Apagar um registro de peso."""
    _unwrap(T.delete_weight(weight_id))
    return {"ok": True}


# ── receitas (Fatia 2) ───────────────────────────────────────────────────────

@router.get("/recipes")
def get_recipes(category: str = Query(""), digestibility: str = Query(""),
                safe_only: bool = Query(False), gut_state: str = Query("")) -> dict[str, Any]:
    """Listar receitas ativas (com porções no freezer) e filtrar por categoria, tag, segurança ou fase."""
    return _unwrap(T.list_recipes(category=category, digestibility=digestibility,
                                  safe_only=safe_only, gut_state=gut_state))


@router.post("/recipes")
def post_recipe(body: RecipeBody) -> dict[str, Any]:
    """Cadastrar uma receita."""
    return _unwrap(T.create_recipe(**body.model_dump()))


@router.post("/recipes/import")
def post_recipe_import(body: RecipeImportBody) -> dict[str, Any]:
    """Ler o texto de uma receita e devolver um rascunho para revisão (nada é salvo)."""
    return _unwrap(T.import_recipe(body.text_or_url))


@router.post("/recipes/seed")
def post_recipe_seed() -> dict[str, Any]:
    """Carregar a base modular da nutricionista (idempotente)."""
    return _unwrap(T.seed_nutritionist_recipes())


@router.patch("/recipes/{recipe_id}")
def patch_recipe(recipe_id: int, body: RecipePatch) -> dict[str, Any]:
    """Editar uma receita (só os campos enviados)."""
    return _unwrap(T.update_recipe(recipe_id=recipe_id, **body.model_dump(exclude_unset=True)))


@router.delete("/recipes/{recipe_id}")
def remove_recipe(recipe_id: int) -> dict[str, Any]:
    """Arquivar uma receita (soft delete)."""
    _unwrap(T.delete_recipe(recipe_id))
    return {"ok": True}


# ── freezer e compras (Fatia 2) ──────────────────────────────────────────────

@router.get("/freezer")
def get_freezer() -> dict[str, Any]:
    """Listar lotes do freezer e avisos suaves de Comida Segura acabando."""
    return _unwrap(T.list_freezer())


@router.post("/freezer")
def post_freezer(body: FreezerBody) -> dict[str, Any]:
    """Guardar um lote novo no freezer."""
    return _unwrap(T.add_freezer_stock(**body.model_dump()))


@router.patch("/freezer/{stock_id}")
def patch_freezer(stock_id: int, body: FreezerPatch) -> dict[str, Any]:
    """Ajustar um lote (-1/+1 ou quantidade exata, nunca abaixo de zero)."""
    return _unwrap(T.update_freezer_stock_by_id(stock_id=stock_id, **body.model_dump()))


@router.post("/shopping/preview")
def post_shopping_preview(body: ShoppingPreviewBody) -> dict[str, Any]:
    """Prévia consolidada da lista de compras (sem duplicar ingredientes)."""
    return _unwrap(T.preview_shopping_list(**body.model_dump()))


@router.post("/shopping/send-nami")
def post_shopping_send(body: ShoppingSendBody) -> dict[str, Any]:
    """Enviar a lista de compras para a lista da Nami."""
    return _unwrap(T.send_shopping_to_nami(items=[i.model_dump() for i in body.items], list_name=body.list_name))


# ── experimentos, apoio psicogastro, estatísticas e relatório (Fatia 3) ──────

@router.get("/experiments")
def get_experiments() -> dict[str, Any]:
    """Listar experimentos da Nutrição (via Kaguya): o ativo (se houver) e os recentes."""
    items = T.list_nutrition_experiments()
    active = next((e for e in items if e["status"] != "completed"), None)
    recent = [e for e in items if e["status"] == "completed"][:10]
    return {"active_experiment": active, "recent": recent}


@router.post("/experiments")
def post_experiment(body: ExperimentBody) -> dict[str, Any]:
    """Criar um experimento na Kaguya (lista "Nutrição"); só um ativo por vez."""
    return _unwrap(T.create_nutrition_experiment(**body.model_dump()))


@router.post("/experiments/{experiment_id}/log")
def post_experiment_log(experiment_id: int, body: ExperimentLogBody) -> dict[str, Any]:
    """Registrar o check-in do dia ("fiz" ou "não fiz")."""
    return _unwrap(T.log_nutrition_experiment(
        experiment_id=experiment_id, outcome=body.outcome, day=body.day, note=body.note))


@router.post("/experiments/{experiment_id}/review")
def post_experiment_review(experiment_id: int, body: ExperimentReviewBody) -> dict[str, Any]:
    """Encerrar o experimento com a revisão (manter, pausar ou adaptar)."""
    return _unwrap(T.review_nutrition_experiment(
        experiment_id=experiment_id, verdict=body.verdict, review=body.review))


@router.get("/support/difficult-meal")
def get_difficult_meal(gut_state: str = "", situacao: str = "bloqueio") -> dict[str, Any]:
    """Apoio guiado do "Tá difícil comer agora" (nada é gravado)."""
    return _unwrap(T.difficult_meal_support(gut_state=gut_state, situacao=situacao))


@router.get("/stats")
def get_stats_route(days: int = Query(30, ge=1, le=90)) -> dict[str, Any]:
    """Estatísticas gentis do período (sem sequência e sem percentual punitivo)."""
    return _unwrap(T.get_stats(days=days))


@router.get("/report")
def get_report(days: int = Query(30, ge=1, le=90), format: str = Query("markdown")) -> dict[str, Any]:
    """Relatório limpo de consulta, em Markdown ou JSON."""
    return _unwrap(T.get_consultation_report(days=days, fmt=format))
