"""Router FastAPI da Maomao (`/api/maomao/*` — spec 084).

Fachada fina sobre ``agents.maomao.tools``: toda a regra vive no agente; aqui só
validamos o formato do corpo (pydantic) e traduzimos erro em HTTP 400.
Todas as rotas exigem ``Depends(require_user)`` (dados de saúde: nada público).
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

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


class MealPatch(BaseModel):
    """Corpo de ``PATCH /meals/{id}`` (só o que vier preenchido muda)."""
    status: str = ""
    portion_eaten: str = ""
    title: str = ""
    digestive_feedback: str = ""
    notes: str = ""
    emotion_chips: Optional[list[str]] = None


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
def get_week(start: str = Query("")) -> dict[str, Any]:
    """Resumo de 7 dias (padrão: os últimos 7)."""
    return _unwrap(T.get_week_plan(start=start))


@router.post("/meals")
def post_meal(body: MealBody) -> dict[str, Any]:
    """Registrar um bloco do dia."""
    return _unwrap(T.log_meal(
        block=body.block, title=body.title, portion_eaten=body.portion_eaten, status=body.status,
        emotion_chips=body.emotion_chips, notes=body.notes, day=body.day, source="webapp"))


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
    return _unwrap(T.update_meal(meal_id=meal_id, **body.model_dump()))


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
