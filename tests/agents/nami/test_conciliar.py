"""Regra única de conciliação (spec 092, FR-016 a FR-018): é o mesmo gasto, talvez seja ou é novo?"""

import random
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from agents.nami.pareamento import conciliar, conciliar_conjunto

D = date(2026, 12, 23)


def gasto(id="a", valor="8.50", loja="Padaria Pão Quente", dia=23, card="c", conta=None, source="email", status="pending", fontes=(), **mais):
    """Montar um gasto inventado; serve de movimentação e de candidato."""
    return {"id": id, "kind": "gasto", "valor": Decimal(valor), "data": D.replace(day=dia), "merchant": loja, "installments": 1,
            "account_id": conta, "card_id": card, "source": source, "status": status, "fontes": set(fontes), **mais}


@pytest.mark.parametrize("cand, esperado", [
    (gasto(), "certo"),
    (gasto(loja="PADARIA PAO QUENTE SAO PAULO BR"), "certo"),
    (gasto(dia=21), "certo"),
    (gasto(dia=20), "novo"),
    (gasto(valor="8.51"), "novo"),
    (gasto(card="outro"), "novo"),
    (gasto(card=None), "certo"),
    (gasto(loja=None), "certo"),
    (gasto(loja=None, card=None), "talvez"),       # só valor e data: pouco para juntar sozinha
    (gasto(loja="Farmácia Azul"), "talvez"),
    (gasto(kind="entrada"), "novo"),
    (gasto(installments=2), "novo"),
])
def test_um_candidato(cand, esperado):
    assert conciliar(gasto("novo"), [cand])[0] == esperado


def test_dois_cafes_com_dois_emails_gastam_um_candidato_cada():
    a, b = gasto("a"), gasto("b")
    veredito, qual = conciliar(gasto(), [a, b])
    assert veredito == "certo"
    qual["fontes"].add("email")
    segundo = conciliar(gasto(), [a, b])
    assert segundo[0] == "certo" and segundo[1]["id"] != qual["id"]


def test_linha_do_extrato_a_mais_e_outro_gasto_e_email_a_mais_pergunta():
    assert conciliar(gasto(source="import"), [gasto(fontes=["import"])]) == ("novo", None)
    assert conciliar(gasto(), [gasto(fontes=["email"])])[0] == "talvez"


def test_dois_candidatos_de_lojas_diferentes_so_a_loja_desempata():
    a, b = gasto("a", loja="Farmácia Azul"), gasto("b")
    assert conciliar(gasto(), [a, b])[1]["id"] == "b"
    assert conciliar(gasto(loja="Mercado Bom"), [a, b])[0] == "talvez"


def test_ignorada_so_explica_quando_nao_ha_nada_vivo():
    ignorada, viva = gasto("a", status="ignored"), gasto("b", dia=22)
    assert conciliar(gasto(), [ignorada, viva])[1]["id"] == "b"
    assert conciliar(gasto(), [ignorada])[1]["id"] == "a"


def test_sem_valor_ou_sem_sentido_nunca_concilia():
    assert conciliar(gasto(kind="nao_entendi"), [gasto()]) == ("novo", None)
    assert conciliar({**gasto(), "valor": None}, [gasto()]) == ("novo", None)


@pytest.mark.parametrize("semente", range(300))
def test_sorteio_embaralhar_nao_muda_nada_e_cada_gasto_responde_uma_vez(semente):
    """Linhas e gastos sorteados: a resposta é a mesma em qualquer ordem, e nenhum gasto explica duas linhas."""
    sorte = random.Random(semente)

    def um(n, **mais):
        return gasto(f"g{n}", valor=sorte.choice(["8.50", "12.00"]), loja=sorte.choice(["Padaria Sol", "Farmacia Azul", None]), dia=sorte.randint(20, 24),
                     card=sorte.choice(["c", "c", None]), **mais)
    cands = [um(n, status=sorte.choice(["pending", "accepted", "ignored"]), fontes=sorte.choice([(), (), ("import",)])) for n in range(sorte.randint(0, 6))]
    linhas = [um(n, source="import") for n in range(sorte.randint(1, 8))]

    def resposta(movs, cs):
        r = conciliar_conjunto(movs, cs)
        usados = [c["id"] for v, c in r if c]
        assert len(usados) == len(set(usados))
        return Counter((str(m["data"]), str(m["valor"]), m["merchant"], m["card_id"], v, c and c["id"]) for m, (v, c) in zip(movs, r))
    base = resposta(linhas, cands)
    for _ in range(5):
        assert resposta(sorte.sample(linhas, len(linhas)), sorte.sample(cands, len(cands))) == base


@pytest.mark.parametrize("n", range(1, 6))
def test_n_compras_iguais_casam_com_n_e_a_seguinte_e_nova(n):
    cands = [gasto(f"g{i}") for i in range(n)]
    r = conciliar_conjunto([gasto("m", source="import") for _ in range(n + 1)], cands)
    assert [v for v, _ in r].count("certo") == n and [v for v, _ in r].count("novo") == 1
