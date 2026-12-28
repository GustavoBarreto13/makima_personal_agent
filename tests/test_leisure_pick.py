"""Regra pura da sugestão de lazer (spec 101): cabe no tempo, o que já começou vem antes e nada se repete."""

from unittest.mock import patch

from webapp.backend import leisure_pick
from webapp.backend.leisure_pick import pick


def _item(agent, ref, going=False, **extra):
    """Montar um item do catálogo."""
    return {"agent": agent, "ref": ref, "title": f"{agent} {ref}", "going": going, "cover": None, **extra}


CATALOGO = [
    _item("akane", "1", minutes=140), _item("akane", "2", minutes=88, genres=["Comédia"]), _item("futaba", "3", True),
    _item("frieren", "4"), _item("marin", "5", True, genres=["Horror"]), _item("mai", "6"),
]


def _refs(*args, **kwargs):
    """Escolher e devolver só os ids."""
    return [i["ref"] for i in pick(CATALOGO, *args, **kwargs)]


def test_cabe_no_tempo_e_o_que_ja_comecou_vem_antes():
    assert _refs(30) == ["5", "4"]
    assert _refs(120) == ["3", "5", "2"]
    # O filme de 140 min nunca cabe, nem em duas horas.
    assert "1" not in _refs(120, skip={"futaba:3", "marin:5", "akane:2"})


def test_leve_tira_genero_pesado_e_outras_opcoes_nao_repetem():
    assert _refs(30, light=True) == ["4"]
    assert _refs(30, skip={"marin:5", "frieren:4"}) == []


def test_um_agente_fora_do_ar_nao_derruba_os_outros():
    def ler(sql):
        """Só a Frieren responde."""
        if "books" not in sql:
            raise RuntimeError("fora do ar")
        return [{"ref": "b1", "title": "Livro", "cover": None, "going": True, "minutes": None, "genres": [None], "updated_at": None}]

    with patch.object(leisure_pick, "run_select", ler):
        r = leisure_pick.suggest(30)
    assert [i["href"] for i in r["items"]] == ["/frieren/livro/b1"]
    assert r["errors"] == ["akane", "marin", "mai", "futaba"]
