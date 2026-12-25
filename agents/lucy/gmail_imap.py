"""Camada IMAP pura da Lucy — conectar, buscar, parsear, etiquetar e arquivar.

Portada do script base (`n8n-python-scripts/lucy_email_agent/main.py`), sem
dependências novas (imaplib/email são stdlib). Reusada pelas tools read-only do
`lucy_agent` (fetch/search/get) e pelo script agendado `scripts/send_lucy_digest.py`
(fetch + label/archive).

As operações de escrita (`apply_label`, `archive`) existem aqui mas **não** são
expostas como tools do agente — a garantia de somente-leitura do `lucy_agent` é
estrutural (R7 do research.md).
"""

from __future__ import annotations

import email
import html
import imaplib
import os
import re
import time
from datetime import datetime, timedelta
from email.header import decode_header
from typing import Optional
from zoneinfo import ZoneInfo

# Fuso do usuário: "ontem" do digest é o dia local (SP), não o dia UTC do servidor.
_TZ = ZoneInfo("America/Sao_Paulo")

# Tamanho máximo do resumo do corpo guardado/enviado à IA (poupa tokens e armazenamento).
_SNIPPET_MAX_CHARS = 500


def _connect() -> imaplib.IMAP4_SSL:
    """Conectar e autenticar no Gmail via IMAP4_SSL, selecionando a inbox.

    Raises:
        RuntimeError: se GMAIL_USERNAME/GMAIL_APP_PASSWORD não estiverem configuradas.
        imaplib.IMAP4.error: falha de login/conexão.
    """
    # Credenciais vêm do ambiente (nunca do código): é uma "senha de app" do Google, não a senha da conta.
    username = os.environ.get("GMAIL_USERNAME")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not username or not password:
        raise RuntimeError("GMAIL_USERNAME/GMAIL_APP_PASSWORD não configuradas")

    # IMAP4_SSL = conexão criptografada; timeout de 30 s evita travar para sempre se o Gmail não responder.
    mail = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
    mail.login(username, password)
    # Seleciona a caixa de entrada: é nela que as buscas e os arquivamentos acontecem.
    mail.select("inbox")
    return mail


def _decode(header_value: str) -> str:
    """Decodificar um header de email (RFC2047), lidando com partes mistas.

    Args:
        header_value: valor bruto do header (ex.: `msg.get("Subject", "")`).

    Returns:
        String decodificada em utf-8 (fallback ignorando bytes inválidos).
    """
    if not header_value:
        return ""
    # Um header pode misturar pedaços em encodings diferentes; decodifica um a um e junta.
    parts = []
    for part, encoding in decode_header(header_value):
        if isinstance(part, bytes):
            enc = encoding or "utf-8"
            try:
                parts.append(part.decode(enc, errors="ignore"))
            # LookupError = encoding desconhecido: cai para utf-8 em vez de perder o assunto.
            except LookupError:
                parts.append(part.decode("utf-8", errors="ignore"))
        else:
            parts.append(str(part))
    return "".join(parts)


def _extract_body(msg: email.message.Message) -> str:
    """Extrair o corpo em texto puro de um email (multipart ou não).

    Prioriza `text/plain`; cai para `text/html` com tags removidas se não houver
    parte texto puro. Ignora anexos.
    """
    body = ""
    # Email com várias partes (texto, HTML, anexos): percorre todas procurando o texto.
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))
            # Anexos nunca viram "corpo".
            if "attachment" in content_disposition:
                continue
            # Texto puro vence: para assim que achar.
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    body = payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
                break
            if content_type == "text/html" and not body:
                payload = part.get_payload(decode=True)
                if payload:
                    html_content = payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
                    # Sem texto puro, usa o HTML tirando as tags (aproximação simples, suficiente para resumo).
                    body = re.sub(r"<[^>]+>", " ", html_content)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            body = payload.decode(msg.get_content_charset() or "utf-8", errors="ignore")
            if msg.get_content_type() == "text/html":
                body = re.sub(r"<[^>]+>", " ", body)
    return body


