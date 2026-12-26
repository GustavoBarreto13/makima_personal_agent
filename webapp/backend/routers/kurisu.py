"""Router da Kurisu — Caderno de notas (spec 080) como endpoints REST.

Cada endpoint embrulha uma função de `agents/kurisu/notes/tools.py`. As tools devolvem dicts com
`"status"`: `"ok"`/`"error"`/`"conflict"` — o router converte `"error"` em HTTP 400 (mensagem em
português) e deixa `"conflict"` passar com HTTP 200 (a cópia de conflito já foi gravada).

Toda rota que organiza o Caderno chama a tool com `undo=True`: a resposta traz `undo_id` e `POST /undo` desfaz (spec 090).

Usage:
    # Em main.py:
    from webapp.backend.routers import kurisu as kurisu_router
    app.include_router(kurisu_router.router, prefix="/api/kurisu", tags=["kurisu"])
"""

from typing import Annotated, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from agents.kurisu.notes import ai, attachments, entities, git_sync, undo
from agents.kurisu.rag_local import indexer as rag_indexer, metrics as rag_metrics, search as rag_search
from agents.kurisu.notes import tools as notes
from agents.kurisu.notes import tools_links as connections
from agents.kurisu.notes import tools_stats as stats
from webapp.backend.deps import require_user

router = APIRouter(dependencies=[Depends(require_user)])

# Texto de uma nota: até 1 MB (contrato). Em caracteres, o que é uma boa aproximação para pt-BR.
MAX_BODY = 1_000_000


def _check_result(result: dict) -> dict:
    """Converter ``{"status": "error"}`` de uma tool em HTTP 400; deixar "ok"/"conflict" passar."""
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Erro desconhecido"))
    return result


Space = Literal["all", "personal", "work"]
# Espaço Trabalho/Pessoal (fatia 7a): a nota herda o da pasta. `all` (padrão) não filtra.
_SPACE_Q = Query("all", description="all | personal | work — a nota herda o espaço da pasta")


# ── Modelos ───────────────────────────────────────────────────────────────────

class CreateNoteBody(BaseModel):
    """Corpo para criar nota: título, pasta, texto e modelo opcionais."""
    title: Optional[str] = Field(None, max_length=200)
    folder: str = Field("", max_length=400)
    body: Optional[str] = Field(None, max_length=MAX_BODY)
    template: Optional[str] = Field(None, max_length=60)


class UpdateNoteBody(BaseModel):
    """Corpo para editar nota; ``base_hash`` protege contra sobrescrever edição mais nova."""
    body_md: Optional[str] = Field(None, max_length=MAX_BODY)
    base_hash: Optional[str] = Field(None, max_length=128)
    title: Optional[str] = Field(None, max_length=200)
    pinned: Optional[bool] = None
    # `git` e `restore` são só internos (contrato).
    source: Literal["web", "ai", "hermes", "agent"] = "web"
    # O texto traz uma edição do painel de Propriedades: ela entra em "Desfazer ações recentes".
    properties: bool = False


class MoveNoteBody(BaseModel):
    """Corpo para mover/renomear nota (pasta e/ou título)."""
    folder: Optional[str] = Field(None, max_length=400)
    title: Optional[str] = Field(None, max_length=200)


class LinkMentionBody(BaseModel):
    """Corpo para transformar uma menção sem link em ``[[link]]`` (confere o hash do texto)."""
    source_id: str = Field(..., max_length=64)
    base_hash: str = Field(..., max_length=128)
    start: Optional[int] = Field(None, ge=0)
    end: Optional[int] = Field(None, ge=0)
    all: bool = False


class SaveTemplateBody(BaseModel):
    """Corpo para salvar uma nota como modelo."""
    note_id: str = Field(..., max_length=64)
    name: Optional[str] = Field(None, max_length=120)


class SectionBody(BaseModel):
    """Escrever uma seção da nota de um item (resenha, sessão de uma data, anotações)."""

    section: Literal["resenha", "sessao", "anotacoes"]
    date: Optional[str] = Field(None, max_length=10, description="AAAA-MM-DD, só para a sessão")
    text: str = Field("", max_length=MAX_BODY)
    base_hash: Optional[str] = Field(None, max_length=128, description="hash da seção que o cliente viu (read text)")


class LinkEntityBody(BaseModel):
    """Ligar uma nota já existente a um item de agente (livro, filme, anime, série ou pessoa)."""

    agent: Literal["frieren", "akane", "marin", "mai", "komi"]
    entity_type: Literal["book", "movie", "anime", "series", "person"]
    entity_id: str = Field(..., min_length=1, max_length=128)


