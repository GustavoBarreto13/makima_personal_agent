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

_DINHEIRO = re.compile(r"\b(dinheiro|financ\w+|divida\w*|endivid\w+|orcamento\w*|poupa\w*|reserva de emergencia|invest\w+|gast\w+|renda|"
                       r"parcel\w+|credito|salario|emprestimo\w*)\b")
# A nota precisa se declarar de finanças na pasta, no título, no tema ou numa etiqueta. Falar de dinheiro no texto não basta.
_DE_FINANCAS = re.compile(r"\b(financ|dinheiro|divida|endivid|orcament|poupanca|investiment|economia domestica|reserva de emergencia)")
# Dado de saúde não sai da Makima. São pedaços de palavra, procurados em qualquer posição: "antidepressivos", "planosaude"
# e "fisioterapeuta" contam. Pega nota boa de vez em quando, e tudo bem: na dúvida, fica de fora.
_SAUDE = re.compile(
    r"saude|crohn|maomao|medic|remedio|farmac|drogaria|convenio|unimed|hapvida|sulamerica|doenca|doente|sintoma|sindrom|transtorno|"
    r"depressao|depressiv|antidepress|ansiedade|ansios|ansiolit|insonia|burnout|bipolar|autis[mt]|terapi|terapeut|psicol|psicot|psiqu|"
    r"hospita|clinic|enfermeir|enfermag|pronto socorro|consulta|cirurg|tratament|paciente|internacao|internacoes|internad|atestad|diagnost|"
    r"ultrass|resson|tomogr|endoscop|colonoscop|biops|hemogram|radiograf|raio x|fisio|odonto|dentist|vacina|nutri|suplement|vitamin|"
    r"intestin|gastrit|gastroent|colite|diabet|hipertens|cancer|imunobiolog|corticoid|comprimido|"
    r"venvanse|vyvanse|lisdex|ritalina|metilfen|mesalazin|sertralin|fluoxetin|escitalopram|venlafaxin|bupropion|quetiapin|clonazepam|"
    r"rivotril|zolpidem|azatioprin|prednison|infliximab|adalimumab|ustequinumab|vedolizumab|"
    # Curtas demais para valer no meio de outra palavra.
    r"\b(?:tdah|amil|sus|cid|inss|exame|laudo|dieta|panico|alergi)")
# A expressão é de dinheiro; sozinha, não faz a nota ser de saúde.
_NAO_E_SAUDE = re.compile(r"\bsaude financeira\b")
# Diário, Pessoas, Maomao e o manual da própria Makima, pela identidade da nota ("pessoais", de finanças pessoais, pode)...
_LUGAR_PROIBIDO = re.compile(r"70 documentacao|diario|notas? do dia|\b(?:journal|daily|violet|komi|pessoas?|contatos?)\b|\b\d{4} \d\d \d\d\b|\b20\d{6}\b")
# ... ou por um link para dentro dessas pastas.
_LINK_PROIBIDO = re.compile(r"(diario|pessoas|maomao|violet|komi|notas do dia)[\w ]*/")


def normalizar(texto: str | None) -> str:
    """Deixar o texto em minúsculas e sem acento, para comparar palavras

    Example:
        >>> normalizar("Dívida")
        'divida'
    """
    return "".join(c for c in unicodedata.normalize("NFKD", (texto or "").lower()) if not unicodedata.combining(c))


def separar(texto: str | None, *, barra: bool = False) -> str:
    """Normalizar e trocar todo separador por espaço, para nada se esconder colado em ``_``, ``-``, ``#`` ou maiúscula

    Args:
        texto: Texto cru.
        barra: Manter ``/``, para reconhecer um link para dentro de uma pasta.

    Example:
        >>> separar("40 Biblioteca/gastos_saude.md"), separar("planoSaude #meu-tdah")
        ('40 biblioteca gastos saude md', 'plano saude meu tdah')
    """
    solto = normalizar(re.sub(r"(?<=[a-zà-ÿ0-9])(?=[A-ZÀ-Ý])", " ", texto or ""))
    return " ".join(re.sub(r"[^a-z0-9/]+" if barra else r"[^a-z0-9]+", " ", solto).split())


