"""Regressões do endurecimento da Fase 1 dos cards (spec 089): orçamento zstd, staging, mídia homônima, GUID concorrente,
NUL, URLs de mídia no MCP, dedup de upload, estados do Anki sem revlog e voz padrão do TTS."""

import concurrent.futures
import io
import os
import sqlite3
import zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import zstandard
from fastapi.testclient import TestClient

from agents.kurisu.cards import importer, mcp_tools, media
from tests.agents import _apkg_builder as B

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"
SP = ZoneInfo("America/Sao_Paulo")


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_hardening_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def env(_banco, tmp_path, monkeypatch):
    """Banco limpo, mídia em memória e staging temporário."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_media, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("UPDATE anki_config SET default_tts_voices = '{\"ja\":\"ja-JP-NanamiNeural\"}'::jsonb")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid = 555")
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp_path / "staging"))
    storage = media.MemoryStorage()
    media.set_storage(storage)
    yield tmp_path, storage
    media.set_storage(None)


@pytest.fixture
def client(env):
    """Cliente logado; exceções do servidor sobem para o teste (um 500 falharia aqui)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _commit(tmp, name, *args, build=B.build_v11, notes=None, media_set=None, revlog=None, **kwargs):
    """Constrói um pacote, faz o preview e o commit; devolve o resultado do commit."""
    pkg = build(tmp / name, notes, revlog, media_set)
    prev = importer.preview_apkg(pkg, name)
    assert prev["status"] == "ok", prev
    return importer.commit_apkg(prev["import_token"], *args, **kwargs)


def _notes(prefix, count=2, **extra):
    """Notas do Kaishi com GUIDs próprios (para pacotes diferentes não colidirem)."""
    out = B.kaishi_notes(count)
    for i, note in enumerate(out):
        note["guid"] = f"{prefix}-{i}"
        note["id"] = note["id"] + hash(prefix) % 100_000 * 100
        note.update(extra)
    return out


def _count(sql):
    from agents.db import run_select

    return run_select(sql)[0]["n"]


# ── 1) orçamento cumulativo pós-zstd, janela, teto legado antes de ler ──────────────────────────────────────────

def test_orcamento_cumulativo_do_pacote_inteiro_aborta_sem_gravar(env, monkeypatch):
    """Várias mídias que isoladamente cabem (1 MB) estouram o orçamento do pacote: nada é gravado e o token volta."""
    tmp, _ = env
    big = {f"m{i}.png": B.PNG + bytes([i]) * 1_000_000 for i in range(6)}
    prev = importer.preview_apkg(B.build_v18(tmp / "orc.apkg", media=big), "orc.apkg")
    monkeypatch.setattr(importer, "MAX_TOTAL_DECOMPRESSED_BYTES", 3_500_000)
    stopped = importer.commit_apkg(prev["import_token"])
    assert stopped["status"] == "error" and "grande demais" in stopped["message"]
    assert _count("SELECT COUNT(*) AS n FROM anki_notes") == 0 and _count("SELECT COUNT(*) AS n FROM anki_media") == 0
    monkeypatch.undo()
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp / "staging"))
    assert importer.commit_apkg(prev["import_token"])["status"] == "ok"  # com o orçamento normal, o mesmo token serve


def test_zstd_recusa_janela_acima_do_teto(monkeypatch):
    """Um frame que exige janela maior que ``MAX_ZSTD_WINDOW_BYTES`` é recusado antes de ocupar memória."""
    params = zstandard.ZstdCompressionParameters.from_level(3, window_log=23)
    compressor = zstandard.ZstdCompressor(compression_params=params).compressobj()
    frame = compressor.compress(b"a" * 100_000) + compressor.flush()
    monkeypatch.setattr(importer, "MAX_ZSTD_WINDOW_BYTES", 1 << 20)
    with pytest.raises(importer.PackageError):
        importer._zstd_decompress(frame, 10_000_000, "teste")
    monkeypatch.setattr(importer, "MAX_ZSTD_WINDOW_BYTES", 1 << 24)
    assert len(importer._zstd_decompress(frame, 10_000_000, "teste")) == 100_000


def test_legado_valida_teto_de_20mb_antes_de_ler(env, monkeypatch):
    """No pacote legado o tamanho declarado acima do teto de mídia é recusado sem ler o conteúdo."""
    tmp, _ = env
    work = tmp / "w"
    work.mkdir()
    with importer.Package(B.build_v11(tmp / "leg.apkg"), work) as package:
        monkeypatch.setattr(importer, "MAX_MEDIA_BYTES", 10)
        monkeypatch.setattr(importer, "_read_limited", lambda *a, **k: pytest.fail("leu antes de validar o teto"))
        with pytest.raises(importer.PackageError):
            package.read_media("3")  # pic.png: 48 bytes declarados, acima do teto de 10


def test_memoria_nao_retem_bytes_de_midia_depois_do_envio(env):
    """O resultado de ``_prepare_media`` só carrega metadados leves (sem os bytes)."""
    tmp, _ = env
    work = tmp / "w"
    work.mkdir()
    with importer.Package(B.build_v11(tmp / "mem.apkg"), work) as package:
        ready, warnings, skipped, failed = importer._prepare_media(package)
    assert len(ready) == 4 and not warnings and skipped == 0
    assert all(item.data == b"" and item.size > 0 for item in ready)


# ── 2) coletor de .used-* ───────────────────────────────────────────────────────────────────────────────────────

def test_coletor_nao_apaga_used_recente_mas_apaga_abandonado(env, monkeypatch):
    """Um preview concorrente não derruba o staging que um commit acabou de adquirir; abandonado vence pela carência."""
    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "u.apkg"), "u.apkg")["import_token"]
    _, taken, _ = importer._consume(token)
    assert taken.name.startswith(".used-")
    importer.preview_apkg(B.build_v11(tmp / "outro.apkg"), "outro.apkg")  # roda cleanup_expired
    assert (taken / "package.bin").exists()
    real = importer._clock()
    monkeypatch.setattr(importer, "_clock", lambda: real + importer.USED_GRACE_SECONDS + 5)
    importer.cleanup_expired()
    assert taken.exists()  # carência vencida, mas o commit ainda segura o flock: NÃO remove
    importer._release(taken)
    importer.cleanup_expired()
    assert not taken.exists()


def test_commit_tambem_limpa_used_abandonado(env):
    """Sem nenhum preview por perto, o commit coleta ``.used-*`` antigo."""
    tmp, _ = env
    old = importer.staging_root() / ".used-1-abandonado"
    old.mkdir()
    (old / "package.bin").write_bytes(b"x")
    assert _commit(tmp, "c.apkg")["status"] == "ok"
    assert not old.exists()


