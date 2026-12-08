"""Testes da robustez do host makima-mcp (dez/2026).

Cobre o que foi mudado para o Hermes conseguir usar o servidor no dia a dia:

- toda tool roda em thread com timeout (`app._run_in_thread`) sem mudar o schema que o
  cliente MCP vê;
- uma tool lenta não trava as outras (antes travava o processo inteiro);
- tool que passa do tempo devolve um erro legível, não uma conexão caída;
- nenhuma tool exposta usa `**kwargs` (o FastMCP transformava isso num parâmetro de
  texto obrigatório e a tool nunca funcionava);
- as versões explícitas de `update_person`, `update_emotion_log` e `update_letter`
  repassam só os campos que vieram.
"""

import functools
import inspect
import os
import time

os.environ.setdefault("MAKIMA_MCP_TOKEN", "test-token")

import anyio
import pytest
from mcp.server.fastmcp import FastMCP

from mcp_servers.makima import app as host
from mcp_servers.makima.registry import DOMAINS


def _tool_lenta(segundos: float) -> dict:
    """Ferramenta de teste que dorme `segundos` (simula consulta pesada)."""
    time.sleep(segundos)
    return {"status": "ok", "dormiu": segundos}


def _tool_com_args(nome: str, quantidade: int = 1) -> dict:
    """Ferramenta de teste com um argumento obrigatório e um opcional."""
    return {"nome": nome, "quantidade": quantidade}


def test_wrapper_preserva_nome_docstring_e_schema():
    # O schema que o Hermes recebe tem que ser idêntico com ou sem o embrulho.
    servidor_puro = FastMCP("puro")
    servidor_puro.tool()(_tool_com_args)
    servidor_embrulhado = FastMCP("embrulhado")
    servidor_embrulhado.tool()(host._run_in_thread(_tool_com_args))

    puro = servidor_puro._tool_manager.get_tool("_tool_com_args")
    embrulhado = servidor_embrulhado._tool_manager.get_tool("_tool_com_args")
    assert embrulhado is not None
    assert embrulhado.description == puro.description
    assert embrulhado.parameters == puro.parameters
    assert embrulhado.is_async is True


def test_call_tool_pelo_fastmcp_funciona():
    # Caminho real do MCP: o FastMCP valida os argumentos e chama o embrulho.
    servidor = FastMCP("t")
    servidor.tool()(host._run_in_thread(_tool_com_args))

    async def _chamar():
        return await servidor._tool_manager.call_tool("_tool_com_args", {"nome": "x", "quantidade": 3})

    assert anyio.run(_chamar) == {"nome": "x", "quantidade": 3}


def test_tool_lenta_nao_bloqueia_o_event_loop():
    # Enquanto uma tool "dorme" 0,5s na thread, o event loop continua livre: uma tarefa
    # concorrente termina bem antes. Antes da mudança, ela só rodava depois da lenta.
    lenta = host._run_in_thread(_tool_lenta)
    marcas: dict[str, float] = {}

    async def _cenario():
        inicio = time.monotonic()

        async def _rapida():
            await anyio.sleep(0.05)
            marcas["rapida"] = time.monotonic() - inicio

        async with anyio.create_task_group() as tg:
            tg.start_soon(functools.partial(lenta, segundos=0.5))
            tg.start_soon(_rapida)

    anyio.run(_cenario)
    assert marcas["rapida"] < 0.3


def test_timeout_devolve_erro_legivel(monkeypatch):
    # Com o teto em 0,1s, uma tool de 1s vira um dict de erro com dica, sem exceção.
    monkeypatch.setattr(host, "_DEFAULT_TIMEOUT_S", 0.1)
    lenta = host._run_in_thread(_tool_lenta)

    resultado = anyio.run(lambda: lenta(segundos=1.0))
    assert resultado["status"] == "error"
    assert "hint" in resultado


def test_timeout_por_tipo_de_tool():
    assert host._timeout_for("gerar_conselho_do_dia") == host._SLOW_TIMEOUT_S
    assert host._timeout_for("sync_mal") == host._SLOW_TIMEOUT_S
    assert host._timeout_for("leitura_emocional") == host._SLOW_TIMEOUT_S
    assert host._timeout_for("list_accounts") == host._DEFAULT_TIMEOUT_S


@pytest.mark.parametrize("dominio", sorted(DOMAINS))
def test_nenhuma_tool_usa_kwargs(dominio):
    # **kwargs não tem schema: o FastMCP o expõe como texto obrigatório e a tool quebra.
    for tool in DOMAINS[dominio]:
        tipos = {p.kind for p in inspect.signature(tool).parameters.values()}
        assert inspect.Parameter.VAR_KEYWORD not in tipos, f"{dominio}.{tool.__name__} usa **kwargs"
        assert inspect.Parameter.VAR_POSITIONAL not in tipos, f"{dominio}.{tool.__name__} usa *args"


def test_legacy_nao_e_mais_montado():
    assert "legacy" not in host._domain_apps
    assert "calendar" in host._domain_apps


def test_update_person_repassa_so_campos_preenchidos(monkeypatch):
    from agents.komi import toolset as komi_toolset

    capturado: dict = {}

    def _falso(person_id, **campos):
        capturado.update(person_id=person_id, campos=campos)
        return {"status": "ok"}

    monkeypatch.setattr(komi_toolset, "_update_person", _falso)
    # "" é válido (limpa o campo); None/omitido não mexe.
    komi_toolset.update_person("p1", nickname="Bia", city="", birth_day=None)
    assert capturado == {"person_id": "p1", "campos": {"nickname": "Bia", "city": ""}}


def test_update_emotion_log_e_update_letter_repassam_so_campos_preenchidos(monkeypatch):
    from agents.journal import toolset as journal_toolset

    chamadas: list = []
    monkeypatch.setattr(
        journal_toolset, "_update_emotion_log",
        lambda log_id, **campos: chamadas.append(("log", log_id, campos)) or {"status": "ok"},
    )
    monkeypatch.setattr(
        journal_toolset, "_update_letter",
        lambda letter_id, person_ids=None, **campos: chamadas.append(("carta", letter_id, person_ids, campos))
        or {"status": "ok"},
    )

    journal_toolset.update_emotion_log(7, adaptive_response="respirei")
    journal_toolset.update_letter(3, body="texto novo")
    assert chamadas == [
        ("log", 7, {"adaptive_response": "respirei"}),
        ("carta", 3, None, {"body": "texto novo"}),
    ]