def nota_permitida(declaracao: str, identidade: str, texto: str) -> bool:
    """Dizer se a nota pode virar dica: precisa se declarar de finanças E não ter nenhum sinal proibido

    Args:
        declaracao: Caminho, título, tema e etiquetas.
        identidade: A declaração mais todas as propriedades.
        texto: A nota inteira.

    Example:
        >>> nota_permitida("40 Biblioteca/Finanças/Aula.md", "", "Cuide da sua saúde financeira.")
        True
        >>> nota_permitida("40 Biblioteca/Aula.md", "", "Dinheiro, dívida e orçamento.")
        False
        >>> nota_permitida("Finanças/Aula.md", "tags: meu_tdah", "Anote tudo."), nota_permitida("Finanças.md", "", "Paguei o antidepressivo.")
        (False, False)
    """
    quem, corpo = (_NAO_E_SAUDE.sub(" ", separar(t)) for t in (f"{declaracao} | {identidade}", texto))
    return bool(_DE_FINANCAS.search(separar(declaracao))) and not (
        _LUGAR_PROIBIDO.search(quem) or _SAUDE.search(quem) or _SAUDE.search(corpo) or _LINK_PROIBIDO.search(separar(texto, barra=True)))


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


def _notas_inteiras(cur, refs: list[str]) -> dict[str, tuple[str, str, str]]:
    """Ler ``{source_ref: (declaração, identidade, texto)}`` das notas que existem e não são de um item de outro agente

    Junta o texto do Caderno com todos os trechos do índice: se um dos dois estiver atrasado, o sinal ainda aparece.
    """
    cur.execute(
        "SELECT 'note:' || n.id, "
        "concat_ws(' | ', n.path, n.title, n.frontmatter->>'tags', n.frontmatter->>'tema', "
        "          string_agg(concat_ws(' ', c.tema, array_to_string(c.tags, ' ')), ' | ')), "
        "concat_ws(' | ', n.frontmatter::text, string_agg(concat_ws(' ', c.path, c.title), ' | ')), "
        "concat_ws(E'\\n', n.body_md, string_agg(concat_ws(' ', c.section, c.texto), E'\\n')) "
        "FROM kurisu_notes n LEFT JOIN rag_chunks c ON c.source_ref = 'note:' || n.id "
        "WHERE n.deleted_at IS NULL AND 'note:' || n.id = ANY(%s) "
        "AND NOT EXISTS (SELECT 1 FROM kurisu_note_entities e WHERE e.note_id = n.id) GROUP BY n.id", (refs,))
    return {ref: tuple(partes) for ref, *partes in cur.fetchall()}


def notas_de_dinheiro(lidas: dict[str, str], fechadas: list[str], guardadas: list[str]) -> dict:
    """Listar as notas sobre dinheiro que são novas ou mudaram

    Args:
        lidas: ``{source_ref: versão}`` do que já foi lido.
        fechadas: Notas que nunca mais voltam (o dono removeu a dica delas).
        guardadas: Notas que hoje têm dica ou leitura guardada, para conferir de novo.

    Returns:
        ``{"status": "ok", "notas": [{source_ref, versao, fonte, trechos}], "liberadas": set}``. ``liberadas`` são as
        guardadas que ainda existem e continuam permitidas; as outras devem sair.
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
    permitidas = {ref for ref, partes in inteiras.items() if nota_permitida(*partes)}
    notas: dict[str, dict] = {}
    for ref, versao, path, title, texto, _cos in linhas:
        if ref not in permitidas or (ref not in notas and len(notas) >= MAX_NOTAS):
            continue
        nota = notas.setdefault(ref, {"source_ref": ref, "versao": versao, "fonte": title or path, "trechos": []})
        if len(nota["trechos"]) < MAX_TRECHOS:
            nota["trechos"].append(texto[:MAX_CHARS])
    return {"status": "ok", "notas": list(notas.values()),
            "liberadas": permitidas & set(guardadas)}