# ── 3) mídia homônima e vínculos coerentes ──────────────────────────────────────────────────────────────────────

def test_midia_homonima_com_sha_diferente_ganha_nome_novo_e_reescreve_referencias(env):
    """O pacote B traz ``pic.png`` com outro conteúdo: vira ``pic_<sha8>.png``; as notas de B apontam para ele e as de A seguem intactas."""
    from agents.db import run_select

    tmp, storage = env
    assert _commit(tmp, "a.apkg", notes=_notes("a"))["status"] == "ok"
    other_png = B.PNG + b"\x01"
    done = _commit(tmp, "b.apkg", notes=_notes("b"), media_set={"pic.png": other_png, "word_a.mp3": B.MP3, "sent_b.mp3": B.MP3 + b"1"})
    assert done["status"] == "ok" and done["media_renamed"] == 1 and any("pic_" in w for w in done["warnings"])
    import hashlib
    new_name = f"pic_{hashlib.sha256(other_png).hexdigest()[:8]}.png"
    assert _count(f"SELECT COUNT(*) AS n FROM anki_media WHERE filename = '{new_name}'") == 1
    pitch_b = run_select("SELECT fields->>'Pitch' AS p FROM anki_notes WHERE guid = 'b-0'")[0]["p"]
    pitch_a = run_select("SELECT fields->>'Pitch' AS p FROM anki_notes WHERE guid = 'a-0'")[0]["p"]
    assert new_name in pitch_b and "pic.png" not in pitch_b and 'src="pic.png"' in pitch_a
    links = run_select("""SELECT n.guid, m.filename FROM anki_note_media nm JOIN anki_notes n ON n.id = nm.note_id
                          JOIN anki_media m ON m.id = nm.media_id WHERE nm.field_name = 'Pitch' ORDER BY n.guid""")
    assert {(r["guid"], r["filename"]) for r in links} == {("a-0", "pic.png"), ("a-1", "pic.png"), ("b-0", new_name), ("b-1", new_name)}
    assert len(storage.objects) == 5  # 4 do pacote A + a imagem nova de B (os áudios de B já existiam)


def test_reimportar_pacote_mais_antigo_mantem_vinculos_do_que_esta_gravado(env):
    """Nota mantida (skip) liga a mídia dos campos GRAVADOS, não dos campos descartados do pacote antigo."""
    from agents.db import run_select

    tmp, _ = env
    assert _commit(tmp, "v1.apkg", notes=_notes("g"))["status"] == "ok"
    novo = _notes("g")
    for n in novo:
        n["fields"][5] = '<span class="pitch">x</span><img src="pic2.png">'
    assert _commit(tmp, "v2.apkg", notes=novo, media_set={**B.MEDIA, "pic2.png": B.PNG + b"2"}, duplicate_policy="update")["notes_updated"] == 2
    done = _commit(tmp, "v1b.apkg", notes=_notes("g"))  # o pacote mais antigo, política padrão (skip)
    assert done["notes_kept"] == 2
    names = {r["filename"] for r in run_select("""SELECT m.filename FROM anki_note_media nm JOIN anki_media m ON m.id = nm.media_id
                                                  WHERE nm.field_name = 'Pitch'""")}
    assert names == {"pic2.png"}


# ── 5) GUID concorrente e política de duplicadas ────────────────────────────────────────────────────────────────

def test_guid_concorrente_cria_uma_vez_e_resolve_a_outra_como_duplicada(env):
    """Dois commits paralelos com os mesmos GUIDs novos: um cria, o outro mantém; zero erro, zero duplicata."""
    tmp, _ = env
    _commit(tmp, "base.apkg", notes=_notes("base", 1))  # cria o tipo de nota antes da corrida
    tokens = [importer.preview_apkg(B.build_v11(tmp / f"p{i}.apkg", _notes("race", 5)), f"p{i}.apkg")["import_token"] for i in range(2)]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(importer.commit_apkg, tokens))
    assert [r["status"] for r in results] == ["ok", "ok"]
    assert sum(r["notes_created"] for r in results) == 5 and sum(r["notes_kept"] for r in results) == 5
    assert _count("SELECT COUNT(*) AS n FROM anki_notes WHERE guid LIKE 'race-%%'") == 5


def test_politica_update_atualiza_mesmo_com_edicao_anterior_no_anki_e_preserva_kurisu_notes(env):
    """A decisão é da política (não de comparar ``mod`` do Anki com ``updated_at``); ``kurisu_notes`` nunca muda."""
    from agents.db import run_dml, run_select

    tmp, _ = env
    _commit(tmp, "p1.apkg", notes=_notes("pol", 1))
    run_dml("UPDATE anki_notes SET kurisu_notes = 'meu mnemônico' WHERE guid = 'pol-0'")
    velho = _notes("pol", 1)
    velho[0]["mod"] = 1_000  # edição no Anki muito ANTERIOR à importação
    velho[0]["fields"][1] = "leituraNova"
    assert _commit(tmp, "p2.apkg", notes=velho)["notes_kept"] == 1  # padrão skip
    assert run_select("SELECT fields->>'Reading' AS r FROM anki_notes WHERE guid = 'pol-0'")[0]["r"] == "たべる"
    assert _commit(tmp, "p3.apkg", notes=velho, duplicate_policy="update")["notes_updated"] == 1
    row = run_select("SELECT fields->>'Reading' AS r, kurisu_notes FROM anki_notes WHERE guid = 'pol-0'")[0]
    assert row == {"r": "leituraNova", "kurisu_notes": "meu mnemônico"}
    assert importer.commit_apkg("x" * 30, duplicate_policy="invalida")["status"] == "error"


# ── 6) NUL → 4xx e nenhum str(exc) na resposta ──────────────────────────────────────────────────────────────────

def test_nul_vira_4xx_no_router_e_no_dominio(client, env):
    """Texto com NUL: 422 nos corpos, 400 em nomes de arquivo/URL e erro amigável nas tools (nunca 500)."""
    from agents.kurisu.cards import tools

    assert client.post(f"{BASE}/decks", json={"name": "a\x00b"}).status_code == 422
    assert client.patch(f"{BASE}/config", json={"default_tts_voices": {"ja": "x\x00"}}).status_code == 422
    assert client.post(f"{BASE}/media/tts", json={"text": "o\x00i", "lang": "ja"}).status_code == 422
    assert client.post(f"{BASE}/import/commit", json={"import_token": "t\x00"}).status_code == 422
    assert client.get(f"{BASE}/media/a%00b.png").status_code == 400
    assert media.store_media(B.PNG, "a\x00.png")["status"] == "error"
    assert client.post(f"{BASE}/media/upload", files={"file": ("..x.png", io.BytesIO(B.PNG), "image/png")}).status_code == 400
    assert tools.create_deck("a\x00b")["status"] == "error"
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    deck = tools.create_deck("D")["deck"]
    assert tools.create_note(nt, {"Frente": "a\x00", "Verso": "b"}, deck["id"])["status"] == "error"
    assert media.generate_tts("a\x00", "ja")["status"] == "error"


