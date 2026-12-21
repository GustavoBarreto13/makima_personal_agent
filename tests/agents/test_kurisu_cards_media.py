"""Testes de ``media.py`` e ``templates.py``: magic bytes, nomes seguros, SVG, dedup/ordem de upload e TTS."""

import hashlib
import os

import pytest

from agents.kurisu.cards import media, templates

DB = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
FRAME = b"\xff\xfb\x90\x00" + b"\0" * 413  # frame MPEG-1 L3 completo (417 bytes)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 30


# ── puros (sem banco) ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("data,ext,kind", [
    (b"ID3\x03\0\0\0\0\0\0" + FRAME, ".mp3", "audio"), (FRAME, ".mp3", "audio"), (b"OggS\0\x02" + b"\0" * 20, ".ogg", "audio"),
    (b"OggS\0\x02" + b"\0" * 20 + b"OpusHead", ".opus", "audio"), (b"RIFF\0\0\0\0WAVEfmt ", ".wav", "audio"),
    (b"\0\0\0\x18ftypM4A \0\0", ".m4a", "audio"), (PNG, ".png", "image"), (b"\xff\xd8\xff\xe0" + b"\0" * 12, ".jpg", "image"),
    (b"RIFF\0\0\0\0WEBPVP8 ", ".webp", "image"), (b"GIF89a" + b"\0" * 10, ".gif", "image"),
    (b"\0\0\0\x1cftypavif\0\0", ".avif", "image"), (b"wOF2" + b"\0" * 12, ".woff2", "font"),
    (b"wOFF" + b"\0" * 12, ".woff", "font"), (b"\0\x01\0\0" + b"\0" * 12, ".ttf", "font"), (b"OTTO" + b"\0" * 12, ".otf", "font"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', ".svg", "image"),
])
def test_sniff_por_magic_bytes(data, ext, kind):
    """O tipo vem dos primeiros bytes, para todos os formatos aceitos."""
    found = media.sniff(data)
    assert found and found[0] == ext and found[2] == kind


def test_sniff_recusa_conteudo_desconhecido():
    """HTML/executável disfarçado não é mídia."""
    assert media.sniff(b"<html><script>alert(1)</script></html>") is None
    assert media.sniff(b"MZ\x90\x00" + b"\0" * 20) is None


@pytest.mark.parametrize("name", ["../x.png", "a/b.png", "a\\b.png", "x\x00.png", "..", "", " a.png", "a..png", "a" * 300])
def test_nomes_inseguros_sao_recusados(name):
    """Path traversal, NUL, barra, nome vazio ou gigante."""
    with pytest.raises(ValueError):
        media.safe_filename(name)


def test_nome_valido_e_fonte_preservada():
    """``_font.woff2`` (nome do Kaishi) passa intacto."""
    assert media.safe_filename("_font.woff2") == "_font.woff2"


def test_prepare_extensao_precisa_combinar_com_o_conteudo():
    """Um .png que na verdade é MP3 é recusado; tamanho acima de 20 MB também."""
    with pytest.raises(ValueError):
        media.prepare(b"ID3\x03\0\0\0\0\0\0" + FRAME, "falso.png")
    with pytest.raises(ValueError):
        media.prepare(b"ID3\x03\0\0\0\0\0\0" + FRAME + b"\0" * media.MAX_BYTES, "grande.mp3")
    assert media.prepare(PNG, "ok.png").gcs_key == f"cards/media/{hashlib.sha256(PNG).hexdigest()[:2]}/{hashlib.sha256(PNG).hexdigest()}.png"


