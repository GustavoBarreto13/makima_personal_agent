"""Regressões para a seleção local de testes pelo diff."""

import pathlib
import runpy
import subprocess
from unittest.mock import Mock

import pytest


@pytest.fixture
def gate(tmp_path, monkeypatch):
    script = pathlib.Path(__file__).resolve().parents[1] / "scripts/makima-check"
    scope = runpy.run_path(str(script))["run_affected"].__globals__
    monkeypatch.setitem(scope, "ROOT", tmp_path)
    for path, source in {
        "agents/kurisu/__init__.py": "",
        "tests/agents/test_kurisu_cards.py": "",
        "tests/test_shared_route.py": "from agents.kurisu import cards",
        "tests/test_unrelated.py": "",
        "tests/test_avisos.py": "from scripts import envia_avisos",
        "webapp/frontend/src/cards.ts": "",
    }.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
    return scope


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        ({"agents/kurisu/cards/browser.py"}, ["tests/agents/test_kurisu_cards.py", "tests/test_shared_route.py"]),
        ({"webapp/backend/routers/kurisu_cards.py"}, ["tests/agents/test_kurisu_cards.py", "tests/test_shared_route.py"]),
        # O banco de um agente escolhe os testes dele, não a suíte inteira.
        ({"agents/kurisu/schema_pg.sql"}, ["tests/agents/test_kurisu_cards.py", "tests/test_shared_route.py"]),
        # Arquivo compartilhado escolhe quem cita o nome dele; sem ninguém citando, roda tudo (seguro).
        ({"scripts/envia_avisos.py"}, ["tests/test_avisos.py"]),
        ({"scripts/sem_nenhum_teste.py"}, ["tests"]),
        ({"requirements.txt"}, ["tests"]),
        ({"tests/conftest.py"}, ["tests"]),
        ({"tests/test_unrelated.py"}, ["tests/test_unrelated.py"]),
        ({"tests/test_deleted.py"}, ["tests"]),
    ],
)
def test_affected_backend(gate, paths, expected):
    assert gate["affected_backend"](paths) == expected


def test_affected_uses_base_ref_and_skips_unaffected_backend(gate, monkeypatch):
    changed = Mock(return_value={"webapp/frontend/src/cards.ts", "AGENTS.md"})
    backend = Mock()
    frontend = Mock(return_value=0)
    monkeypatch.setitem(gate, "changed_files", changed)
    monkeypatch.setitem(gate, "run_guardrails", lambda: 0)
    monkeypatch.setitem(gate, "run_backend", backend)
    monkeypatch.setitem(gate, "run_frontend", frontend)

    assert gate["run_affected"]("origin/master") == 0
    changed.assert_called_once_with("origin/master")
    backend.assert_not_called()
    frontend.assert_called_once_with(["--changed", "origin/master", "--passWithNoTests"])


def test_affected_reports_git_errors(gate, monkeypatch):
    error = subprocess.CalledProcessError(128, ["git"], stderr=b"unknown revision")
    monkeypatch.setitem(gate, "changed_files", Mock(side_effect=error))
    guardrails = Mock()
    monkeypatch.setitem(gate, "run_guardrails", guardrails)

    assert gate["run_affected"]("invalid-ref") == 1
    guardrails.assert_not_called()


def test_changed_files_includes_branch_and_worktree(gate, tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Makima Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "base")
    git("branch", "base")
    (tmp_path / "committed file.py").touch()
    git("add", "committed file.py")
    git("-c", "user.name=Makima Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "change")

    (tmp_path / "staged.py").touch()
    git("add", "staged.py")
    (tmp_path / "tests/test_unrelated.py").unlink()
    (tmp_path / "new.py").touch()

    local_paths = {"staged.py", "tests/test_unrelated.py", "new.py"}
    assert gate["changed_files"](None) == local_paths
    assert gate["changed_files"]("base") == local_paths | {"committed file.py"}


def test_freio_de_testes_demais(gate, tmp_path, monkeypatch):
    """Barrar teste que vira dezenas de casos e entrega que cria testes demais."""
    combinacoes = (
        "import pytest\nDIAS = [1, 2, 3, 4, 5]\n"
        "@pytest.mark.parametrize('dia', DIAS)\n@pytest.mark.parametrize('mes', [1, 2, 3, 4, 5])\n"
        "def test_combina(dia, mes):\n    pass\n"
    )
    (tmp_path / "tests/test_novo.py").write_text(combinacoes, encoding="utf-8")
    muitos = "".join(f"+def test_{n}():\n" for n in range(41))
    respostas = {"merge-base": "base\n", "ls-files": "tests/test_novo.py\n", "diff": muitos, "show": ""}
    monkeypatch.setitem(gate, "_git_output", lambda args: respostas[args[0]])
    monkeypatch.delenv("MAKIMA_TESTES_APROVADOS", raising=False)

    achados = gate["check_test_bloat"]()
    assert [a.rule for a in achados] == ["too-many-cases", "too-many-tests"]

    monkeypatch.setenv("MAKIMA_TESTES_APROVADOS", "1")
    assert gate["check_test_bloat"]() == []