def test_pacote_com_nul_e_recusado_com_erro_amigavel(env):
    """Campo de nota com NUL no .apkg: erro 4xx amigável no preview (não estoura no psycopg2)."""
    tmp, _ = env
    notes = B.kaishi_notes(1)
    notes[0]["fields"][1] = "ab\x00cd"
    result = importer.preview_apkg(B.build_v11(tmp / "nul.apkg", notes), "nul.apkg")
    assert result["status"] == "error" and "NUL" in result["message"]


def test_erro_do_armazenamento_nunca_vaza_detalhe_interno(env):
    """RuntimeError com segredo no armazenamento vira mensagem fixa em português (detalhe só no log)."""
    tmp, _ = env

    class Quebrado(media.MemoryStorage):
        def put(self, key, data, content_type):
            raise RuntimeError("segredo-do-bucket-xyz")

        def get(self, key):
            raise RuntimeError("segredo-do-bucket-xyz")

    media.set_storage(Quebrado())
    up = media.store_media(B.PNG, "q.png")
    assert up["status"] == "error" and "segredo" not in up["message"]
    prev = importer.preview_apkg(B.build_v11(tmp / "q.apkg"), "q.apkg")
    done = importer.commit_apkg(prev["import_token"])
    assert done["status"] == "error" and "segredo" not in done["message"]
    from agents.db import run_dml
    run_dml("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind) VALUES ('r.png', 'x', 'image/png', 1, 'k', 'image')")
    read = media.read_media("r.png")
    assert read["status"] == "error" and "segredo" not in read["message"]


# ── 7) MCP: metadados e URL autenticada de mídia ────────────────────────────────────────────────────────────────

def test_mcp_devolve_metadados_e_url_de_cada_midia(env):
    """``ler_card`` e ``ler_deck_cards`` trazem filename, campo, mime, tamanho, tipo, disponibilidade e URL autenticada."""
    tmp, _ = env
    faltando = {k: v for k, v in B.MEDIA.items() if k != "pic.png"}
    assert _commit(tmp, "m.apkg", media_set=faltando)["status"] == "ok"
    deck = next(d for d in mcp_tools.listar_decks_cards()["decks"] if d["name"] == "Japonês::Kaishi 1.5k")
    listed = mcp_tools.ler_deck_cards(deck["id"], limite=1)["cards"][0]
    card = mcp_tools.ler_card(listed["card_id"])["card"]
    for view in (listed, card):
        files = {(m["field_name"], m["filename"]): m for m in view["midias_arquivos"]}
        audio = files[("Audio", "word_a.mp3")]
        assert audio["mime_type"] == "audio/mpeg" and audio["kind"] == "audio" and audio["available"] is True
        assert audio["size_bytes"] == len(B.MP3) and audio["url"] == "/api/kurisu/cards/media/word_a.mp3"
        assert files[("SentenceAudio", "sent_b.mp3")]["url"].endswith("/sent_b.mp3")
        missing = files[("Pitch", "pic.png")]
        assert missing["available"] is False and missing["url"] is None


# ── 8) dedup de upload ──────────────────────────────────────────────────────────────────────────────────────────

def test_upload_nao_reenvia_conteudo_que_o_catalogo_ja_tem(env):
    """Mesmo SHA com outro nome (ou em outro pacote) não gera novo ``put`` no bucket."""
    tmp, storage = env
    assert media.store_media(B.MP3, "um.mp3")["status"] == "ok" and storage.puts == 1
    other = media.store_media(B.MP3, "dois.mp3")
    assert other["status"] == "ok" and storage.puts == 1
    assert _commit(tmp, "d1.apkg", notes=_notes("d1"))["status"] == "ok"
    puts = storage.puts  # word_a.mp3 já existia (mesmo conteúdo de um.mp3): só os 3 restantes subiram
    assert puts == 1 + 3
    assert _commit(tmp, "d2.apkg", notes=_notes("d2"))["status"] == "ok"
    assert storage.puts == puts  # todo o conteúdo já estava catalogado
    dup = {"x1.png": B.PNG, "x2.png": B.PNG}  # mesmo conteúdo, dois nomes no mesmo pacote
    before = storage.puts
    assert _commit(tmp, "d3.apkg", notes=_notes("d3"), media_set={**B.MEDIA, **dup})["status"] == "ok"
    assert storage.puts == before


# ── 9) estados do Anki sem/ com revlog ──────────────────────────────────────────────────────────────────────────

def test_reset_false_respeita_suspenso_enterrado_e_mapeia_aprendizado_sem_revlog(env):
    """Suspenso/enterrado do Anki continuam assim (mesmo com revlog); learn/relearn sem revlog não viram new."""
    from agents.db import run_select

    tmp, _ = env
    crt = 1_600_000_000
    base = int(datetime(2026, 1, 1, tzinfo=SP).timestamp() * 1000)
    notes = _notes("est", 6)
    learn_due = int(datetime(2026, 12, 25, 10, 30, tzinfo=SP).timestamp())
    notes[0].update(type=2, queue=-1, due=2000, ivl=21, factor=2500, reps=3)  # suspenso COM revlog
    notes[1].update(type=1, queue=1, due=learn_due, ivl=0, factor=2500, reps=1)  # aprendendo, sem revlog
    notes[2].update(type=3, queue=3, due=2100, ivl=10, factor=2300, reps=8, lapses=2)  # reaprendendo entre dias
    notes[3].update(type=2, queue=-2, due=2000, ivl=15, factor=2500, reps=4)  # enterrado pelo sistema
    notes[4].update(type=2, queue=-3, due=2000, ivl=15, factor=2500, reps=4)  # enterrado pela pessoa
    notes[5].update(type=0, queue=-1)  # novo e suspenso
    revlog = [(base, notes[0]["id"] * 10, 3, 1, 0), (base + 86_400_000, notes[0]["id"] * 10, 3, 3, 1)]
    assert _commit(tmp, "est.apkg", False, notes=notes, revlog=revlog)["status"] == "ok"
    cards = {r["guid"]: r for r in run_select(
        """SELECT n.guid, c.queue, c.prev_queue, c.due_at, c.buried_until_day, c.stability, c.lapses, c.reps
             FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id""")}
    assert cards["est-0"]["queue"] == "suspended" and cards["est-0"]["prev_queue"] in ("review", "learn")
    assert cards["est-1"]["queue"] == "learn" and cards["est-1"]["due_at"] == datetime.fromtimestamp(learn_due, SP)
    assert cards["est-2"]["queue"] == "day_learn" and cards["est-2"]["stability"] == 10 and cards["est-2"]["lapses"] == 2
    due2 = datetime.fromtimestamp(crt, SP).date() + timedelta(days=2100)
    assert cards["est-2"]["due_at"].astimezone(SP).date() == due2 and cards["est-2"]["due_at"].astimezone(SP).hour == 4
    assert cards["est-3"]["queue"] == "sched_buried" and cards["est-3"]["prev_queue"] == "review"
    assert cards["est-3"]["buried_until_day"] == datetime.now(SP).date() + timedelta(days=1)
    assert cards["est-4"]["queue"] == "user_buried" and cards["est-4"]["buried_until_day"] is None
    assert cards["est-5"]["queue"] == "suspended" and cards["est-5"]["prev_queue"] == "new"


