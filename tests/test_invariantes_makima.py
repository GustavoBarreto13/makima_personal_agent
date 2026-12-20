"""Testes de invariantes transversais da Makima (base da Pirâmide de Confiança).

Garantem por código — e não apenas por texto em `AGENTS.md` — três classes de
invariantes que causam bugs graves se regredirem:
1. Privacidade de dados de saúde (Maomao / Violet fora do resumo geral do Hub).
2. Virada de dia em UTC-3 (`America/Sao_Paulo`) entre 00:00 e 02:59 UTC (21:00–23:59 BRT).
3. Integridade do próprio gate determinístico (`scripts/makima-check`).

Execute com:
    .venv/bin/pytest tests/test_invariantes_makima.py -v
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import pathlib
import sys
from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_makima_check():
    """Carrega `scripts/makima-check` como módulo Python para testar seus guardrails."""
    script_path = ROOT / "scripts/makima-check"
    loader = importlib.machinery.SourceFileLoader("makima_check_mod", str(script_path))
    spec = importlib.util.spec_from_loader("makima_check_mod", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    # Registra em sys.modules antes de exec_module para `@dataclass` com annotations adiadas
    sys.modules["makima_check_mod"] = mod
    loader.exec_module(mod)
    return mod


# ── Invariante 1: Privacidade de saúde no Hub ────────────────────────────────

FORBIDDEN_HEALTH_TERMS = (
    "crise",
    "sensivel",
    "sensível",
    "estavel",
    "estável",
    "crohn",
    "sintoma",
    "diarreia",
    "dor",
    "peso",
    "kg",
)


def test_hub_maomao_nao_vaza_dados_clinicos_de_saude():
    """O card da Maomao em `/api/hub/summary` só pode exibir contagens neutras de cuidado."""
    from webapp.backend.routers import hub

    fake_meals = [
        {"day": date(2026, 12, 20), "block": "cafe_manha", "status": "consumido", "portion_eaten": "metade"},
        {"day": date(2026, 12, 20), "block": "almoco", "status": "consumido", "portion_eaten": "poucas_garfadas"},
        {"day": date(2026, 12, 18), "block": "janta", "status": "resgate", "portion_eaten": "tudo"},
    ]

    with patch("agents.maomao.models_pure.today_local", return_value=date(2026, 12, 20)), \
         patch("agents.maomao.tools._fetch", return_value=fake_meals):
        payload = hub._maomao()

    serialized = str(payload).lower()
    for term in FORBIDDEN_HEALTH_TERMS:
        assert term not in serialized, f"Dado clínico sensível vazou no resumo do Hub: {term!r} em {payload}"

    assert payload["stat"]["v"] == "2"
    assert payload["stat2"]["v"] == "3"


# ── Invariante 2: Virada de dia UTC-3 (21:00–23:59 BRT) ──────────────────────

@pytest.mark.parametrize(
    ("utc_dt", "expected_sp_date"),
    [
        # 21:00 BRT de 19/12 = 00:00 UTC de 20/12 (exato instante da virada UTC)
        (datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc), date(2026, 12, 19)),
        # 22:15 BRT de 19/12 = 01:15 UTC de 20/12
        (datetime(2026, 12, 20, 1, 15, tzinfo=timezone.utc), date(2026, 12, 19)),
        # 23:59 BRT de 31/12 = 02:59 UTC de 01/01 do ano seguinte (virada de ano!)
        (datetime(2027, 1, 1, 2, 59, tzinfo=timezone.utc), date(2026, 12, 31)),
        # 00:00 BRT de 01/01 = 03:00 UTC de 01/01
        (datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc), date(2027, 1, 1)),
    ],
)
def test_helpers_hoje_respeitam_virada_utc3(utc_dt: datetime, expected_sp_date: date):
    """Todos os helpers centrais de 'hoje' devem devolver a data de São Paulo, não UTC."""
    from agents.kaguya import tz as kaguya_tz
    from agents.mai import tools as mai_tools
    from agents.maomao import models_pure as maomao_pure

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc_dt.astimezone(tz) if tz is not None else utc_dt.replace(tzinfo=None)

    with patch.object(kaguya_tz, "datetime", _FrozenDatetime), \
         patch.object(maomao_pure, "datetime", _FrozenDatetime), \
         patch.object(mai_tools, "datetime", _FrozenDatetime):
        assert kaguya_tz.today_sp() == expected_sp_date
        assert maomao_pure.today_local() == expected_sp_date
        assert mai_tools._today_sp() == expected_sp_date


def test_fragmento_sql_kaguya_usa_america_sao_paulo():
    """Constante SQL compartilhada da Kaguya deve sempre converter para America/Sao_Paulo."""
    from agents.kaguya.tz import SP_TODAY_SQL

    assert "America/Sao_Paulo" in SP_TODAY_SQL
    assert "CURRENT_DATE" not in SP_TODAY_SQL


# ── Invariante 3: Gate determinístico (`scripts/makima-check`) ───────────────

def test_makima_check_guardrails_passa_no_repo_atual():
    """O repositório atual deve passar em todos os guardrails estáticos sem exceções."""
    mod = _load_makima_check()
    assert mod.check_utc3_backend() == []
    assert mod.check_utc3_frontend() == []
    assert mod.check_mcp_pin() == []
    assert mod.check_agents_symlinks() == []


def test_makima_check_detecta_violacoes_sinteticas(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    """Garante que os guardrails realmente pegam violações (e ignoram comentários/docstrings)."""
    mod = _load_makima_check()
    monkeypatch.setattr(mod, "ROOT", tmp_path)

    # 1. Backend com docstring mencionando date.today() (OK) + chamada real e SQL UTC (2 erros)
    agents_dir = tmp_path / "agents/demo"
    agents_dir.mkdir(parents=True)
    (agents_dir / "bad.py").write_text(
        '"""Nunca use date.today() nem CURRENT_DATE."""\n'
        "from datetime import date\n"
        "def f():\n"
        "    d = date.today()\n"
        '    q = "SELECT * FROM x WHERE day = CURRENT_DATE"\n'
        "    return d, q\n",
        encoding="utf-8",
    )
    be_rules = {item.rule for item in mod.check_utc3_backend()}
    assert be_rules == {"utc3-backend-date-today", "utc3-backend-sql"}

    # 2. Frontend com comentário seguro (OK) + uso real de toISOString().slice(0, 10) (1 erro)
    fe_dir = tmp_path / "webapp/frontend/src/pages/demo"
    fe_dir.mkdir(parents=True)
    (fe_dir / "bad.ts").write_text(
        "// Nunca usar new Date().toISOString().slice(0, 10)\n"
        "export const wrong = () => new Date().toISOString().slice(0, 10)\n",
        encoding="utf-8",
    )
    fe_findings = mod.check_utc3_frontend()
    assert len(fe_findings) == 1
    assert fe_findings[0].rule == "utc3-frontend-iso-slice"
    assert fe_findings[0].location.endswith(":2")

    # 3. Pin mcp==1.29.0 ausente deve falhar
    (tmp_path / "requirements.txt").write_text("mcp==2.0.0\n", encoding="utf-8")
    assert [f.rule for f in mod.check_mcp_pin()] == ["mcp-pin"]

    # 4. AGENTS.md sem symlinks CLAUDE.md / GEMINI.md deve falhar
    (tmp_path / "AGENTS.md").write_text("# Demo\n", encoding="utf-8")
    sym_rules = {f.rule for f in mod.check_agents_symlinks()}
    assert sym_rules == {"agents-symlink-missing"}


def test_makima_check_docs_mapeia_docs_afetadas_e_teste_mcp():
    """O subcomando `docs` deve mapear rotas, schema, frontend e MCP para as docs corretas."""
    mod = _load_makima_check()
    checklist, needs_mcp = mod.map_affected_docs(
        [
            "agents/maomao/tools.py",
            "scripts/migrate_maomao.py",
            "webapp/backend/routers/nutrition.py",
            "webapp/frontend/src/pages/maomao/StatsView.tsx",
            "claude_ai/skills/maomao/SKILL.md",
        ]
    )
    docs = {doc for doc, _ in checklist}
    assert needs_mcp is True
    assert "ROADMAP.md" not in docs, "ROADMAP.md está congelado; o roadmap agora é a Kaguya"
    assert {
        "agents/maomao/AGENTS.md",
        "docs/referencia/POSTGRES.md",
        "webapp/docs/API.md",
        "webapp/docs/FRONTEND.md",
        "webapp/docs/FEATURE_MAP.md",
        "claude_ai/AGENTS.md",
    }.issubset(docs)

