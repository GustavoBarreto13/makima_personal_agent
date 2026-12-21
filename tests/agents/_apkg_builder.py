"""Gera pacotes ``.apkg`` sintéticos (schema 11 e schema 18 + zstd + Protobuf) simulando o Kaishi 1.5k.

Usado só pelos testes de importação: nada aqui toca banco ou rede.
"""

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import zstandard

# Tag ID3v2 vazia (tamanho 0) seguida de um frame MPEG-1 Layer III válido (FF FB 90 00): passa na validação estrutural.
MPEG_FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413  # frame COMPLETO: 128 kbps, 44,1 kHz → 417 bytes
MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + MPEG_FRAME + b"\x00" * 64
WOFF2 = b"wOF2" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
# Verso com os 2 áudios (palavra e frase) e o Pitch accent, como no Kaishi.
TEMPLATE_BACK = "{{FrontSide}}<hr>{{Sentence}}{{Audio}}{{SentenceAudio}}{{Pitch}}"
CSS = "@font-face { font-family: Kaishi; src: url('_font.woff2'); } .pitch { color: red }"


def _varint(n: int) -> bytes:
    """Varint do Protobuf."""
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _field_str(number: int, value: str | bytes) -> bytes:
    """Campo length-delimited."""
    raw = value.encode() if isinstance(value, str) else value
    return _varint(number << 3 | 2) + _varint(len(raw)) + raw


def _field_int(number: int, value: int) -> bytes:
    """Campo varint."""
    return _varint(number << 3) + _varint(value)


def kaishi_notes(count: int = 3) -> list[dict]:
    """Notas no estilo Kaishi: palavra, leitura, frase com furigana, 2 áudios e pitch accent."""
    notes = []
    for i in range(count):
        notes.append({
            "id": 1000 + i, "guid": f"kaishi-{i}", "mod": 1_700_000_000, "tags": " JLPT_N5 pitch ",
            "fields": [f"食べる{i}", "たべる", "<ruby>食<rt>た</rt></ruby>べる / 食[た]べる",
                       "[sound:word_a.mp3]", "[sound:sent_b.mp3]",
                       '<span class="pitch">た↓べる</span><img src="pic.png">'],
        })
    return notes


FIELD_NAMES = ["Word", "Reading", "Sentence", "Audio", "SentenceAudio", "Pitch"]
MEDIA = {"word_a.mp3": MP3, "sent_b.mp3": MP3 + b"1", "_font.woff2": WOFF2, "pic.png": PNG}


def _populate(conn: sqlite3.Connection, notes: list[dict], mid: int, did: int, revlog: list[tuple]) -> None:
    """Cria notes/cards/revlog (iguais nos dois schemas)."""
    conn.executescript("""
        CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT, mid INTEGER, mod INTEGER, usn INTEGER, tags TEXT,
                            flds TEXT, sfld TEXT, csum INTEGER, flags INTEGER, data TEXT);
        CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER, mod INTEGER, usn INTEGER,
                            type INTEGER, queue INTEGER, due INTEGER, ivl INTEGER, factor INTEGER, reps INTEGER,
                            lapses INTEGER, left INTEGER, odue INTEGER, odid INTEGER, flags INTEGER, data TEXT);
        CREATE TABLE revlog (id INTEGER PRIMARY KEY, cid INTEGER, usn INTEGER, ease INTEGER, ivl INTEGER,
                             lastIvl INTEGER, factor INTEGER, time INTEGER, type INTEGER);
    """)
    for n in notes:
        conn.execute("INSERT INTO notes VALUES (?,?,?,?,0,?,?,?,0,0,'')",
                     (n["id"], n["guid"], mid, n["mod"], n["tags"], "\x1f".join(n["fields"]), n["fields"][0]))
        conn.execute("INSERT INTO cards VALUES (?,?,?,0,0,0,?,?,?,?,?,?,?,0,0,0,0,'')",
                     (n["id"] * 10, n["id"], did, n.get("type", 0), n.get("queue", 0), n.get("due", 1),
                      n.get("ivl", 0), n.get("factor", 0), n.get("reps", 0), n.get("lapses", 0)))
    for row in revlog:
        conn.execute("INSERT INTO revlog VALUES (?,?,0,?,?,0,2500,3000,?)", row)
    conn.commit()


