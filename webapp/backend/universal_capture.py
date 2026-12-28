"""Captura universal: uma linha de texto vira gasto, receita, tarefa ou nota (com prévia antes de gravar).

Motor PURO e determinístico (sem banco, sem rede): `parse_line` só classifica e extrai campos.
A gravação acontece no router (`/api/hub/capture/commit`) chamando as tools que já existem.

Regras (pt-BR):
    - "gastei/paguei/comprei 32 no ifood"  → gasto (Nami), categoria sugerida pelo estabelecimento;
    - "recebi/ganhei 500 de freela"        → receita (Nami);
    - "32 almoço"                          → gasto, mesmo sem verbo; "3 maçãs" vira pergunta (spec 097);
    - "nota: …", "ideia: …" ou texto longo → nota (Kurisu);
    - "assisti…", "li…", "joguei…"         → `open`: abre o registro do agente certo;
    - sintoma, refeição ou remédio tomado  → `open` na Maomao, e NUNCA `chat` (dado de saúde não sai daqui);
    - pergunta ou pedido livre             → `chat`, que só é enviado se a pessoa tocar para enviar;
    - verbo de tarefa ou data na frase     → tarefa (Kaguya);
    - qualquer outra coisa                 → tarefa com `confidence="low"` e a pergunta "tarefa ou nota?";
    - datas: hoje, ontem, anteontem, amanhã, depois de amanhã, "dia 20", "20/12", "sábado", "semana que vem".
      Em dinheiro a data olha para trás ("sábado" é o que passou); em tarefa, para a frente;
    - comandos com barra (`/gasto`, `/task`, `/nota`, `/diario`, `/foco`, `/buscar`, `/abrir`) dizem o destino sem dúvida;
    - "li até a página 152", "joguei duas horas de X", "quero assistir X" e "o que tenho hoje?" → `action` (spec 093);
    - dois pedidos na mesma linha: a prévia é do primeiro e o segundo volta em `rest`; `split_requests` separa até cinco;
    - `@Nome` fica em `mentions`; quem resolve a pessoa (regra 0/1/2+ da Komi) é o router.

Usage:
    >>> r = parse_line("gastei 32 no ifood ontem", today=date(2026, 11, 15))
    >>> (r["kind"], r["fields"]["valor"], r["fields"]["data"], r["fields"]["categoria"])
    ('expense', 32.0, '2026-11-14', 'Comer Fora')
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

# Categorias válidas da Nami (agents/nami/tools.py::CATEGORIES) — "Inbox" é o balde de triagem.
# A ORDEM importa: a primeira categoria cujas palavras aparecem no texto vence (ex.: "bar" cai em Comer Fora antes de Lazer).
_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("Comer Fora", ("ifood", "restaurante", "lanche", "almoco", "jantar", "pizza", "hamburguer", "padaria", "cafe", "bar", "sorvete")),
    ("Supermercado", ("mercado", "supermercado", "feira", "atacadao", "hortifruti")),
    ("Transporte", ("uber", "99", "gasolina", "combustivel", "onibus", "metro", "estacionamento", "pedagio", "taxi")),
    ("Farmacia", ("farmacia", "remedio", "drogaria")),
    ("Saude", ("consulta", "medico", "dentista", "exame", "terapia")),
    ("Assinaturas", ("netflix", "spotify", "youtube", "disney", "assinatura", "icloud", "chatgpt")),
    ("Lazer", ("cinema", "show", "festa", "jogo", "ingresso", "bar")),
    ("Moradia", ("aluguel", "condominio", "luz", "agua", "internet", "gas")),
]

# Valor em pt-BR: "1.234,50" (milhar com ponto, centavos com vírgula) ou simples "32", "32,5", "32.50"; "R$" opcional.
_AMOUNT = r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
# `rest` guarda o que vem depois do valor (estabelecimento, data); o verbo no início decide o tipo.
_EXPENSE_RE = re.compile(rf"^\s*(?:gastei|paguei|comprei|gasto|despesa)\s+{_AMOUNT}\s*(?:reais|real|conto|contos)?\b\s*(?P<rest>.*)$", re.I)
_INCOME_RE = re.compile(rf"^\s*(?:recebi|ganhei|entrou|receita)\s+{_AMOUNT}\s*(?:reais|real|conto|contos)?\b\s*(?P<rest>.*)$", re.I)
# @Nome (aceita acentos) — só extrai o texto; resolver a pessoa de verdade é trabalho do router/Komi.
_MENTION_RE = re.compile(r"@([\wÀ-ÿ]+)")
_DAY_RE = re.compile(r"\bdia\s+(\d{1,2})\b", re.I)
# Palavras de ligação no começo do título ("no ifood" → "ifood"), para o título ficar limpo.
_FILLER_RE = re.compile(r"^(?:no|na|nos|nas|em|de|do|da|com|pra|para|num|numa|o|a)\s+", re.I)


def _norm(s: str) -> str:
    """Minúsculas sem acento (para casar palavras-chave)."""
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _to_float(raw: str) -> float:
    """'1.234,50' → 1234.5 ; '32,5' → 32.5 ; '32' → 32.0."""
    s = raw.strip()
    # Vírgula = decimal em pt-BR; então os pontos antes dela são separadores de milhar e saem.
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    # Sem vírgula, "1.234" (grupos de 3 dígitos) é milhar, não decimal; "32.50" segue como decimal normal.
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    return float(s)


# Dias da semana sem acento → número do Python (segunda = 0).
_WEEKDAYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
# Palavra de ligação antes da data ("até sexta", "para amanhã"): sai junto, para não sobrar solta no título.
_PRE = r"(?:\b(?:no|na|neste|nesta|nesse|nessa|pro|pra|para|até|ate|em|de|do|da)\s+)?(?:\b(?:pr[oó]xim[oa]|est[ea]|ess[ea])\s+)?"
# "segunda vez" e "quinta série" são ordem, não dia da semana.
_WEEKDAY_RE = re.compile(
    _PRE + r"\b(segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo)\b(?:[\s-]+feira\b)?(?:\s+(?:que\s+vem|passad[oa])\b)?"
    r"(?!\s+(?:vez|parte|temporada|s[ée]rie|edi[çc][ãa]o|via|fase|op[çc][ãa]o|aula|pessoa|vers[ãa]o|dose)\b)", re.I)
_NEXT_WEEK_RE = re.compile(_PRE + r"\b(?:semana\s+que\s+vem|pr[oó]xima\s+semana)\b", re.I)
_DMY_RE = re.compile(_PRE + r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", re.I)


def _cut(text: str, m: re.Match) -> str:
    """Tirar da frase o pedaço que casou, sem juntar as palavras vizinhas"""
    return (text[: m.start()] + " " + text[m.end():]).strip()


def _safe_date(year: int, month: int, day: int) -> date | None:
    """Montar a data, ou None quando ela não existe no calendário (31/04)"""
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _extract_date(text: str, today: date, past: bool = False) -> tuple[str, date | None]:
    """Tira da frase a palavra de data e devolve (frase sem ela, data ou None).

    Args:
        text: Frase digitada.
        today: Hoje, no fuso de São Paulo.
        past: `True` para dinheiro: "sábado" e "dia 10" são os que já passaram. `False` para tarefa: os próximos.
    """
    # Dias relativos como deslocamento a partir de hoje. "depois de amanhã" vem ANTES de "amanhã" para não ser engolido por ele.
    patterns: list[tuple[str, int]] = [
        (r"\bdepois\s+de\s+amanh[ãa]\b", 2), (r"\bamanh[ãa]\b", 1), (r"\banteontem\b", -2), (r"\bontem\b", -1), (r"\bhoje\b", 0),
    ]
    for pat, delta in patterns:
        m = re.search(_PRE + pat, text, re.I)
        if m:
            return _cut(text, m), today + timedelta(days=delta)

    m = _NEXT_WEEK_RE.search(text)
    if m:
        return _cut(text, m), today + timedelta(days=7 - today.weekday())  # a próxima segunda-feira

    m = _WEEKDAY_RE.search(text)
    if m:
        alvo = _WEEKDAYS[_norm(m.group(1))]
        # De 1 a 7 dias: no próprio sábado, "sábado" é o outro (para o de hoje a pessoa diz "hoje").
        dias = (today.weekday() - alvo - 1) % 7 + 1 if past else (alvo - today.weekday() - 1) % 7 + 1
        return _cut(text, m), today + timedelta(days=-dias if past else dias)

    m = _DMY_RE.search(text)
    if m:
        dia, mes, ano_txt = int(m.group(1)), int(m.group(2)), m.group(3)
        if ano_txt:
            cand = _safe_date(int(ano_txt) + (2000 if len(ano_txt) == 2 else 0), mes, dia)
        else:
            cand = _safe_date(today.year, mes, dia)
            # Sem o ano: usa a ocorrência mais próxima do lado certo (passado para dinheiro, futuro para tarefa).
            if cand and past and cand > today:
                cand = _safe_date(today.year - 1, mes, dia)
            elif cand and not past and cand < today:
                cand = _safe_date(today.year + 1, mes, dia)
        if cand:
            return _cut(text, m), cand

    m = re.search(_PRE + _DAY_RE.pattern, text, re.I)
    if m and 1 <= int(m.group(1)) <= 31:
        dia, ano, mes = int(m.group(1)), today.year, today.month
        # Anda até 3 meses: cobre meses curtos (dia 31 em fevereiro) sem laço infinito.
        for _ in range(3):
            cand = _safe_date(ano, mes, dia)
            if cand and (cand <= today if past else cand >= today):
                return _cut(text, m), cand
            mes += -1 if past else 1
            if mes > 12:
                ano, mes = ano + 1, 1
            elif mes < 1:
                ano, mes = ano - 1, 12
    return text.strip(), None


def _clean_title(text: str) -> str:
    """Limpar o título: espaços, pontuação das pontas e palavras de enchimento"""
    # Junta espaços repetidos e tira pontuação solta das pontas antes de capitalizar.
    t = re.sub(r"\s+", " ", text).strip(" ,.;-")
    t = _FILLER_RE.sub("", t).strip()
    return t[:1].upper() + t[1:] if t else ""


def _category_for(text: str) -> str:
    """Escolher a categoria financeira pelas palavras-chave do texto (Inbox se nenhuma bater)"""
    # Compara palavra inteira (não pedaço): "bar" não pode casar dentro de "barato".
    words = set(re.findall(r"[a-z0-9]+", _norm(text)))
    for cat, hints in _CATEGORY_HINTS:
        if any(h in words for h in hints):
            return cat
    return "Inbox"


def _brl(v: float) -> str:
    """Formatar em reais (R$ 1.234,50), sem os centavos quando são ",00"."""
    # Troca temporária por X: inverte os separadores do formato en-US para o pt-BR sem um sobrescrever o outro.
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").removesuffix(",00")


def _when(d: date, today: date) -> str:
    """Escrever a data em linguagem natural (hoje, amanhã…) ou DD/MM"""
    delta = (d - today).days
    return {0: "hoje", 1: "amanhã", -1: "ontem", -2: "anteontem", 2: "depois de amanhã"}.get(delta, f"{d.day:02d}/{d.month:02d}")


# Dinheiro sem valor logo depois do verbo ("paguei a luz 120", "gastei no mercado").
_MONEY_VERB_RE = re.compile(r"^\s*(?P<verb>gastei|paguei|comprei|recebi)\s+(?P<rest>.+)$", re.I | re.S)
# Valor no FIM da frase: "a luz 120", "ifood R$ 32,50".
_AMOUNT_END_RE = re.compile(rf"^(?P<rest>.*?)\s+(?:de\s+|por\s+)?{_AMOUNT}\s*(?:reais|real|conto|contos)?\s*$", re.I | re.S)
# Valor no COMEÇO, sem verbo. O que vem colado nele não pode ser hora, data, porcentagem ou ordinal (18h, 10:30, 15/03, 20%, 2ª).
_LEAD_RE = re.compile(rf"^\s*(?P<cur>r\$\s*)?{_AMOUNT}(?![\d.,]|\s*(?::\d|/\d|%|[ªº°])|\s*h(?:rs?|oras?)?\b)\s*(?P<unit>reais\b|real\b|contos?\b)?+\s+(?P<rest>\S.*)$", re.I | re.S)
# Só o valor ("50 reais", "R$ 50", "50").
_ONLY_RE = re.compile(rf"^\s*(?P<cur>r\$\s*)?{_AMOUNT}\s*(?P<unit>reais|real|contos?)?\s*$", re.I)
# Lugar primeiro, valor depois, sem verbo ("mercado 45,90", "uber 23 nubank"). Mesmas exceções de hora e data do caso acima.
_TRAIL_RE = re.compile(rf"^(?P<pre>[^\d]+?)\s+(?P<cur>r\$\s*)?{_AMOUNT}(?![\d.,]|\s*(?::\d|/\d|%|[ªº°])|\s*h(?:rs?|oras?)?\b)\s*(?P<unit>reais\b|real\b|contos?\b)?+(?P<rest>\s.*)?$", re.I | re.S)
# Número seguido de medida é quantidade, não dinheiro ("2 kg de arroz").
_MEASURE_RE = re.compile(r"^(?:kg|kgs|quilos?|g|gramas?|l|litros?|ml|km|min|mins|minutos?|dias?|semanas?|meses|vezes|x|un|unidades?|pacotes?|caixas?|d[úu]zias?|p[áa]ginas?|cap[íi]tulos?|epis[óo]dios?|flex[õo]es|passos)\b", re.I)

# "anotar X" e "nota: X" são só o pedido e saem do texto; "nota fiscal" não é pedido de nota.
_NOTE_RE = re.compile(r"^\s*(?:anota(?:r|ção|cao)?(?:\s+a[íi])?\b\s*[:\-,]?\s*|(?:nota|id[ée]ia|ideia)\s*(?:[:\-,]\s*|$))", re.I)
# "ideia de presente" sem dois-pontos: também é nota, mas a palavra faz parte da frase e fica.
_IDEA_RE = re.compile(r"^\s*id[ée]ia\b", re.I)
_TASK_PREFIX_RE = re.compile(r"^\s*(?:tarefa|lembrete)\s*[:\-]?\s*", re.I)
_TASK_VERB_RE = re.compile(
    r"^\s*(?:tarefa|lembrar|lembra|lembrete|ligar|comprar|enviar|mandar|marcar|pagar|fazer|levar|buscar|pegar|entregar|responder|limpar"
    r"|arrumar|consertar|agendar|renovar|cancelar|devolver|lavar|preparar|organizar|imprimir|assinar|trocar|tomar|regar|separar|revisar"
    r"|terminar|estudar|confirmar|resolver|falar|reservar|baixar|instalar|atualizar|conferir|avisar|jogar\s+fora)\b", re.I)
_CHAT_RE = re.compile(
    r"^(?:quanto|quantos|quantas|qual|quais|quando|como|onde|quem|por\s*que|porque|o\s+que|sera\s+que|makima"
    r"|me\s+(?:mostra|ajuda|explica|conta|diz|lembra)|mostra|resume|resuma|explica|sugere|sugira)\b")

# Palavras (sem acento) que indicam saúde. Só decidem o destino; o texto não é guardado nem enviado.
_HEALTH_RE = re.compile(
    r"\b(?:dor|dores|doendo|doi|enjoo|enjoado|enjoada|nausea|vomit\w*|diarreia|colicas?|febre|sintomas?|azia|inchac\w*|inchad[oa]"
    r"|evacu\w*|fezes|sangramento|refluxo|tontura|enxaqueca|crohn|barriga|remedios?|comprimidos?|suplementos?"
    r"|almocei|jantei|lanchei|comi|bebi|cafe\s+da\s+manha)\b")
# Sentimento é do diário: também não vai para o Chat.
_FEELING_RE = re.compile(r"\b(?:me\s+sint\w*|me\s+senti\w*|me\s+sentindo|querido\s+diario|(?:estou|to|tou)\s+(?:triste|ansios[oa]|feliz|mal|cansad[oa]|deprimid[oa]))\b|^diario\b")
_MEDIA_RE = re.compile(r"^(?:(?P<see>assisti|maratonei|vi\s+(?:o|a|um|uma)?\s*(?=filme|serie|anime|episodio))|(?P<read>li|terminei\s+de\s+ler)|(?P<play>joguei|zerei))\b")

# Destinos de `open`: `?registrar=1` faz a tela do agente abrir o próprio formulário.
_OPEN = {
    "akane": {"kind": "open", "agent": "akane", "label": "Filme", "href": "/akane?registrar=1"},
    "mai": {"kind": "open", "agent": "mai", "label": "Série", "href": "/mai?registrar=1"},
    "marin": {"kind": "open", "agent": "marin", "label": "Anime", "href": "/marin?registrar=1"},
    "frieren": {"kind": "open", "agent": "frieren", "label": "Leitura", "href": "/frieren?registrar=1"},
    "futaba": {"kind": "open", "agent": "futaba", "label": "Jogo", "href": "/futaba/sessao"},
    "maomao": {"kind": "open", "agent": "maomao", "label": "Abrir a Maomao", "href": "/maomao?registrar=1"},
    "violet": {"kind": "open", "agent": "violet", "label": "Abrir o diário", "href": "/violet?registrar=1"},
}
_AS_TASK = {"kind": "task", "label": "Tarefa"}
_AS_NOTE = {"kind": "note", "label": "Nota"}
_AS_EXPENSE = {"kind": "expense", "label": "Gasto"}
# Texto maior que isto dificilmente é uma tarefa: vira nota.
_LONG_TEXT = 140


def _result(kind: str, agent: str | None, title: str, summary: str, fields: dict, mentions: list[str], *,
            confidence: str = "high", choices: list[dict] | None = None, missing: list[str] | None = None) -> dict:
    """Montar a resposta da prévia sempre com as mesmas chaves"""
    return {"rest": "", "contact": "", "kind": kind, "agent": agent, "confidence": confidence, "title": title, "summary": summary, "fields": fields,
            "mentions": mentions, "choices": choices or [], "missing": missing or []}


def _money(kind: str, valor: float | None, rest: str, today: date, mentions: list[str], **extra) -> dict:
    """Montar a prévia de gasto ou receita a partir do valor e do resto da frase"""
    rest, d = _extract_date(rest, today, past=True)
    # Sem data na frase, assume hoje (o caso comum de "gastei 32 no ifood").
    d = d or today
    expense = kind == "expense"
    title = _clean_title(rest) or ("Gasto" if expense else "Receita")
    cat = _category_for(rest) if expense else "Receita"
    fields = {"name": title, "valor": valor, "tipo": "Despesa" if expense else "Receita", "categoria": cat, "data": d.isoformat()}
    quanto = f" de {_brl(valor)}" if valor is not None else ""
    return _result(kind, "nami", title, f"{'Gasto' if expense else 'Receita'}{quanto} · {title} · {cat} · {_when(d, today)}",
                   fields, mentions, missing=[] if valor is not None else ["valor"], **extra)


def _parse_money(clean: str, today: date, mentions: list[str]) -> dict | None:
    """Reconhecer dinheiro na frase; `None` quando não é gasto nem receita"""
    for regex, kind in ((_EXPENSE_RE, "expense"), (_INCOME_RE, "income")):
        m = regex.match(clean)
        # "comprei 2 kg de arroz": o número é quantidade; segue para a regra do verbo sem valor.
        if m and not _MEASURE_RE.match(m.group("rest")):
            return _money(kind, _to_float(m.group(1)), m.group("rest"), today, mentions)

    m = _MONEY_VERB_RE.match(clean)
    if m:
        kind = "income" if m.group("verb").lower() == "recebi" else "expense"
        # A data sai antes de procurar o valor no fim, senão "ifood 32 ontem" não termina em número.
        rest, d = _extract_date(m.group("rest"), today, past=True)
        fim = _AMOUNT_END_RE.match(rest)
        valor = _to_float(fim.group(2)) if fim else None
        r = _money(kind, valor, fim.group("rest") if fim else rest, today, mentions)
        if d:
            r["fields"]["data"] = d.isoformat()
            r["summary"] = r["summary"].rsplit(" · ", 1)[0] + f" · {_when(d, today)}"
        return r

    m = _ONLY_RE.match(clean)
    if m:
        r = _money("expense", _to_float(m.group(2)), "", today, mentions)
        if not (m.group("cur") or m.group("unit") or "," in m.group(2)):
            r["confidence"], r["choices"] = "low", [_AS_EXPENSE, _AS_TASK]
        return r

    m = _LEAD_RE.match(clean)
    if m:
        rest, raw = m.group("rest"), m.group(2)
        if _MEASURE_RE.match(rest):
            return None
        r = _money("expense", _to_float(raw), rest, today, mentions)
        # "R$", "reais", centavos ou um lugar conhecido deixam claro que é dinheiro. Sem isso, "3 maçãs" vira pergunta.
        if not (m.group("cur") or m.group("unit") or "," in raw or r["fields"]["categoria"] != "Inbox"):
            r["confidence"], r["choices"] = "low", [_AS_EXPENSE, _AS_TASK]
        return r

    # Valor depois do lugar. A data sai antes, senão "posto dia 20" viraria um gasto de R$ 20.
    rest, d = _extract_date(clean, today, past=True)
    m = None if _TASK_VERB_RE.match(clean) else _TRAIL_RE.match(rest)
    if m and not _MEASURE_RE.match((m.group("rest") or "").strip()):
        clear = bool(m.group("cur") or m.group("unit") or "," in m.group(3))
        # Sem sinal de dinheiro, só vale quando o lugar é conhecido: "sala 8" e "capítulo 3" não são gastos.
        if clear or _category_for(m.group("pre")) != "Inbox":
            r = _money("expense", _to_float(m.group(3)), m.group("pre") + " " + (m.group("rest") or "").strip(), d or today, mentions)
            r["summary"] = r["summary"].rsplit(" · ", 1)[0] + f" · {_when(d or today, today)}"
            # Palavras depois do número deixam dúvida ("mercado 3 amigos"); reconhecer a conta depois tira essa dúvida.
            if m.group("rest") and not clear:
                r["confidence"], r["choices"] = "low", [_AS_EXPENSE, _AS_TASK]
            return r
    return None


def match_account(text: str, accounts: list[dict]) -> tuple[str, list[dict]]:
    """Achar na frase o nome de uma conta ou cartão ("almoço nubank" → Nubank).

    Args:
        text: Descrição do gasto, já sem valor e data.
        accounts: Contas e cartões `[{"id", "name", ...}]`.

    Returns:
        (descrição sem o nome da conta, contas que combinam). Mais de uma = quem chama precisa perguntar.

    Example:
        >>> match_account("Almoço Nubank", [{"id": "a", "name": "Nubank"}, {"id": "b", "name": "Inter"}])
        ('Almoço', [{'id': 'a', 'name': 'Nubank'}])
    """
    words = [(_norm(m.group()), m.span()) for m in re.finditer(r"[\wÀ-ÿ]+", text)]
    # 1º o nome inteiro ("Nubank PJ"), do maior para o menor; 2º a primeira palavra do nome ("nubank" de "Nubank PJ").
    for whole in (True, False):
        sizes: dict[tuple[int, int], list[dict]] = {}
        for acc in accounts:
            parts = re.findall(r"\w+", _norm(acc["name"]))
            parts = parts if whole else parts[:1]
            # Nome curto demais ("CC") casaria com qualquer coisa.
            if not parts or len("".join(parts)) < 4:
                continue
            for i in range(len(words) - len(parts) + 1):
                if [w for w, _ in words[i:i + len(parts)]] == parts:
                    sizes.setdefault((words[i][1][0], words[i + len(parts) - 1][1][1]), []).append(acc)
                    break
        if sizes:
            start, end = max(sizes, key=lambda s: s[1] - s[0])
            left = re.sub(r"\s+(?:no|na|do|da|com|pelo|pela)\s*$", " ", text[:start], flags=re.I)
            return _clean_title(left + " " + text[end:]), sizes[(start, end)]
    return text, []


# ── comandos e ações diretas (spec 093, história 8) ──────────────────────────

_COMMAND_RE = re.compile(r"^/(?P<name>[\wÀ-ÿ]+)(?:\s+(?P<rest>.*))?$", re.S)
_COMMANDS = {
    "gasto": "expense", "receita": "income", "task": "task", "tarefa": "task", "nota": "note",
    "diario": "diary", "foco": "focus", "buscar": "search", "abrir": "goto",
}
_PAGE_RE = re.compile(
    r"^(?:eu\s+)?li\s+(?:o\s+|a\s+)?(?:(?P<before>.+?)\s+)?at[ée]\s+(?:a\s+|o\s+)?(?:p[áa]g(?:ina)?|p|cap[íi]tulo|cap|volume|vol)\.?\s*(?P<page>\d{1,5})"
    r"(?:\s+(?:de|do|da)\s+(?P<after>.+))?$", re.I)
_NUMBER_WORDS = {"uma": 1, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}
_PLAY_RE = re.compile(r"^(?:eu\s+)?joguei\s+(?P<time>.+?)\s+(?:de|do|da|no|na|em)\s+(?P<game>.+)$", re.I)
_WATCHLIST_RE = re.compile(r"^(?:eu\s+)?(?:quero|queria|preciso)\s+(?:assistir|ver)\s+(?:o\s+filme\s+)?(?P<title>\S.*)$", re.I)
_TODAY_RE = re.compile(r"^(?:o\s+)?que\s+(?:eu\s+)?(?:tenho|tem|temos)\s+(?:pra\s+|para\s+)?hoje$")
# "Ligar para minha mãe": quem é a pessoa. O vínculo só acontece se quem usa tocar no nome.
_CONTACT_RE = re.compile(
    r"^(?:ligar|falar|encontrar|visitar|escrever|responder|mandar\s+(?:mensagem|e-?mail)|avisar)\s+(?:para|pra|pro|com|ao|à|a|o)?\s*"
    r"(?:a\s+|o\s+)?(?:minha\s+|meu\s+)?(?P<who>[^\d,.;]{2,40})$", re.I)


def _minutes(text: str) -> int | None:
    """Ler uma duração: "2h", "1h30", "duas horas e meia", "meia hora", "45 minutos"

    Example:
        >>> [_minutes(t) for t in ("1h30", "duas horas e meia", "meia hora", "45 min", "ontem")]
        [90, 150, 30, 45, None]
    """
    t = _norm(text).strip()
    if t == "meia hora":
        return 30
    if m := re.fullmatch(r"(\d{1,3})\s*(?:min|mins|minutos?|m)", t):
        return int(m.group(1))
    m = re.fullmatch(r"(\d{1,2}|uma|duas|tres|quatro|cinco|seis)\s*(?:h|hs|horas?)\s*(?:e\s+)?(meia|\d{1,2})?\s*(?:min|minutos?|m)?", t)
    if not m:
        return None
    hours = _NUMBER_WORDS.get(m.group(1)) or int(m.group(1) if m.group(1).isdigit() else 0)
    return hours * 60 + (30 if m.group(2) == "meia" else int(m.group(2) or 0))


def _action(do: str, agent: str | None, **fields) -> dict:
    """Montar uma ação direta. Quem chama completa com as opções (livros, jogos) que só o banco conhece"""
    return _result("action", agent, "", "", {"do": do, **fields}, [])


def _parse_command(raw: str, today: date) -> dict | None:
    """Ler um comando com barra; `None` quando não é um dos conhecidos"""
    m = _COMMAND_RE.match(raw)
    kind = _COMMANDS.get(_norm(m.group("name"))) if m else None
    if not kind:
        return None
    rest = (m.group("rest") or "").strip()
    if kind == "note":
        return _note(rest, [], missing=[] if rest else ["body"])
    if kind == "diary":
        return _action("diary", "violet", content=rest)
    if kind == "focus":
        minutes = _minutes(rest) or (int(rest) if rest.isdigit() else 25)
        return _action("focus", "kaguya", focus_min=min(max(minutes, 1), 240))
    if kind == "search":
        return _action("search", None, q=rest)
    if kind == "goto":
        return _action("goto", None, q=rest)
    mentions = [x.group(1) for x in _MENTION_RE.finditer(rest)]
    clean = _MENTION_RE.sub("", rest).strip()
    if kind == "task":
        return _task(clean, today, mentions, sure=True)
    # O comando já disse que é dinheiro: a pergunta "gasto ou tarefa?" não faz sentido.
    verb = "recebi" if kind == "income" else "gastei"
    r = _parse_money(f"{verb} {clean}", today, mentions) or _money(kind, None, clean, today, mentions)
    return {**r, "confidence": "high", "choices": []}


def _parse_action(clean: str, norm: str) -> dict | None:
    """Reconhecer as frases que viram ação direta em outro agente"""
    if _TODAY_RE.match(norm.rstrip("?!. ")):
        return _action("today", "makima")
    if m := _PAGE_RE.match(clean.rstrip(". ")):
        return _action("reading", "frieren", current_page=int(m.group("page")), title=(m.group("before") or m.group("after") or "").strip())
    m = _PLAY_RE.match(clean.rstrip(". "))
    if m and (minutes := _minutes(m.group("time"))):
        return _action("play", "futaba", duration_minutes=minutes, title=m.group("game").strip())
    if m := _WATCHLIST_RE.match(clean.rstrip(". ")):
        return _action("watch", "akane", title=m.group("title").strip())
    return None


def _split_first(text: str, today: date) -> tuple[str, str]:
    """Separar o primeiro pedido do resto, quando a linha tem mais de um.

    Ponto e vírgula sempre separa. "e" só separa dinheiro de tarefa: "comprar pão e ligar pro João" pode ser uma tarefa só.

    Example:
        >>> _split_first("gastei 32 no almoço e comprar café amanhã", date(2026, 11, 15))
        ('gastei 32 no almoço', 'comprar café amanhã')
    """
    def is_money(part: str) -> bool:
        if _EXPENSE_RE.match(part) or _INCOME_RE.match(part) or _MONEY_VERB_RE.match(part):
            return True
        # "32 almoço" não tem verbo, mas é gasto com certeza; "3 maçãs" é dúvida e não separa.
        money = _parse_money(part, today, [])
        return bool(money) and money["confidence"] == "high"

    for m in re.finditer(r"\s*;\s*|\s+e\s+", text):
        first, rest = text[: m.start()].strip(), text[m.end():].strip()
        if not first or not rest:
            continue
        a, b = is_money(first), is_money(rest)
        if ";" in m.group():
            if a or _TASK_VERB_RE.match(first):
                return first, rest
        elif (a and _TASK_VERB_RE.match(rest)) or (b and _TASK_VERB_RE.match(first)):
            return first, rest
    return text, ""


MAX_ITEMS = 5
# Onde uma fala pode mudar de assunto. Só vira corte se os DOIS lados forem pedidos claros.
_BREAK_RE = re.compile(r"\s*[;,.\n]\s+(?:e\s+)?(?:tamb[ée]m\s+|depois\s+)?|\s+(?:e\s+(?:tamb[ée]m|depois)|e|tamb[ée]m|depois)\s+", re.I)
_LEAD_WORDS_RE = re.compile(r"^(?:(?:eu\s+)?(?:preciso|tenho\s+que|quero|lembrar\s+de|lembra\s+de|me\s+lembra\s+de)\s+)(?=(?:comprar|ligar|pagar|marcar|enviar|mandar|levar|buscar|pegar|falar|agendar|fazer|limpar|responder)\b)", re.I)


def _opens_request(part: str, today: date) -> str:
    """Dizer que tipo de pedido começa aqui: "money", "task", "other" ou "" (nenhum pedido claro)"""
    clean = _LEAD_WORDS_RE.sub("", part.strip())
    if _NOTE_RE.match(clean):
        return "other"
    if _parse_action(clean, _norm(clean)) or _MEDIA_RE.match(_norm(clean)):
        return "other"
    if _EXPENSE_RE.match(clean) or _INCOME_RE.match(clean) or _MONEY_VERB_RE.match(clean):
        return "money"
    if _TASK_VERB_RE.match(clean):
        return "task"
    # Saúde só abre um pedido pelo verbo ("tomei", "almocei"): "dor" no meio da frase é continuação.
    if re.match(r"(?:almocei|jantei|lanchei|comi|bebi)\b", _norm(clean)):
        return "other"
    money = _parse_money(clean, today, [])
    return "money" if money and money["confidence"] == "high" else ""


def split_requests(text: str, today: date) -> list[str]:
    """Separar uma fala em até cinco pedidos. Na dúvida não separa: a frase inteira volta sozinha (spec 099, FR-020).

    "comprar pão e ligar pro João" continua um pedido só, porque o "e" entre duas tarefas pode ser uma tarefa com dois
    passos; com vírgula, ponto ou "e também", são duas.

    Args:
        text: O que a pessoa falou ou escreveu.
        today: Hoje, no fuso de São Paulo.

    Returns:
        Os pedidos, na ordem. Mais de cinco: o quinto leva o resto junto, para nada se perder.

    Example:
        >>> split_requests("gastei 32 no almoço, ligar pro João amanhã e li até a página 50", date(2026, 11, 15))
        ['gastei 32 no almoço', 'ligar pro João amanhã', 'li até a página 50']
    """
    raw = text.strip()
    if not raw or raw.startswith("/") or _NOTE_RE.match(raw) or _IDEA_RE.match(raw) or _FEELING_RE.search(_norm(raw)):
        return [raw] if raw else []
    parts: list[str] = []
    start, kind = 0, _opens_request(raw, today)
    if not kind:
        return [raw]
    for m in _BREAK_RE.finditer(raw):
        if len(parts) == MAX_ITEMS - 1:
            break
        before, after = raw[start:m.start()].strip(), raw[m.end():].strip()
        following = _opens_request(after, today) if before and after else ""
        plain_and = m.group().strip().lower() == "e"
        # O pedido de antes precisa se sustentar sozinho: "paguei" sem mais nada não é um gasto.
        if not following or len(before.split()) < 2 or (plain_and and kind == following == "task"):
            continue
        parts.append(before)
        start, kind = m.end(), following
    return [*parts, raw[start:].strip(" .;,")] if parts else [raw]


def parse_line(text: str, today: date) -> dict:
    """Classifica a linha e extrai os campos. Nunca grava nada.

    Args:
        text: Linha digitada (ou falada) pelo usuário.
        today: Data local de hoje (America/Sao_Paulo), passada pelo chamador para o motor ficar puro.

    Returns:
        ``{"kind", "agent", "confidence": "high"|"low", "title", "summary", "fields", "mentions", "choices", "missing"}``.
        ``kind``: ``expense``, ``income``, ``task``, ``note``, ``open`` (outro agente), ``action`` (ação direta, com o nome
        em ``fields["do"]``), ``chat`` ou ``empty``. ``rest`` é o pedido seguinte da mesma linha, e ``contact``, o nome de
        quem a tarefa cita sem ``@``.
        ``choices`` traz até 3 opções quando há dúvida; ``missing``, os campos obrigatórios que faltam.

    Example:
        >>> parse_line("ligar pro contador amanhã", date(2026, 11, 15))["fields"]["due_date"]
        '2026-11-16'
        >>> parse_line("32 almoço", date(2026, 11, 15))["fields"]["categoria"]
        'Comer Fora'
    """
    raw = (text or "").strip()
    if not raw:
        return _result("empty", None, "", "", {}, [], confidence="low")

    if command := _parse_command(raw, today):
        return command
    # Nota e texto de várias linhas são um pedido só, com qualquer pontuação dentro.
    if "\n" not in raw and not _NOTE_RE.match(raw) and not _IDEA_RE.match(raw):
        first, rest = _split_first(raw, today)
        if rest:
            return {**parse_line(first, today), "rest": rest}

    # Guarda as menções e as tira do texto, para o @Nome não virar parte do título nem do estabelecimento.
    mentions = [m.group(1) for m in _MENTION_RE.finditer(raw)]
    clean = _MENTION_RE.sub("", raw).strip()
    norm = _norm(clean)

    # Nota pedida com todas as letras vence qualquer outra leitura.
    if m := _NOTE_RE.match(raw):
        body = raw[m.end():].strip()
        return _note(body, mentions, missing=[] if body else ["body"])
    if _IDEA_RE.match(raw):
        return _note(raw, mentions)

    if money := _parse_money(clean, today, mentions):
        return money

    task_verb = bool(_TASK_VERB_RE.match(clean))
    # Saúde e sentimento vêm ANTES do Chat: esse texto não pode ser oferecido para um serviço de fora.
    # Pedido claro de tarefa ("comprar remédio amanhã") continua tarefa.
    if not task_verb and _HEALTH_RE.search(norm):
        return _result("open", "maomao", "", "", {}, mentions, choices=[_OPEN["maomao"], _AS_TASK])
    if not task_verb and _FEELING_RE.search(norm):
        return _result("open", "violet", "", "", {}, mentions, choices=[_OPEN["violet"], _AS_TASK])

    if not task_verb and (action := _parse_action(clean, norm)):
        return action

    if m := _MEDIA_RE.match(norm):
        if m.group("read"):
            who = ["frieren"]
        elif m.group("play"):
            who = ["futaba"]
        else:
            said = [a for a, word in (("akane", "filme"), ("mai", "serie"), ("marin", "anime")) if re.search(rf"\b{word}\b", norm)]
            who = said or (["mai", "marin"] if "episodio" in norm else ["akane", "mai", "marin"])
        return _result("open", who[0] if len(who) == 1 else None, "", "", {}, mentions, choices=[_OPEN[a] for a in who])

    if not task_verb and (clean.endswith("?") or _CHAT_RE.match(norm)):
        return _result("chat", "makima", clean, "", {"text": raw}, mentions,
                       choices=[{"kind": "chat", "label": "Perguntar no Chat"}, _AS_TASK, _AS_NOTE])

    if not task_verb and (len(clean) > _LONG_TEXT or "\n" in clean):
        return _note(raw, mentions)

    return _task(clean, today, mentions, sure=task_verb)


def _task(clean: str, today: date, mentions: list[str], sure: bool) -> dict:
    """Montar a prévia de tarefa. `sure` = a frase já deixou claro que é tarefa"""
    rest, d = _extract_date(clean, today)
    title = _clean_title(_TASK_PREFIX_RE.sub("", rest))
    fields: dict = {"title": title}
    if d:
        fields["due_date"] = d.isoformat()
    when = f" · {_when(d, today)}" if d else ""
    # Verbo de tarefa ou uma data bastam para ter certeza; sem os dois, pergunta se é tarefa ou nota.
    sure = sure or d is not None
    contact = _CONTACT_RE.match(title) if not mentions else None
    r = _result("task", "kaguya", title, f"Tarefa · {title}{when}" if title else "", fields, mentions,
                confidence="high" if sure else "low", choices=[] if sure else [_AS_TASK, _AS_NOTE],
                missing=[] if title else ["title"])
    r["contact"] = contact.group("who").strip() if contact else ""
    return r


def _note(body: str, mentions: list[str], missing: list[str] | None = None) -> dict:
    """Montar a prévia de nota: a primeira linha (até 80 letras) vira o título"""
    title = _clean_title(body.split("\n", 1)[0])[:80].strip()
    return _result("note", "kurisu", title, f"Nota · {title}" if title else "", {"title": title, "body": body}, mentions, missing=missing)