class RestoreVersionBody(BaseModel):
    """Corpo para restaurar uma versão antiga (confere o hash atual)."""
    base_hash: str = Field(..., max_length=128)


class FolderBody(BaseModel):
    """Corpo com o caminho de uma pasta."""
    path: str = Field(..., min_length=1, max_length=400)


class RenameFolderBody(BaseModel):
    """Corpo para renomear/mover uma pasta."""
    path: str = Field(..., min_length=1, max_length=400)
    new_path: str = Field(..., min_length=1, max_length=400)


class TreeOrderBody(BaseModel):
    """Ordem manual de um grupo de irmãs: ``ordered`` = caminhos completos, na ordem desejada, todos filhos de ``parent``."""

    kind: Literal["folder", "tag"]
    parent: str = Field("", max_length=400)
    ordered: list[str] = Field(..., min_length=1, max_length=500)


class FolderSpaceBody(BaseModel):
    """Corpo para escolher o espaço (pessoal/trabalho) de uma pasta; ``null`` herda da mãe."""
    path: str = Field(..., min_length=1, max_length=400)
    space: Optional[Literal["personal", "work"]] = Field(None, description="null = herdar da pasta-mãe")


class DeleteFolderBody(BaseModel):
    """Corpo para excluir pasta; exige ``confirm`` quando ela tem notas."""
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
    root: bool = False,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    space: Space = _SPACE_Q,
):
    """Listar notas (fixadas primeiro, depois as mais recentes), com filtros."""
    return _check_result(notes.list_notes(folder=folder, tag=tag, q=q, untagged=untagged, pinned=pinned,
                                          limit=limit, offset=offset, space=space, root=root))


@router.post("/notes", status_code=201)
def create_note(body: CreateNoteBody):
    """Criar uma nota. O caminho é único (`Título (2).md` se colidir)."""
    return _check_result(notes.create_note(title=body.title, folder=body.folder, body=body.body, template=body.template, undo=True))


# Rotas fixas ANTES de `/notes/{note_id}`: senão "suggest" seria lido como um id.
@router.get("/notes/suggest")
def suggest_notes(q: str = Query("", max_length=200), limit: int = Query(8, ge=1, le=30)):
    """Notas para o autocomplete do `[[` (prefixo antes de trecho; `insert` já vem com o caminho se o nome repete)."""
    return _check_result(connections.suggest_notes(q, limit=limit))


@router.get("/notes/{note_id}")
def get_note(note_id: str):
    """Ler uma nota completa (texto, hash, tags, sumário)."""
    result = _check_result(notes.get_note(note_id))
    return result.get("note", result)


@router.patch("/notes/{note_id}")
def update_note(note_id: str, body: UpdateNoteBody):
    """Salvar texto, renomear ou fixar. Texto exige `base_hash`; divergente vira cópia de conflito."""
    # Edição de corpo exige controle de concorrência otimista (`base_hash`) para não sobrescrever mudanças simultâneas.
    if body.body_md is not None and not body.base_hash:
        raise HTTPException(status_code=422, detail="Informe o base_hash do texto que você editou.")
    return _check_result(notes.update_note(
        note_id, body_md=body.body_md, base_hash=body.base_hash, title=body.title,
        pinned=body.pinned, source=body.source, undo=True, properties=body.properties,
    ))


@router.get("/notes/{note_id}/backlinks")
def backlinks(note_id: str):
    """Quem aponta para a nota, com a linha em volta de cada link."""
    return _check_result(connections.backlinks(note_id))


@router.get("/notes/{note_id}/unlinked")
def unlinked_mentions(note_id: str):
    """Trechos de outras notas que citam esta nota sem linkar."""
    return _check_result(connections.unlinked_mentions(note_id))


@router.post("/notes/{note_id}/link-mention")
def link_mention(note_id: str, body: LinkMentionBody):
    """Transformar uma menção (ou todas as de uma nota) em `[[link]]`."""
    # Sem `all=true`, exige o intervalo exato (`start`/`end`) da menção a converter.
    if not body.all and (body.start is None or body.end is None):
        raise HTTPException(status_code=422, detail="Informe start e end, ou all=true.")
    return _check_result(connections.link_mention(
        note_id, body.source_id, body.base_hash, start=body.start, end=body.end, all_mentions=body.all, undo=True))