def build_v11(path: Path, notes: list[dict] | None = None, revlog: list[tuple] | None = None, media: dict | None = None,
              name: str = "collection.anki21", extra_entries: dict | None = None) -> Path:
    """``.apkg`` legado: SQLite schema 11 + ``media`` JSON."""
    notes = notes if notes is not None else kaishi_notes()
    media = MEDIA if media is None else media
    db = path.with_suffix(".sqlite")
    conn = sqlite3.connect(db)
    conn.create_collation("unicase", lambda a, b: (a.lower() > b.lower()) - (a.lower() < b.lower()))
    conn.execute("CREATE TABLE col (id INTEGER PRIMARY KEY, crt INTEGER, mod INTEGER, scm INTEGER, ver INTEGER, "
                 "dty INTEGER, usn INTEGER, ls INTEGER, conf TEXT, models TEXT, decks TEXT, dconf TEXT, tags TEXT)")
    models = {"555": {"id": 555, "name": "Kaishi 1.5k", "type": 0, "sortf": 0, "css": CSS,
                      "flds": [{"name": n, "ord": i, "sticky": False, "rtl": False} for i, n in enumerate(FIELD_NAMES)],
                      "tmpls": [{"name": "Cartão 1", "ord": 0, "qfmt": "{{Word}}", "afmt": TEMPLATE_BACK}]}}
    decks = {"7": {"id": 7, "name": "Japonês::Kaishi 1.5k", "dyn": 0}}
    conn.execute("INSERT INTO col VALUES (1, 1600000000, 0, 0, 11, 0, 0, 0, '{}', ?, ?, '{}', '{}')",
                 (json.dumps(models), json.dumps(decks)))
    _populate(conn, notes, 555, 7, revlog or [])
    conn.close()
    manifest = {str(i): n for i, n in enumerate(media)}
    with zipfile.ZipFile(path, "w") as z:
        z.write(db, name)
        z.writestr("media", json.dumps(manifest))
        for i, data in enumerate(media.values()):
            z.writestr(str(i), data)
        for entry, data in (extra_entries or {}).items():
            z.writestr(entry, data)
    db.unlink()
    return path


def build_v18(path: Path, notes: list[dict] | None = None, revlog: list[tuple] | None = None, media: dict | None = None) -> Path:
    """``.apkg`` moderno: ``collection.anki21b`` (zstd, schema 18) + manifesto Protobuf zstd + mídias zstd."""
    notes = notes if notes is not None else kaishi_notes()
    media = MEDIA if media is None else media
    db = path.with_suffix(".sqlite")
    conn = sqlite3.connect(db)
    conn.create_collation("unicase", lambda a, b: (a.lower() > b.lower()) - (a.lower() < b.lower()))
    conn.executescript("""
        CREATE TABLE col (id INTEGER PRIMARY KEY, crt INTEGER, mod INTEGER, scm INTEGER, ver INTEGER, dty INTEGER,
                          usn INTEGER, ls INTEGER, conf TEXT, models TEXT, decks TEXT, dconf TEXT, tags TEXT);
        CREATE TABLE notetypes (id INTEGER PRIMARY KEY, name TEXT COLLATE unicase, mtime_secs INTEGER, usn INTEGER, config BLOB);
        CREATE TABLE fields (ntid INTEGER, ord INTEGER, name TEXT COLLATE unicase, config BLOB, PRIMARY KEY (ntid, ord));
        CREATE TABLE templates (ntid INTEGER, ord INTEGER, name TEXT COLLATE unicase, mtime_secs INTEGER, usn INTEGER,
                                config BLOB, PRIMARY KEY (ntid, ord));
        CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT COLLATE unicase, mtime_secs INTEGER, usn INTEGER, common BLOB, kind BLOB);
    """)
    conn.execute("INSERT INTO col VALUES (1, 1600000000, 0, 0, 18, 0, 0, 0, '', '', '', '', '')")
    conn.execute("INSERT INTO notetypes VALUES (555, 'Kaishi 1.5k', 0, 0, ?)", (_field_int(1, 0) + _field_int(2, 0) + _field_str(3, CSS),))
    for i, n in enumerate(FIELD_NAMES):
        conn.execute("INSERT INTO fields VALUES (555, ?, ?, ?)", (i, n, _field_int(1, 0)))
    conn.execute("INSERT INTO templates VALUES (555, 0, 'Cartão 1', 0, 0, ?)",
                 (_field_str(1, "{{Word}}") + _field_str(2, TEMPLATE_BACK),))
    conn.execute("INSERT INTO decks VALUES (7, ?, 0, 0, x'', x'')", ("Japonês\x1fKaishi 1.5k",))
    _populate(conn, notes, 555, 7, revlog or [])
    conn.close()
    compressor = zstandard.ZstdCompressor()
    manifest = b"".join(
        _field_str(1, _field_str(1, n) + _field_int(2, len(d)) + _field_str(3, hashlib.sha1(d).digest()))
        for n, d in media.items())
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("collection.anki21b", compressor.compress(db.read_bytes()))
        z.writestr("collection.anki21", b"dummy: update Anki")  # o Anki moderno inclui um stub legado
        z.writestr("media", compressor.compress(manifest))
        for i, data in enumerate(media.values()):
            z.writestr(str(i), compressor.compress(data))
        z.writestr("meta", b"\x08\x03")
    db.unlink()
    return path
