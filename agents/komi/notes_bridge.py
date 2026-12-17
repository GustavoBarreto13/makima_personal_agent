"""Ponte Komi ↔ Caderno da Kurisu (spec 080, fatia 3c).

A nota ``Pessoas/<Nome>.md`` guarda as **anotações ativas** da pessoa (``person_notes``) como uma lista em
``## Anotações``; a tabela continua sendo o espelho que a Komi, o Hermes e o webapp leem. Quem faz as duas direções é
``agents/kurisu/notes/entities.py``; este módulo só sabe ler e gravar o lado da Komi, recebendo o cursor da transação
da nota (mesmo banco).

Diferente dos outros agentes (um texto corrido), as anotações são **uma lista com tipo e espaço**. O formato:

    ## Anotações

    ### Presentes
    - livro de orquídeas
    - (trabalho) caneca da firma      ← só quando o espaço da anotação foge do padrão da pessoa

    ### Gosta
    - café sem açúcar

Títulos de bloco: ``Presentes``, ``Gosta``, ``Não gosta``, ``Notas`` (= ``presente``/``gosta``/``nao_gosta``/``nota``).

Regras (FR-022 — a nota nunca apaga do agente):
  - Só as anotações **ativas** aparecem na nota; sugestões da IA e descartadas ficam só na Komi.
  - Nota → Komi: item novo vira anotação ativa; item que já existe (ativa, sugerida ou descartada) é reativado e
    ajustado (tipo/espaço pelo bloco e pelo marcador); **nada é apagado** porque sumiu da nota.
  - Texto editado na nota vira uma anotação nova (a antiga continua na Komi e volta à nota no próximo push) — apague a
    antiga pela aba Anotações da pessoa.
  - Komi → nota: acrescenta o que falta e **preserva** qualquer outro texto da seção (parágrafos livres, listas
    aninhadas). Anotação editada/apagada na Komi tem a linha antiga retirada da nota (``forget_note``).

Usage:
    >>> from agents.komi import notes_bridge
    >>> notes_bridge.push_person(person_id)        # depois de gravar uma anotação na Komi
    >>> notes_bridge.forget_note(person_id, "texto antigo")   # depois de apagar/editar
"""

from __future__ import annotations

import logging
import re

from agents.komi import naming
from agents.kurisu.notes import vault_layout
from agents.kurisu.notes.sections import ParsedItemNote

logger = logging.getLogger(__name__)

AGENT = "komi"
TYPE = "person"
FOLDER = vault_layout.folder("pessoas")   # KURISU_FOLDER_PESSOAS (padrão "Pessoas")
WITH_REVIEW_SECTION = False     # uma pessoa não tem "resenha"
WITH_NOTES_SECTION = True       # a nota nasce com o cartão de anotações
GENERATED_CARDS = {"interacoes": "interactions"}   # cartão só de IDA: a Komi escreve (contatos), a nota mostra; nunca é lido de volta
CARD_KEYS = ("anotacoes",)      # a lista de anotações é um cartão `> [!anotacoes]` (arrastável); seção `## Anotações` antiga ainda é lida

KINDS = ("presente", "gosta", "nao_gosta", "nota")
HEADINGS = {"presente": "Presentes", "gosta": "Gosta", "nao_gosta": "Não gosta", "nota": "Notas"}
_KIND_OF_HEADING = {naming.norm(h): k for k, h in HEADINGS.items()} | {"presente": "presente", "nota": "nota"}
_MARKS = {"work": "(trabalho)", "personal": "(pessoal)"}
_MARK_RE = re.compile(r"^\((trabalho|pessoal)\)\s*", re.IGNORECASE)
_BULLET_RE = re.compile(r"^[-*+]\s+(?!\[[ xX]\]\s)(.+)$")      # só no nível zero; `- [ ]` é tarefa, não anotação
_HEADING_RE = re.compile(r"^###\s+(.+?)\s*#*\s*$")
_FENCE = "```"

_KIND_LABEL = {"mensagem": "mensagem", "ligacao": "ligação", "encontro": "encontro", "video": "vídeo", "outro": "contato"}
MAX_INTERACTIONS = 30

# (tipo, espaço marcado — None = o padrão da pessoa —, texto)
Item = tuple[str, "str | None", str]


# ── motor PURO (sem banco) ───────────────────────────────────────────────────────────────────────────────────


def default_space(person_context: str) -> str:
    """Espaço de uma anotação sem marcador: ``work`` para quem é só do trabalho; senão ``personal``."""
    return "work" if person_context == "work" else "personal"


