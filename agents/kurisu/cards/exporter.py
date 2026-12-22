"""Exportador dos cards da Kurisu (spec 089, T045): ``.apkg``, ``.colpkg``, CSV e JSON. Nada fica preso aqui.

O pacote do Anki sai no formato *legacy* (``collection.anki21``, schema 11, manifesto de mídia em JSON), que o
Anki Desktop, o AnkiDroid e o nosso :mod:`~agents.kurisu.cards.importer` abrem. Só lê o banco: não muda nada.

* Card emprestado a um baralho filtrado sai no baralho de origem.
* ``kurisu_notes`` vai num campo extra «Kurisu Notes», que a reimportação devolve ao lugar.
* Card e nota apagados não saem; revisões desfeitas também não.

Usage:
    >>> from agents.kurisu.cards import exporter
    >>> exporter.export_package(1)["path"]  # doctest: +SKIP
"""

from __future__ import annotations

import csv
import html
import json
import logging
import os
import sqlite3
import tempfile
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from agents.kurisu.cards import importer, media, templates, tools
from agents.kurisu.cards import schema as cards_schema

logger = logging.getLogger(__name__)

SP = ZoneInfo("America/Sao_Paulo")

_DECK_ID_BASE = 1_500_000_000_000  # ids de baralho/preset no formato do Anki (parecem milissegundos)
_QUEUE_CODES = {"suspended": -1, "sched_buried": -2, "user_buried": -3}
_REVLOG_TYPES = {"learn": 0, "review": 1, "relearn": 2, "filtered": 3, "manual": 4}
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")  # início que planilha trata como fórmula

# Esquema 11 do Anki (o mínimo que o Anki exige para abrir e atualizar a coleção).
_SCHEMA = """
CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null,
    ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null,
    models text not null, decks text not null, dconf text not null, tags text not null);
CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null,
    usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null,
    flags integer not null, data text not null);
CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null,
    mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null,
    ivl integer not null, factor integer not null, reps integer not null, lapses integer not null,
    left integer not null, odue integer not null, odid integer not null, flags integer not null, data text not null);
CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null,
    ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null,
    type integer not null);
CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
CREATE INDEX ix_notes_usn on notes (usn);
CREATE INDEX ix_cards_usn on cards (usn);
CREATE INDEX ix_revlog_usn on revlog (usn);
CREATE INDEX ix_cards_nid on cards (nid);
CREATE INDEX ix_cards_sched on cards (did, queue, due);
CREATE INDEX ix_revlog_cid on revlog (cid);
CREATE INDEX ix_notes_csum on notes (csum);
"""


# ── leitura ───────────────────────────────────────────────────────────────────────────────────────────────────

