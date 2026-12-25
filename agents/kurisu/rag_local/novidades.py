"""Achar no índice da Kurisu as notas de dinheiro novas ou mudadas (spec 092, US 13).

Diferente da busca normal, aqui a lista do que já foi lido entra na consulta, e uma falha de verdade (serviço de
vetores fora do ar) nunca é confundida com "não há nada novo". Só lê: quem guarda as dicas é a Nami.

Usage:
    from agents.kurisu.rag_local.novidades import notas_de_dinheiro
    notas_de_dinheiro(lidas={"note:abc": "hash-da-versao-lida"}, fechadas=[])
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

#: A documentação da própria Makima fala muito de finanças, mas não ensina nada sobre dinheiro.
PASTA_DOCUMENTACAO = "70 documentacao"
_DINHEIRO = re.compile(r"\b(dinheiro|financ\w+|divida\w*|endivid\w+|orcamento\w*|poupa\w*|reserva de emergencia|invest\w+|gast\w+|renda|"
                       r"parcel\w+|credito|salario|emprestimo\w*)\b")
# Dado de saúde não sai da Makima: na dúvida, o trecho fica de fora.
_SAUDE = re.compile(r"\b(saude|crohn|medic\w+|remedio\w*|doenca\w*|sintoma\w*|depress\w+|tdah|ansiedade|terapia\w*|psic\w+|hospital\w*|"
                    r"exame\w*|dieta\w*|nutri\w+|diagnost\w+|consulta medica|cirurgia\w*)\b")
_DIARIO = re.compile(r"\b(diario|notas do dia|nota do dia|journal|daily)\b")


def normalizar(texto: str | None) -> str:
    """Deixar o texto em minúsculas e sem acento, para comparar palavras

    Example:
        >>> normalizar("Dívida")
        'divida'
    """
    return "".join(c for c in unicodedata.normalize("NFKD", (texto or "").lower()) if not unicodedata.combining(c))


def nota_permitida(*identidade: str | None) -> bool:
    """Dizer se a nota pode virar dica, olhando caminho, título, tema e etiquetas

    Example:
        >>> nota_permitida("40 Biblioteca/Finanças.md"), nota_permitida("40 Biblioteca/Saúde/Crohn.md")
        (True, False)
        >>> nota_permitida("70 Documentação/Makima/Nami.md"), nota_permitida("10 Diário/2026-12-01.md")
        (False, False)
    """
    texto = normalizar(" | ".join(p for p in identidade if p))
    return PASTA_DOCUMENTACAO not in texto and not _SAUDE.search(texto) and not _DIARIO.search(texto)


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


def notas_de_dinheiro(lidas: dict[str, str], fechadas: list[str]) -> dict:
    """Listar as notas sobre dinheiro que são novas ou mudaram

    Args:
        lidas: ``{source_ref: versão}`` do que já foi lido.
        fechadas: Notas que nunca mais voltam (o dono removeu a dica delas).

    Returns:
        ``{"status": "ok", "notas": [{source_ref, versao, fonte, trechos}], "existentes": set}``. ``existentes`` traz as
        notas que ainda podem ter dica. ``{"status": "falhou"}`` quando não deu para saber: não mude nada.
    """
    try:
        vetores = _vetores()
    except embeddings.EmbedIndisponivel:
        return {"status": "falhou"}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, path, title FROM kurisu_notes WHERE deleted_at IS NULL")
        existentes = {f"note:{i}" for i, path, title in cur.fetchall() if nota_permitida(path, title)}
        cur.execute(
            "SELECT * FROM (SELECT c.source_ref, c.content_hash, c.path, c.title, c.tema, c.tags, c.texto, "
            "  (SELECT max(1 - (c.embedding <=> q.v)) FROM (SELECT unnest(%(vetores)s::text[])::vector AS v) q) AS cos "
            "FROM rag_chunks c WHERE c.corpus = 'biblioteca' AND c.space = 'personal' AND c.embed_model = %(modelo)s "
            "AND c.embedding IS NOT NULL AND c.source_ref <> ALL(%(fechadas)s::text[]) "
            "AND NOT EXISTS (SELECT 1 FROM unnest(%(refs)s::text[], %(versoes)s::text[]) l(r, v) "
            "                WHERE l.r = c.source_ref AND l.v = c.content_hash)) t "
            "WHERE cos >= %(limiar)s ORDER BY cos DESC, source_ref",
            {"vetores": [embeddings.vetor_para_sql(v) for v in vetores], "modelo": config.EMBED_MODEL_ID, "fechadas": fechadas,
             "refs": list(lidas), "versoes": list(lidas.values()), "limiar": _limiar()})
        linhas = cur.fetchall()
    if not existentes:
        # Um Cofre sem nenhuma nota é sinal de tabela vazia ou restauração no meio, não de que tudo foi apagado.
        return {"status": "falhou"}
    notas: dict[str, dict] = {}
    for ref, versao, path, title, tema, tags, texto, _cos in linhas:
        plano = normalizar(texto)
        if ref not in existentes or not nota_permitida(path, title, tema, *(tags or [])):
            continue
        # O índice acha por sentido; a palavra confirma que o trecho é mesmo de dinheiro.
        if not _DINHEIRO.search(plano) or _SAUDE.search(plano):
            continue
        if ref not in notas and len(notas) >= MAX_NOTAS:
            continue
        nota = notas.setdefault(ref, {"source_ref": ref, "versao": versao, "fonte": title or path, "trechos": []})
        if len(nota["trechos"]) < MAX_TRECHOS:
            nota["trechos"].append(texto[:MAX_CHARS])
    return {"status": "ok", "notas": list(notas.values()), "existentes": existentes}
