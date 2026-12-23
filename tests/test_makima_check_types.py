"""Gate `makima-check affected`: mudança em TypeScript confere os tipos antes dos testes.

O Vitest não confere tipos, então um erro de `tsc` só aparecia no build do CI.

Usage:
    .venv/bin/pytest tests/test_makima_check_types.py
"""
import pathlib
import runpy

import pytest


@pytest.mark.parametrize(
    ("path", "typecheck_rc", "expected_steps"),
    [
        ("webapp/frontend/src/lib/api.test.ts", 0, ["tsc", "vitest"]),
        ("webapp/frontend/src/App.tsx", 2, ["tsc"]),
        ("webapp/frontend/src/index.css", 0, ["vitest"]),
    ],
)
def test_affected_checks_types_when_typescript_changes(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, path: str, typecheck_rc: int, expected_steps: list[str],
) -> None:
    script = pathlib.Path(__file__).resolve().parents[1] / "scripts/makima-check"
    gate = runpy.run_path(str(script))["run_affected"].__globals__
    (tmp_path / "agents").mkdir()
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    file.touch()
    (tmp_path / "webapp/frontend/tsconfig.json").touch()
    steps: list[str] = []
    monkeypatch.setitem(gate, "ROOT", tmp_path)
    monkeypatch.setitem(gate, "changed_files", lambda since: {path})
    monkeypatch.setitem(gate, "run_guardrails", lambda: 0)
    # Só o comando que sairia para o terminal é trocado: a escolha das etapas é a de verdade.
    monkeypatch.setattr(gate["subprocess"], "run", lambda cmd, **_: (
        steps.append("tsc" if "tsc" in cmd else "vitest"),
        gate["subprocess"].CompletedProcess(cmd, typecheck_rc if "tsc" in cmd else 0),
    )[1])

    assert gate["run_affected"](None) == typecheck_rc
    assert steps == expected_steps
