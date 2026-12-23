"""Spec 090 — anexos do Caderno pelas rotas do webapp, com o SDK real do Google falando com um armazenamento local.

O código usa o SDK do Google Cloud Storage, que fala a API JSON do GCS; um servidor S3 (MinIO) não a entende. O próprio
SDK aceita ``STORAGE_EMULATOR_HOST``, então o teste aponta para o ``fake-gcs-server``, em memória, sem mudar produção.

Como rodar:
    docker run -d --rm --name gcs-teste -p 127.0.0.1:55498:4443 fsouza/fake-gcs-server:1.52.2 \\
        -scheme http -backend memory -port 4443 -external-url http://127.0.0.1:55498
    export KURISU_TEST_GCS="http://127.0.0.1:55498"
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_attachments_gcs_db.py -v
"""

import hashlib
import os
import sys
import uuid
from unittest.mock import Mock

import pytest
import requests

from agents.kurisu.notes import schema, tools as T
from tests.agents.db_testing import banco_temporario

GCS = os.environ.get("KURISU_TEST_GCS", "")
pytestmark = pytest.mark.skipif(not (os.environ.get("DATABASE_URL") and GCS.startswith("http://127.0.0.1:")),
                                reason="Defina DATABASE_URL e KURISU_TEST_GCS (emulador em 127.0.0.1)")

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 8
PDF = b"%PDF-1.7\n" + b"x" * 64


@pytest.fixture(scope="module", autouse=True)
def sdk_real():
    """Usar o SDK de verdade neste arquivo (uma vez só: os módulos dele guardam referência uns aos outros)."""
    with pytest.MonkeyPatch.context() as mp:
        # O conftest.py da raiz troca `google.*` por um objeto falso, que aceita qualquer envio sem guardar nada. Aqui o SDK
        # tem de ser o de verdade; o contexto devolve os falsos no fim, para os outros testes.
        for nome in [n for n, m in sys.modules.items() if n.split(".")[0] == "google" and isinstance(m, Mock)]:
            mp.delitem(sys.modules, nome)
        import google
        # Os submódulos reais já carregados (google.auth, google.api_core…) voltam a ser atributos do pacote recriado.
        for nome, modulo in list(sys.modules.items()):
            if nome.startswith("google.") and nome.count(".") == 1:
                mp.setattr(google, nome.split(".")[1], modulo, raising=False)
        from google.cloud import storage
        assert not isinstance(storage, Mock)
        yield