# ── 10) voz padrão do banco ─────────────────────────────────────────────────────────────────────────────────────

def test_tts_usa_a_voz_padrao_da_configuracao_quando_nao_informada(client, monkeypatch):
    """``POST /media/tts`` sem voz consulta ``anki_config.default_tts_voices``; voz explícita vence."""
    from agents.db import run_dml

    run_dml("UPDATE anki_config SET default_tts_voices = '{\"ja\":\"ja-JP-KeitaNeural\",\"en\":\"en-GB-SoniaNeural\"}'::jsonb")
    seen = []

    def fake(self, text, lang, voice=None):
        seen.append(self.voice_for(lang, voice))
        return B.MP3 + text.encode()

    monkeypatch.setattr(media.EdgeTtsProvider, "synthesize", fake)
    assert client.post(f"{BASE}/media/tts", json={"text": "犬", "lang": "ja"}).status_code == 200
    assert client.post(f"{BASE}/media/tts", json={"text": "dog", "lang": "en"}).status_code == 200
    assert client.post(f"{BASE}/media/tts", json={"text": "猫", "lang": "ja", "voice": "ja-JP-NanamiNeural"}).status_code == 200
    assert client.post(f"{BASE}/media/tts", json={"text": "gato", "lang": "pt"}).status_code == 200
    assert seen == ["ja-JP-KeitaNeural", "en-GB-SoniaNeural", "ja-JP-NanamiNeural", "pt-BR-FranciscaNeural"]


# ── 11) enriquecimento: .anki2, CSV com vírgula, template com 2 áudios + Pitch, manifesto Protobuf moderno ────────

def test_anki2_legado_e_template_com_dois_audios_e_pitch(env):
    """Pacote ``collection.anki2``: o template do Kaishi (2 áudios + Pitch) chega inteiro e os vínculos de mídia cobrem os 3 campos."""
    from agents.db import run_select

    tmp, _ = env
    pkg = B.build_v11(tmp / "legado.apkg", name="collection.anki2")
    assert importer.preview_apkg(pkg, "legado.apkg")["format"] == "anki2"
    assert _commit(tmp, "legado2.apkg", build=lambda p, n, r, m: B.build_v11(p, n, r, m, name="collection.anki2"))["status"] == "ok"
    template = run_select("SELECT templates FROM anki_notetypes WHERE anki_mid = 555")[0]["templates"][0]
    assert all(tag in template["afmt"] for tag in ("{{SentenceAudio}}", "{{Audio}}", "{{Pitch}}"))
    fields = {r["field_name"] for r in run_select("SELECT DISTINCT field_name FROM anki_note_media")}
    assert fields == {"Audio", "SentenceAudio", "Pitch"}
    pitch = run_select("SELECT fields->>'Pitch' AS p FROM anki_notes LIMIT 1")[0]["p"]
    assert 'class="pitch"' in pitch and "た↓べる" in pitch


def test_manifesto_protobuf_moderno_com_sha1_e_lido(env):
    """O manifesto do Anki moderno traz tamanho (campo 2) e SHA-1 (campo 3); o leitor ignora o que não usa e acha os nomes."""
    tmp, _ = env
    pkg = B.build_v18(tmp / "mod.apkg")
    with importer.Package(pkg, tmp) as package:
        assert sorted(package.media.values()) == sorted(B.MEDIA)
        raw = package._entry("media", importer.MAX_MANIFEST_BYTES, "m", charge=False)
        first = importer.parse_proto(importer._zstd_decompress(raw, importer.MAX_MANIFEST_BYTES, "m"))[1][0]
        entry = importer.parse_proto(first)
        assert len(entry[3][0]) == 20 and entry[2][0] > 0


def test_csv_com_virgula_e_campos_entre_aspas(env):
    """Sem diretiva, a vírgula é detectada e a célula ``"a, b"`` fica inteira."""
    from agents.db import run_select
    from agents.kurisu.cards import tools

    tmp, _ = env
    deck = tools.create_deck("CSV virgula")["deck"]
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    f = tmp / "v.csv"
    f.write_text('frente,verso\nmaçã,"fruta, vermelha"\npão,"massa ""leve"""\n', "utf-8")
    prev = importer.preview_import(f, "v.csv")
    assert prev["delimiter"] == "comma" and prev["rows"] == 3
    done = importer.commit_import(prev["import_token"], notetype_id=nt, deck_id=deck["id"], field_map={"Frente": 0, "Verso": 1})
    assert done["notes_created"] == 2
    versos = {r["v"] for r in run_select("SELECT fields->>'Verso' AS v FROM anki_notes")}
    assert versos == {"fruta, vermelha", "massa &quot;leve&quot;"}


# ═══ Rodada final ═══════════════════════════════════════════════════════════════════════════════════════════════

def test_orcamento_recusa_no_preview_sem_token_e_no_commit_sem_objeto_orfao(env, monkeypatch):
    """Teto baixo ANTES do preview: sem token. Teto baixado depois do preview, vários lotes: 0 objetos no bucket."""
    tmp, storage = env
    big = {f"m{i}.png": B.PNG + bytes([i]) * 500_000 for i in range(8)}
    pkg = B.build_v18(tmp / "o.apkg", media=big)
    monkeypatch.setattr(importer, "MAX_TOTAL_DECOMPRESSED_BYTES", 1_000_000)
    refused = importer.preview_apkg(pkg, "o.apkg")
    assert refused["status"] == "error" and "import_token" not in refused and not any(importer.staging_root().iterdir())
    monkeypatch.undo()
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp / "staging"))
    prev = importer.preview_apkg(B.build_v18(tmp / "o2.apkg", media=big), "o2.apkg")
    monkeypatch.setattr(importer, "MEDIA_BATCH_ITEMS", 2)  # vários lotes: o 1º já subiria antes do estouro
    monkeypatch.setattr(importer, "MAX_TOTAL_DECOMPRESSED_BYTES", 3_000_000)
    stopped = importer.commit_apkg(prev["import_token"])
    assert stopped["status"] == "error" and storage.objects == {} and storage.puts == 0
    assert _count("SELECT COUNT(*) AS n FROM anki_media") == 0


