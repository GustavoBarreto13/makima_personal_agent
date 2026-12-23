"""Testes do importador (.anki21 schema 11, .anki21b schema 18 + zstd + Protobuf, segurança do ZIP, token, dedup, replay, CSV)."""

import os
import zipfile
from datetime import datetime, timezone

import pytest

from agents.kurisu.cards import importer, media
from tests.agents import _apkg_builder as B

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_importer_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def env(_banco, tmp_path, monkeypatch):
    """Banco limpo, mídia em memória e staging numa pasta temporária."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_media, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid = 555")
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp_path / "staging"))
    storage = media.MemoryStorage()
    media.set_storage(storage)
    yield tmp_path, storage
    media.set_storage(None)


def _count(sql):
    from agents.db import run_select

    return run_select(sql)[0]["n"]


@pytest.mark.parametrize("build", [B.build_v11, B.build_v18], ids=["anki21-schema11", "anki21b-schema18"])
def test_preview_nao_grava_e_commit_importa_tudo(env, build):
    """Preview conta decks/notetypes/notas/cards/mídias sem gravar; commit cria tudo com áudio, fonte e furigana intactos."""
    tmp, storage = env
    pkg = build(tmp / "kaishi.apkg")
    prev = importer.preview_apkg(pkg, "kaishi.apkg")
    assert prev["status"] == "ok" and prev["counts"] == {"decks": 1, "notetypes": 1, "notes": 3, "cards": 3, "media": 4, "missing_media": 0}
    assert prev["decks"][0]["name"] == "Japonês::Kaishi 1.5k" and prev["guid_conflicts"] == 0 and prev["has_revlog"] is False
    assert _count("SELECT COUNT(*) AS n FROM anki_notes") == 0 and not storage.objects
    done = importer.commit_apkg(prev["import_token"])
    assert done["status"] == "ok" and done["notes_created"] == 3 and done["cards_created"] == 3 and done["media_imported"] == 4
    assert _count("SELECT COUNT(*) AS n FROM anki_media WHERE filename IN ('_font.woff2','word_a.mp3','sent_b.mp3','pic.png')") == 4
    assert _count("SELECT COUNT(*) AS n FROM anki_note_media") == 9  # 3 notas × (2 áudios + 1 imagem)
    assert len(storage.objects) == 4 and all(k.startswith("cards/media/") for k in storage.objects)
    from agents.db import run_select
    nt = run_select("SELECT * FROM anki_notetypes WHERE anki_mid = 555")[0]
    assert nt["css"] == B.CSS and [f["name"] for f in nt["fields"]] == B.FIELD_NAMES
    note = run_select("SELECT fields, tags FROM anki_notes ORDER BY id LIMIT 1")[0]
    assert "<ruby>食<rt>た</rt></ruby>" in note["fields"]["Sentence"] and "食[た]べる" in note["fields"]["Sentence"]
    assert run_select("SELECT DISTINCT queue FROM anki_cards") == [{"queue": "new"}]
    assert run_select("SELECT name FROM anki_decks WHERE starts_with(name, 'Japon') ORDER BY name") == [{"name": "Japonês"}, {"name": "Japonês::Kaishi 1.5k"}]


def test_token_so_pode_ser_usado_uma_vez_e_expira(env, monkeypatch):
    """Reuso de token → not_found; token expirado (30 min) → not_found; token inválido nunca vira caminho."""
    tmp, _ = env
    prev = importer.preview_apkg(B.build_v11(tmp / "a.apkg"), "a.apkg")
    assert importer.commit_apkg(prev["import_token"])["status"] == "ok"
    assert importer.commit_apkg(prev["import_token"])["status"] == "not_found"
    prev2 = importer.preview_apkg(B.build_v11(tmp / "b.apkg"), "b.apkg")
    real = importer._clock()
    monkeypatch.setattr(importer, "_clock", lambda: real + importer.IMPORT_TTL_SECONDS + 5)
    assert importer.commit_apkg(prev2["import_token"])["status"] == "not_found"
    assert importer.commit_apkg("../../etc/passwd")["status"] == "not_found"
    assert importer.cleanup_expired() >= 0 and not any(importer.staging_root().iterdir())


def test_commit_concorrente_so_um_vence(env):
    """Dois commits com o mesmo token: exatamente um importa."""
    import concurrent.futures

    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "c.apkg"), "c.apkg")["import_token"]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: importer.commit_apkg(token)["status"], range(2)))
    assert sorted(results) == ["not_found", "ok"]
    assert _count("SELECT COUNT(*) AS n FROM anki_notes") == 3


def test_reimportacao_deduplica_por_guid_e_preserva_kurisu_notes(env):
    """Reimportar não duplica notas e nunca sobrescreve kurisu_notes (nem edições mais novas do usuário)."""
    from agents.db import run_dml, run_select

    tmp, _ = env
    pkg = B.build_v11(tmp / "d.apkg")
    importer.commit_apkg(importer.preview_apkg(pkg, "d.apkg")["import_token"])
    run_dml("UPDATE anki_notes SET kurisu_notes = 'mnemônico meu' WHERE guid = 'kaishi-0'")
    prev = importer.preview_apkg(B.build_v11(tmp / "d2.apkg"), "d2.apkg")
    assert prev["guid_conflicts"] == 3
    done = importer.commit_apkg(prev["import_token"])
    assert done["notes_created"] == 0 and done["cards_created"] == 0 and done["notes_kept"] == 3
    assert _count("SELECT COUNT(*) AS n FROM anki_notes") == 3
    assert run_select("SELECT kurisu_notes FROM anki_notes WHERE guid = 'kaishi-0'")[0]["kurisu_notes"] == "mnemônico meu"
    # Pacote atualizado (mod mais novo): campos mudam, kurisu_notes fica.
    notes = B.kaishi_notes()
    notes[0]["mod"] = 4_000_000_000
    notes[0]["fields"][1] = "novaLeitura"
    prev3 = importer.preview_apkg(B.build_v11(tmp / "d3.apkg", notes), "d3.apkg")["import_token"]
    done = importer.commit_apkg(prev3, duplicate_policy="update")  # a política é explícita: o padrão é manter
    assert done["notes_updated"] == 3  # "update" vale para todas as duplicadas do pacote
    row = run_select("SELECT fields, kurisu_notes FROM anki_notes WHERE guid = 'kaishi-0'")[0]
    assert row["fields"]["Reading"] == "novaLeitura" and row["kurisu_notes"] == "mnemônico meu"


def test_kaishi_1500_notas_em_menos_de_60s(env):
    """Simula o Kaishi 1.5k (anki21b): 1500 notas importadas com folga dentro do SC-002."""
    import time

    tmp, _ = env
    pkg = B.build_v18(tmp / "k.apkg", B.kaishi_notes(1500))
    start = time.monotonic()
    done = importer.commit_apkg(importer.preview_apkg(pkg, "k.apkg")["import_token"])
    assert done["status"] == "ok" and done["notes_created"] == 1500 and done["cards_created"] == 1500
    assert time.monotonic() - start < 60


def test_replay_sm2_para_fsrs_quando_preserva_historico(env):
    """reset_scheduling=False: card maduro vira review com S/D do FSRS e o revlog é importado (idempotente)."""
    from agents.db import run_select

    tmp, _ = env
    base = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    day = 86_400_000
    notes = B.kaishi_notes(1)
    notes[0].update(type=2, queue=2, due=2000, ivl=21, factor=2500, reps=3, lapses=0)
    revlog = [(base, 10000, 3, 1, 0), (base + 2 * day, 10000, 3, 3, 1), (base + 9 * day, 10000, 4, 9, 1)]
    prev = importer.preview_apkg(B.build_v11(tmp / "r.apkg", notes, revlog), "r.apkg")
    assert prev["has_revlog"] is True
    done = importer.commit_apkg(prev["import_token"], reset_scheduling=False)
    assert done["revlog_imported"] == 3 and done["status"] == "ok"
    card = run_select("SELECT queue, stability, difficulty, reps FROM anki_cards")[0]
    assert card["queue"] == "review" and card["stability"] > 0 and 1 <= card["difficulty"] <= 10 and card["reps"] == 3
    assert [r["rating"] for r in run_select("SELECT rating FROM anki_revlog ORDER BY reviewed_at")] == [3, 3, 4]
    # Sem reset, reimportar não duplica o histórico.
    importer.commit_apkg(importer.preview_apkg(B.build_v11(tmp / "r2.apkg", notes, revlog), "r2.apkg")["import_token"], reset_scheduling=False)
    assert _count("SELECT COUNT(*) AS n FROM anki_revlog") == 3


def test_replay_puro_ignora_cram_e_manual():
    """Só respostas reais entram na conversão; sem respostas válidas devolve None."""
    t = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert importer.replay_to_fsrs([{"at": t, "rating": 0, "type": 4}, {"at": t, "rating": 3, "type": 3}]) is None
    out = importer.replay_to_fsrs([{"at": t, "rating": 1, "type": 0}, {"at": t.replace(day=2), "rating": 3, "type": 1}])
    assert out["reps"] == 2 and out["stability"] > 0


def test_protobuf_minimo_decodifica_varint_e_texto():
    """O decodificador de ~30 linhas entende varint multibyte e campos de texto; truncado dá erro claro."""
    assert importer.parse_proto(b"\x08\x96\x01\x12\x03abc") == {1: [150], 2: [b"abc"]}
    with pytest.raises(importer.PackageError):
        importer.parse_proto(b"\x12\x09abc")


# ── segurança do ZIP ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("entry", ["../evil", "/abs/evil", "a\\b", "C:/evil"])
def test_zip_slip_e_recusado(env, entry):
    """Caminho com .., absoluto, barra invertida ou unidade de disco → erro e nada vai para o staging."""
    tmp, _ = env
    pkg = B.build_v11(tmp / "z.apkg", extra_entries={entry: b"x"})
    result = importer.preview_apkg(pkg, "z.apkg")
    assert result["status"] == "error" and "inseguro" in result["message"]
    assert not list(importer.staging_root().iterdir())


def test_symlink_e_recusado(env):
    """Entrada de symlink dentro do ZIP é rejeitada."""
    tmp, _ = env
    pkg = B.build_v11(tmp / "s.apkg")
    with zipfile.ZipFile(pkg, "a") as z:
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        z.writestr(info, "/etc/passwd")
    assert importer.preview_apkg(pkg, "s.apkg")["status"] == "error"


def test_zip_bomb_zip_e_zstd(env, monkeypatch):
    """Tamanho declarado acima do limite, total acima do limite e zstd que explode além do teto são recusados."""
    import zstandard

    tmp, _ = env
    pkg = B.build_v11(tmp / "b.apkg")
    monkeypatch.setattr(importer, "MAX_ZIP_ENTRY_BYTES", 100)
    assert importer.preview_apkg(pkg, "b.apkg")["status"] == "error"
    monkeypatch.undo()
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp / "staging"))
    monkeypatch.setattr(importer, "MAX_ZIP_TOTAL_BYTES", 100)
    assert importer.preview_apkg(pkg, "b.apkg")["status"] == "error"
    monkeypatch.undo()
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp / "staging"))
    bomb = zstandard.ZstdCompressor().compress(b"\0" * 5_000_000)
    with pytest.raises(importer.PackageError):
        importer._zstd_decompress(bomb, 1_000_000, "teste")
    monkeypatch.setattr(importer, "MAX_COLLECTION_BYTES", 200)
    assert importer.preview_apkg(B.build_v18(tmp / "b18.apkg"), "b18.apkg")["status"] == "error"


def test_arquivo_que_nao_e_zip_e_midia_invalida_nao_derrubam(env):
    """Arquivo qualquer → erro amigável; mídia inválida/inofensiva no pacote é pulada com aviso (o resto importa)."""
    tmp, _ = env
    junk = tmp / "j.apkg"
    junk.write_bytes("isto não é um zip".encode())
    assert importer.preview_apkg(junk, "j.apkg")["status"] == "error"
    media_set = {**B.MEDIA, "falso.png": b"<html><script>x</script></html>", "..evil.png": B.PNG}
    pkg = B.build_v11(tmp / "m.apkg", media=media_set)
    done = importer.commit_apkg(importer.preview_apkg(pkg, "m.apkg")["import_token"])
    assert done["status"] == "ok" and done["media_imported"] == 4 and done["media_skipped"] == 2 and done["warnings"]


# ── CSV / TSV ──────────────────────────────────────────────────────────────────────────────────────────────

def test_csv_preview_e_commit_com_dedup(env):
    """TSV com cabeçalho: preview detecta colunas; commit cria notas e cards; reimportar atualiza sem duplicar."""
    from agents.kurisu.cards import tools

    tmp, _ = env
    deck = tools.create_deck("CSV")["deck"]
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    f = tmp / "w.tsv"
    f.write_text("frente\tverso\ttags\ncachorro\tdog <b>\tanimais\ngato\tcat\t\n,\t\t\n", "utf-8")
    prev = importer.preview_import(f, "w.tsv")
    assert prev["status"] == "ok" and prev["delimiter"] == "tab" and prev["columns"] == ["frente", "verso", "tags"] and prev["rows"] == 4
    done = importer.commit_import(prev["import_token"], notetype_id=nt, deck_id=deck["id"], field_map={"Frente": 0, "Verso": 1}, tags_column=2)
    assert done["status"] == "ok" and done["notes_created"] == 3 and done["cards_created"] == 3
    f2 = tmp / "w2.tsv"
    f2.write_text("frente\tverso\ncachorro\tdog2\n", "utf-8")
    skipped = importer.commit_import(importer.preview_import(f2, "w2.tsv")["import_token"], notetype_id=nt, deck_id=deck["id"], field_map={"Frente": 0, "Verso": 1})
    assert skipped["notes_kept"] == 1 and skipped["notes_updated"] == 0  # padrão: skip
    f2.write_text("frente\tverso\ncachorro\tdog2\n", "utf-8")
    again = importer.commit_import(importer.preview_import(f2, "w2.tsv")["import_token"], notetype_id=nt, deck_id=deck["id"], field_map={"Frente": 0, "Verso": 1}, duplicate_policy="update")
    assert again["notes_updated"] == 1 and again["notes_created"] == 0
    assert _count("SELECT COUNT(*) AS n FROM anki_notes") == 3
    f3 = tmp / "w3.tsv"
    f3.write_text("frente\tverso\ncachorro\tdog3\n", "utf-8")  # o preview move o arquivo para o staging
    bad = importer.commit_import(importer.preview_import(f3, "w3.tsv")["import_token"], notetype_id=nt, deck_id=deck["id"], field_map={"Inexistente": 0})
    assert bad["status"] == "error"


# ── data de criação original (id da nota e do card no Anki) ──────────────────────────────────────────────────

NOTE_MS, CARD_MS = 1_398_130_163_168, 1_398_130_163_900  # abril de 2014, em milissegundos


def _dated_package(tmp, name, note_ms=NOTE_MS, card_ms=CARD_MS):
    """Pacote de uma nota com os ids escolhidos (no Anki, o id é o instante da criação)."""
    import sqlite3

    source = B.build_v11(tmp / f"base_{name}", B.kaishi_notes(1))
    target = tmp / name
    db = tmp / f"{name}.sqlite"
    with zipfile.ZipFile(source) as old:
        db.write_bytes(old.read("collection.anki21"))
        conn = sqlite3.connect(db)
        conn.execute("UPDATE notes SET id = ?", (note_ms,))
        conn.execute("UPDATE cards SET id = ?, nid = ?", (card_ms, note_ms))
        conn.commit()
        conn.close()
        with zipfile.ZipFile(target, "w") as new:
            for item in old.namelist():
                new.writestr(item, db.read_bytes() if item == "collection.anki21" else old.read(item))
    return target


def _import_dated(path, policy="skip"):
    done = importer.commit_apkg(importer.preview_apkg(path, path.name)["import_token"], duplicate_policy=policy)
    assert done["status"] == "ok", done
    return done


def _created_ms():
    """Criação da nota e do card, em milissegundos."""
    from agents.db import run_select

    return tuple(run_select(f"SELECT round(extract(epoch FROM created_at) * 1000)::bigint AS ms FROM {t}")[0]["ms"]
                 for t in ("anki_notes", "anki_cards"))


def test_importacao_guarda_a_criacao_original(env):
    _import_dated(_dated_package(env[0], "a.apkg"))
    assert _created_ms() == (NOTE_MS, CARD_MS)


def test_reimportacao_com_atualizar_corrige_a_criacao_e_a_padrao_nao_mexe(env):
    from agents.db import run_dml, run_select

    tmp, _ = env
    _import_dated(_dated_package(tmp, "a.apkg"))
    run_dml("UPDATE anki_notes SET created_at = '2026-12-01T12:00:00Z', updated_at = '2026-12-01T12:00:00Z'")
    run_dml("UPDATE anki_cards SET created_at = '2026-12-01T12:00:00Z', updated_at = '2026-12-01T12:00:00Z', flag = 4")
    before = _created_ms()
    _import_dated(_dated_package(tmp, "b.apkg"))
    assert _created_ms() == before
    _import_dated(_dated_package(tmp, "c.apkg"), policy="update")
    assert _created_ms() == (NOTE_MS, CARD_MS)
    # O sync por delta só enxerga quem teve ``updated_at`` carimbado; o resto do card fica como estava.
    card = run_select("SELECT flag, updated_at > '2026-12-02' AS stamped FROM anki_cards")[0]
    assert card == {"flag": 4, "stamped": True}


@pytest.mark.parametrize("bad", [1000, 99_999_999_999_999, 9_000_000_000_000_000_000])
def test_id_que_nao_e_data_fica_com_a_data_da_importacao(env, bad):
    """Id antigo, no futuro ou fora de faixa não vira data absurda nem derruba a importação."""
    import time

    _import_dated(_dated_package(env[0], "x.apkg", bad, bad))
    assert all(abs(ms / 1000 - time.time()) < 120 for ms in _created_ms())