def _extract_html(msg: email.message.Message) -> str:
    """Extrair o corpo HTML cru (para ler a newsletter na íntegra na Central de Avisos).

    Prefere `text/html`; sem ele, converte o `text/plain` em parágrafos simples. Ignora anexos.
    O HTML sai **sem sanitizar** — quem grava (`notifications.sanitize`) é que limpa.
    """
    html_body = ""
    plain_body = ""
    # Email simples (sem partes) é tratado como uma lista de uma parte só.
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if "attachment" in str(part.get("Content-Disposition")):
            continue
        content_type = part.get_content_type()
        if content_type not in ("text/html", "text/plain"):
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
        if content_type == "text/html" and not html_body:
            html_body = text
        elif content_type == "text/plain" and not plain_body:
            plain_body = text
    if html_body:
        return html_body
    if plain_body:
        # Só há texto puro: escapa os caracteres especiais e vira parágrafos HTML (evita HTML injetado).
        paragrafos = [p.strip() for p in re.split(r"\n\s*\n", plain_body) if p.strip()]
        escapados = [
            "<p>" + p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>") + "</p>"
            for p in paragrafos
        ]
        return "".join(escapados)
    return ""


def _extract_snippet(msg: email.message.Message) -> str:
    """Extrair um snippet de texto puro do corpo do email (~500 chars)."""
    # split()+join colapsa quebras de linha e espaços repetidos num texto contínuo.
    full_text = " ".join(_extract_body(msg).split())
    return full_text[:_SNIPPET_MAX_CHARS]


# Anexos: só PDF, poucos e pequenos. Um e-mail estranho não pode encher a memória do digest.
MAX_PDFS = 3
MAX_PDF_BYTES = 5 * 1024 * 1024
_TEXTO_MAX_CHARS = 6000


def _extract_text(msg: email.message.Message) -> str:
    """Extrair o corpo em texto, com as quebras de linha e sem o CSS/JS do HTML (para achar valores e rótulos).

    Fica só dentro da Makima: a classificação por IA continua recebendo apenas o `snippet`.
    """
    corpo = _extract_body(msg)
    if "<" in corpo or "{" in corpo:
        bruto = _extract_html(msg)
        bruto = re.sub(r"(?is)<(style|script|head)\b.*?</\1\s*>", " ", bruto)
        bruto = re.sub(r"(?i)<(?:br|/p|/div|/tr|/li|/h\d)[^>]*>", "\n", bruto)
        corpo = re.sub(r"<[^>]+>", " ", bruto)
    corpo = html.unescape(corpo).replace("\u00a0", " ")
    # Junta espaços, mas mantém uma linha por informação.
    return "\n".join(linha for linha in (" ".join(p.split()) for p in corpo.splitlines()) if linha)[:_TEXTO_MAX_CHARS]


def _extract_pdfs(msg: email.message.Message) -> list[dict]:
    """Extrair os anexos em PDF, sem gravar nem marcar nada na caixa (a leitura já é feita pelo FETCH).

    Returns:
        ``[{"nome", "conteudo"}]``, no máximo `MAX_PDFS`, cada um até `MAX_PDF_BYTES`. `conteudo` é None quando o anexo é
        grande demais ou não é um PDF de verdade: a extensão e o tipo declarados pelo e-mail podem mentir.
    """
    achados: list[dict] = []
    for parte in msg.walk():
        if len(achados) >= MAX_PDFS:
            break
        nome = _decode(parte.get_filename() or "")
        if parte.is_multipart() or not (parte.get_content_type() == "application/pdf" or nome.lower().endswith(".pdf")):
            continue
        bruto = parte.get_payload()
        # Em base64 o texto é 1/3 maior: descarta o gigante antes de decodificar.
        cabe = isinstance(bruto, str) and len(bruto) <= MAX_PDF_BYTES * 1.5
        conteudo = (parte.get_payload(decode=True) or b"") if cabe else b""
        serve = 0 < len(conteudo) <= MAX_PDF_BYTES and b"%PDF-" in conteudo[:1024]
        # O que não serve entra sem conteúdo: a Nami precisa saber que havia um PDF, para não mandar o e-mail à IA.
        achados.append({"nome": nome or "boleto.pdf", "conteudo": conteudo if serve else None})
    return achados


def _extract_gmail_msgid(fetch_data) -> str:
    """Extrair o X-GM-MSGID (id permanente do Gmail) da resposta de FETCH.

    Args:
        fetch_data: resposta bruta de `mail.uid('FETCH', uid, '(X-GM-MSGID RFC822)')`.

    Returns:
        O valor do X-GM-MSGID como string, ou "" se não encontrado.
    """
    # A resposta do FETCH mistura tuplas (cabeçalho, corpo) e bytes soltos; procura o id nos dois.
    for item in fetch_data:
        if isinstance(item, tuple):
            header_bytes = item[0]
        else:
            header_bytes = item
        if not isinstance(header_bytes, (bytes, bytearray)):
            continue
        # X-GM-MSGID é o id permanente do Gmail (o UID do IMAP pode mudar de pasta).
        match = re.search(rb"X-GM-MSGID (\d+)", header_bytes)
        if match:
            return match.group(1).decode("ascii")
    return ""