def test_coletor_respeita_flock_de_commit_ativo_mesmo_com_mtime_antigo(env, monkeypatch):
    """Staging ``.used-*`` com carência vencida (e mtime velho) é preservado enquanto um commit segura o flock."""
    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "f.apkg"), "f.apkg")["import_token"]
    _, taken, _ = importer._consume(token)
    os.utime(taken, (1, 1))  # mtime de 1970
    real = importer._clock()
    monkeypatch.setattr(importer, "_clock", lambda: real + 10 * importer.USED_GRACE_SECONDS)
    assert importer.cleanup_expired() == 0 and (taken / "package.bin").exists()
    importer._release(taken)
    assert importer.cleanup_expired() == 1 and not taken.exists()


def _png(extra: bytes) -> bytes:
    return B.PNG + extra


def test_nome_alternativo_ocupado_com_outro_sha_avanca_para_sha16(env):
    """Se ``pic_<sha8>.png`` já existe com OUTRO conteúdo, a mídia vai para ``pic_<sha16>.png``."""
    import hashlib
    from agents.db import run_dml, run_select

    tmp, _ = env
    assert _commit(tmp, "a.apkg", notes=_notes("a"))["status"] == "ok"
    novo = _png(b"\x01")
    sha = hashlib.sha256(novo).hexdigest()
    run_dml("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind) "
            f"VALUES ('pic_{sha[:8]}.png', 'outro', 'image/png', 1, 'k', 'image')")
    done = _commit(tmp, "b.apkg", notes=_notes("b"), media_set={"pic.png": novo})
    assert done["status"] == "ok" and done["media_renamed"] == 1
    assert run_select(f"SELECT COUNT(*) AS n FROM anki_media WHERE filename = 'pic_{sha[:16]}.png'")[0]["n"] == 1


def test_register_corrida_no_insert_e_relida_pelo_sha_completo(env):
    """Outra transação toma o nome entre o SELECT e o INSERT: re-consulta, compara o SHA e usa o próximo nome livre."""
    import hashlib
    from agents.kurisu.cards import tools

    media.set_storage(media.MemoryStorage())
    prepared = media.prepare(_png(b"\x02"), "corrida.png")
    sha = hashlib.sha256(prepared.data).hexdigest()

    class Racing:
        """Cursor que, antes do 1º INSERT, grava o mesmo nome com outro conteúdo (a corrida)."""
        def __init__(self, cur):
            self.cur, self.fired = cur, False

        def execute(self, query, params=None):
            if "INSERT INTO anki_media" in query and not self.fired:
                self.fired = True
                self.cur.execute("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind) "
                                 "VALUES ('corrida.png', 'rival', 'image/png', 1, 'k', 'image')")
            return self.cur.execute(query, params)

        def __getattr__(self, name):
            return getattr(self.cur, name)

    with tools._cursor() as cur:
        out = media.register(Racing(cur), prepared, "import", rename_on_conflict=True)
        assert out["status"] == "ok" and out["media"]["filename"] == f"corrida_{sha[:8]}.png"
        sem = media.register(Racing(cur), media.prepare(_png(b"\x03"), "corrida.png"), "import", rename_on_conflict=False)
        assert sem["status"] == "conflict"


def test_homonima_que_falha_no_upload_nao_liga_o_objeto_antigo(env):
    """Falhou o envio da mídia nova de mesmo nome: a nota NÃO se liga ao objeto antigo (outro conteúdo)."""
    from agents.db import run_select

    tmp, storage = env
    assert _commit(tmp, "a.apkg", notes=_notes("a", 1))["status"] == "ok"
    antigo = storage.put

    def falha(key, data, content_type):
        if data.endswith(b"\x09"):
            raise OSError("rede caiu")
        antigo(key, data, content_type)

    storage.put = falha
    done = _commit(tmp, "b.apkg", notes=_notes("b", 1), media_set={**B.MEDIA, "pic.png": _png(b"\x09")})
    assert done["status"] == "ok" and done["media_skipped"] == 1
    ligados = {r["filename"] for r in run_select("""SELECT m.filename FROM anki_note_media nm JOIN anki_media m ON m.id = nm.media_id
                                                      JOIN anki_notes n ON n.id = nm.note_id WHERE n.guid = 'b-0' AND nm.field_name = 'Pitch'""")}
    assert ligados == set()  # a imagem não foi ligada nem ao antigo pic.png


def test_nomes_renomeados_sao_reescritos_em_template_e_css_do_tipo_de_nota(env):
    """Fonte homônima com outro conteúdo: o @font-face do CSS e o template do tipo de nota importado apontam para o nome novo."""
    import hashlib
    from agents.db import run_select

    tmp, _ = env
    assert media.store_media(B.WOFF2 + b"velha", "_font.woff2")["status"] == "ok"
    nova = B.WOFF2 + b"nova"
    done = _commit(tmp, "t.apkg", notes=_notes("t"), media_set={**B.MEDIA, "_font.woff2": nova, "pic.png": B.PNG})
    novo_nome = f"_font_{hashlib.sha256(nova).hexdigest()[:8]}.woff2"
    assert done["media_renamed"] == 1
    nt = run_select("SELECT css, templates FROM anki_notetypes WHERE anki_mid = 555")[0]
    assert novo_nome in nt["css"] and "'_font.woff2'" not in nt["css"]
    assert nt["templates"][0]["afmt"] == B.TEMPLATE_BACK  # sem referências a trocar: intacto


def test_notetypes_concorrentes_em_colecao_vazia_criam_um_so(env):
    """Dois commits paralelos sem nenhum tipo de nota prévio: exatamente UM ``anki_mid = 555``."""
    tmp, _ = env
    tokens = [importer.preview_apkg(B.build_v11(tmp / f"n{i}.apkg", _notes(f"nt{i}", 3)), f"n{i}.apkg")["import_token"] for i in range(2)]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = list(pool.map(importer.commit_apkg, tokens))
    assert [r["status"] for r in results] == ["ok", "ok"] and sum(r["notetypes_created"] for r in results) == 1
    assert _count("SELECT COUNT(*) AS n FROM anki_notetypes WHERE anki_mid = 555") == 1