def test_svg_sanitizado_remove_script_eventos_e_href_externo():
    """Image Occlusion: tudo que executa ou busca algo fora sai; o desenho fica."""
    svg = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="x()">'
           b'<script>alert(1)</script><foreignObject><div/></foreignObject><rect onclick="y()" width="5" height="5"/>'
           b'<a href="javascript:alert(1)"><circle r="2"/></a><image xlink:href="http://evil/x.png"/>'
           b'<use href="#ok"/></svg>')
    clean = media.sanitize_svg(svg).lower()
    for bad in (b"script", b"foreignobject", b"onload", b"onclick", b"javascript:", b"evil"):
        assert bad not in clean
    # Lista de permissão: o desenho (rect) fica; <use>, <a>, <image> e qualquer href somem.
    assert b"<rect" in clean and b"href" not in clean and b"<use" not in clean and b"<image" not in clean


def test_svg_com_doctype_ou_entity_e_recusado():
    """XXE: DOCTYPE/ENTITY nunca passam."""
    with pytest.raises(ValueError):
        media.sanitize_svg(b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>')


def test_templates_texto_limpo_furigana_midias_e_cloze():
    """Texto limpo sem script/style, furigana legível nos dois formatos, mídias locais e cloze."""
    html = '<style>x{}</style><div>Olá</div><script>alert(1)</script><ruby>食<rt>た</rt></ruby>べる<br>食[た]べる [sound:a.mp3]'
    assert templates.clean_text(html) == "Olá\n食(た)べる\n食(た)べる"
    media_found = templates.list_media('[sound:a.mp3] <img src="b.png"> <img src=\'c.png\'> <img src="http://x/y.png"> <img src="data:image/png;base64,AA">')
    assert media_found == {"audio": ["a.mp3"], "images": ["b.png", "c.png"]}
    assert templates.cloze_parts("{{c1::犬::いぬ}} と {{c2::猫}}") == [
        {"n": 1, "answer": "犬", "hint": "いぬ"}, {"n": 2, "answer": "猫", "hint": None}]
    assert templates.cloze_readable("A {{c1::capital::cidade}}") == "A capital [cidade]"
    assert templates.cloze_readable("A {{c1::capital}}", reveal=False) == "A [...]"
    assert templates.clean_text("{{c1::a}}", keep_cloze=False) == "a"


# ── com banco e armazenamento em memória ────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_media_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def mem(_banco):
    """Armazenamento em memória injetado e tabelas de mídia limpas."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_note_media, anki_media, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    storage = media.MemoryStorage()
    media.set_storage(storage)
    yield storage
    media.set_storage(None)


@DB
def test_upload_dedup_por_sha_e_chave_no_bucket(mem):
    """Mesmo conteúdo com outro nome reaproveita o objeto; a chave segue cards/media/<sha[:2]>/<sha><ext>."""
    from agents.db import run_select

    a = media.store_media(PNG, "a.png")
    assert a["status"] == "ok" and a["media"]["gcs_key"] in mem.objects
    b = media.store_media(PNG, "b.png")
    assert b["status"] == "ok" and b["media"]["gcs_key"] == a["media"]["gcs_key"]
    assert len(mem.objects) == 1
    assert run_select("SELECT COUNT(*) AS n FROM anki_media")[0]["n"] == 2
    assert media.store_media(PNG, "a.png")["reused"] is True


@DB
def test_upload_falho_nao_cria_linha_no_banco(mem):
    """Se o upload ao GCS falha, anki_media continua vazia (upload SEMPRE antes do INSERT)."""
    from agents.db import run_select

    class Quebrado:
        def put(self, *a):
            raise OSError("rede fora")

        def get(self, key):
            raise KeyError(key)

    media.set_storage(Quebrado())
    result = media.store_media(PNG, "x.png")
    assert result["status"] == "error"
    assert run_select("SELECT COUNT(*) AS n FROM anki_media")[0]["n"] == 0


@DB
def test_mesmo_nome_com_outro_conteudo_no_upload_ganha_sufixo(mem):
    """Upload com nome já usado por outro conteúdo não sobrescreve: renomeia com parte do hash."""
    media.store_media(PNG, "x.png")
    other = media.store_media(PNG + b"\x01", "x.png")
    assert other["status"] == "ok" and other["media"]["filename"] != "x.png"


@DB
def test_sync_note_media_liga_sound_e_img_e_acusa_ausentes(mem):
    """anki_note_media é recalculada a partir dos campos; arquivo inexistente é reportado."""
    from agents.db import run_select
    from agents.kurisu.cards import tools

    a = media.store_media(PNG, "pic.png")
    deck = tools.create_deck("D")["deck"]
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    res = tools.create_note(nt, {"Frente": 'texto <img src="pic.png"> [sound:faltando.mp3]', "Verso": "x"}, deck["id"])
    assert res["status"] == "ok", res
    note = res["note"]
    with tools._cursor() as cur:
        result = media.sync_note_media(cur, note["id"], note["fields"])
    assert result == {"linked": 1, "missing": ["faltando.mp3"]}
    assert run_select("SELECT media_id FROM anki_note_media")[0]["media_id"] == a["media"]["id"]


class _FakeTts(media.TtsProvider):
    """Provedor falso: devolve MP3 fixo e guarda a voz pedida."""

    def __init__(self):
        self.calls = []

    def voice_for(self, lang, voice=None):
        return voice or media.DEFAULT_VOICES[lang]

    def synthesize(self, text, lang, voice=None):
        self.calls.append((text, lang, self.voice_for(lang, voice)))
        return b"ID3\x03\0\0\0\0\0\0" + FRAME + text.encode()


@DB
def test_tts_gera_mp3_deduplicado_e_devolve_tag_sound(mem):
    """O áudio vira mídia real tts_<lang>_<sha12>.mp3; repetir o texto reaproveita; vozes padrão por idioma."""
    fake = _FakeTts()
    first = media.generate_tts("食べる", "ja", provider=fake)
    assert first["status"] == "ok" and first["tag"] == f"[sound:{first['filename']}]"
    assert first["filename"].startswith("tts_ja_") and first["filename"].endswith(".mp3") and len(first["filename"]) == len("tts_ja_") + 12 + 4
    assert media.generate_tts("食べる", "ja", provider=fake)["reused"] is True
    media.generate_tts("hello", "en", provider=fake)
    media.generate_tts("olá", "pt", provider=fake)
    assert [c[2] for c in fake.calls][:1] == ["ja-JP-NanamiNeural"]
    assert {c[2] for c in fake.calls} == {"ja-JP-NanamiNeural", "en-US-AriaNeural", "pt-BR-FranciscaNeural"}
    assert media.generate_tts("", "ja", provider=fake)["status"] == "error"


def test_edge_provider_vozes_padrao_e_voz_invalida():
    """EdgeTtsProvider escolhe a voz padrão do idioma e recusa nome de voz estranho (sem rede)."""
    p = media.EdgeTtsProvider()
    assert p.voice_for("ja") == "ja-JP-NanamiNeural" and p.voice_for("pt-BR") == "pt-BR-FranciscaNeural"
    with pytest.raises(ValueError):
        p.voice_for("ja", "../etc")


# ── SVG por lista de permissão, MP3 estrutural e referências ───────────────────────────────────────────────────

SVG_NS = b'xmlns="http://www.w3.org/2000/svg"'


@pytest.mark.parametrize("svg", [
    b'<svg ' + SVG_NS + b'><style>@import url(http://x);</style><rect width="1" height="1"/></svg>',
    b'<svg ' + SVG_NS + b'><rect width="1" height="1" style="fill:url(http://x)"/></svg>',
    b'<svg ' + SVG_NS + b'><rect width="1" height="1" fill="url(http://evil/x.svg#a)"/></svg>',
    b'<svg ' + SVG_NS + b'><rect width="1" height="1" fill="java\\73 cript:alert(1)"/></svg>',
    b'<svg ' + SVG_NS + b' xmlns:xlink="http://www.w3.org/1999/xlink"><use xlink:href="http://evil/#a"/><rect width="1" height="1"/></svg>',
    b'<svg ' + SVG_NS + b'><animate attributeName="href" values="javascript:x()"/><rect width="1" height="1"/></svg>',
])
def test_svg_allowlist_remove_vetores_de_css_href_e_animacao(svg):
    """Nada de style, url() externo, escape CSS, href ou animação sobrevive; o desenho permitido fica."""
    clean = media.sanitize_svg(svg).lower()
    for bad in (b"style", b"evil", b"http://x", b"javascript", b"\\", b"href", b"animate", b"@import", b"url(http"):
        assert bad not in clean
    assert b"<rect" in clean


def test_svg_mantem_so_o_permitido_e_ancora_interna_em_fill():
    """Elementos e atributos de desenho passam; ``fill="url(#id)"`` (interno) é aceito, texto só em <text>."""
    clean = media.sanitize_svg(b'<svg ' + SVG_NS + b' viewBox="0 0 10 10"><g><path d="M0 0L5 5" fill="url(#g)"/>'
                               b'<text x="1" y="2">oi</text><rect/></g></svg>')
    assert b'viewBox="0 0 10 10"' in clean and b"<path" in clean and b"<text" in clean and b"oi" in clean and b'fill="url(#g)"' in clean


@pytest.mark.parametrize("svg", [
    b'<?xml version="1.0"?><!DOCTYPE svg><svg ' + SVG_NS + b'/>',
    '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>'.encode("utf-16"),
    b'<svg ' + SVG_NS + b'><?php system("x"); ?></svg>',
    b'<svg ' + SVG_NS + b'>' + b"<g>" * 40 + b"</g>" * 40 + b'</svg>',
    b'<svg ' + SVG_NS + b'>' + b"<g/>" * (media.MAX_SVG_NODES + 5) + b'</svg>',
    b'<html/>', b'<svg ',
])
def test_svg_estrutura_invalida_e_erro_controlado(svg):
    """DOCTYPE/ENTITY/PI (inclusive em UTF-16), profundidade acima de 32, nós acima de 5000 e XML quebrado: ValueError."""
    with pytest.raises(ValueError):
        media.sanitize_svg(svg)


def test_mp3_estrutural_id3_truncado_ou_sem_frames_e_recusado():
    """ID3 só vale com tamanho synchsafe coerente e um frame MPEG válido logo depois."""
    frame = FRAME
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x00" + frame)[0] == ".mp3"
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x00" + frame[:68]) is None  # frame diz 417 bytes, só há 68
    # ID3 com 5 bytes de tag: o frame começa em 10 + 5.
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x05" + b"x" * 5 + frame)[0] == ".mp3"
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x00") is None  # truncado
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x05xxxxx") is None  # tamanho promete 5 bytes e nada vem depois
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\0" * 70) is None  # sem frames
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x00\xff\xe0\x00\x00" + b"\0" * 8) is None  # camada reservada
    assert media.sniff(b"ID3\x03\x00\x00\x00\x00\x00\x80\x00" + frame) is None  # synchsafe com bit alto
    assert media.sniff(b"\xff\xfb\xf0\x00" + b"\0" * 420) is None  # taxa de bits inválida


def test_rewrite_references_troca_sound_e_img_sem_tocar_o_resto():
    """Só os nomes renomeados mudam; áudio, imagem com espaço/aspas e texto comum seguem iguais."""
    fields = {"A": "oi [sound:a.mp3] [sound:b.mp3]", "B": "<img src='p q.png'> <img src=\"x.png\">", "C": 3}
    out = media.rewrite_references(fields, {"a.mp3": "a_1.mp3", "p q.png": "p q_2.png"})
    assert out["A"] == "oi [sound:a_1.mp3] [sound:b.mp3]" and out["C"] == 3
    assert templates.list_media(out["B"]) == {"audio": [], "images": ["p q_2.png", "x.png"]}
