"""Achar no índice da Kurisu as notas de dinheiro novas ou mudadas (spec 092, US 13).

Diferente da busca normal, aqui a lista do que já foi lido entra na consulta, e uma falha de verdade (serviço de
vetores fora do ar) nunca é confundida com "não há nada novo". Só lê: quem guarda as dicas é a Nami.

Usage:
    from agents.kurisu.rag_local.novidades import notas_de_dinheiro
    notas_de_dinheiro(lidas={"note:abc": "hash-da-versao-lida"}, fechadas=[], guardadas=["note:abc"])
"""

from __future__ import annotations

import os
import re
import unicodedata

from agents.db import get_conn
from agents.kurisu.rag_local import config, embeddings

#: O que perguntar ao índice: temas que ajudam no mês e nas dívidas (nunca taxas).
PERGUNTAS = ("como organizar o dinheiro do mês e gastar menos", "como sair das dívidas e negociar com o banco",
             "reserva de emergência e guardar dinheiro")
MAX_NOTAS = 6
MAX_TRECHOS = 3
MAX_CHARS = 900

#: Quanto do texto precisa falar de dinheiro para este ser o assunto principal (palavras de dinheiro / palavras).
DENSIDADE_MINIMA = 0.02

_DINHEIRO = re.compile(r"\b(dinheiro|financ\w+|divida\w*|endivid\w+|orcamento\w*|poupa\w*|reserva de emergencia|invest\w+|gast\w+|renda|"
                       r"parcel\w+|credito|salario|emprestimo\w*)\b")
# Pasta, título, tema ou etiqueta que já diz que a nota é de finanças.
_MARCA_DE_FINANCAS = re.compile(r"\b(financ\w+|dinheiro|dividas?|orcamento\w*|investiment\w+|economia domestica)\b")
# Dado de saúde não sai da Makima. Um sinal em qualquer lugar da nota basta para ela inteira ficar de fora.
_SAUDE = re.compile(
    r"\b(saude|crohn|maomao|medic\w+|remedi\w+|farmac\w+|drogaria\w*|convenio\w*|unimed|hapvida|amil|sulamerica|doenca\w*|doente\w*|sintoma\w*|"
    r"depress\w+|tdah|ansiedade|ansios\w+|insonia|burnout|panico|terapi\w+|terapeut\w+|psic\w+|psiq\w+|hospita\w+|clinica\w*|exame\w*|laudo\w*|biops\w+|"
    r"colonoscop\w+|endoscop\w+|intestin\w+|gastr\w+|imunobiolog\w+|infliximab\w*|adalimumab\w*|dieta\w*|nutri\w+|suplement\w+|vacina\w*|"
    r"diagnost\w+|consulta\w*|cirurgi\w+|tratamento\w*|paciente\w*|dentista\w*|odonto\w*|internacao|internad\w+|sus|cid|inss)\b")
# A expressão é de dinheiro; sozinha, não faz a nota ser de saúde.
_NAO_E_SAUDE = re.compile(r"\bsaude financeira\b")
# Diário, Pessoas, Maomao e o manual da própria Makima, pela identidade da nota...
_LUGAR_PROIBIDO = re.compile(r"\b(70 documentacao|diario\w*|notas? do dia|journal|daily|violet|maomao|pessoas?|contatos?|komi)\b|\b\d{4}-\d{2}-\d{2}\b")
# ... ou por um link para dentro dessas pastas.
_LINK_PROIBIDO = re.compile(r"\b(diario|pessoas|maomao|notas do dia)/")


def normalizar(texto: str | None) -> str:
    """Deixar o texto em minúsculas e sem acento, para comparar palavras

    Example:
        >>> normalizar("Dívida")
        'divida'
    """
    return "".join(c for c in unicodedata.normalize("NFKD", (texto or "").lower()) if not unicodedata.combining(c))


def nota_limpa(identidade: str, texto: str) -> bool:
    """Dizer se nada na nota lembra saúde, Diário, Maomao ou Pessoas

    Args:
        identidade: Caminho, título, propriedades, tema e etiquetas, juntos.
        texto: A nota inteira.

    Example:
        >>> nota_limpa("40 Biblioteca/Custos.md", "Gastos do mês. Depois, a farmácia.")
        False
        >>> nota_limpa("40 Biblioteca/Custos.md", "Cuide da sua saúde financeira."), nota_limpa("10 Diário/x.md", "Gastos")
        (True, False)
    """
    quem = _NAO_E_SAUDE.sub(" ", normalizar(identidade))
    corpo = _NAO_E_SAUDE.sub(" ", normalizar(texto))
    return not (_LUGAR_PROIBIDO.search(quem) or _SAUDE.search(quem) or _SAUDE.search(corpo) or _LINK_PROIBIDO.search(corpo))


def nota_permitida(identidade: str, texto: str) -> bool:
    """Dizer se a nota pode virar dica: precisa estar limpa E ser claramente de dinheiro. Na dúvida, não entra

    Example:
        >>> nota_permitida("40 Biblioteca/Finanças/Aula.md", "Anote tudo.")
        True
        >>> nota_permitida("40 Biblioteca/Aula.md", "Separe o dinheiro do mês e pague a dívida mais cara.")
        True
        >>> nota_permitida("40 Biblioteca/Viagem.md", "Fomos de trem, " * 60 + "e o dinheiro deu.")
        False
    """
    if not nota_limpa(identidade, texto):
        return False
    corpo = normalizar(texto)
    achados = len(_DINHEIRO.findall(corpo))
    return bool(_MARCA_DE_FINANCAS.search(normalizar(identidade))) or (
        achados >= 2 and achados / max(len(corpo.split()), 1) >= DENSIDADE_MINIMA)