def test_steps_fora_do_intervalo_viram_422_e_400_nunca_500(client):
    """Passos acima de 1 ano (ou zero) são recusados no Pydantic (422) e nas tools (erro), antes do INT4 do Postgres."""
    from agents.kurisu.cards import tools

    for body in ({"name": "P", "learning_steps_sec": [31_536_001]}, {"name": "P", "relearning_steps_sec": [0]},
                 {"name": "P", "learning_steps_sec": [2_147_483_648]}):
        assert client.post(f"{BASE}/presets", json=body).status_code == 422
    assert tools.create_preset("Q", learning_steps_sec=[2_147_483_648])["status"] == "error"
    assert tools.create_preset("R", learning_steps_sec=[60, 31_536_000])["status"] == "ok"


def test_mcp_nul_campos_originais_e_midias_em_busca_e_leeches(env):
    """``buscar_cards`` recusa NUL; ``ler_deck_cards`` traz ``campos``; busca e leeches trazem ``midias_arquivos`` reais."""
    from agents.db import run_dml

    tmp, _ = env
    assert _commit(tmp, "m.apkg", notes=_notes("mc", 2))["status"] == "ok"
    assert mcp_tools.buscar_cards("a\x00b")["status"] == "error"
    deck = next(d for d in mcp_tools.listar_decks_cards()["decks"] if d["name"] == "Japonês::Kaishi 1.5k")
    card = mcp_tools.ler_deck_cards(deck["id"])["cards"][0]
    assert card["campos"]["Word"].startswith("食べる") and card["campos"]["Audio"] == "[sound:word_a.mp3]"
    found = mcp_tools.buscar_cards("食べる")["cards"][0]
    assert {m["filename"] for m in found["midias_arquivos"]} == {"word_a.mp3", "sent_b.mp3", "pic.png"}
    run_dml("UPDATE anki_notes SET tags = array_append(tags, 'leech')")
    leech = mcp_tools.listar_leeches_cards()["cards"][0]
    assert all(m["available"] and m["url"].startswith("/api/kurisu/cards/media/") for m in leech["midias_arquivos"]) and leech["midias_arquivos"]


def test_upload_gcs_usa_if_generation_match_zero_e_trata_412_como_dedup(monkeypatch):
    """``GcsStorage.put`` envia com ``if_generation_match=0``; 412 (já existe) não é erro."""
    class PreconditionFailed(Exception):
        code = 412

    calls = []

    class Blob:
        def upload_from_string(self, data, content_type=None, if_generation_match=None):
            calls.append(if_generation_match)
            if len(calls) == 2:
                raise PreconditionFailed("já existe")

    class Bucket:
        def blob(self, key):
            return Blob()

    monkeypatch.setattr(media.GcsStorage, "_bucket", lambda self: Bucket())
    storage = media.GcsStorage()
    storage.put("k", b"x", "image/png")
    storage.put("k", b"x", "image/png")  # 412: tratado como dedup
    assert calls == [0, 0]
    mem = media.MemoryStorage()
    mem.put("k", b"1", "x")
    mem.put("k", b"2", "x")
    assert mem.objects["k"] == b"1" and mem.puts == 1  # zero sobrescrita


def test_day_learn_com_historico_e_negativos_sem_historico_usam_type(env):
    """queue=3 com revlog continua ``day_learn``; suspenso sem histórico usa ``type`` e o formato do ``due``."""
    from agents.db import run_select

    tmp, _ = env
    crt = 1_600_000_000
    base = int(datetime(2026, 1, 1, tzinfo=SP).timestamp() * 1000)
    notes = _notes("dl", 4)
    notes[0].update(type=3, queue=3, due=2200, ivl=7, factor=2500, reps=5, lapses=1)  # com revlog
    notes[1].update(type=1, queue=-1, due=int(datetime(2026, 12, 25, 9, 0, tzinfo=SP).timestamp()), ivl=0, factor=2500, reps=1)
    notes[2].update(type=3, queue=-1, due=2300, ivl=9, factor=2500, reps=6, lapses=1)  # relearn suspenso, due em dias
    notes[3].update(type=2, queue=-1, due=2000, ivl=20, factor=2500, reps=4)
    revlog = [(base, notes[0]["id"] * 10, 1, 0, 0)]
    assert _commit(tmp, "dl.apkg", False, notes=notes, revlog=revlog)["status"] == "ok"
    cards = {r["guid"]: r for r in run_select("""SELECT n.guid, c.queue, c.prev_queue, c.due_at FROM anki_cards c
                                                 JOIN anki_notes n ON n.id = c.note_id""")}
    due0 = datetime.fromtimestamp(crt, SP).date() + timedelta(days=2200)
    assert cards["dl-0"]["queue"] == "day_learn" and cards["dl-0"]["due_at"].astimezone(SP).date() == due0
    assert cards["dl-1"]["queue"] == "suspended" and cards["dl-1"]["prev_queue"] == "learn"
    assert cards["dl-1"]["due_at"] == datetime(2026, 12, 25, 9, 0, tzinfo=SP)
    assert cards["dl-2"]["prev_queue"] == "day_learn"
    assert cards["dl-2"]["due_at"].astimezone(SP).date() == datetime.fromtimestamp(crt, SP).date() + timedelta(days=2300)
    assert cards["dl-3"]["prev_queue"] == "review"


def test_fixture_moderna_anki21b_template_e_pitch_exatos(env):
    """T017: após importar o ``.anki21b``, template (2 áudios + Pitch) e conteúdo do Pitch são EXATAMENTE os da fixture."""
    from agents.db import run_select

    tmp, _ = env
    assert _commit(tmp, "mod.apkg", build=B.build_v18)["status"] == "ok"
    template = run_select("SELECT templates FROM anki_notetypes WHERE anki_mid = 555")[0]["templates"][0]
    assert template["qfmt"] == "{{Word}}" and template["afmt"] == B.TEMPLATE_BACK
    assert "{{Audio}}{{SentenceAudio}}{{Pitch}}" in template["afmt"]
    pitch = run_select("SELECT fields->>'Pitch' AS p FROM anki_notes WHERE guid = 'kaishi-0'")[0]["p"]
    assert pitch == '<span class="pitch">た↓べる</span><img src="pic.png">'


# ── rodada final do Lupa: orçamento exato, skip sem mexer em vínculos, nomes longos, devolução e day_learn ──────