@router.post("/notes/{note_id}/sync-name")
def sync_name(note_id: str):
    """O título assentou: renomeia o arquivo para acompanhá-lo (só se a nota segue o título) e reescreve os links."""
    return _check_result(notes.sync_name(note_id, undo=True))


@router.post("/notes/{note_id}/move")
def move_note(note_id: str, body: MoveNoteBody):
    """Mover para outra pasta e/ou renomear o arquivo."""
    return _check_result(notes.move_note(note_id, folder=body.folder, title=body.title, undo=True))


@router.delete("/notes/{note_id}")
def delete_note(note_id: str):
    """Mandar para a lixeira."""
    return _check_result(notes.delete_note(note_id, undo=True))


@router.post("/notes/{note_id}/restore")
def restore_note(note_id: str):
    """Tirar da lixeira (se o caminho colidiu, ganha ` (2)`)."""
    return _check_result(notes.restore_note(note_id, undo=True))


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
    return _check_result(notes.restore_version(note_id, version_id, body.base_hash, undo=True))


# ── Lixeira, árvore, início ───────────────────────────────────────────────────

@router.get("/trash")
def list_trash():
    """Notas na lixeira."""
    return _check_result(notes.list_trash())


@router.get("/tree")
def get_tree(space: Space = _SPACE_Q,
             include_files: bool = Query(False, description="somar `files`: metadados de todos os arquivos do espaço")):
    """Árvore de pastas (principal), de tags (secundária) e contagens, na ordem manual de cada nível."""
    return _check_result(notes.get_tree(space=space, include_files=include_files))


@router.put("/tree/order")
def set_tree_order(body: TreeOrderBody):
    """Gravar a ordem manual de pastas ou tags irmãs (regrava a lista inteira)."""
    return _check_result(notes.set_tree_order(body.kind, body.parent, body.ordered, undo=True))


@router.get("/home")
def home(space: Space = _SPACE_Q):
    """Início: recentes, fixadas e contagens."""
    return _check_result(notes.home(space=space))


@router.get("/today")
def today():
    """Palavras escritas hoje (dia local), para o contador e a meta do dia."""
    return _check_result(notes.today_words())


@router.get("/stats")
def get_stats(year: int = Query(0, ge=0, le=2200), month: Optional[int] = Query(None, ge=1, le=12), space: Space = _SPACE_Q):
    """Estatísticas do ano (ou de um mês) no contrato `StatsPayload` do Design System."""
    return _check_result(stats.get_stats_payload(year, month, space=space))


@router.get("/graph")
def get_graph(note_id: Optional[str] = Query(None), depth: int = Query(1, ge=1, le=stats.GRAPH_MAX_DEPTH), space: Space = _SPACE_Q,
              mode: Literal["all", "notes", "tags"] = "notes", tag: Optional[str] = Query(None, min_length=1),
              folder: Optional[str] = Query(None)):
    """Grafo global ou local em volta de uma nota ou tag. O modo padrão inclui apenas citações."""
    return _check_result(stats.get_graph(note_id, depth, space=space, mode=mode, tag=tag, folder=folder))


# ── Pastas ────────────────────────────────────────────────────────────────────

@router.post("/folders", status_code=201)
def create_folder(body: FolderBody):
    """Criar pasta (útil para pasta vazia)."""
    return _check_result(notes.create_folder(body.path, undo=True))


@router.patch("/folders")
def rename_folder(body: RenameFolderBody):
    """Renomear/mover pasta; os caminhos das notas dentro dela são reescritos."""
    return _check_result(notes.rename_folder(body.path, body.new_path, undo=True))


@router.put("/folders/space")
def set_folder_space(body: FolderSpaceBody):
    """Escolher o espaço (Pessoal/Trabalho) de uma pasta; `null` volta a herdar da pasta-mãe."""
    return _check_result(notes.set_folder_space(body.path, body.space, undo=True))


@router.delete("/folders")
def delete_folder(body: DeleteFolderBody):
    """Apagar pasta. Com notas dentro exige `confirm` e manda as notas para a lixeira."""
    return _check_result(notes.delete_folder(body.path, confirm=body.confirm, undo=True))


# ── Desfazer (spec 090) ───────────────────────────────────────────────────────

class UndoBody(BaseModel):
    """Ações a desfazer juntas (tudo ou nada): os ``undo_id`` das respostas, ou os ``redo_ids`` para refazer."""
    # O teto do id é o do BIGINT: acima dele o banco daria erro em vez de "não encontrada".
    ids: list[Annotated[int, Field(ge=1, le=2**63 - 1)]] = Field(..., min_length=1, max_length=undo.MAX_IDS)