def _parse_message(uid: bytes, fetch_data) -> Optional[dict]:
    """Montar o dict padrão de email a partir da resposta de FETCH.

    Returns:
        `{imap_uid, gmail_msgid, from_name, from_addr, subject, date, snippet}`
        ou None se o RFC822 não puder ser extraído.
    """
    raw_email = None
    # O email bruto vem no 2º item da tupla (o 1º é o envelope do FETCH).
    for item in fetch_data:
        if isinstance(item, tuple) and len(item) == 2:
            raw_email = item[1]
            break
    if raw_email is None:
        return None

    msg = email.message_from_bytes(raw_email)

    subject = _decode(msg.get("Subject", ""))
    from_header = _decode(msg.get("From", ""))
    from_name, from_addr = _split_from(from_header)
    date_header = msg.get("Date", "")

    # Cabeçalhos de lista (List-Id/List-Unsubscribe) indicam newsletter e permitem descadastrar.
    list_unsubscribe = _decode(msg.get("List-Unsubscribe", "")).strip()
    list_id = _decode(msg.get("List-Id", "")).strip()
    list_unsubscribe_post = _decode(msg.get("List-Unsubscribe-Post", "")).strip()

    return {
        "imap_uid": uid.decode("utf-8"),
        "gmail_msgid": _extract_gmail_msgid(fetch_data),
        "from_name": from_name,
        "from_addr": from_addr,
        "subject": subject,
        "date": date_header,
        "snippet": _extract_snippet(msg),
        "html": _extract_html(msg),
        # Só para a Nami, dentro da Makima: corpo mais longo e PDFs anexados (boletos).
        "texto": _extract_text(msg),
        "pdfs": _extract_pdfs(msg),
        # Cabeçalhos de lista — sinal forte de newsletter e base do "descadastrar".
        "list_id": list_id,
        "list_unsubscribe": list_unsubscribe,
        "list_unsubscribe_post": list_unsubscribe_post,
        "has_list_headers": bool(list_id or list_unsubscribe),
    }


def _split_from(from_header: str) -> tuple[str, str]:
    """Separar 'Nome <endereco@ex.com>' em (nome, endereço).

    Se não houver `<...>`, trata o header inteiro como endereço (nome vazio).
    """
    # Padrão "Nome <endereço>": captura o que vem antes e dentro dos sinais < >.
    match = re.match(r"^\s*(.*?)\s*<(.+?)>\s*$", from_header)
    if match:
        return match.group(1).strip().strip('"'), match.group(2).strip()
    return "", from_header.strip()


# Erros de REDE/conexão que valem uma nova tentativa (ex.: "The read operation timed out").
# OSError cobre timeout, conexão resetada e erros de SSL; imaplib.IMAP4.error cobre
# o servidor derrubando a sessão no meio.
_RETRYABLE_ERRORS = (OSError, imaplib.IMAP4.error)
# Esperas (em segundos) entre as tentativas: 5s e depois 15s => no máximo 3 tentativas.
_RETRY_DELAYS = (5, 15)


def _with_retry(func, *args, **kwargs):
    """Executar `func` repetindo em caso de falha de rede, com espera crescente (backoff).

    Por que: o Gmail às vezes demora a responder e a leitura estoura o tempo limite. Uma única
    falha dessas derrubava o digest inteiro da manhã (visto em 29/nov/2026). Tentar de novo
    após alguns segundos resolve quase sempre.

    Args:
        func: função a executar (cada tentativa abre sua própria conexão).
        *args: argumentos posicionais repassados a `func`.
        **kwargs: argumentos nomeados repassados a `func`.

    Returns:
        O que `func` retornar na primeira tentativa que funcionar.

    Raises:
        OSError | imaplib.IMAP4.error: o último erro, se todas as tentativas falharem.
    """
    # O `None` no fim marca a última tentativa (sem espera depois): 3 tentativas no total.
    for attempt, delay in enumerate((*_RETRY_DELAYS, None), start=1):
        try:
            return func(*args, **kwargs)
        except _RETRYABLE_ERRORS:
            # Última tentativa falhou: deixa o erro subir para o runner alertar.
            if delay is None:
                raise
            time.sleep(delay)


