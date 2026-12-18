"""Conselho do Dia escrito pelo Hermes (spec 088, Fase 5) — o código prepara e valida, o Hermes escreve.

Por que existe: o conselho antigo (``counsel.gerar_conselho``) usa 3 chamadas de IA do Gemini. Aqui o Hermes
(que já conhece o tom da Makima) lê o contexto pronto e escreve o texto; o servidor continua dono de tudo
que precisa ser confiável: a fonte de cada citação ``[N]``, os tetos de tamanho, o texto sem cobrança e a
gravação no mesmo lugar (``journal_counsel``), então a tela do Caderno não muda.

Fluxo (duas tools expostas ao Hermes em ``violet_tools.py``)::

    preparar_conselho_do_dia(date)  -> dia, contexto, trechos numerados da base, memórias recentes
    salvar_conselho_do_dia(date, essay_md, actions, espelho, memorias)  -> valida e grava

Plano B: se qualquer passo falhar, o Hermes chama ``gerar_conselho_do_dia`` (o caminho antigo, intacto).

**Memórias do conselho:** até 2 observações curtas e duráveis por conselho (ex.: "descansar antes das
reuniões ajuda"). Ficam guardadas **só dentro da Makima**, no próprio conselho (``digest_json.memorias``) —
dado de saúde nunca sai para serviço externo — e voltam como contexto nos próximos conselhos. O cron do
Hermes roda sem a memória própria dele, por isso elas vivem aqui.

Usage:
    from agents.kurisu.counsel_hermes import preparar_conselho, salvar_conselho
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date as _date, timedelta
from typing import Optional

import psycopg2.extras

from agents.journal.tools import get_page
from agents.kurisu import counsel as C
from agents.kurisu import violet_ai as AI
from agents.kurisu import violet_context as CTX

logger = logging.getLogger(__name__)

# Tetos: o conselho é para ler em poucos minutos (regra de acessibilidade cognitiva do projeto).
MAX_PALAVRAS = 480
MAX_ACOES = 2
MAX_MEMORIAS = 2
MAX_MEMORIA_CHARS = 200
# Quantos dias para trás as memórias voltam como contexto.
DIAS_MEMORIA = 30
# Vocabulário de cobrança/culpa que não pode entrar em conselho, ação ou memória.
_CULPA = re.compile(
    r"\b(preguiç\w*|fracass\w*|desculpa\w*|você falhou|você deveria|você precisa|tem que|sem desculpas|"
    r"de novo|mais uma vez|adiou \d+|streak|sequência de)\b",
    re.IGNORECASE,
)


def _tem_culpa(texto: str) -> Optional[str]:
    """Achar uma palavra de cobrança/culpa no texto (``None`` se estiver limpo).

    Example:
        >>> _tem_culpa("Hoje foi um dia puxado, e tudo bem.")
        >>> _tem_culpa("Você deveria ter feito isso.")
        'você deveria'
    """
    m = _CULPA.search(texto or "")
    return m.group(0).lower() if m else None


def _garantir_tabelas() -> None:
    """Criar a tabela do rascunho (trechos entregues ao Hermes), idempotente."""
    conn = C._get_conn()
    try:
        with conn.cursor() as cur:
            # O rascunho guarda os trechos numerados que o Hermes viu, para o [N] do texto ser validado
            # contra os MESMOS trechos na hora de salvar (a busca no RAG não é determinística).
            cur.execute("""
                CREATE TABLE IF NOT EXISTS journal_counsel_draft (
                    page_id      INT PRIMARY KEY REFERENCES journal_pages(id) ON DELETE CASCADE,
                    trechos_json JSONB NOT NULL DEFAULT '[]',
                    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
        conn.commit()
    finally:
        conn.close()


def _queries_padrao(dia: dict, texto_dia: str) -> list[str]:
    """Montar as buscas da base sem IA: emoções do dia + ângulos fixos de "o que fazer na prática"."""
    emocoes = [str(e.get("emotion") or e.get("name") or "").strip() for e in dia.get("emotion_logs", [])]
    base = [f"como lidar com {e}" for e in emocoes if e][:3]
    # Ângulos fixos: cobrem o "porquê" e o "primeiro passo pequeno", que é o que o conselho precisa.
    base += [
        "ativação comportamental primeiro passo pequeno",
        "dia de baixa energia o mínimo viável",
        "autocompaixão e reenquadrar o dia difícil",
        "organizar tarefas por energia e não por relógio",
    ]
    return base[:8]


def _memorias_recentes(ref: _date) -> list[str]:
    """Ler as memórias guardadas nos conselhos dos últimos dias (mais novas primeiro, sem repetir)."""
    try:
        conn = C._get_conn()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """SELECT c.digest_json FROM journal_counsel c JOIN journal_pages p ON p.id = c.page_id
                       WHERE p.date >= %s AND p.date < %s ORDER BY p.date DESC""",
                    (ref - timedelta(days=DIAS_MEMORIA), ref),
                )
                linhas = cur.fetchall()
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 — memória é acessório; nunca derruba o conselho
        logger.warning("conselho: não consegui ler as memórias recentes: %s", exc)
        return []
    vistas: list[str] = []
    for r in linhas:
        for m in (C._json(r["digest_json"], {}) or {}).get("memorias") or []:
            if m not in vistas:
                vistas.append(m)
    return vistas[:10]


