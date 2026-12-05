"""Spec 080 · fatia 4 (US5) — anexos do Caderno.

O motor puro roda sem banco; a persistência roda contra um PostgreSQL descartável com um bucket falso:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_attachments.py -v
"""

import os
from datetime import datetime, timezone

import pytest

from agents.kurisu.notes import attachments as A, paths

_BUCKET_REAL = A._bucket   # antes de qualquer teste trocar por um falso
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"x" * 32


# ── motor puro ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("data,mime", [
    (PNG, "image/png"), (JPG, "image/jpeg"), (b"GIF89a" + b"\0" * 10, "image/gif"),
    (b"RIFF\0\0\0\0WEBPVP8 ", "image/webp"), (b"\0\0\0\x1cftypavif" + b"\0" * 4, "image/avif"), (PDF, "application/pdf"),
])
def test_sniff_reconhece_os_tipos_aceitos(data, mime):
    assert A.sniff(data) == mime


@pytest.mark.parametrize("data", [b"", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
                                  b"MZ\x90\x00", b"#!/bin/sh\n", b"PK\x03\x04", b"<html></html>"])
def test_sniff_recusa_svg_executavel_e_o_resto(data):
    assert A.sniff(data) is None


def test_nome_generico_do_navegador_vira_data_e_hora_locais():
    quando = datetime(2026, 12, 5, 2, 30, 15, tzinfo=timezone.utc)   # 23:30:15 do dia 4 em Brasília
    assert A.base_name("image.png", "image/png", quando) == "Imagem 2026-12-04 233015.png"
    assert A.base_name("", "application/pdf", quando) == "PDF 2026-12-04 233015.pdf"
    assert A.base_name("Captura1.png", "image/png", quando).startswith("Imagem ")


def test_nome_do_usuario_e_limpo_e_ganha_a_extensao_detectada():
    agora = datetime.now(timezone.utc)
    assert A.base_name("Diagrama do projeto.jpeg", "image/jpeg", agora) == "Diagrama do projeto.jpg"
    assert A.base_name("a/b\\c:d?.png", "image/png", agora) == "c-d-.png"   # só o último trecho, sem caracteres proibidos


def test_nome_repetido_ganha_numero_sem_diferenciar_caixa():
    assert A.unique_name({"foto.png"}, "FOTO.png") == "FOTO (2).png"
    assert A.unique_name({"foto.png", "foto (2).png"}, "foto.png") == "foto (3).png"
    assert A.unique_name(set(), "foto.png") == "foto.png"


def test_alvo_de_anexo():
    assert paths.is_attachment_target("anexos/x.png") and paths.is_attachment_target(" Anexos/X.PDF")
    assert not paths.is_attachment_target("Anexos de reunião") and not paths.is_attachment_target("Nota")


# ── persistência (banco + bucket falso) ──────────────────────────────────────────────────────────────────────────

db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


class _Blob:
    def __init__(self, store, key): self.store, self.key = store, key
    def upload_from_string(self, data, content_type=None): self.store[self.key] = (data, content_type)
    def download_as_bytes(self): return self.store[self.key][0]


class _Bucket:
    def __init__(self): self.objects: dict = {}
    def blob(self, key): return _Blob(self.objects, key)


@pytest.fixture()
def banco(monkeypatch):
    from agents.kurisu.notes import schema
    from tests.agents.db_testing import banco_temporario
    bucket = _Bucket()
    monkeypatch.setattr(A, "_bucket", lambda: bucket)
    with banco_temporario("kurisu_attachments_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield bucket


@db
def test_guarda_no_bucket_e_devolve_caminho_do_vault(banco):
    r = A.store(PNG, "image.png")
    assert r["status"] == "ok" and not r["reused"]
    a = r["attachment"]
    assert a["path"].startswith("anexos/Imagem ") and a["path"].endswith(".png") and a["mime"] == "image/png"
    assert a["size"] == len(PNG)
    (key,) = banco.objects
    assert key.startswith("caderno/anexos/") and banco.objects[key] == (PNG, "image/png")


@db
def test_mesmo_conteudo_reaproveita_a_linha_e_o_objeto(banco):
    a = A.store(PNG, "a.png")["attachment"]
    r = A.store(PNG, "outro-nome.png")
    assert r["reused"] and r["attachment"]["id"] == a["id"] and r["attachment"]["path"] == a["path"]
    assert len(banco.objects) == 1


@db
def test_conteudo_diferente_com_mesmo_nome_ganha_numero(banco):
    um = A.store(PNG, "foto.png")["attachment"]
    dois = A.store(PNG + b"\x01", "foto.png")["attachment"]
    assert um["path"] == "anexos/foto.png" and dois["path"] == "anexos/foto (2).png"


@db
def test_recusa_sem_gravar_nada(banco):
    assert A.store(b"", "x.png")["status"] == "error"
    assert "não aceito" in A.store(b"<svg/>", "x.svg")["message"]
    assert "limite" in A.store(b"%PDF-" + b"0" * A.MAX_BYTES, "x.pdf")["message"]
    assert not banco.objects


@db
def test_le_por_id_e_por_caminho_e_nao_acha_o_que_nao_existe(banco):
    a = A.store(PDF, "Contrato.pdf")["attachment"]
    por_id = A.read(attachment_id=a["id"])
    por_caminho = A.read(path="ANEXOS/contrato.PDF")       # o vault não diferencia caixa
    assert por_id["data"] == PDF == por_caminho["data"]
    assert por_id["attachment"]["mime"] == "application/pdf"
    assert A.read(attachment_id="nao-existe")["status"] == "error"
    assert A.read(path="anexos/fantasma.png")["status"] == "error"


@db
def test_falha_do_bucket_nao_deixa_linha_solta(banco, monkeypatch):
    class Quebrado:
        def blob(self, key): raise ConnectionError("sem rede")
    monkeypatch.setattr(A, "_bucket", lambda: Quebrado())
    r = A.store(PNG, "x.png")
    assert r["status"] == "error" and "agora" in r["message"]
    from agents.kurisu.notes import tools as T
    with T._cursor() as cur:   # noqa: SLF001
        cur.execute("SELECT COUNT(*) AS n FROM kurisu_attachments")
        assert cur.fetchone()["n"] == 0


@db
def test_sem_bucket_configurado_explica(banco, monkeypatch):
    monkeypatch.setattr(A, "_bucket", _BUCKET_REAL)
    monkeypatch.delenv("KURISU_ATTACHMENTS_BUCKET", raising=False)
    monkeypatch.setenv("GCS_BACKUP_BUCKET", "makima-backups")   # nunca é usado: o bucket do backup expira objetos em 30 dias
    r = A.store(PNG, "x.png")
    assert r["status"] == "error" and "bucket" in r["message"]


@db
def test_embed_de_anexo_nao_vira_link_pendente_nem_backlink(banco):
    from agents.kurisu.notes import tools as T
    nota = T.create_note(title="Com imagem", body="# Com imagem\n\n![[anexos/foto.png]]\n\nVeja [[Outra nota]].\n")["note"]
    with T._cursor() as cur:   # noqa: SLF001
        cur.execute("SELECT target_text FROM kurisu_note_links WHERE source_id = %s", (nota["id"],))
        alvos = [r["target_text"] for r in cur.fetchall()]
    assert alvos == ["Outra nota"]