@router.get("/undo")
def list_undo(limit: int = Query(20, ge=1, le=100)):
    """Ações que ainda dá para desfazer, da mais nova para a mais antiga (sobrevive a recarregar a página; 30 dias)."""
    return _check_result(undo.list_undo(limit))


@router.post("/undo")
def undo_actions(body: UndoBody):
    """Desfazer (ou refazer) ações. ``conflict`` = nada mudou; a mensagem diz o que fazer. Repetir é seguro."""
    return _check_result(undo.undo(body.ids))


# ── Conexões: resolver link, nota do dia e modelos ────────────────────────────

@router.get("/resolve")
def resolve_link(target: str = Query(..., min_length=1, max_length=400), from_id: Optional[str] = Query(None, alias="from", max_length=64)):
    """A que nota `[[target]]` se refere (a partir da pasta da nota `from`). `note: null` se não existe."""
    return _check_result(connections.resolve_link(target, from_id))


@router.get("/daily")
def daily(date: Optional[str] = Query(None, max_length=10)):
    """Nota do dia (`Notas do dia/AAAA-MM-DD.md`); cria na primeira vez. Separada do diário da Violet."""
    return _check_result(connections.daily_note(date, undo=True))


@router.get("/templates")
def list_templates():
    """Modelos (notas da pasta `Modelos/`); na primeira vez semeia 3 de exemplo."""
    return _check_result(connections.list_templates())


@router.get("/templates/{template_id}/render")
def render_template(template_id: str, title: str = Query("", max_length=200)):
    """Texto do modelo com as variáveis trocadas (data/hora de agora, `title` = nota onde vai entrar)."""
    return _check_result(connections.render_template(template_id, title))


@router.post("/templates", status_code=201)
def save_template(body: SaveTemplateBody):
    """Guardar uma cópia da nota como modelo."""
    return _check_result(connections.save_as_template(body.note_id, body.name, undo=True))


# ── Busca ─────────────────────────────────────────────────────────────────────

@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(20, ge=1, le=50), space: Space = _SPACE_Q):
    """Busca por texto (ignora acento), com trecho destacado."""
    return _check_result(notes.search_notes(q, limit=limit, space=space))


# ── IA da Kurisu (fatia 6) ──────────────────────────────────────────────────────────────────────────────────

class AskBody(BaseModel):
    """Corpo da pergunta às notas (3 a 600 caracteres)."""
    question: str = Field(..., min_length=3, max_length=600)


class AiAcceptBody(BaseModel):
    """O que o usuário aceitou: ``summary`` → texto; ``links`` → ids de notas; ``tags`` → tags; ``tasks`` → ``{title, due}``."""
    base_hash: str = Field("", max_length=64)
    text: Optional[str] = Field(None, max_length=4000)
    items: list = Field(default_factory=list, max_length=20)


AiAction = Literal["summary", "links", "tags", "tasks"]


@router.post("/ask")
def ask(body: AskBody, space: Space = _SPACE_Q):
    """Pergunta às notas: resposta com citações que abrem as notas de origem, ou ``found: false`` (não inventa)."""
    return _check_result(ai.ask(body.question, space=space))


@router.post("/notes/{note_id}/ai/{action}")
def ai_propose(note_id: str, action: AiAction):
    """Proposta da IA para a nota (resumo, links, tags ou tarefas). **Não grava nada.**"""
    return _check_result(ai.propose(note_id, action))


@router.post("/notes/{note_id}/ai/{action}/accept")
def ai_accept(note_id: str, action: AiAction, body: AiAcceptBody):
    """Aplicar o que o usuário aceitou: escreve na nota (hash velho = ``status: conflict``) ou cria as tarefas na Kaguya."""
    # Resumo recebe texto livre; links, tags e tarefas recebem a lista de itens aprovados.
    items = body.text if action == "summary" else body.items
    return _check_result(ai.accept(note_id, action, items or "", base_hash=body.base_hash, undo=True))


# ── Notas ligadas a itens dos agentes (fatia 3) ────────────────────────────────────────────────────────────

@router.get("/notes/{note_id}/entity")
def note_entity(note_id: str):
    """A que item de agente a nota pertence (faixa do item) e o último resultado da sincronização; ``entity: null`` se é nota comum."""
    return _check_result(entities.get_entity_of_note(note_id))