def render_notes(rows: list[dict], person_context: str = "personal") -> str:
    """Texto de ``## Anotações`` a partir das anotações ativas (``kind``, ``context``, ``text``), um bloco por tipo."""
    # Só emite o marcador `(trabalho)`/`(pessoal)` quando o espaço da anotação difere do padrão da pessoa.
    base = default_space(person_context)
    blocks: list[str] = []
    for kind in KINDS:
        lines = []
        for r in rows:
            if r["kind"] != kind:
                continue
            mark = _MARKS[r["context"]] + " " if r["context"] != base else ""
            lines.append(f"- {mark}{r['text']}")
        if lines:
            blocks.append(f"### {HEADINGS[kind]}\n" + "\n".join(lines))
    return "\n\n".join(blocks)


def render_interactions(rows: list[dict]) -> str:
    """Texto do cartão ``Interações``: um item por contato (``- AAAA-MM-DD · ligação — observação``), do mais novo ao mais
    antigo, até ``MAX_INTERACTIONS``. Cartão gerado pela Komi: o que se edita na nota não volta para a Komi."""
    lines = []
    for r in rows[:MAX_INTERACTIONS]:
        text = naming.clean(r.get("note")) or ""
        lines.append(f"- {r['date']} · {_KIND_LABEL.get(r['kind'], r['kind'])}" + (f" — {text}" if text else ""))
    return "\n".join(lines)


def parse_notes(text: str | None) -> list[Item]:
    """Itens da lista: cada ``- texto`` do nível zero, com o tipo do bloco (``###``) e o espaço do marcador.

    Linhas fora de lista, itens aninhados, tarefas (``- [ ]``) e código são ignorados (ficam na nota, não sincronizam).
    Item antes de qualquer bloco, ou sob um título desconhecido, é do tipo ``nota``.
    """
    items: list[Item] = []
    kind = "nota"
    in_code = False
    for raw in (text or "").split("\n"):
        line = raw.rstrip()
        # Ignora conteúdo dentro de blocos de código cercados por ``` para não interpretar exemplos como itens.
        if line.lstrip().startswith(_FENCE):
            in_code = not in_code
            continue
        if in_code:
            continue
        head = _HEADING_RE.match(line)
        if head:
            kind = _KIND_OF_HEADING.get(naming.norm(head.group(1)), "nota")
            continue
        bullet = _BULLET_RE.match(line)
        if not bullet:
            continue
        body, space = bullet.group(1).strip(), None
        mark = _MARK_RE.match(body)
        if mark:
            space = "work" if mark.group(1).lower() == "trabalho" else "personal"
            body = body[mark.end():].strip()
        body = naming.clean(body)
        if body:
            items.append((kind, space, body))
    return items


def _bullet_text(line: str) -> str | None:
    """Texto normalizado do item de uma linha (``None`` se não for item), sem o marcador de espaço."""
    bullet = _BULLET_RE.match(line.rstrip())
    if not bullet:
        return None
    body = _MARK_RE.sub("", bullet.group(1).strip(), count=1)
    return naming.norm(naming.clean(body)) or None


def merge_notes(current: str, snap: dict) -> str:
    """``## Anotações`` atual + o que a Komi tem a mais. Só acrescenta (item que já está — em qualquer bloco — não
    muda) e preserva o resto do texto. É o ``merge_notes`` que ``entities._merge_snapshot`` chama."""
    # Coleta textos já presentes na seção (independente do bloco) para só acrescentar o que falta.
    have = {n for line in (current or "").split("\n") if (n := _bullet_text(line))}
    out = current or ""
    for kind, space, text in parse_notes(snap.get("notes")):
        if naming.norm(text) in have:
            continue
        mark = _MARKS[space] + " " if space else ""
        out = _add_bullet(out, kind, f"- {mark}{text}")
        have.add(naming.norm(text))
    return out


def _add_bullet(section: str, kind: str, bullet: str) -> str:
    """Pôr ``bullet`` no fim do bloco do tipo (criando o bloco no fim da seção se ainda não existe)."""
    lines = section.split("\n") if section else []
    start = next((i for i, ln in enumerate(lines)
                  if (m := _HEADING_RE.match(ln.rstrip())) and _KIND_OF_HEADING.get(naming.norm(m.group(1)), "nota") == kind
                  and naming.norm(m.group(1)) in _KIND_OF_HEADING), None)
    if start is None:
        head = f"### {HEADINGS[kind]}"
        return (section.rstrip("\n") + "\n\n" if section.strip() else "") + head + "\n" + bullet
    # Insere imediatamente após o último conteúdo do bloco, antes das linhas em branco que antecedem o próximo ###.
    end = next((i for i in range(start + 1, len(lines)) if _HEADING_RE.match(lines[i].rstrip())), len(lines))
    at = end
    while at > start + 1 and not lines[at - 1].strip():
        at -= 1
    lines.insert(at, bullet)
    return "\n".join(lines)


