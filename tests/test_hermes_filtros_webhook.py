"""Testes dos filtros dos webhooks do Hermes (spec 082, Fase 6): `infra_filtro.py` (Uptime Kuma) e `github_filtro.py`.

Os filtros rodam dentro do container do Hermes (só biblioteca padrão), então aqui são carregados pelo caminho do
arquivo e testados como funções puras, mais uma rodada pela entrada/saída padrão como o Hermes os chama.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "hermes" / "scripts"


def _carregar(nome: str):
    """Importar um script de `hermes/scripts/` (que não é um pacote Python)."""
    spec = importlib.util.spec_from_file_location(nome, RAIZ / f"{nome}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


infra = _carregar("infra_filtro")
github = _carregar("github_filtro")


def _kuma(status, **extra):
    """Montar um payload do Kuma 1.23 (provider webhook)."""
    return {"monitor": {"name": "makima-web", "type": "http", "url": "https://x"},
            "heartbeat": {"status": status, "msg": "timeout", "time": "2026-12-14 10:00:00", **extra},
            "msg": "[makima-web] [Down] timeout"}


def test_kuma_caiu_e_voltou_viram_estado_em_palavra():
    assert infra.traduzir(_kuma(0))["estado"] == "CAIU"
    assert infra.traduzir(_kuma(1))["estado"] == "VOLTOU"


def test_kuma_pendente_e_manutencao_sao_ruido():
    assert infra.traduzir(_kuma(2)) is None
    assert infra.traduzir(_kuma(3)) is None
    assert infra.traduzir(_kuma(None)) is None


def test_kuma_botao_test_vira_teste_e_texto_externo_e_cortado():
    assert infra.traduzir({"msg": "Testing"})["estado"] == "TESTE"
    longo = infra.traduzir(_kuma(0, msg="x" * 5000))
    assert len(longo["mensagem"]) <= 500


def _run(**sobrescrever):
    """Montar um evento `workflow_run` do GitHub com falha na master."""
    execucao = {"name": "Testes", "conclusion": "failure", "head_branch": "master", "head_sha": "abcdef123456",
                "run_attempt": 1, "html_url": "https://github.com/x/y/actions/runs/1",
                "head_commit": {"message": "fix: algo\n\ncorpo longo"}}
    execucao.update(sobrescrever)
    return {"action": "completed", "workflow_run": execucao}


def test_github_falha_na_master_passa_reduzida():
    saida = github.reduzir(_run())
    assert saida["workflow"] == "Testes" and saida["commit"] == "abcdef1"
    assert saida["mensagem_commit"] == "fix: algo"


def test_github_ignora_sucesso_cancelamento_outra_branch_e_ping():
    assert github.reduzir(_run(conclusion="success")) is None
    assert github.reduzir(_run(conclusion="cancelled")) is None
    assert github.reduzir(_run(head_branch="feature")) is None
    assert github.reduzir({"zen": "Keep it logically awesome.", "hook_id": 1}) is None
    em_andamento = _run()
    em_andamento["action"] = "in_progress"
    assert github.reduzir(em_andamento) is None


def test_pela_entrada_padrao_como_o_hermes_chama():
    def rodar(script, payload):
        return subprocess.run([sys.executable, str(RAIZ / script)], input=json.dumps(payload),
                              capture_output=True, text=True, check=True).stdout

    assert json.loads(rodar("infra_filtro.py", _kuma(0)))["estado"] == "CAIU"
    assert rodar("infra_filtro.py", _kuma(2)) == ""  # saída vazia = o Hermes ignora a chamada
    assert json.loads(rodar("github_filtro.py", _run()))["conclusao"] == "failure"
    assert rodar("github_filtro.py", _run(conclusion="success")) == ""
    entrada_invalida = subprocess.run([sys.executable, str(RAIZ / "infra_filtro.py")], input="nao e json",
                                      capture_output=True, text=True)
    assert entrada_invalida.returncode == 0 and entrada_invalida.stdout == ""