@router.post("/notes/{note_id}/entity")
def link_note_entity(note_id: str, body: LinkEntityBody):
    """Ligar uma nota já existente (criada à mão) a um item de agente, sem duplicar a nota."""
    return _check_result(entities.link_note_to_item(note_id, body.agent, body.entity_type, body.entity_id, undo=True))


@router.get("/items/{agent}/{entity_type}/{entity_id}/mentions")
def item_mentions(agent: str, entity_type: str, entity_id: str):
    """Notas do Caderno que citam o item (por ``/ref`` ou ``[[link]]``), fora a própria nota do item."""
    return _check_result(entities.item_mentions(agent, entity_type, entity_id))


@router.get("/items/{agent}/{entity_type}/{entity_id}/note")
def item_note(agent: str, entity_type: str, entity_id: str):
    """A nota ligada ao item, ou ``note: null`` se ele ainda não tem. Não cria nada."""
    return _check_result(entities.get_item_note(agent, entity_type, entity_id))


@router.post("/items/{agent}/{entity_type}/{entity_id}/note")
def open_item_note(agent: str, entity_type: str, entity_id: str):
    """"Abrir no Caderno": devolve a nota do item, criando-a (com o que o agente já guarda) se ainda não existir."""
    return _check_result(entities.ensure_item_note(agent, entity_type, entity_id))


@router.get("/items/{agent}/{entity_type}/{entity_id}/text")
def item_text(agent: str, entity_type: str, entity_id: str,
              section: Literal["resenha", "sessao", "anotacoes"] = Query(...), date: Optional[str] = Query(None, max_length=10)):
    """Texto de uma seção da nota do item e o hash dele (``base_hash`` da próxima escrita). Sem nota ainda: texto vazio."""
    return _check_result(entities.read_item_text(agent, entity_type, entity_id, section, date))


@router.put("/items/{agent}/{entity_type}/{entity_id}/section")
def write_item_section(agent: str, entity_type: str, entity_id: str, body: SectionBody):
    """Escrever uma seção (cria a nota se preciso) e refletir no agente. Hash divergente vira cópia de conflito (HTTP 200)."""
    return _check_result(entities.write_section(agent, entity_type, entity_id, body.section, body.text,
                                                base_hash=body.base_hash, date=body.date))


# ── Anexos (fatia 4): imagem e PDF no GCS, servidos só com sessão ───────────────────────────────────────────────

@router.post("/attachments", status_code=201)
def upload_attachment(file: UploadFile = File(...), private: bool = Query(False)):
    """Guardar uma imagem ou PDF (até 20 MB). ``private`` = nunca sai da Makima. O mesmo conteúdo enviado de novo devolve o anexo que já existe."""
    data = file.file.read(attachments.MAX_BYTES + 1)   # lê um byte a mais: é o que revela "passou do limite"
    return _check_result(attachments.store(data, file.filename, private))["attachment"]