@pytest.fixture()
def api(monkeypatch):
    """``(cliente com login, nome do bucket)`` com banco e bucket novos."""
    from fastapi.testclient import TestClient
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    bucket = f"anexos-{uuid.uuid4().hex[:12]}"
    # Sem credencial nenhuma: se o endereço do emulador fosse ignorado, o SDK falharia em vez de alcançar o Google.
    for nome in ("GCP_CREDENTIALS_JSON", "GOOGLE_APPLICATION_CREDENTIALS"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("STORAGE_EMULATOR_HOST", GCS)
    original = requests.Session.request

    def so_local(self, method, url, *args, **kwargs):
        """Segunda trava: qualquer pedido para fora da máquina derruba o teste."""
        assert url.startswith(GCS + "/"), f"pedido para fora do emulador: {url}"
        return original(self, method, url, *args, **kwargs)
    monkeypatch.setattr(requests.Session, "request", so_local)
    monkeypatch.setenv("KURISU_ATTACHMENTS_BUCKET", bucket)
    assert requests.post(f"{GCS}/storage/v1/b?project=t", json={"name": bucket}, timeout=5).ok
    with banco_temporario("kurisu_attachments_gcs_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        app.dependency_overrides[require_user] = lambda: {"email": "t@example.invalid"}
        yield TestClient(app), bucket
        app.dependency_overrides.pop(require_user, None)


def _objetos(bucket):
    r = requests.get(f"{GCS}/storage/v1/b/{bucket}/o", timeout=5).json()
    return {o["name"]: o for o in r.get("items", [])}


def _linhas():
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_attachments")
        return cur.fetchone()["n"]


def _enviar(cliente, dados, nome="foto.png"):
    return cliente.post("/api/kurisu/attachments", files={"file": (nome, dados, "text/html")})


def test_envia_e_le_os_mesmos_bytes(api):
    cliente, bucket = api
    r = _enviar(cliente, PNG)
    assert r.status_code == 201, r.text
    anexo, sha = r.json(), hashlib.sha256(PNG).hexdigest()
    assert (anexo["path"], anexo["mime"], anexo["size"], anexo["sha256"]) == ("anexos/foto.png", "image/png", len(PNG), sha)
    objeto = _objetos(bucket)[f"caderno/anexos/{sha[:2]}/{sha}.png"]
    assert objeto["contentType"] == "image/png"        # vem dos bytes, não do text/html que o cliente mandou
    for rota in (f"/{anexo['id']}", "/by-path?path=anexos/foto.png"):
        lido = cliente.get(f"/api/kurisu/attachments{rota}")
        assert lido.status_code == 200 and lido.content == PNG
        assert lido.headers["content-type"] == "image/png" and lido.headers["x-content-type-options"] == "nosniff"
        assert lido.headers["cache-control"].startswith("private")


def test_sem_sessao_nao_envia_nem_le(api):
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    cliente, bucket = api
    anexo = _enviar(cliente, PNG).json()
    app.dependency_overrides.pop(require_user)
    assert _enviar(cliente, PDF, "b.pdf").status_code == 401
    for rota in (f"/{anexo['id']}", "/by-path?path=anexos/foto.png"):
        r = cliente.get(f"/api/kurisu/attachments{rota}")
        assert r.status_code == 401 and PNG not in r.content
    assert len(_objetos(bucket)) == 1


def test_mesmo_conteudo_reaproveita_e_nome_igual_ganha_numero(api):
    cliente, bucket = api
    um, de_novo = _enviar(cliente, PNG).json(), _enviar(cliente, PNG, "outro nome.png").json()
    assert de_novo == um and len(_objetos(bucket)) == _linhas() == 1
    outro = _enviar(cliente, PNG + b"!").json()
    assert outro["path"] == "anexos/foto (2).png" and len(_objetos(bucket)) == _linhas() == 2


def test_arquivo_recusado_nao_deixa_rastro(api):
    cliente, bucket = api
    for dados in (b"", b"<svg onload='x()'/>", b"\x89PNG\r\n\x1a\n" + b"0" * (20 * 1024 * 1024)):
        assert _enviar(cliente, dados).status_code == 400
    assert _objetos(bucket) == {} and _linhas() == 0


def test_falha_do_armazenamento_nao_grava_linha_e_a_nova_tentativa_funciona(api, monkeypatch):
    cliente, bucket = api
    monkeypatch.setenv("KURISU_ATTACHMENTS_BUCKET", "bucket-que-nao-existe")
    r = _enviar(cliente, PNG)
    assert r.status_code == 400 and "Tente de novo" in r.json()["detail"] and _linhas() == 0
    monkeypatch.setenv("KURISU_ATTACHMENTS_BUCKET", bucket)
    anexo = _enviar(cliente, PNG)
    assert anexo.status_code == 201
    # O objeto sumiu do armazenamento: a leitura avisa (503) em vez de devolver um arquivo vazio.
    nome = next(iter(_objetos(bucket))).replace("/", "%2F")
    assert requests.delete(f"{GCS}/storage/v1/b/{bucket}/o/{nome}", timeout=5).ok
    lido = cliente.get(f"/api/kurisu/attachments/{anexo.json()['id']}")
    assert lido.status_code == 503 and "Não foi possível abrir" in lido.json()["detail"]
    assert cliente.get("/api/kurisu/attachments/nao-existe").status_code == 404