def fetch_emails(criteria: str, limit: int = 50) -> list[dict]:
    """Buscar emails por critério IMAP, repetindo se a conexão falhar (ver `_with_retry`).

    Args:
        criteria: critério de busca IMAP.
        limit: cap de resultados — se houver mais, mantém os `limit` mais recentes.

    Returns:
        Lista de dicts `{imap_uid, gmail_msgid, from_name, from_addr, subject, date, snippet}`.
    """
    return _with_retry(_fetch_emails_once, criteria, limit)


def _fetch_emails_once(criteria: str, limit: int = 50) -> list[dict]:
    """Buscar emails por critério IMAP (ex.: `(SINCE "..." BEFORE "...")`).

    Usa `mail.uid('SEARCH', ...)` para localizar UIDs e `mail.uid('FETCH', ...,
    '(X-GM-MSGID RFC822)')` para trazer o conteúdo + o id permanente do Gmail em
    uma única viagem por email.

    Args:
        criteria: critério de busca IMAP (ex.: `'(SINCE "05-Jul-2026" BEFORE "06-Jul-2026")'`).
        limit: cap de resultados — se houver mais, mantém os `limit` mais recentes.

    Returns:
        Lista de dicts `{imap_uid, gmail_msgid, from_name, from_addr, subject, date, snippet}`.
    """
    mail = _connect()
    # try/finally: sempre faz logout, senão conexões IMAP ficariam abertas e o Gmail passa a recusar.
    try:
        status, messages = mail.uid("SEARCH", None, criteria)
        if status != "OK" or not messages[0]:
            return []

        uids = messages[0].split()
        # Mais resultados que o limite: fica com os últimos (UIDs maiores = mais recentes).
        if len(uids) > limit:
            uids = uids[-limit:]

        emails = []
        for uid in uids:
            # Um email por vez; falha em um não derruba o lote inteiro.
            status, data = mail.uid("FETCH", uid, "(X-GM-MSGID RFC822)")
            if status != "OK":
                continue
            parsed = _parse_message(uid, data)
            if parsed:
                emails.append(parsed)
        return emails
    finally:
        mail.logout()


def get_email_full(uid: str) -> Optional[dict]:
    """Buscar o conteúdo completo de um email por UID (para exibição na íntegra).

    Args:
        uid: IMAP UID como string.

    Returns:
        `{"from_name", "from_addr", "subject", "date", "body"}` ou None se o UID não existir.
    """
    mail = _connect()
    try:
        # Aqui traz o email COMPLETO (RFC822), diferente do digest que só usa um resumo.
        status, data = mail.uid("FETCH", uid.encode("utf-8"), "(RFC822)")
        if status != "OK" or not data or not data[0]:
            return None

        raw_email = None
        for item in data:
            if isinstance(item, tuple) and len(item) == 2:
                raw_email = item[1]
                break
        if raw_email is None:
            return None

        msg = email.message_from_bytes(raw_email)
        subject = _decode(msg.get("Subject", ""))
        from_name, from_addr = _split_from(_decode(msg.get("From", "")))
        body = _extract_body(msg)

        return {
            "from_name": from_name,
            "from_addr": from_addr,
            "subject": subject,
            "date": msg.get("Date", ""),
            "body": body.strip(),
            # Só para conferir se é de saúde, aqui dentro; a tool tira antes de responder.
            "_conferir": {"pdfs": _extract_pdfs(msg), "has_list_headers": bool(msg.get("List-Id") or msg.get("List-Unsubscribe"))},
        }
    finally:
        mail.logout()


# ── Operações de escrita (usadas só pelo digest — NÃO expostas como tool) ──────

# Categorias fixas → nome da label no Gmail (entre aspas por causa de espaços e "/"). Só nomes listados aqui são aplicados.
_LABEL_MAP = {
    "Art / Hobbies": '"Art / Hobbies"',
    "Finance": '"Finance"',
    "Knowledge": '"Knowledge"',
    "Shopping": '"Shopping"',
    "Personal": '"Personal"',
    "Health": '"Health"',
    "Security": '"Security"',
    "Work": '"Work"',
    "Junk": '"Junk"',
    "Other": '"Other"',
    # Sub-tag: newsletter é Knowledge + a label aninhada Knowledge/Newsletter.
    "Knowledge/Newsletter": '"Knowledge/Newsletter"',
}