def _serve(result: dict) -> Response:
    """Transforma o resultado de um anexo em resposta HTTP (404 se não achou, 503 se o armazenamento falhou)."""
    if result.get("status") == "error":
        raise HTTPException(status_code=404 if "não encontrado" in result.get("message", "") else 503, detail=result["message"])
    meta = result["attachment"]
    return Response(
        content=result["data"], media_type=meta["mime"],
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",   # o conteúdo de um anexo nunca muda
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


@router.get("/attachments/by-path")
def attachment_by_path(path: str = Query(..., min_length=1, max_length=400)):
    """O arquivo de ``![[anexos/x.png]]`` pelo caminho que está no texto."""
    return _serve(attachments.read(path=path))


@router.get("/attachments/{attachment_id}")
def attachment_by_id(attachment_id: str):
    """Serve um anexo pelo id (só com sessão)."""
    return _serve(attachments.read(attachment_id=attachment_id))


# ── Espelho Git (fatia 5): as notas como arquivos .md num repositório GitHub, nos dois sentidos ────────────────

class SyncConnectBody(BaseModel):
    """Corpo para ligar ou desligar o espelho Git."""
    enabled: bool = True


@router.get("/sync")
def sync_status():
    """Estado do espelho: configurado no servidor?, conectado?, último sync, último erro, quantas notas esperam."""
    return _check_result(git_sync.status())


@router.get("/sync/preview")
def sync_preview():
    """Prévia, só leitura: o que um ciclo faria agora (importar, enviar, trazer, mesclar…). Consulta o GitHub, mas não grava nada."""
    return _check_result(git_sync.preview())


class MergeRestoreBody(BaseModel):
    """Corpo para escolher qual versão de uma mescla da IA voltar: Caderno (``ours``) ou Obsidian (``theirs``)."""
    side: Literal["ours", "theirs"]   # ours = versão do Caderno, theirs = versão do Obsidian


@router.post("/sync/merges/{merge_id}/restore")
def sync_merge_restore(merge_id: int, body: MergeRestoreBody):
    """Volta a nota a uma das duas versões de antes da mescla por IA; o próximo ciclo a envia ao repositório."""
    return _check_result(git_sync.restore_merge(merge_id, body.side))


@router.post("/sync/connect")
def sync_connect(body: SyncConnectBody):
    """Liga (confere o acesso ao repositório e diz quantas notas ele já tem) ou desliga o espelho."""
    return _check_result(git_sync.connect(body.enabled))


@router.post("/sync/run", status_code=202)
def sync_run(background: BackgroundTasks):
    """"Sincronizar agora": dispara um ciclo em segundo plano (a 1ª vez pode demorar); a tela acompanha por ``GET /sync``."""
    # Valida pré-condições antes de enfileirar em background; se já houver sync rodando, evita fila duplicada.
    st = git_sync.status()
    if not st["configured"]:
        raise HTTPException(status_code=400, detail=f"Falta configurar o servidor: {', '.join(st['missing'])}.")
    if not st["enabled"]:
        raise HTTPException(status_code=400, detail="O espelho Git não está conectado.")
    if st["running"]:
        return {"status": "busy", "message": "Já existe uma sincronização em andamento."}
    background.add_task(git_sync.run)
    return {"status": "started"}


@router.get("/quick")
def quick(q: str = Query("", max_length=200), limit: int = Query(20, ge=1, le=50), space: Space = _SPACE_Q):
    """Seletor rápido (Ctrl+O): notas por título."""
    return _check_result(notes.quick_find(q, limit=limit, space=space))


# ── RAG local (spec 085): painel do índice, desempenho e Raio-X ────────────────────────────────────────────

class RagInspectBody(BaseModel):
    """Corpo para inspecionar a busca do RAG com uma pergunta (e filtros opcionais)."""
    query: str = Field(..., min_length=2, max_length=1000)
    corpus: Optional[Literal["biblioteca", "operacional"]] = None
    tema: Optional[str] = Field(None, max_length=80)
    limite: int = Field(10, ge=1, le=30)


@router.get("/rag/status")
def rag_status() -> dict:
    """Estado do índice: backend, modelo, saúde do makima-embed, totais por domínio e últimos ciclos."""
    return rag_metrics.painel_status()


@router.post("/rag/sync", status_code=202)
def rag_sync(background: BackgroundTasks, full: bool = False) -> dict:
    """Disparar um ciclo de sincronização em segundo plano (o advisory lock impede dois ao mesmo tempo)."""
    background.add_task(rag_indexer.sync, trigger="manual", full=full)
    return {"status": "iniciado", "full": full}


@router.post("/rag/inspect")
def rag_inspect(body: RagInspectBody) -> dict:
    """Raio-X: a busca crua (sem piso de relevância) com os scores de cada ramo, para entender por que algo apareceu."""
    # Sem corpus especificado, consulta os dois corpora e trunca cada trecho para o payload do Raio-X.
    corpora = (body.corpus,) if body.corpus else ("biblioteca", "operacional")
    r = rag_search.buscar(body.query, corpora=corpora, tema=body.tema, limite=body.limite, aplicar_piso=False)
    return {"status": r["status"], "motor": r.get("motor"), "embed_ms": r.get("embed_ms"), "db_ms": r.get("db_ms"),
            "trechos": [{k: t[k] for k in ("fonte", "uri", "header", "section", "domain", "subdomain", "corpus", "score", "scores", "tema", "tags")}
                        | {"texto": t["texto"][:600]} for t in r["trechos"]]}


@router.get("/rag/performance")
def rag_performance(dias: int = Query(14, ge=1, le=90)) -> dict:
    """Série diária de latência/qualidade por consumidor + as últimas avaliações das perguntas-ouro."""
    return rag_metrics.painel_desempenho(dias)


@router.post("/rag/eval", status_code=202)
def rag_eval(background: BackgroundTasks) -> dict:
    """Rodar as perguntas-ouro em segundo plano e gravar o resultado em `rag_eval_runs`."""
    background.add_task(rag_metrics.executar_avaliacao, trigger="manual")
    return {"status": "iniciado"}