def preparar_conselho(date: str, type_id: int = 1, queries: Optional[list[str]] = None) -> dict:
    """Montar tudo que o Hermes precisa para escrever o conselho do dia (só leitura + rascunho dos trechos).

    Args:
        date: Dia do conselho (``AAAA-MM-DD``).
        type_id: Tipo de diário (padrão 1).
        queries: Buscas extras na base (opcional); sem elas usa as padrão.

    Returns:
        ``{"status": "ok", "dia", "contexto", "trechos": [{n, nota, texto}], "memorias", "regras"}`` ou
        ``{"status": "error", "message"}`` (dia sem nada escrito).
    """
    page = get_page(date=date, type_id=type_id).get("page") or {}
    dias = CTX.dias(_date.fromisoformat(date), _date.fromisoformat(date))
    dia = dias[0] if dias else {}
    if not page.get("id") or C._dia_esta_vazio(dia):
        return {"status": "error", "message": "Ainda não há nada escrito neste dia para analisar."}
    try:
        _garantir_tabelas()
        texto_dia = CTX.resumir_dia(dia)
        ctx = C._contexto(date, dia)
        citadas = {u for c in ctx["historico"] for u in (c.get("fontes") or []) if u}
        qs = [q for q in (queries or []) if q and q.strip()] or _queries_padrao(dia, texto_dia)
        trechos = AI.recuperar_amplo(qs, citadas)
        conn = C._get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO journal_counsel_draft (page_id, trechos_json) VALUES (%s, %s)
                       ON CONFLICT (page_id) DO UPDATE SET trechos_json = EXCLUDED.trechos_json, created_at = NOW()""",
                    (page["id"], json.dumps(trechos)),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 — o Hermes cai no plano B (gerar_conselho_do_dia)
        logger.exception("conselho: falha ao preparar")
        return {"status": "error", "message": f"Não consegui preparar o conselho: {exc}"}
    return {
        "status": "ok",
        "dia": texto_dia,
        "contexto": C._bloco_contexto(ctx),
        "trechos": [{"n": i + 1, "nota": AI.titulo_da_fonte(t.get("fonte") or ""), "texto": (t.get("texto") or "")[:900]}
                    for i, t in enumerate(trechos)],
        "memorias": _memorias_recentes(_date.fromisoformat(date)),
        "regras": {
            "palavras_max": MAX_PALAVRAS, "acoes_max": MAX_ACOES, "memorias_max": MAX_MEMORIAS,
            "citar": "use [N] só com os números de `trechos`; o servidor confere a fonte",
            "tom": "honesto e gentil, sem cobrança, sem culpa, sem 'você deveria'; ações de 5 minutos",
        },
    }


def _validar(essay_md: str, actions: list, memorias: list) -> tuple[Optional[str], list[dict], list[str]]:
    """Validar o que o Hermes escreveu. Devolve ``(erro, ações_limpas, memórias_limpas)``."""
    essay_md = (essay_md or "").strip()
    if not essay_md:
        return "Faltou o texto do conselho (essay_md).", [], []
    if len(essay_md.split()) > MAX_PALAVRAS:
        return f"O conselho passou de {MAX_PALAVRAS} palavras; encurte.", [], []
    achou = _tem_culpa(essay_md)
    if achou:
        return f"O texto tem tom de cobrança ('{achou}'); reescreva sem culpa.", [], []
    acoes: list[dict] = []
    for a in (actions or [])[:MAX_ACOES]:
        texto = str((a or {}).get("texto") or "").strip()
        if not texto:
            continue
        if _tem_culpa(texto):
            return f"A ação '{texto[:40]}' tem tom de cobrança; reescreva.", [], []
        acoes.append({"texto": texto[:200], "motivo": str((a or {}).get("motivo") or "")[:240]})
    mems: list[str] = []
    for m in (memorias or []):
        m = str(m or "").strip()
        # Memória boa é curta, durável e sem julgamento; o resto é descartado em silêncio (nunca derruba o conselho).
        if 8 <= len(m) <= MAX_MEMORIA_CHARS and not _tem_culpa(m) and m not in mems:
            mems.append(m)
    return None, acoes, mems[:MAX_MEMORIAS]


def salvar_conselho(date: str, essay_md: str, actions: Optional[list] = None, espelho: str = "",
                    memorias: Optional[list] = None, type_id: int = 1) -> dict:
    """Validar e gravar o conselho escrito pelo Hermes (mesma tabela do conselho antigo).

    Args:
        date: Dia do conselho (``AAAA-MM-DD``).
        essay_md: Texto em Markdown, até 480 palavras, com citações ``[N]``.
        actions: Até 2 passos mínimos ``[{"texto", "motivo"}]``.
        espelho: Resumo curto do dia (2–3 frases) para o card; se vazio usa o começo do texto.
        memorias: Até 2 observações duráveis e sem julgamento (ficam só na Makima).
        type_id: Tipo de diário (padrão 1).

    Returns:
        ``{"status": "ok", "counsel": {...}, "memorias_salvas": n}`` ou ``{"status": "error", "message"}``.
    """
    page = get_page(date=date, type_id=type_id).get("page") or {}
    if not page.get("id"):
        return {"status": "error", "message": "Ainda não há nada escrito neste dia para analisar."}
    erro, acoes, mems = _validar(essay_md, actions or [], memorias or [])
    if erro:
        return {"status": "error", "message": erro}
    page_id = page["id"]
    try:
        _garantir_tabelas()
        conn = C._get_conn()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SELECT trechos_json FROM journal_counsel_draft WHERE page_id = %s", (page_id,))
                rasc = cur.fetchone()
                trechos = C._json(rasc["trechos_json"], []) if rasc else []
                # Quem decide a fonte de cada [N] é o servidor: citação inventada some do texto.
                essay, sources = AI.normalizar_citacoes(essay_md.strip(), trechos)
                mirror = (espelho or "").strip()[:600] or essay[:300]
                digest = {"humor": None, "observacoes": [], "principios": [], "cobrancas": [], "evolucao": [],
                          "fontes_citadas": [s["uri"] or s["fonte"] for s in sources],
                          "recomendacoes": [a["texto"] for a in acoes], "memorias": mems, "escrito_por": "hermes"}
                signals = {"rag_trechos": len(trechos), "fontes_citadas": len(sources), "used_web": False, "escrito_por": "hermes"}
                # Regerar preserva a ligação ação → tarefa da Kaguya (casa pelo texto), como o conselho antigo.
                cur.execute("SELECT actions_json FROM journal_counsel WHERE page_id = %s", (page_id,))
                prev = cur.fetchone()
                prev_task = {a["texto"]: a.get("task_id") for a in C._json(prev["actions_json"], []) if a.get("task_id")} if prev else {}
                acoes_db = [{**a, "task_id": prev_task.get(a["texto"])} for a in acoes]
                cur.execute("""
                    INSERT INTO journal_counsel
                        (page_id, mirror, toolkit_json, actions_json, signals_json, used_web, model,
                         tokens_in, tokens_out, essay_md, sources_json, digest_json)
                    VALUES (%s, %s, '[]', %s, %s, FALSE, 'hermes', 0, 0, %s, %s, %s)
                    ON CONFLICT (page_id) DO UPDATE SET
                        mirror = EXCLUDED.mirror, toolkit_json = '[]', actions_json = EXCLUDED.actions_json,
                        signals_json = EXCLUDED.signals_json, used_web = FALSE, model = 'hermes',
                        essay_md = EXCLUDED.essay_md, sources_json = EXCLUDED.sources_json,
                        digest_json = EXCLUDED.digest_json, updated_at = NOW()
                    RETURNING *
                """, (page_id, mirror, json.dumps(acoes_db), json.dumps(signals), essay, json.dumps(sources), json.dumps(digest)))
                row = cur.fetchone()
                if prev:
                    cur.execute("""
                        INSERT INTO journal_counsel_messages (counsel_id, role, content_md)
                        SELECT %s, 'marker', 'Conselho regerado'
                        WHERE EXISTS (SELECT 1 FROM journal_counsel_messages WHERE counsel_id = %s)
                    """, (row["id"], row["id"]))
                messages = C.list_messages(cur, row["id"])
                cur.execute("DELETE FROM journal_counsel_draft WHERE page_id = %s", (page_id,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 — a tool nunca levanta: o Hermes cai no plano B
        logger.exception("conselho: falha ao salvar")
        return {"status": "error", "message": f"Não consegui gravar o conselho: {exc}"}
    return {"status": "ok", "counsel": C._serialize_counsel_row(row, date, messages), "memorias_salvas": len(mems)}
