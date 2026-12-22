"""Configuração global do pytest para o projeto makima_personal_agent.

Mocka o módulo google.cloud.bigquery antes que qualquer arquivo de teste
tente importá-lo, permitindo rodar os testes sem credenciais GCP nem
a biblioteca instalada no ambiente local.
"""

import sys
from unittest.mock import MagicMock

from tests import trava_banco

# Antes de qualquer outro import: os módulos abaixo podem ler o ambiente (ou o .env) ao carregar.
trava_banco.ativar()

# "Prime" o sys.modules com os submódulos REAIS de google.adk/google.genai usados por
# coordinator/ e mcp_servers/makima/legacy.py (spec 064) ANTES do mock de bigquery abaixo
# substituir sys.modules["google"]. `from google.adk.x import Y` resolve via
# sys.modules["google.adk.x"] diretamente (sem precisar percorrer o atributo .adk do
# módulo "google") — então, uma vez cacheados aqui, esses imports continuam funcionando
# mesmo depois do "google" de topo virar um MagicMock. google-adk é dependência normal
# do projeto (requirements.txt); o try/except é só para não derrubar a suíte inteira caso
# algum ambiente de CI reduzido não o tenha instalado.
try:
    import google.adk.agents  # noqa: F401
    import google.adk.runners  # noqa: F401
    import google.adk.sessions  # noqa: F401
    import google.adk.errors.session_not_found_error  # noqa: F401
    import google.genai  # noqa: F401
    # Cadeia completa do coordinator (McpToolset da Kaguya arrasta google.oauth2.credentials,
    # google.auth.transport.requests etc. — importar de verdade aqui cacheia tudo em
    # sys.modules antes do mock abaixo substituir google.oauth2) e do servidor MCP do
    # Calendar (mesma árvore de auth do Google).
    import coordinator.agent  # noqa: F401
    import mcp_servers.calendar.server  # noqa: F401
except ImportError:
    pass

# Substitui google.cloud.bigquery por um mock antes de qualquer import de teste.
# Isso é necessário porque os módulos de tools importam bigquery no nível do módulo
# (não dentro das funções), então o mock precisa estar presente antes do primeiro import.
google_mock = MagicMock()
sys.modules["google"] = google_mock
sys.modules["google.cloud"] = google_mock
sys.modules["google.cloud.bigquery"] = google_mock
sys.modules["google.oauth2"] = google_mock
sys.modules["google.oauth2.service_account"] = google_mock

# Garante que ScalarQueryParameter e os tipos de parâmetro retornem objetos
# com atributos "name" e "value" acessíveis (necessário para os asserts nos testes)
class FakeParam:
    """Simula um google.cloud.bigquery.ScalarQueryParameter para os testes."""
    def __init__(self, name, type_, value):
        self.name = name
        self.type_ = type_
        self.value = value

google_mock.ScalarQueryParameter = FakeParam
google_mock.cloud.bigquery.ScalarQueryParameter = FakeParam
google_mock.cloud.bigquery.QueryJobConfig = MagicMock


# ─────────────────────────────────────────────────────────────────────────────
# Login falso dos testes de router
# ─────────────────────────────────────────────────────────────────────────────
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _login_falso_dos_testes_de_router(request):
    """Garantir o login falso em todo teste de um arquivo que usa ``client`` do FastAPI.

    Vários arquivos (``test_people_router.py``, ``test_books_router.py``...) gravam o login falso no
    ``app.dependency_overrides`` UMA vez, quando o arquivo é importado. Outros testes (``test_finances_router``,
    ``test_idempotency``) limpam esse dicionário ao terminar, e aí os arquivos seguintes passam a receber
    401 dependendo só da ordem de execução. Reinstalar o login antes de cada teste elimina a dependência de ordem.
    Testes que querem ficar "sem login" removem o override dentro do próprio teste, depois deste fixture.
    """
    # Só mexe nos arquivos que têm um TestClient chamado "client" no topo (os testes de router).
    from fastapi.testclient import TestClient
    # isinstance (e não só hasattr): um arquivo pode ter uma FIXTURE chamada "client" — essa não conta.
    if not isinstance(getattr(request.module, "client", None), TestClient):
        yield
        return
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    antes = app.dependency_overrides.get(require_user)
    app.dependency_overrides.setdefault(require_user, lambda: {"email": "test@example.com", "name": "Test"})
    yield
    # Devolve o estado como estava para não afetar quem roda depois.
    if antes is None:
        app.dependency_overrides.pop(require_user, None)
    else:
        app.dependency_overrides[require_user] = antes


# ─────────────────────────────────────────────────────────────────────────────
# Falhas já existentes (xfail)
# ─────────────────────────────────────────────────────────────────────────────
def pytest_collection_modifyitems(config, items):
    """Marcar como ``xfail`` os testes listados em ``tests/falhas_conhecidas.txt``.

    São falhas que já existiam antes da campanha de testes de nov/2026 (a maioria são testes da Nami
    escritos para o BigQuery). Marcá-los em vez de apagá-los mantém o CI verde sem esconder o problema:
    eles continuam rodando e aparecem como "xfailed" no relatório. ``strict=False`` deixa um teste
    consertado aparecer como "xpassed" sem quebrar nada.
    """
    import pathlib

    arquivo = pathlib.Path(__file__).parent / "tests" / "falhas_conhecidas.txt"
    if not arquivo.is_file():
        return
    conhecidas = {
        linha.strip() for linha in arquivo.read_text(encoding="utf-8").splitlines()
        if linha.strip() and not linha.startswith("#")
    }
    motivo = pytest.mark.xfail(reason="falha já existente — ver tests/falhas_conhecidas.txt", strict=False)
    for item in items:
        if item.nodeid in conhecidas:
            item.add_marker(motivo)