def test_orcamento_no_teto_exato_preview_e_commit_aceitam_e_um_byte_a_menos_recusa(env, monkeypatch):
    """O commit conta a coleção 1 vez só: com o teto igual aos bytes reais, preview E commit aceitam; teto-1 recusa."""
    tmp, _ = env
    pkg = B.build_v18(tmp / "x.apkg", notes=_notes("x", 2))
    with importer.Package(pkg, tmp) as package:  # mede o total real: manifesto + coleção + todas as mídias
        package.open_collection().close()
        for zip_name in package.media:
            package.read_media(zip_name)
        exato = package.budget.used
    monkeypatch.setattr(importer, "MAX_TOTAL_DECOMPRESSED_BYTES", exato - 1)
    assert importer.preview_apkg(pkg, "x.apkg")["status"] == "error"
    monkeypatch.setattr(importer, "MAX_TOTAL_DECOMPRESSED_BYTES", exato)
    prev = importer.preview_apkg(pkg, "x.apkg")
    assert prev["status"] == "ok", prev
    done = importer.commit_apkg(prev["import_token"])
    assert done["status"] == "ok" and done["notes_created"] == 2, done


def test_skip_nao_toca_nos_vinculos_de_midia_de_notas_mantidas(env):
    """Reimportar com ``skip`` + upload homônimo falho: as 3 notas são mantidas e os 3 vínculos do Pitch seguem intactos."""
    tmp, storage = env
    assert _commit(tmp, "a.apkg", notes=_notes("sk", 3))["status"] == "ok"
    sql = ("SELECT COUNT(*) AS n FROM anki_note_media nm JOIN anki_media m ON m.id = nm.media_id "
           "WHERE nm.field_name = 'Pitch' AND m.filename = 'pic.png'")
    assert _count(sql) == 3
    antigo = storage.put

    def falha(key, data, content_type):
        if data.endswith(b"\x09"):
            raise OSError("rede caiu")
        antigo(key, data, content_type)

    storage.put = falha
    done = _commit(tmp, "b.apkg", notes=_notes("sk", 3), duplicate_policy="skip",
                   media_set={**B.MEDIA, "pic.png": _png(b"\x09")})
    assert done["status"] == "ok" and done["notes_kept"] == 3 and done["notes_created"] == 0
    assert _count(sql) == 3


def test_candidatos_de_nome_respeitam_255_caracteres():
    """Com nome-base de 255 chars, todos os candidatos com sufixo continuam ≤ 255 e distintos."""
    nome = "a" * 251 + ".png"
    candidatos = list(media._candidate_names(nome, "ab" * 32))  # noqa: SLF001
    assert candidatos[0] == nome and len(candidatos) == len(set(candidatos)) == 11
    assert all(len(c) <= media.MAX_FILENAME and c.endswith(".png") for c in candidatos)


def test_nomes_esgotados_contam_como_media_skipped(env):
    """Sem nome livre (todos os candidatos ocupados por outro conteúdo): a mídia conta em ``media_skipped``."""
    import hashlib
    from agents.db import run_dml

    tmp, _ = env
    novo = _png(b"\x07")
    sha = hashlib.sha256(novo).hexdigest()
    for nome in media._candidate_names("pic.png", sha):  # noqa: SLF001
        run_dml("INSERT INTO anki_media (filename, sha256, mime_type, size_bytes, gcs_key, kind) "
                f"VALUES ('{nome}', 'outro', 'image/png', 1, 'k', 'image')")
    done = _commit(tmp, "e.apkg", notes=_notes("e", 1), media_set={"pic.png": novo})
    assert done["status"] == "ok" and done["media_skipped"] == 1 and done["media_imported"] == 0


def test_fonte_renomeada_em_tipo_reutilizado_cria_variante_sem_tocar_no_antigo(env):
    """NoteType já existente + fonte renomeada: o deck novo usa uma variante; o tipo antigo e o deck antigo ficam intactos."""
    import hashlib
    from agents.db import run_select

    tmp, _ = env
    assert _commit(tmp, "a.apkg", notes=_notes("va", 1))["status"] == "ok"
    nova = B.WOFF2 + b"nova"
    novo_nome = f"_font_{hashlib.sha256(nova).hexdigest()[:8]}.woff2"
    assert _commit(tmp, "b.apkg", notes=_notes("vb", 1), media_set={**B.MEDIA, "_font.woff2": nova})["media_renamed"] == 1
    # Reimportar o mesmo pacote com outros GUIDs reaproveita a mesma variante (não cria uma por importação).
    assert _commit(tmp, "c.apkg", notes=_notes("vc", 1), media_set={**B.MEDIA, "_font.woff2": nova})["status"] == "ok"
    antigo = run_select("SELECT css FROM anki_notetypes WHERE anki_mid = 555")[0]["css"]
    assert "'_font.woff2'" in antigo and novo_nome not in antigo
    variantes = run_select("SELECT id, css FROM anki_notetypes WHERE anki_mid IS NULL AND name LIKE 'Kaishi 1.5k (mídia %%'")
    assert len(variantes) == 1 and novo_nome in variantes[0]["css"]
    usados = {r["guid"]: r["notetype_id"] for r in run_select("SELECT guid, notetype_id FROM anki_notes WHERE guid LIKE 'v%%'")}
    assert usados["vb-0"] == usados["vc-0"] == variantes[0]["id"] and usados["va-0"] != variantes[0]["id"]


def test_give_back_mantem_o_flock_durante_a_devolucao(env, monkeypatch):
    """Coleta intercalada no meio do ``_give_back`` (mtime/carência vencidos) não vê a pasta destravada."""
    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "g.apkg"), "g.apkg")["import_token"]
    origin, taken, _ = importer._consume(token)
    os.utime(taken, (1, 1))
    real_clock = importer._clock()
    monkeypatch.setattr(importer, "_clock", lambda: real_clock + 10 * importer.USED_GRACE_SECONDS)
    real_rename = os.rename
    vistos = []

    def rename_com_coleta(src, dst):
        vistos.append(importer.cleanup_expired())  # o coletor roda EXATAMENTE durante a devolução
        real_rename(src, dst)

    monkeypatch.setattr(importer.os, "rename", rename_com_coleta)
    importer._give_back(origin, taken)
    assert vistos == [0] and (origin / "package.bin").exists() and not (origin / ".lock").exists()
    assert not taken.exists()


def test_replay_com_fila_negativa_e_interday_preserva_day_learn(env):
    """Suspenso/enterrado em (re)aprendizado entre dias, COM revlog: ``prev_queue`` fica ``day_learn`` (due em SP)."""
    from agents.db import run_select

    tmp, _ = env
    crt = 1_600_000_000
    base = int(datetime(2026, 1, 1, tzinfo=SP).timestamp() * 1000)
    notes = _notes("nq", 2)
    notes[0].update(type=3, queue=-1, due=2300, ivl=9, factor=2500, reps=6, lapses=1)
    notes[1].update(type=1, queue=-2, due=2400, ivl=0, factor=2500, reps=1)
    revlog = [(base + i, n["id"] * 10, 1, 0, 0) for i, n in enumerate(notes)]
    assert _commit(tmp, "nq.apkg", False, notes=notes, revlog=revlog)["status"] == "ok"
    cards = {r["guid"]: r for r in run_select("""SELECT n.guid, c.queue, c.prev_queue, c.due_at FROM anki_cards c
                                                 JOIN anki_notes n ON n.id = c.note_id""")}
    dia = datetime.fromtimestamp(crt, SP).date()
    assert cards["nq-0"]["queue"] == "suspended" and cards["nq-0"]["prev_queue"] == "day_learn"
    assert cards["nq-0"]["due_at"].astimezone(SP).date() == dia + timedelta(days=2300)
    assert cards["nq-1"]["queue"] == "sched_buried" and cards["nq-1"]["prev_queue"] == "day_learn"
    assert cards["nq-1"]["due_at"].astimezone(SP).date() == dia + timedelta(days=2400)


