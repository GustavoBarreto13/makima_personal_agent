"""Testes de `agents.lucy.digest_hermes` (leitura dos e-mails classificados para o digest do Hermes)."""

from contextlib import contextmanager

from agents.lucy import digest_hermes


class _Cur:
    """Cursor falso: devolve as linhas combinadas e ignora o SQL."""

    def __init__(self, linhas):
        self._linhas = linhas

    def execute(self, *_a, **_k):
        return None

    def fetchall(self):
        return self._linhas

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class _Conn:
    def __init__(self, linhas):
        self._linhas = linhas

    def cursor(self):
        return _Cur(self._linhas)

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _usar_linhas(monkeypatch, linhas):
    """Troca a conexão do banco por uma falsa que devolve `linhas`."""
    monkeypatch.setattr(digest_hermes, "get_conn", lambda: _Conn(linhas))


def test_separa_newsletter_e_conta_por_categoria(monkeypatch):
    linhas = [
        ("u1", "Nubank", "n@nu.com", "Dívida", "Finance", "high", "agir", "Quitar dívida", None, False),
        ("u2", None, "x@y.com", "Semanal", "Knowledge", "low", "ler", "Resumo", "Newsletter", False),
        ("u3", "Ana", "a@b.com", "Oi", "Personal", "medium", "responder", "Convite", None, False),
    ]
    _usar_linhas(monkeypatch, linhas)
    r = digest_hermes.preparar_digest_lucy("2026-12-08")
    assert r["status"] == "success"
    assert (r["total"], r["newsletters"]) == (3, 1)
    assert r["por_categoria"] == {"Finance": 1, "Personal": 1}
    assert [e["uid"] for e in r["emails"]] == ["u1", "u3"]  # newsletter fica de fora da lista


def test_dia_sem_emails_devolve_total_zero(monkeypatch):
    _usar_linhas(monkeypatch, [])
    r = digest_hermes.preparar_digest_lucy("2026-12-08")
    assert r["status"] == "success" and r["total"] == 0 and r["emails"] == []


def test_erro_no_banco_vira_resposta_de_erro(monkeypatch):
    def _quebra():
        raise RuntimeError("sem banco")

    monkeypatch.setattr(digest_hermes, "get_conn", _quebra)
    r = digest_hermes.preparar_digest_lucy("2026-12-08")
    assert r["status"] == "error" and "sem banco" in r["message"]
