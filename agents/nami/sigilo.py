"""O que pode sair da Makima com nome: a decisão única sobre dado de saúde em avisos e e-mails (spec 092).

Aviso no celular, Telegram, resumo do dia, relatório e tudo o que o Hermes lê passam por serviços de fora. Dado de saúde fica
só dentro da Makima, então ali ele sai sem nome. No app, a pessoa vê tudo.

É a mesma regra dos boletos (`boleto.e_de_saude`): na dúvida, trata como saúde. Aqui a categoria também ajuda a decidir.

Usage:
    >>> privado("Drogasil", "Farmacia"), privado("Padaria Sol", "Comer Fora"), privado("Instituto Vida", "Inbox")
    (True, False, True)
"""

from __future__ import annotations

import re

from agents.nami.boleto import e_de_saude, sugere_saude, tem_abreviacao_de_saude
from agents.nami.tools import _norm

CATEGORIAS_DE_SAUDE = {"saude", "farmacia"}
# "Inbox" quer dizer que ninguém disse ainda o que é: não serve de prova.
_SEM_CATEGORIA = {"", "inbox"}

# Num boletim, falar de saúde não é dado de ninguém. Estas palavras dizem que o e-mail é sobre a própria pessoa.
_SOBRE_A_PESSOA = re.compile(
    r"\b(?:resultados? d\w+ (?:seus? |suas? )?(?:exame|laudo|biopsia|teste)|laudo|(?:seu|sua|seus|suas) (?:consulta|exame|laudo|receita|pedido|boleto|"
    r"fatura|guia|plano|convenio|carteirinha|reembolso|medic)|consulta (?:agendada|confirmada|marcada|remarcada)|agendamento|boleto|fatura|autorizacao|"
    r"comprovante|reembolso|protocolo|segunda via|2a via|internacao|sessao|prontuario|carteirinha|pedido)")
# Assuntos que são sobre a saúde da pessoa mesmo sem outra palavra de saúde e mesmo vindo de um laboratório desconhecido.
_SO_PODE_SER_DELA = re.compile(r"\b(?:(?:seu|sua) (?:resultado|sessao|internacao|prontuario|carteirinha|receita)|resultado\w* (?:de|do seu|dos seus) exame)")


def privado(nome: str | None, categoria: str | None = None) -> bool:
    """Dizer se uma loja, um cobrador ou uma conta precisa sair sem nome da Makima

    Args:
        nome: Nome da loja, de quem cobra ou da conta.
        categoria: Categoria do gasto. Uma categoria conhecida, que não é de saúde, tira a dúvida sobre um nome desconhecido.

    Returns:
        True quando é de saúde ou pode ser.
    """
    grupo = _norm(categoria or "").strip()
    if grupo in CATEGORIAS_DE_SAUDE:
        return True
    if not (nome or "").strip():
        return False        # não há nome para vazar
    veredito = e_de_saude(nome)
    return veredito == "sim" or (veredito == "duvida" and grupo in _SEM_CATEGORIA)


def nome_publico(nome: str, categoria: str | None = None, neutro: str = "Uma conta") -> str:
    """Devolver o nome, ou um texto neutro quando ele não pode sair

    Example:
        >>> nome_publico("Unimed", "Moradia"), nome_publico("Luz", "Moradia")
        ('Uma conta', 'Luz')
    """
    return neutro if privado(nome, categoria) else nome


def categoria_publica(categoria: str) -> str:
    """Devolver a categoria, sem dizer que é de saúde

    Example:
        >>> categoria_publica("Farmacia"), categoria_publica("Lazer")
        ('Outra categoria', 'Lazer')
    """
    return "Outra categoria" if _norm(categoria or "").strip() in CATEGORIAS_DE_SAUDE else categoria


def email_de_saude(remetente: str | None, endereco: str | None, assunto: str | None, boletim: bool = False, pdfs: str = "") -> bool:
    """Dizer, só com leitura local, se um e-mail é de saúde da pessoa

    Args:
        remetente: Nome de quem mandou.
        endereco: Endereço de quem mandou; só o domínio conta.
        assunto: Assunto.
        boletim: Veio com cabeçalho de lista (newsletter, divulgação ou envio automático).
        pdfs: Texto dos PDFs anexados.

    Returns:
        True quando o e-mail não pode ir para nenhuma IA nem canal de fora.

    Example:
        >>> email_de_saude("Fleury", "x@fleury.com.br", "Resultado do seu exame", True), email_de_saude("Drauzio", "n@x.com", "5 dicas de saúde", True)
        (True, False)
    """
    if sugere_saude(pdfs):
        return True
    # "Saúde financeira" é assunto de banco.
    titulo = _norm(assunto or "").replace("saude financeira", "")
    dominio = re.sub(r"[^a-z]+", " ", _norm((endereco or "").rpartition("@")[2]))
    quem = f"{remetente or ''} {dominio}"
    if sugere_saude(quem) or tem_abreviacao_de_saude(quem) or _SO_PODE_SER_DELA.search(titulo):
        return True         # quem manda já é da área: o cabeçalho de lista vem em todo e-mail automático, não prova nada
    # Só o assunto fala de saúde: de um boletim, é notícia, a não ser que fale da pessoa.
    return sugere_saude(titulo) and (not boletim or bool(_SOBRE_A_PESSOA.search(titulo)))