def _load(deck_id: int | None) -> dict:
    """Ler, numa foto só do banco, tudo que vai para o arquivo (``deck_id=None`` = coleção inteira)."""
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("SELECT * FROM anki_decks WHERE deleted_at IS NULL ORDER BY name")
        decks = {d["id"]: dict(d) for d in cur.fetchall()}
        root = None
        if deck_id is not None:
            root = decks.get(deck_id)
            if not root:
                raise tools._Fail("Baralho não encontrado.", "not_found")  # noqa: SLF001
        wanted = [i for i, d in decks.items()
                  if root is None or d["id"] == deck_id or d["name"].startswith(root["name"] + "::")]
        cur.execute(
            "SELECT c.*, COALESCE(c.orig_deck_id, c.deck_id) AS home_id FROM anki_cards c JOIN anki_notes n"
            " ON n.id = c.note_id WHERE c.deleted_at IS NULL AND n.deleted_at IS NULL"
            " AND (COALESCE(c.orig_deck_id, c.deck_id) = ANY(%s) OR c.deck_id = ANY(%s)) ORDER BY c.id",
            (wanted, wanted))
        cards = [dict(c) for c in cur.fetchall()]
        cur.execute("SELECT * FROM anki_notes WHERE id = ANY(%s) ORDER BY id", ([c["note_id"] for c in cards],))
        notes = [dict(n) for n in cur.fetchall()]
        cur.execute("SELECT * FROM anki_notetypes WHERE id = ANY(%s) ORDER BY id", ([n["notetype_id"] for n in notes],))
        notetypes = [dict(t) for t in cur.fetchall()]
        cur.execute("SELECT * FROM anki_revlog WHERE card_id = ANY(%s) AND undone_at IS NULL ORDER BY reviewed_at, id",
                    ([c["id"] for c in cards],))
        revlog = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT * FROM anki_deck_presets")
        presets = {p["id"]: dict(p) for p in cur.fetchall()}
        cur.execute("SELECT m.*, l.note_id FROM anki_media m LEFT JOIN anki_note_media l ON l.media_id = m.id")
        rows = cur.fetchall()
    # Baralhos que aparecem no arquivo: os pedidos e a casa de cada card (nunca o filtrado), mais os pais.
    used = {c["home_id"] for c in cards} | {i for i in wanted if not decks[i]["is_filtered"]}
    names = {decks[i]["name"] for i in used if i in decks}
    names |= {"::".join(n.split("::")[:k]) for n in names for k in range(1, len(n.split("::")))}
    catalog = {r["filename"]: dict(r) for r in rows}
    linked = {r["filename"] for r in rows if r["note_id"] in {n["id"] for n in notes}}
    return {"root": root, "decks": [d for d in decks.values() if d["name"] in names], "cards": cards, "notes": notes,
            "notetypes": notetypes, "revlog": revlog, "presets": presets, "catalog": catalog, "linked": linked}