# ── últimos ajustes: trava por token fora da pasta, update com variante e extensão gigante ──────────────────────

def _fds() -> int:
    """Quantidade de descritores abertos do processo."""
    return len(os.listdir("/proc/self/fd"))


def test_consume_logo_apos_o_rename_do_give_back_nao_ve_o_token_pela_metade(env, monkeypatch):
    """Um novo ``_consume`` logo após o rename da devolução é recusado (trava ativa); depois dela o pacote volta, sem vazar fd."""
    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "r.apkg"), "r.apkg")["import_token"]
    antes = _fds()
    origin, taken, _ = importer._consume(token)
    real_rename = os.rename
    tentativas = []

    def rename_e_consome(src, dst):
        real_rename(src, dst)
        try:
            importer._consume(token)  # retry concorrente imediatamente após o rename
        except importer.PackageError as exc:
            tentativas.append(exc.status)

    monkeypatch.setattr(importer.os, "rename", rename_e_consome)
    importer._give_back(origin, taken)
    monkeypatch.undo()
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp / "staging"))
    assert tentativas == ["not_found"] and (origin / "package.bin").exists()
    origin2, taken2, _ = importer._consume(token)  # após a devolução o pacote continua acessível
    importer._release(taken2, discard=True)
    shutil_rm = __import__("shutil").rmtree
    shutil_rm(taken2, ignore_errors=True)
    assert importer.cleanup_expired() == 0 and _fds() == antes
    assert not any(importer.staging_root().iterdir())


def test_consume_concorrente_em_commit_ativo_e_recusado_sem_renomear(env):
    """Com o ``flock`` do token ocupado, ``_consume`` falha com ``not_found`` e a pasta fica onde está; sem fd vazado."""
    tmp, _ = env
    token = importer.preview_apkg(B.build_v11(tmp / "k.apkg"), "k.apkg")["import_token"]
    fd = importer._try_lock(importer._lock_path(importer._lock_id(token)), create=True)
    antes = _fds()
    with pytest.raises(importer.PackageError) as exc:
        importer._consume(token)
    assert exc.value.status == "not_found" and (importer.staging_root() / token).exists() and _fds() == antes
    os.close(fd)


def test_update_por_guid_move_a_nota_para_a_variante_do_notetype(env):
    """``update`` + fonte homônima com outro SHA: a nota atualizada aponta para a variante (CSS com a fonte renomeada)."""
    import hashlib
    from agents.db import run_dml, run_select

    tmp, _ = env
    assert _commit(tmp, "a.apkg", notes=_notes("up", 1))["status"] == "ok"
    antigo = run_select("SELECT notetype_id FROM anki_notes WHERE guid = 'up-0'")[0]["notetype_id"]
    run_dml("UPDATE anki_notes SET kurisu_notes = 'minha nota' WHERE guid = 'up-0'")
    nova = B.WOFF2 + b"nova"
    novo_nome = f"_font_{hashlib.sha256(nova).hexdigest()[:8]}.woff2"
    done = _commit(tmp, "b.apkg", notes=_notes("up", 1), duplicate_policy="update", media_set={**B.MEDIA, "_font.woff2": nova})
    assert done["status"] == "ok" and done["notes_updated"] == 1
    row = run_select("""SELECT n.notetype_id, n.kurisu_notes, t.css, t.anki_mid FROM anki_notes n
                        JOIN anki_notetypes t ON t.id = n.notetype_id WHERE n.guid = 'up-0'""")[0]
    assert row["notetype_id"] != antigo and row["anki_mid"] is None and novo_nome in row["css"]
    assert row["kurisu_notes"] == "minha nota"


def test_extensao_gigante_continua_dentro_de_255_e_passa_no_validador(env):
    """Nome ``a.`` + 253 letras (PNG válido): todo candidato tem ≤ 255 chars e passa por ``safe_filename``."""
    nome = "a." + "b" * 253
    for sha in ("ab" * 32, "cd" * 32):
        candidatos = list(media._candidate_names(nome, sha))  # noqa: SLF001
        assert len(candidatos) == len(set(candidatos))
        assert all(len(c) <= media.MAX_FILENAME and media.safe_filename(c) == c for c in candidatos)


# ── micro-ajustes: fd sempre fechado quando o unlink falha e candidatos sempre válidos ─────────────────────────

def test_unlink_com_permission_error_nao_vaza_fd_nos_tres_caminhos(env, monkeypatch):
    """``PermissionError`` ao apagar a trava (release, coletor de órfãs, rename falho) não deixa descritor aberto."""
    from pathlib import Path

    tmp, _ = env
    real_unlink = Path.unlink

    def unlink_falho(self, *a, **kw):
        if self.name.startswith(".lock-"):
            raise PermissionError("sem permissão")
        return real_unlink(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", unlink_falho)
    antes = _fds()
    # 1) _release(discard=True)
    token = importer.preview_apkg(B.build_v11(tmp / "p1.apkg"), "p1.apkg")["import_token"]
    _, taken, _ = importer._consume(token)
    importer._release(taken, discard=True)
    assert _fds() == antes
    # 2) coletor de trava órfã (sem pasta correspondente)
    orfa = importer._lock_path("f" * 32)
    orfa.write_text("")
    importer.cleanup_expired()
    assert _fds() == antes
    # 3) falha de rename em _consume (token válido, mas inexistente)
    with pytest.raises(importer.PackageError):
        importer._consume("A" * 43)
    assert _fds() == antes


def test_candidatos_com_espaco_exposto_pelo_corte_passam_no_safe_filename():
    """``"a." + "b"*243 + " " + "b"*9``: nenhum candidato termina em espaço/ponto e todos passam no validador."""
    nome = "a." + "b" * 243 + " " + "b" * 9
    candidatos = list(media._candidate_names(nome, "ab" * 32))  # noqa: SLF001
    assert len(candidatos) >= 2
    assert all(len(c) <= media.MAX_FILENAME and media.safe_filename(c) == c for c in candidatos[1:])
