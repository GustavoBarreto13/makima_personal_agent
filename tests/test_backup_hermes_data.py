"""Testes do backup do volume hermes_data (sem tocar no GCS)."""

import os
import sys
import tarfile
import types

import pytest

# O script importa o cliente do GCS (google.cloud) só para o upload; nos testes
# trocamos por um módulo falso para não depender de credenciais nem da biblioteca.
fake = types.ModuleType("scripts.backup_postgres")
fake._gcs_client = lambda: None
sys.modules.setdefault("scripts.backup_postgres", fake)

from scripts.backup_hermes_data import build_archive, should_exclude  # noqa: E402


def test_exclui_pastas_de_cache():
    assert should_exclude("cache/modelo.bin")
    assert should_exclude("lazy-packages/x/y")


def test_mantem_whatsapp_e_memoria():
    assert not should_exclude("whatsapp/session/creds.json")
    assert not should_exclude("memories/MEMORY.md")


def test_build_archive_inclui_so_o_necessario(tmp_path):
    origem = tmp_path / "vol"
    (origem / "whatsapp").mkdir(parents=True)
    (origem / "cache").mkdir()
    (origem / "whatsapp" / "creds.json").write_text("{}")
    (origem / "cache" / "lixo.bin").write_text("x")
    destino = tmp_path / "out.tar.gz"
    total = build_archive(str(origem), str(destino))
    with tarfile.open(destino) as tar:
        nomes = tar.getnames()
    assert total == 1
    assert "hermes_data/whatsapp/creds.json" in nomes
    assert not any("cache" in n for n in nomes)


def test_volume_ausente_levanta_erro(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_archive(str(tmp_path / "nao_existe"), str(tmp_path / "x.tar.gz"))