def _media_names(data: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """``(mídias a levar, referências sem arquivo)`` das notas e dos modelos exportados."""
    referenced: set[str] = set()
    for note in data["notes"]:
        for found in templates.list_media_of_fields(note["fields"]).values():
            referenced.update(found["audio"] + found["images"])
    # Fontes e imagens do modelo (CSS ``url(_x)``): procura o nome de cada arquivo do catálogo no texto.
    text = " ".join(t["css"] + json.dumps(t["templates"], ensure_ascii=False) for t in data["notetypes"])
    in_models = {name for name in data["catalog"] if name in text}
    wanted = (referenced | in_models | data["linked"]) & set(data["catalog"])
    return sorted(wanted), sorted(referenced - set(data["catalog"]))


# ── montagem da coleção do Anki ───────────────────────────────────────────────────────────────────────────────

def _mid(notetype: Mapping[str, Any]) -> int:
    """Id do tipo de nota no pacote (os nativos e os criados aqui ganham faixas que o importador reconhece)."""
    anki_mid = notetype["anki_mid"]
    if anki_mid is None:
        return importer.USER_MID_BASE + notetype["id"]
    return anki_mid if anki_mid > 0 else importer.NATIVE_MID_BASE - anki_mid


def _unique(wanted: int, taken: set[int]) -> int:
    """Id do Anki (instante em milissegundos) sem repetir."""
    while wanted in taken:
        wanted += 1
    taken.add(wanted)
    return wanted


def _millis(moment: datetime) -> int:
    """Instante em milissegundos desde 1970."""
    return int(moment.timestamp() * 1000)


def _model(notetype: Mapping[str, Any], with_notes: bool, now: int) -> dict:
    """Tipo de nota no formato ``col.models``."""
    def field(ord_: int, spec: Mapping[str, Any], description: str = "") -> dict:
        return {"name": spec["name"], "ord": ord_, "sticky": bool(spec.get("sticky")), "rtl": bool(spec.get("rtl")),
                "font": "Arial", "size": 20, "description": description, "media": []}

    fields = [field(i, f) for i, f in enumerate(notetype["fields"])]
    if with_notes:
        fields.append(field(len(fields), {"name": importer.KURISU_FIELD}, importer.KURISU_MARK))
    return {
        "id": _mid(notetype), "name": notetype["name"], "type": 0 if notetype["kind"] == "standard" else 1,
        "mod": now, "usn": -1, "sortf": notetype["sort_field_idx"], "did": 1, "flds": fields,
        "tmpls": [{"name": t["name"], "ord": i, "qfmt": t["qfmt"], "afmt": t["afmt"], "did": None, "bqfmt": "",
                   "bafmt": "", "bfont": "", "bsize": 0} for i, t in enumerate(notetype["templates"])],
        "css": notetype["css"], "latexPre": "", "latexPost": "", "latexsvg": False, "req": [], "tags": [], "vers": [],
    }


def _deck_entry(deck_id: int, name: str, conf: int, description: str, now: int) -> dict:
    """Baralho no formato ``col.decks``."""
    return {"id": deck_id, "name": name, "mod": now, "usn": -1, "desc": description, "dyn": 0, "conf": conf,
            "collapsed": False, "browserCollapsed": False, "extendNew": 0, "extendRev": 0,
            "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0]}


def _deck_config(config_id: int, preset: Mapping[str, Any], now: int) -> dict:
    """Preset no formato ``col.dconf``."""
    return {
        "id": config_id, "name": preset["name"], "mod": now, "usn": -1, "maxTaken": 60, "autoplay": preset["autoplay_audio"],
        "timer": 0, "replayq": True, "dyn": False,
        "new": {"delays": [s / 60 for s in preset["learning_steps_sec"]], "perDay": preset["new_per_day"],
                "ints": [1, 4, 0], "initialFactor": 2500, "order": 1, "bury": preset["bury_new_siblings"]},
        "rev": {"perDay": preset["reviews_per_day"], "ease4": 1.3, "ivlFct": 1, "maxIvl": preset["max_interval_days"],
                "bury": preset["bury_review_siblings"], "hardFactor": 1.2},
        "lapse": {"delays": [s / 60 for s in preset["relearning_steps_sec"]], "mult": 0, "minInt": 1,
                  "leechFails": preset["leech_threshold"], "leechAction": 0 if preset["leech_action"] == "suspend" else 1},
    }


def _schedule(card: Mapping[str, Any], crt_day: date, position: int) -> dict:
    """Colunas de agendamento do Anki (``type``, ``queue``, ``due``, ``ivl``...) a partir do nosso card."""
    queue = card["queue"]
    real = queue
    if queue in _QUEUE_CODES:  # suspenso/enterrado: ``prev_queue`` diz em que fila ele estava
        real = (card["prev_queue"] or "new").split(":")[-1]
        if real not in ("new", "learn", "review", "day_learn"):
            real = "review" if card["stability"] else "new"
    due_at = card["due_at"]
    # Antes das 04:00 ainda é o dia de estudo anterior (o importador devolve o vencimento às 04:00).
    day = ((due_at.astimezone(SP) - timedelta(hours=4)).date() - crt_day).days if due_at else 0
    relearning = 3 if card["lapses"] else 1
    learning_ivl = round(card["interval_days"])  # quem reaprende guarda o intervalo, como no Anki
    if real == "review":
        out = {"type": 2, "queue": 2, "due": day, "ivl": max(1, round(card["interval_days"]))}
    elif real == "learn":
        out = {"type": relearning, "queue": 1, "due": int(due_at.timestamp()) if due_at else 0, "ivl": learning_ivl}
    elif real == "day_learn":
        out = {"type": relearning, "queue": 3, "due": day, "ivl": learning_ivl}
    else:
        out = {"type": 0, "queue": 0, "due": position, "ivl": 0}
    out["queue"] = _QUEUE_CODES.get(queue, out["queue"])
    memory = {"s": card["stability"], "d": card["difficulty"]} if card["stability"] else {}
    if card["last_review_at"]:  # o Anki FSRS usa o instante da última revisão
        memory["lrt"] = int(card["last_review_at"].timestamp())
    if card["step_index"]:  # chave só nossa (o Anki ignora): em que passo de aprendizado o card está
        memory["ks"] = card["step_index"]
    return {**out, "factor": int(card["legacy_ease"] * 1000), "reps": card["reps"], "lapses": card["lapses"],
            "data": json.dumps(memory)}


def _write_collection(path: Path, data: Mapping[str, Any], scheduling: bool) -> None:
    """Gravar o SQLite ``collection.anki21``."""
    now_ms = int(time.time() * 1000)
    now = now_ms // 1000
    moments = [c["created_at"] for c in data["cards"]] + [c["due_at"] for c in data["cards"] if c["due_at"]]
    first = min(moments).astimezone(SP) if moments else datetime.now(SP)
    # A contagem de dias do Anki começa às 04:00 (virada do dia) do primeiro instante exportado.
    crt_day = first.date() - timedelta(days=1)
    crt = int(datetime(crt_day.year, crt_day.month, crt_day.day, 4, tzinfo=SP).timestamp())

    with_notes = {n["notetype_id"] for n in data["notes"] if n["kurisu_notes"]}
    models = {str(_mid(t)): _model(t, t["id"] in with_notes, now) for t in data["notetypes"]}
    deck_ids = {d["id"]: _DECK_ID_BASE + d["id"] for d in data["decks"]}
    decks = {"1": _deck_entry(1, "Default", 1, "", now)}
    dconf: dict[str, dict] = {}
    for deck in data["decks"]:
        preset = data["presets"][deck["preset_id"]]
        conf = _DECK_ID_BASE + preset["id"]
        dconf[str(conf)] = _deck_config(conf, preset, now)
        decks[str(deck_ids[deck["id"]])] = _deck_entry(deck_ids[deck["id"]], deck["name"], conf,
                                                       deck["description_md"], now)
    default = next(iter(data["presets"].values()))
    dconf["1"] = _deck_config(1, {**default, "name": "Default"}, now)
    conf = {"activeDecks": [1], "curDeck": 1, "newSpread": 0, "collapseTime": 1200, "timeLim": 0, "estTimes": True,
            "dueCounts": True, "curModel": next(iter(models), "1"), "nextPos": len(data["cards"]) + 1,
            "sortType": "noteFld", "sortBackwards": False, "addToCur": True, "schedVer": 2}

    taken: set[int] = set()
    note_ids = {n["id"]: _unique(_millis(n["created_at"]), taken) for n in data["notes"]}
    taken = set()
    card_ids = {c["id"]: _unique(_millis(c["created_at"]), taken) for c in data["cards"]}
    by_type = {t["id"]: t for t in data["notetypes"]}

    conn = sqlite3.connect(path)
    try:
        conn.executescript(_SCHEMA)
        conn.execute("INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, -1, 0, ?, ?, ?, ?, '{}')",
                     (crt, now_ms, now_ms, json.dumps(conf), json.dumps(models), json.dumps(decks), json.dumps(dconf)))
        for note in data["notes"]:
            notetype = by_type[note["notetype_id"]]
            values = [str(note["fields"].get(f["name"], "")) for f in notetype["fields"]]
            if notetype["id"] in with_notes:
                values.append(html.escape(note["kurisu_notes"], quote=False).replace("\n", "<br>"))
            tags = f" {' '.join(note['tags'])} " if note["tags"] else ""
            conn.execute("INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
                         (note_ids[note["id"]], note["guid"], _mid(notetype), int(note["updated_at"].timestamp()), tags,
                          "\x1f".join(values), note["sort_field"], note["checksum"]))
        in_queue_order = sorted(data["cards"], key=lambda c: (c["due_order"], c["id"]))  # ordem dos novos
        for position, card in enumerate(in_queue_order, start=1):
            state = (_schedule(card, crt_day, position) if scheduling else
                     {"type": 0, "queue": 0, "due": position, "ivl": 0, "factor": 0, "reps": 0, "lapses": 0, "data": "{}"})
            conn.execute("INSERT INTO cards VALUES (?, ?, ?, ?, ?, -1, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?)",
                         (card_ids[card["id"]], note_ids[card["note_id"]], deck_ids.get(card["home_id"], 1),
                          card["template_ord"], int(card["updated_at"].timestamp()), state["type"], state["queue"],
                          state["due"], state["ivl"], state["factor"], state["reps"], state["lapses"], card["flag"],
                          state["data"]))
        if scheduling:
            taken = set()
            for log in data["revlog"]:
                # Intervalo do Anki: positivo em dias, negativo em segundos.
                ivl, last = (round(v) if v >= 1 else -round(v * 86400)
                             for v in (log["interval_days"], log["last_interval_days"]))
                conn.execute("INSERT INTO revlog VALUES (?, ?, -1, ?, ?, ?, 0, ?, ?)",
                             (_unique(_millis(log["reviewed_at"]), taken), card_ids[log["card_id"]], log["rating"],
                              ivl, last, log["duration_ms"], _REVLOG_TYPES[log["review_type"]]))
        conn.commit()
    finally:
        conn.close()


# ── arquivos de saída ─────────────────────────────────────────────────────────────────────────────────────────

def _new_file(suffix: str) -> Path:
    """Criar um arquivo temporário privado e varrer exportações esquecidas há mais de 30 minutos."""
    folder = Path(tempfile.gettempdir()) / "kurisu_cards_export"
    folder.mkdir(mode=0o700, exist_ok=True)
    for old in folder.iterdir():
        try:
            if time.time() - old.stat().st_mtime > importer.IMPORT_TTL_SECONDS:
                old.unlink()
        except FileNotFoundError:  # outro pedido apagou primeiro
            continue
    handle, path = tempfile.mkstemp(dir=folder, suffix=suffix)
    os.close(handle)
    return Path(path)


def discard(path: str) -> None:
    """Apagar o arquivo temporário depois de entregue."""
    Path(path).unlink(missing_ok=True)


def _filename(root: Mapping[str, Any] | None, extension: str) -> str:
    """Nome sugerido para o download (sem caracteres que o sistema de arquivos recusa)."""
    name = root["name"].replace("::", " - ") if root else "kurisu-colecao"
    clean = "".join("_" if c in '\\/:*?"<>|' or ord(c) < 32 else c for c in name).strip(" .")
    return f"{clean[:100] or 'baralho'}.{extension}"


def _done(path: Path, root: Mapping[str, Any] | None, extension: str, data: Mapping[str, Any],
          warnings: list[str]) -> dict:
    """Resposta padrão de uma exportação."""
    return {"status": "ok", "path": str(path), "filename": _filename(root, extension), "notes": len(data["notes"]),
            "cards": len(data["cards"]), "warnings": warnings}


def export_package(deck_id: int | None, scheduling: bool = True) -> dict:
    """Gerar ``.apkg`` (um baralho e os filhos) ou ``.colpkg`` (tudo, com ``deck_id=None``).

    Args:
        deck_id: Baralho, ou ``None`` para a coleção inteira.
        scheduling: ``False`` leva só o conteúdo (todos os cards novos, sem histórico).

    Returns:
        ``{"status": "ok", "path", "filename", "notes", "cards", "warnings"}`` ou erro. Quem chama apaga ``path``
        com :func:`discard`.
    """
    path: Path | None = None
    try:
        data = _load(deck_id)
        names, missing = _media_names(data)
        warnings = [f"Mídia citada e não encontrada: {n}" for n in missing]
        if sum(data["catalog"][n]["size_bytes"] for n in names) > importer.MAX_PACKAGE_BYTES:
            return tools._err("As mídias passam do tamanho máximo de um pacote. Exporte um baralho por vez.")  # noqa: SLF001
        extension = "apkg" if deck_id is not None else "colpkg"
        path = _new_file("." + extension)
        with tempfile.TemporaryDirectory(prefix="kurisu_cards_exp_") as work:
            _write_collection(Path(work) / "collection.anki21", data, scheduling)
            manifest: dict[str, str] = {}
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as package:
                package.write(Path(work) / "collection.anki21", "collection.anki21", zipfile.ZIP_DEFLATED)
                for name in names:  # um arquivo por vez, para não segurar tudo na memória
                    try:
                        blob = media.get_storage().get(data["catalog"][name]["gcs_key"])
                    except KeyError:
                        warnings.append(f"Mídia citada e não encontrada: {name}")
                        continue
                    package.writestr(str(len(manifest)), blob)
                    manifest[str(len(manifest))] = name
                package.writestr("media", json.dumps(manifest, ensure_ascii=False))
        return _done(path, data["root"], extension, data, warnings)
    except cards_schema.SchemaLockTimeout:
        # Falha passageira do banco: sobe para virar 503 (o arquivo pela metade é apagado antes).
        if path:
            discard(str(path))
        raise
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    except Exception:  # noqa: BLE001 — nunca vazar detalhe interno; o arquivo pela metade é apagado
        logger.exception("Cards: falha ao exportar pacote.")
        if path:
            discard(str(path))
        return tools._err("Não foi possível exportar agora. Nada foi alterado; tente de novo.")  # noqa: SLF001


def _cell(value: str) -> str:
    """Impedir que uma célula vire fórmula ao abrir o CSV numa planilha (um espaço não muda o HTML do card)."""
    return " " + value if value.startswith(_FORMULA_STARTS) else value


def export_csv(deck_id: int) -> dict:
    """CSV (uma linha por nota) com os diretivos que o Anki e o nosso importador entendem.

    Args:
        deck_id: Baralho (com os filhos).

    Returns:
        Como :func:`export_package`.
    """
    try:
        data = _load(deck_id)
        types = {t["id"]: t for t in data["notetypes"]}
        columns = list(dict.fromkeys(f["name"] for t in data["notetypes"] for f in t["fields"]))
        deck_names = {d["id"]: d["name"] for d in data["decks"]}
        home = {c["note_id"]: deck_names.get(c["home_id"], "") for c in reversed(data["cards"])}
        path = _new_file(".csv")
        with open(path, "w", encoding="utf-8", newline="") as out:
            out.write("#separator:comma\n#html:true\n")
            writer = csv.writer(out)
            writer.writerow(["guid", "tipo", "baralho", *[_cell(c) for c in columns], importer.KURISU_FIELD, "etiquetas"])
            for note in data["notes"]:
                values = [note["guid"], types[note["notetype_id"]]["name"], home.get(note["id"], ""),
                          *[str(note["fields"].get(c, "")) for c in columns], note["kurisu_notes"],
                          " ".join(note["tags"])]
                writer.writerow([_cell(v) for v in values])
        return _done(path, data["root"], "csv", data, [])
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def export_json(deck_id: int) -> dict:
    """JSON completo do baralho: baralhos, tipos de nota, notas, cards, histórico e nomes das mídias.

    Args:
        deck_id: Baralho (com os filhos).

    Returns:
        Como :func:`export_package`.
    """
    try:
        data = _load(deck_id)
        names, missing = _media_names(data)
        payload = {"version": 1, "media": names,
                   **{key: data[key] for key in ("decks", "notetypes", "notes", "cards", "revlog")}}
        # ``state_before_json`` é controle interno do Desfazer, não faz parte do conteúdo.
        payload["revlog"] = [{k: v for k, v in r.items() if k != "state_before_json"} for r in data["revlog"]]
        path = _new_file(".json")
        path.write_text(json.dumps(tools._ser(payload), ensure_ascii=False), "utf-8")  # noqa: SLF001
        return _done(path, data["root"], "json", data, [f"Mídia citada e não encontrada: {n}" for n in missing])
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