def ensure_label(mail: imaplib.IMAP4_SSL, label: str) -> None:
    """Garantir que a label exista no Gmail (CREATE é idempotente — erro "já existe" é ignorado).

    Para labels aninhadas (`Knowledge/Newsletter`) o Gmail cria o pai se faltar.
    """
    imap_label = _LABEL_MAP.get(label)
    # Categoria desconhecida: ignora (proteção contra criar labels com nomes inventados pela IA).
    if not imap_label:
        return
    try:
        mail.create(imap_label)
    # "Já existe" volta como erro do IMAP; é o caso normal, então é ignorado.
    except imaplib.IMAP4.error:
        pass


def apply_label(mail: imaplib.IMAP4_SSL, uid: str, label: str) -> None:
    """Aplicar uma label do Gmail a um email via STORE +X-GM-LABELS.

    Args:
        mail: conexão IMAP já autenticada (reusada entre chamadas no mesmo lote).
        uid: IMAP UID do email.
        label: nome da categoria (uma das 10 fixas) — mapeada para o rótulo IMAP.
    """
    imap_label = _LABEL_MAP.get(label)
    if not imap_label:
        return
    # "+X-GM-LABELS" é extensão do Gmail: ADICIONA a label sem tirar as que já existem.
    mail.uid("STORE", uid.encode("utf-8"), "+X-GM-LABELS", imap_label)


def archive(mail: imaplib.IMAP4_SSL, uid: str) -> None:
    """Arquivar um email (remover da inbox) via +FLAGS \\Deleted + EXPUNGE.

    No Gmail, EXPUNGE fora da pasta Lixeira não apaga a mensagem — apenas
    remove o label \\Inbox (comportamento documentado do Gmail); a mensagem
    continua acessível em "Todos os e-mails" e por qualquer label aplicada.
    A abordagem `STORE -X-GM-LABELS \\Inbox` (sugerida por vários tutoriais)
    é um no-op silencioso nesta conta — \\Inbox nunca aparece no FETCH
    X-GM-LABELS, então removê-lo não tem efeito algum (confirmado em
    produção 2026-08-15: STORE retornava OK mas a contagem da inbox não
    mudava).

    Args:
        mail: conexão IMAP já autenticada.
        uid: IMAP UID do email.
    """
    # Marca como "deletado" e dá EXPUNGE: no Gmail isso só tira da inbox, não apaga (ver docstring).
    mail.uid("STORE", uid.encode("utf-8"), "+FLAGS", r"(\Deleted)")
    mail.expunge()


def open_connection() -> imaplib.IMAP4_SSL:
    """Abrir uma conexão IMAP autenticada para uso externo (ex.: label/archive em lote).

    O chamador é responsável por `mail.logout()` ao final.
    """
    return _connect()


def knowledge_last_days_criteria(days: int = 7) -> str:
    """Critério IMAP (extensão Gmail X-GM-RAW) p/ os e-mails com a label Knowledge dos últimos N dias.

    Passado inteiro como um único argumento de SEARCH — `fetch_emails(criteria)` o repassa como está.
    """
    # Piso de 1 dia: evita critério inválido com 0 ou negativo.
    days = max(1, int(days))
    return f'X-GM-RAW "label:knowledge newer_than:{days}d"'


def yesterday_search_criteria(now: Optional[datetime] = None) -> str:
    """Montar o critério IMAP `(SINCE ... BEFORE ...)` para o dia anterior (UTC-3).

    Args:
        now: instante de referência (default: agora, em America/Sao_Paulo). Parametrizável
            para testes determinísticos.

    Returns:
        Critério IMAP no formato `(SINCE "DD-Mon-YYYY" BEFORE "DD-Mon-YYYY")`.
    """
    reference = now or datetime.now(_TZ)
    # Data sem fuso é assumida como horário de SP (ajuda testes que passam datas "ingênuas").
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=_TZ)
    today_local = reference.astimezone(_TZ).date()
    yesterday_local = today_local - timedelta(days=1)
    # Formato exigido pelo IMAP: dia-mês(abreviado em inglês)-ano; BEFORE é exclusivo, então cobre só "ontem".
    since_str = yesterday_local.strftime("%d-%b-%Y")
    before_str = today_local.strftime("%d-%b-%Y")
    return f'(SINCE "{since_str}" BEFORE "{before_str}")'
