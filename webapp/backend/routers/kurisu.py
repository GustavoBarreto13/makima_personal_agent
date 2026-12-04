"""Router da Kurisu — Caderno de notas (spec 080) como endpoints REST.

Cada endpoint embrulha uma função de `agents/kurisu/notes/tools.py`. As tools devolvem dicts com
`"status"`: `"ok"`/`"error"`/`"conflict"` — o router converte `"error"` em HTTP 400 (mensagem em
português) e deixa `"conflict"` passar com HTTP 200 (a cópia de conflito já foi gravada).

Usage:
    # Em main.py:
    from webapp.backend.routers import kurisu as kurisu_router
    app.include_router(kurisu_router.router, prefix="/api/kurisu", tags=["kurisu"])
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from agents.kurisu.notes import tools as notes
from webapp.backend.deps import require_user

router = APIRouter(dependencies=[Depends(require_user)])

# Texto de uma nota: até 1 MB (contrato). Em caracteres, o que é uma boa aproximação para pt-BR.
MAX_BODY = 1_000_000


def _check_result(result: dict) -> dict:
    """Converter ``{"status": "error"}`` de uma tool em HTTP 400; deixar "ok"/"conflict" passar."""
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Erro desconhecido"))
    return result


# ── Modelos ───────────────────────────────────────────────────────────────────

class CreateNoteBody(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    folder: str = Field("", max_length=400)
    body: Optional[str] = Field(None, max_length=MAX_BODY)
    template: Optional[str] = Field(None, max_length=60)


class UpdateNoteBody(BaseModel):
    body_md: Optional[str] = Field(None, max_length=MAX_BODY)
    base_hash: Optional[str] = Field(None, max_length=128)
    title: Optional[str] = Field(None, max_length=200)
    pinned: Optional[bool] = None
    # `git` e `restore` são só internos (contrato).
    source: Literal["web", "ai", "hermes", "agent"] = "web"


class MoveNoteBody(BaseModel):
    folder: Optional[str] = Field(None, max_length=400)
    title: Optional[str] = Field(None, max_length=200)


class RestoreVersionBody(BaseModel):
    base_hash: str = Field(..., max_length=128)


class FolderBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=400)


class RenameFolderBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=400)
    new_path: str = Field(..., min_length=1, max_length=400)


class DeleteFolderBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=400)
    confirm: bool = False


# ── Notas ─────────────────────────────────────────────────────────────────────

@router.get("/notes")
def list_notes(
    folder: Optional[str] = Query(None, max_length=400),
    tag: Optional[str] = Query(None, max_length=120),
    q: Optional[str] = Query(None, max_length=200),
    untagged: bool = False,
    pinned: bool = False,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Listar notas (fixadas primeiro, depois as mais recentes), com filtros."""
    return _check_result(notes.list_notes(folder=folder, tag=tag, q=q, untagged=untagged, pinned=pinned,
                                          limit=limit, offset=offset))


@router.post("/notes", status_code=201)
def create_note(body: CreateNoteBody):
    """Criar uma nota. O caminho é único (`Título (2).md` se colidir)."""
    if body.template:
        # Modelos chegam na fatia 2; hoje o campo é aceito e ignorado para não quebrar o cliente.
        pass
    return _check_result(notes.create_note(title=body.title, folder=body.folder, body=body.body))


@router.get("/notes/{note_id}")
def get_note(note_id: str):
    """Ler uma nota completa (texto, hash, tags, sumário)."""
    result = _check_result(notes.get_note(note_id))
    return result.get("note", result)


@router.patch("/notes/{note_id}")
def update_note(note_id: str, body: UpdateNoteBody):
    """Salvar texto, renomear ou fixar. Texto exige `base_hash`; divergente vira cópia de conflito."""
    if body.body_md is not None and not body.base_hash:
        raise HTTPException(status_code=422, detail="Informe o base_hash do texto que você editou.")
    return _check_result(notes.update_note(
        note_id, body_md=body.body_md, base_hash=body.base_hash, title=body.title,
        pinned=body.pinned, source=body.source,
    ))


@router.post("/notes/{note_id}/move")
def move_note(note_id: str, body: MoveNoteBody):
    """Mover para outra pasta e/ou renomear o arquivo."""
    return _check_result(notes.move_note(note_id, folder=body.folder, title=body.title))


@router.delete("/notes/{note_id}")
def delete_note(note_id: str):
    """Mandar para a lixeira."""
    return _check_result(notes.delete_note(note_id))


@router.post("/notes/{note_id}/restore")
def restore_note(note_id: str):
    """Tirar da lixeira (se o caminho colidiu, ganha ` (2)`)."""
    return _check_result(notes.restore_note(note_id))


@router.delete("/notes/{note_id}/purge")
def purge_note(note_id: str):
    """Excluir definitivamente (só quem está na lixeira)."""
    return _check_result(notes.purge_note(note_id))


# ── Versões ───────────────────────────────────────────────────────────────────

@router.get("/notes/{note_id}/versions")
def list_versions(note_id: str):
    """Histórico de versões da nota."""
    return _check_result(notes.list_versions(note_id))


@router.get("/notes/{note_id}/versions/{version_id}")
def get_version(note_id: str, version_id: str):
    """Texto de uma versão antiga (para comparar antes de restaurar)."""
    return _check_result(notes.get_version(note_id, version_id))


@router.post("/notes/{note_id}/versions/{version_id}/restore")
def restore_version(note_id: str, version_id: str, body: RestoreVersionBody):
    """Voltar o texto a uma versão; o texto atual vira uma versão (nada se perde)."""
    return _check_result(notes.restore_version(note_id, version_id, body.base_hash))


# ── Lixeira, árvore, início ───────────────────────────────────────────────────

@router.get("/trash")
def list_trash():
    """Notas na lixeira."""
    return _check_result(notes.list_trash())


@router.get("/tree")
def get_tree():
    """Árvore de pastas (principal), de tags (secundária) e contagens."""
    return _check_result(notes.get_tree())


@router.get("/home")
def home():
    """Início: recentes, fixadas e contagens."""
    return _check_result(notes.home())


# ── Pastas ────────────────────────────────────────────────────────────────────

@router.post("/folders", status_code=201)
def create_folder(body: FolderBody):
    """Criar pasta (útil para pasta vazia)."""
    return _check_result(notes.create_folder(body.path))


@router.patch("/folders")
def rename_folder(body: RenameFolderBody):
    """Renomear/mover pasta; os caminhos das notas dentro dela são reescritos."""
    return _check_result(notes.rename_folder(body.path, body.new_path))


@router.delete("/folders")
def delete_folder(body: DeleteFolderBody):
    """Apagar pasta. Com notas dentro exige `confirm` e manda as notas para a lixeira."""
    return _check_result(notes.delete_folder(body.path, confirm=body.confirm))


# ── Busca ─────────────────────────────────────────────────────────────────────

@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(20, ge=1, le=50)):
    """Busca por texto (ignora acento), com trecho destacado."""
    return _check_result(notes.search_notes(q, limit=limit))


@router.get("/quick")
def quick(q: str = Query("", max_length=200), limit: int = Query(20, ge=1, le=50)):
    """Seletor rápido (Ctrl+O): notas por título."""
    return _check_result(notes.quick_find(q, limit=limit))