def _limiar() -> float:
    """Piso de semelhança para uma nota contar como "de dinheiro" (``NAMI_DICAS_COSSENO``)"""
    try:
        return float(os.environ.get("NAMI_DICAS_COSSENO", "0.80"))
    except ValueError:
        return 0.80


def _vetores() -> list[list[float]]:
    """Vetorizar as perguntas, com uma segunda tentativa: o serviço atende um pedido por vez e pode estar ocupado"""
    try:
        return embeddings.embed(list(PERGUNTAS), kind="query")
    except embeddings.EmbedIndisponivel:
        return embeddings.embed(list(PERGUNTAS), kind="query")


def _notas_inteiras(cur, refs: list[str]) -> dict[str, tuple[str, str]]:
    """Ler ``{source_ref: (identidade, texto)}`` das notas que existem e não são de um item de outro agente

    Junta o texto do Caderno com todos os trechos do índice: se um dos dois estiver atrasado, o sinal ainda aparece.
    """
    cur.execute(
        "SELECT 'note:' || n.id, concat_ws(' | ', n.path, n.title, n.frontmatter::text, string_agg(concat_ws(' ', c.path, c.title, c.tema, "
        "       array_to_string(c.tags, ' '), c.section), ' | ')), concat_ws(E'\\n', n.body_md, string_agg(c.texto, E'\\n')) "
        "FROM kurisu_notes n LEFT JOIN rag_chunks c ON c.source_ref = 'note:' || n.id "
        "WHERE n.deleted_at IS NULL AND 'note:' || n.id = ANY(%s) "
        "AND NOT EXISTS (SELECT 1 FROM kurisu_note_entities e WHERE e.note_id = n.id) GROUP BY n.id", (refs,))
    return {ref: (identidade, texto) for ref, identidade, texto in cur.fetchall()}


def notas_de_dinheiro(lidas: dict[str, str], fechadas: list[str], guardadas: list[str]) -> dict:
    """Listar as notas sobre dinheiro que são novas ou mudaram

    Args:
        lidas: ``{source_ref: versão}`` do que já foi lido.
        fechadas: Notas que nunca mais voltam (o dono removeu a dica delas).
        guardadas: Notas que hoje têm dica ou leitura guardada, para conferir de novo.

    Returns:
        ``{"status": "ok", "notas": [{source_ref, versao, fonte, trechos}], "liberadas": set}``. ``liberadas`` são as
        guardadas que ainda existem e continuam limpas; as outras devem sair.
        ``{"status": "falhou"}`` quando não deu para saber: não mude nada.
    """
    try:
        vetores = _vetores()
    except embeddings.EmbedIndisponivel:
        return {"status": "falhou"}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT EXISTS (SELECT 1 FROM kurisu_notes WHERE deleted_at IS NULL)")
        if not cur.fetchone()[0]:
            # Um Cofre sem nenhuma nota é sinal de tabela vazia ou restauração no meio, não de que tudo foi apagado.
            return {"status": "falhou"}
        cur.execute(
            "SELECT * FROM (SELECT c.source_ref, c.content_hash, c.path, c.title, c.texto, "
            "  (SELECT max(1 - (c.embedding <=> q.v)) FROM (SELECT unnest(%(vetores)s::text[])::vector AS v) q) AS cos "
            "FROM rag_chunks c WHERE c.corpus = 'biblioteca' AND c.space = 'personal' AND c.embed_model = %(modelo)s "
            "AND c.embedding IS NOT NULL AND c.source_ref <> ALL(%(fechadas)s::text[]) "
            "AND NOT EXISTS (SELECT 1 FROM unnest(%(refs)s::text[], %(versoes)s::text[]) l(r, v) "
            "                WHERE l.r = c.source_ref AND l.v = c.content_hash)) t "
            "WHERE cos >= %(limiar)s ORDER BY cos DESC, source_ref",
            {"vetores": [embeddings.vetor_para_sql(v) for v in vetores], "modelo": config.EMBED_MODEL_ID, "fechadas": fechadas,
             "refs": list(lidas), "versoes": list(lidas.values()), "limiar": _limiar()})
        # O índice acha por sentido; a palavra confirma que o trecho é mesmo de dinheiro.
        linhas = [r for r in cur.fetchall() if _DINHEIRO.search(normalizar(r[4]))]
        inteiras = _notas_inteiras(cur, list({*guardadas, *(r[0] for r in linhas)}))
    permitidas = {ref for ref in {r[0] for r in linhas} if ref in inteiras and nota_permitida(*inteiras[ref])}
    notas: dict[str, dict] = {}
    for ref, versao, path, title, texto, _cos in linhas:
        if ref not in permitidas or (ref not in notas and len(notas) >= MAX_NOTAS):
            continue
        nota = notas.setdefault(ref, {"source_ref": ref, "versao": versao, "fonte": title or path, "trechos": []})
        if len(nota["trechos"]) < MAX_TRECHOS:
            nota["trechos"].append(texto[:MAX_CHARS])
    return {"status": "ok", "notas": list(notas.values()),
            "liberadas": {ref for ref in guardadas if ref in inteiras and nota_limpa(*inteiras[ref])}}
