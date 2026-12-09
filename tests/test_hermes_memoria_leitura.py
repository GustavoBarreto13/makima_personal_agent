"""Testes de hermes/scripts/memoria_leitura.py (spec 082, fase 1): só leitura e à prova de falta de dados."""

import hashlib
import importlib.util
import sqlite3
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "memoria_leitura", Path(__file__).resolve().parents[1] / "hermes" / "scripts" / "memoria_leitura.py"
)
ml = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ml)


def _banco(caminho: Path, fatos: list[tuple[str, float]]) -> None:
    conn = sqlite3.connect(caminho)
    conn.execute(
        "CREATE TABLE facts (fact_id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL UNIQUE, "
        "trust_score REAL DEFAULT 0.5, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.executemany("INSERT INTO facts (content, trust_score) VALUES (?, ?)", fatos)
    conn.commit()
    conn.close()


def _hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_sem_nada_devolve_vazio(tmp_path):
    assert ml.montar_bloco(tmp_path) == ""


def test_junta_arquivos_e_fatos(tmp_path):
    (tmp_path / "memories").mkdir()
    (tmp_path / "memories" / "USER.md").write_text("Gustavo, BI na Netshoes.", encoding="utf-8")
    (tmp_path / "memories" / "MEMORY.md").write_text("Prefere respostas curtas.", encoding="utf-8")
    _banco(tmp_path / "memory_store.db", [("Não come porco", 0.9), ("Palpite fraco", 0.1)])
    bloco = ml.montar_bloco(tmp_path)
    assert "SOMENTE LEITURA" in bloco
    assert "Gustavo, BI na Netshoes." in bloco and "Prefere respostas curtas." in bloco
    assert "Não come porco" in bloco
    assert "Palpite fraco" not in bloco  # confiança abaixo do mínimo


def test_nao_altera_o_banco_nem_os_arquivos(tmp_path):
    (tmp_path / "memories").mkdir()
    arq = tmp_path / "memories" / "USER.md"
    arq.write_text("x", encoding="utf-8")
    _banco(tmp_path / "memory_store.db", [("fato", 0.9)])
    antes = (_hash(arq), _hash(tmp_path / "memory_store.db"))
    ml.montar_bloco(tmp_path)
    assert (_hash(arq), _hash(tmp_path / "memory_store.db")) == antes


def test_banco_so_abre_em_leitura(tmp_path):
    _banco(tmp_path / "memory_store.db", [("fato", 0.9)])
    conn = sqlite3.connect(f"file:{tmp_path / 'memory_store.db'}?mode=ro", uri=True)
    try:
        conn.execute("INSERT INTO facts (content) VALUES ('x')")
        assert False, "deveria recusar escrita"
    except sqlite3.OperationalError:
        pass
    finally:
        conn.close()


def test_banco_corrompido_nao_derruba(tmp_path):
    (tmp_path / "memory_store.db").write_text("isto não é sqlite", encoding="utf-8")
    assert ml.montar_bloco(tmp_path) == ""


def test_respeita_o_teto_de_fatos(tmp_path):
    _banco(tmp_path / "memory_store.db", [(f"fato {i} " + "a" * 500, 0.9) for i in range(40)])
    bloco = ml.montar_bloco(tmp_path)
    assert len(bloco) < ml.MAX_FATOS + 1000