def remove_bullet(section: str, text: str) -> str:
    """Tirar da seção os itens cujo texto (sem marcador, sem acento/caixa) é ``text``; o resto fica como está."""
    alvo = naming.norm(naming.clean(text))
    if not alvo:
        return section
    kept = [ln for ln in (section or "").split("\n") if _bullet_text(ln) != alvo]
    return "\n".join(kept)


# ── lado da Komi (banco) ─────────────────────────────────────────────────────────────────────────────────────


def snapshot(cur, person_id: str) -> dict | None:
    """O que a Komi guarda da pessoa: o nome (título da nota) e as anotações ativas já no formato da nota."""
    cur.execute("SELECT name, context FROM people WHERE id = %s AND deleted = FALSE", (person_id,))
    person = cur.fetchone()
    if not person:
        return None
    # Só busca anotações com status='ativa'; sugestões e descartadas permanecem exclusivas da Komi.
    cur.execute(
        "SELECT kind, context, text FROM person_notes WHERE person_id = %s AND deleted = FALSE AND status = 'ativa' "
        "ORDER BY created_at, id",
        (person_id,),
    )
    notes = render_notes(cur.fetchall(), person["context"] or "personal")
    cur.execute(
        "SELECT kind, note, (happened_at AT TIME ZONE 'America/Sao_Paulo')::date::text AS date FROM person_interactions "
        "WHERE person_id = %s AND deleted = FALSE ORDER BY happened_at DESC, id DESC LIMIT %s",
        (person_id, MAX_INTERACTIONS),
    )
    return {
        "title": person["name"] or "Sem nome",
        "review": "",
        "sessions": None,
        "quotes": None,
        "notes": notes,
        "interactions": render_interactions([dict(r) for r in cur.fetchall()]),
    }


def has_content(snap: dict) -> bool:
    """A nota de uma pessoa só nasce quando há alguma anotação ativa."""
    return bool((snap.get("notes") or "").strip())


def apply(cur, person_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    """Gravar na Komi o que a nota diz. Item novo vira anotação ativa; item conhecido é reativado/ajustado; nunca apaga."""
    cur.execute("SELECT context FROM people WHERE id = %s AND deleted = FALSE", (person_id,))
    person = cur.fetchone()
    if not person:
        return ["A pessoa não existe mais na Komi."]
    if parsed.notes is None:
        return []
    from agents.komi.tools import _anotar_no_cursor  # noqa: PLC0415 — evita ciclo (tools importa este pacote só sob demanda)

    base = default_space(person["context"] or "personal")
    # Reconcilia por `text_norm`: cria o que não existe e reativa/ajusta tipo ou espaço do que já existe.
    cur.execute("SELECT id, kind, context, status, text_norm FROM person_notes WHERE person_id = %s AND deleted = FALSE", (person_id,))
    known = {r["text_norm"]: r for r in cur.fetchall()}
    for kind, space, text in parse_notes(parsed.notes):
        key = naming.norm(text)
        row = known.get(key)
        if row is None:
            _anotar_no_cursor(cur, person_id, text, kind=kind, context=space or base)
            known[key] = {"id": None, "kind": kind, "context": space or base, "status": "ativa", "text_norm": key}
            continue
        space = space or row["context"]       # sem marcador = não mexe no espaço (o padrão da pessoa pode ter mudado)
        if row["id"] is None:                 # repetido na própria nota, já criado acima
            continue
        if row["status"] != "ativa" or row["kind"] != kind or row["context"] != space:
            cur.execute("UPDATE person_notes SET status = 'ativa', kind = %s, context = %s, updated_at = NOW() WHERE id = %s",
                        (kind, space, row["id"]))
    return []


def push_person(person_id: str) -> None:
    """Refletir as anotações da pessoa na nota depois de uma gravação feita pela Komi (webapp, Hermes). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(person_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Komi: não consegui refletir as anotações de %s na nota do Caderno.", person_id, exc_info=True)


def forget_note(person_id: str, text: str) -> None:
    """Tirar da nota a linha de uma anotação apagada ou editada na Komi (para o próximo salvamento da nota não a
    trazer de volta). Best-effort; não cria nota."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415

        entities.rewrite_section(AGENT, TYPE, str(person_id), "anotacoes", lambda current: remove_bullet(current, text))
    except Exception:  # noqa: BLE001
        logger.warning("Komi: não consegui tirar a anotação da nota de %s.", person_id, exc_info=True)


def candidates(cur) -> list[str]:
    """Pessoas que já têm anotação ativa — o que a migração leva para o Caderno."""
    cur.execute(
        """SELECT p.id FROM people p
            WHERE p.deleted = FALSE
              AND EXISTS (SELECT 1 FROM person_notes n WHERE n.person_id = p.id AND n.deleted = FALSE AND n.status = 'ativa')
            ORDER BY p.created_at, p.id"""
    )
    return [r["id"] for r in cur.fetchall()]
