"""
Tools do agente Frieren — rastreamento de leitura pessoal.
PostgreSQL para persistência + Google Books API para metadados.
"""

import os           # Para ler variáveis de ambiente (credenciais, chaves de API)
import uuid         # Para gerar IDs únicos universais (UUID v4) para cada livro
import unicodedata  # Para remover acentos na normalização de strings (busca fuzzy)
from datetime import datetime, date  # Tipos de data/hora usados no sistema
from zoneinfo import ZoneInfo                  # Para trabalhar com fuso horário (Brasil)

import re                           # Para remover pontuação na normalização de strings (busca fuzzy)
import requests                    # Cliente HTTP para chamar a Google Books API

# Importa os helpers PostgreSQL compartilhados — substituem o BigQuery _run_select/_run_dml
from agents.db import run_select, run_dml, get_conn

# Vocabulário de unidades (página/capítulo/volume) e formatos (físico/ebook/audiobook/mangá).
from agents.frieren.units import (
    VALID_FORMATS, VALID_UNITS, base_position, default_unit_for, normalize_unit, progress_fraction,
    stopped_label, unit_count_total, unit_label,
)
from agents.frieren.units import DEFAULT_UNIT


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTES GLOBAIS
# ─────────────────────────────────────────────────────────────────────────────

# Status válidos para um livro no sistema de rastreamento.
# Qualquer valor fora dessa lista deve ser rejeitado para manter consistência.
VALID_STATUSES = ["lendo", "lido", "quero_ler", "estante", "wishlist", "pausado", "abandonado"]

# Fuso horário do usuário (Brasil — UTC-3).
# Usado para garantir que todas as datas sejam registradas no horário brasileiro,
# e não no UTC do servidor (que roda no VPS em outro fuso).
_TZ = ZoneInfo("America/Sao_Paulo")

# Endpoint público da Google Books API.
# Não exige autenticação para buscas básicas — a chave de API aumenta o limite
# de requisições, mas é opcional para uso pessoal em baixo volume.
_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS PRIVADOS — infraestrutura (não chamados diretamente pelo agente)
# ─────────────────────────────────────────────────────────────────────────────

def _now() -> datetime:
    """Retorna o datetime atual no fuso horário de São Paulo.

    Usado para preencher campos de timestamp (created_at, updated_at)
    no horário local do usuário, não em UTC.
    """
    return datetime.now(_TZ)


def _today() -> date:
    """Retorna a data de hoje no fuso horário de São Paulo.

    Extraída de _now() para garantir consistência de fuso — usar
    date.today() retornaria a data do servidor (UTC), que pode diferir
    do dia correto no Brasil próximo à meia-noite.
    """
    return _now().date()


# Mensagem única de nota inválida. O router do webapp reconhece o trecho "a avaliação deve ser"
# (lista _FRIEREN_ERRORS em webapp/backend/routers/books.py) para devolver HTTP 400.
_RATING_ERROR = "A avaliação deve ser um valor entre <b>0.5</b> e <b>5.0</b>, em passos de 0.5."

# Campos opcionais que a edição pelo webapp pode apagar (gravar NULL) — ver
# `update_book_metadata_by_id(clear=...)`. Título e status ficam de fora: não podem ficar vazios.
_CLEARABLE_FIELDS = frozenset({
    "author", "cover_url", "total_pages", "genre", "published_year", "isbn", "language",
    "description", "notes", "store_url", "price", "rating", "date_started", "date_finished",
})


# Mensagem única quando se tenta trocar a unidade de um livro que já tem sessões registradas.
# O router do webapp reconhece o trecho "já tem sessões" (lista _FRIEREN_ERRORS) para devolver HTTP 400.
_UNIT_LOCKED_ERROR = (
    "Este livro já tem sessões de leitura registradas, então a unidade não pode mudar "
    "(os números antigos passariam a significar outra coisa). Confirme a troca para manter as sessões."
)


def _check_first_unit(first_unit: int | None) -> str | None:
    """Validar o número da primeira unidade do livro (capítulo/volume inicial).

    Args:
        first_unit: Valor informado; None significa "não informado" e é aceito.

    Returns:
        Mensagem de erro, ou None quando o valor é válido (inteiro maior ou igual a 1).

    Example:
        >>> _check_first_unit(24) is None
        True
        >>> "inicial inválido" in _check_first_unit(0)
        True
    """
    if first_unit is None:
        return None
    if isinstance(first_unit, bool) or not isinstance(first_unit, int) or first_unit < 1:
        return f"Capítulo inicial inválido: <b>{first_unit}</b>. Use um número inteiro a partir de 1."
    return None


def _resolve_format_unit(book_format: str | None, progress_unit: str | None) -> tuple[str, str, str | None]:
    """Validar formato e unidade e preencher a unidade sugerida quando ela não foi informada.

    Args:
        book_format: Formato informado (None = físico).
        progress_unit: Unidade informada (None = a sugerida pelo formato).

    Returns:
        Tupla ``(formato, unidade, erro)``; ``erro`` é None quando tudo é válido.

    Example:
        >>> _resolve_format_unit("audiobook", None)
        ('audiobook', 'chapters', None)
        >>> _resolve_format_unit("fisico", "capitulos")[2] is None
        False
    """
    fmt = (book_format or "fisico").strip().lower()
    if fmt not in VALID_FORMATS:
        return fmt, "pages", f"Formato inválido: <b>{book_format}</b>. Use: {', '.join(VALID_FORMATS)}."
    # Sem unidade informada, vale a sugerida pelo formato (audiobook → capítulos).
    if progress_unit is None or not str(progress_unit).strip():
        return fmt, default_unit_for(fmt), None
    unit = str(progress_unit).strip().lower()
    if unit not in VALID_UNITS:
        return fmt, "pages", f"Unidade inválida: <b>{progress_unit}</b>. Use: {', '.join(VALID_UNITS)}."
    return fmt, unit, None


def _book_has_logs(book_id: str) -> bool:
    """Dizer se o livro já tem alguma sessão de leitura (trava a troca de unidade).

    Args:
        book_id: ID do livro.

    Returns:
        True se existe ao menos uma linha em ``reading_logs`` para o livro.
    """
    rows = run_select("SELECT 1 AS x FROM reading_logs WHERE book_id = %(id)s LIMIT 1", {"id": book_id})
    return bool(rows)


def _push_note(book_id: str) -> None:
    """Refletir resenha, sessões e marcações do livro na nota do Caderno (spec 080, fatia 3). Best-effort."""
    try:
        from agents.frieren.notes_bridge import push_book
        push_book(book_id)
    except Exception:
        pass


def _after_local_change(book_id: str, undo: bool = False) -> None:
    """Registrar uma mudança LOCAL no livro e propagá-la ao MyAnimeList e à nota do Caderno (best-effort).

    Faz duas coisas, sempre DEPOIS de a mutação já estar gravada:
      1. carimba ``books.local_updated_at`` (é o que decide o vencedor quando status/nota mudam dos
         dois lados entre dois syncs — o pull do MAL nunca mexe nesta coluna);
      2. se o livro está vinculado a um mangá do MAL (``mal_manga_id``), envia status, nota e a posição
         atual (capítulos OU volumes, conforme a unidade — páginas nunca vão).

    Qualquer falha é engolida: o MAL fora do ar ou um token vencido jamais desfazem nem bloqueiam o
    que o usuário acabou de gravar.

    Args:
        book_id: ID do livro que acabou de mudar.
        undo: True quando a mudança foi um Desfazer. Aí a releitura e a nota vão ao MAL mesmo "zeradas": sem isso
            o MAL continuaria com a releitura desfeita e a próxima sincronização a traria de volta.
    """
    _push_note(book_id)
    try:
        run_dml("UPDATE books SET local_updated_at = %(now)s WHERE id = %(id)s", {"now": _now(), "id": book_id})
        rows = run_select(
            "SELECT mal_manga_id, status, rating, progress_unit, total_pages, is_rereading, reread_count, current_cycle FROM books WHERE id = %(id)s",
            {"id": book_id},
        )
        livro = rows[0] if rows else {}
        if not livro.get("mal_manga_id"):
            return  # sem vínculo com o MAL: nada a propagar (o caso da maioria dos livros)
        unidade = normalize_unit(livro.get("progress_unit"))
        is_rr = bool(livro.get("is_rereading") or False)
        cycle = int(livro.get("current_cycle") or 1)
        reread_count = int(livro.get("reread_count") or 0)
        if is_rr:
            pos_rows = run_select(
                "SELECT COALESCE(MAX(page_end), 0) AS pos FROM reading_logs WHERE book_id = %(id)s AND cycle = %(c)s",
                {"id": book_id, "c": cycle},
            )
            posicao = int(pos_rows[0]["pos"]) if pos_rows else 0
        elif livro.get("status") == "lido" and livro.get("total_pages"):
            posicao = int(livro["total_pages"])
        else:
            pos_rows = run_select(
                "SELECT COALESCE(MAX(page_end), 0) AS pos FROM reading_logs WHERE book_id = %(id)s AND cycle = %(c)s",
                {"id": book_id, "c": cycle},
            )
            posicao = int(pos_rows[0]["pos"]) if pos_rows else 0
        # Import lazy: o módulo do MAL só carrega quando existe mesmo um livro vinculado.
        from agents.frieren.mal_sync import push_manga_status
        extra: dict = {}
        if undo or is_rr or reread_count > 0 or cycle > 1:
            extra["is_rereading"] = is_rr
            extra["num_times_reread"] = reread_count
        if undo:
            extra["clear_rating"] = True  # sem nota aqui = sem nota lá
        push_manga_status(
            livro["mal_manga_id"],
            status=livro.get("status"),
            rating=float(livro["rating"]) if livro.get("rating") is not None else None,
            chapters_read=posicao if unidade == "chapters" else None,
            volumes_read=posicao if unidade == "volumes" else None,
            **extra,
        )
    except Exception:
        # Best-effort: nunca propaga (nem o carimbo é essencial para a operação local).
        pass


def _abbr(unit: str | None) -> str:
    """Prefixo curto de posição para listas: ``p.``, ``cap.`` ou ``vol.`` (com espaço final nos dois últimos).

    Args:
        unit: Unidade de progresso do livro.

    Returns:
        O prefixo, pronto para colar antes do número.

    Example:
        >>> _abbr("pages") + "10"
        'p.10'
        >>> _abbr("chapters") + "3"
        'cap. 3'
    """
    return {"pages": "p.", "chapters": "cap. ", "volumes": "vol. "}[normalize_unit(unit)]


def _rating_error(rating: float | None) -> str | None:
    """Validar uma nota no padrão do Design System: 0.5 a 5.0, de meio em meio ponto.

    Args:
        rating: Nota informada (None = nenhuma nota, sempre válido).

    Returns:
        A mensagem de erro, ou None se a nota for válida.

    Example:
        >>> _rating_error(4.5) is None
        True
        >>> _rating_error(4.3) is None
        False
    """
    if rating is None:
        return None
    # rating * 2 precisa ser um inteiro (4.5 → 9; 4.3 → 8.6 não serve).
    if not (0.5 <= rating <= 5.0) or abs(rating * 2 - round(rating * 2)) > 1e-9:
        return _RATING_ERROR
    return None


def _status_set_sql() -> str:
    """Trecho SET que troca o status e mantém as datas coerentes com ele.

    Usa os parâmetros %(status)s, %(today)s e %(finished)s (a data de término a gravar se faltar uma). Regras:
      - indo para 'lendo' sem data de início → começa hoje;
      - indo para 'abandonado' → registra o dia do abandono (mantém se já estava abandonado);
      - saindo de 'abandonado' → a data de abandono é apagada (deixa de valer nas estatísticas);
      - vindo de outro status para 'lido' sem data de término → grava %(finished)s. Sem data, o livro ficaria
        fora da meta. Quem já estava 'lido' sem data continua sem: pode ter sido lido há anos.
      - saindo de 'lido' → a data de término fica guardada; as estatísticas só contam quem está 'lido'.
    """
    return """
        status         = %(status)s,
        date_started   = CASE
                             WHEN %(status)s = 'lendo' AND date_started IS NULL
                             THEN %(today)s::date
                             ELSE date_started
                         END,
        -- à direita do "=", a coluna status ainda tem o valor ANTIGO do livro
        date_finished  = CASE
                             WHEN %(status)s = 'lido' AND status IS DISTINCT FROM 'lido'
                             THEN COALESCE(date_finished, %(finished)s::date)
                             ELSE date_finished
                         END,
        date_abandoned = CASE
                             WHEN %(status)s = 'abandonado'
                             THEN COALESCE(date_abandoned, %(today)s::date)
                             ELSE NULL
                         END
    """


def _norm(s: str) -> str:
    """Normaliza uma string para busca fuzzy: minúsculas, sem acentos, sem pontuação, sem espaços extras.

    Usa decomposição NFD (Normalization Form Decomposition) para separar os
    caracteres base dos diacríticos (acentos). Por exemplo, "ã" é decomposto
    em "a" + til combinante (categoria Unicode "Mn"). Em seguida, filtramos
    apenas os caracteres que NÃO são marcas combinantes (Mn), descartando
    os acentos e ficando só com as letras base.

    Também remove pontuação comum (vírgulas, dois-pontos, etc.) para tolerar
    variações de título. Ex.: "Belo mundo, onde" e "Belo mundo onde" são iguais.

    Isso permite que "Duna", "duna" e "Düna" sejam tratados como iguais numa busca.
    """
    # strip() remove espaços nas bordas; lower() deixa tudo minúsculo
    s = s.strip().lower()

    # NFD decompõe caracteres acentuados em letra base + acento separado
    nfd = unicodedata.normalize("NFD", s)

    # Mantém apenas caracteres que NÃO são marcas combinantes (acentos, cedilhas, etc.)
    # unicodedata.category(c) == "Mn" identifica uma "Mark, Nonspacing" (acento solto)
    s = "".join(c for c in nfd if unicodedata.category(c) != "Mn")

    # Substitui pontuação comum por espaço para que "mundo, onde" == "mundo onde"
    s = re.sub(r'[,.;:!?]', ' ', s)

    # Colapsa múltiplos espaços consecutivos em um único espaço
    s = re.sub(r'  +', ' ', s).strip()

    return s


def _norm_sql_col(col: str) -> str:
    """Retorna uma expressão SQL PostgreSQL que normaliza uma coluna de texto
    da mesma forma que _norm() faz no Python.

    Permite comparar títulos armazenados no banco (com acentos e pontuação,
    vindos da Google Books API) contra queries do usuário (sem acentos, sem
    pontuação) usando ILIKE — sem necessidade de coluna extra no schema.

    Exemplo: título armazenado "Belo mundo, onde você está" é normalizado para
    "belo mundo onde voce esta", que casa com a query "belo mundo onde voce esta".
    """
    # Passo 1: converte para minúsculas
    expr = f"LOWER({col})"

    # Passo 2: substitui letras acentuadas pela letra base equivalente
    # — mesma lógica do _norm() Python via NFD, mas implementada com REGEXP_REPLACE
    # A flag 'g' no PostgreSQL equivale ao comportamento global do BigQuery
    for padrao, repl in [
        ("[àáâãä]", "a"),
        ("[èéêë]",  "e"),
        ("[ìíîï]",  "i"),
        ("[òóôõö]", "o"),
        ("[ùúûü]",  "u"),
        ("ç",       "c"),
    ]:
        # PostgreSQL REGEXP_REPLACE exige a flag 'g' para substituição global
        expr = f"REGEXP_REPLACE({expr}, '{padrao}', '{repl}', 'g')"

    # Passo 3: remove pontuação comum (substitui por espaço para não juntar palavras)
    expr = f"REGEXP_REPLACE({expr}, '[,.;:!?]', ' ', 'g')"

    # Passo 4: colapsa múltiplos espaços e remove espaços nas bordas
    expr = f"TRIM(REGEXP_REPLACE({expr}, '  +', ' ', 'g'))"

    return expr


def _is_isbn(query: str) -> bool:
    """Verifica se uma string parece ser um ISBN (10 ou 13 dígitos, com ou sem hífens).

    Remove hífens e espaços antes de verificar — ISBNs podem ser formatados como
    "978-85-359-3200-3" ou "9788535932003"; ambos são válidos.

    Retorna True apenas para 10 ou 13 dígitos — comprimentos exatos dos formatos de ISBN.
    """
    # Remove os separadores comuns no formato de ISBN antes de contar dígitos
    digits_only = query.replace("-", "").replace(" ", "")

    # ISBN-10 tem exatamente 10 dígitos; ISBN-13 tem exatamente 13 dígitos
    return digits_only.isdigit() and len(digits_only) in (10, 13)


def _find_book_by_query(query: str) -> dict | None:
    """Busca um livro na tabela books por título, autor ou ISBN.

    Prioriza livros com status 'lendo' no topo dos resultados — quando o usuário
    diz "atualize meu livro atual", é quase sempre o que está lendo agora.
    Retorna o primeiro resultado 'lendo' se existir, caso contrário o mais recente.

    Se a query parecer um ISBN (10 ou 13 dígitos), tenta primeiro a correspondência
    exata por ISBN antes de fazer a busca fuzzy por título/autor.

    Parâmetros:
        query — Texto de busca (título parcial, nome do autor, ou ISBN)

    Retorna:
        Dicionário com os dados do livro encontrado, ou None se não encontrar nada.
    """
    # Remove hífens e espaços para comparação de ISBN (ex.: "978-85-..." → "9788535...")
    isbn_clean = query.replace("-", "").replace(" ", "")

    # ── Busca por ISBN exato (se a query parece um ISBN) ──────────────────────
    if _is_isbn(query):
        sql_isbn = """
            SELECT *
            FROM books
            WHERE isbn = %(isbn)s AND deleted = FALSE
            ORDER BY
                CASE WHEN status = 'lendo' THEN 0 ELSE 1 END ASC,
                updated_at DESC
            LIMIT 1
        """
        isbn_rows = run_select(sql_isbn, {"isbn": isbn_clean})
        if isbn_rows:
            return isbn_rows[0]

    # ── Busca fuzzy por título ou autor ───────────────────────────────────────
    # Normaliza a query para busca case-insensitive sem acentos
    norm_query = _norm(query)

    # Padrão LIKE com % nas duas pontas para correspondência parcial
    like_pattern = f"%{norm_query}%"

    # Busca por título OU autor usando _norm_sql_col() para normalizar o texto armazenado
    # ORDER BY: status 'lendo' primeiro (CASE retorna 0), depois por data de atualização.
    sql = f"""
        SELECT *
        FROM books
        WHERE (
            {_norm_sql_col("title")} LIKE %(query)s
            OR {_norm_sql_col("author")} LIKE %(query)s
            OR isbn LIKE %(isbn_like)s
        )
        AND deleted = FALSE
        ORDER BY
            CASE WHEN status = 'lendo' THEN 0 ELSE 1 END ASC,
            updated_at DESC
        LIMIT 5
    """

    params = {
        "query":     like_pattern,
        # isbn_like usa o valor sem hífens para normalizar a comparação
        "isbn_like": f"%{isbn_clean}%",
    }

    rows = run_select(sql, params)

    if not rows:
        # ── Fallback: tenta cada segmento separado por ": " ──────────────────
        # O agente às vezes usa o título completo com subtítulo (ex.: "Stardust: O mistério
        # da estrela"), que não casa com o título curto armazenado no banco ("Stardust").
        segmentos = [s.strip() for s in query.split(":") if s.strip()]
        if len(segmentos) > 1:
            for segmento in segmentos:
                resultado = _find_book_by_query(segmento)
                if resultado:
                    return resultado
        # Nenhum livro encontrado nem pelos segmentos
        return None

    # Se o primeiro resultado já é 'lendo', retorna ele diretamente
    for row in rows:
        if row.get("status") == "lendo":
            return row

    # Sem nenhum 'lendo', retorna o primeiro resultado (mais recentemente atualizado)
    return rows[0]


def isbn_forms(isbn: str) -> list[str]:
    """Escrever um ISBN nas formas em que ele pode estar guardado (13 e 10 dígitos).

    Returns:
        As formas válidas, a de 13 primeiro. Vazio quando o código não é de livro (dígito final não confere).

    Example:
        >>> isbn_forms("978-85-359-0277-8")
        ['9788535902778', '8535902775']
        >>> isbn_forms("7891000100103")
        []
    """
    code = re.sub(r"[\s-]", "", isbn or "").upper()
    if re.fullmatch(r"\d{9}[\dX]", code):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(code))
        if total % 11:
            return []
        core = code[:9]
    elif re.fullmatch(r"97[89]\d{10}", code):
        if sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(code)) % 10:
            return []
        if code.startswith("979"):
            return [code]  # os 979 não têm forma de 10 dígitos
        core = code[3:12]
    else:
        return []
    check13 = -sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate("978" + core)) % 10
    check10 = -sum((10 - i) * int(c) for i, c in enumerate(core)) % 11
    return [f"978{core}{check13}", core + ("X" if check10 == 10 else str(check10))]


def find_by_isbn(isbn: str) -> dict:
    """Procurar um livro pelo ISBN: primeiro na biblioteca, depois no Google Books. Não grava nada.

    Args:
        isbn: Código lido ou digitado.

    Returns:
        ``{"status": "ok", "owned", "found"}``. ``owned`` = já está na biblioteca; ``found`` = achado fora dela.
    """
    forms = isbn_forms(isbn)
    if not forms:
        return {"status": "error", "message": "Este código não é de um livro. Confira os números."}
    columns = "SELECT id, title, status FROM books WHERE deleted = FALSE AND "
    rows = run_select(columns + "REPLACE(isbn, '-', '') = ANY(%(forms)s) ORDER BY updated_at DESC LIMIT 1", {"forms": forms})
    if rows:
        return {"status": "ok", "owned": rows[0], "found": None}
    found = next(iter(_fetch_google_books(f"isbn:{forms[0]}", max_results=1)), None)
    if found and found["google_books_id"]:
        # A mesma edição pode ter sido cadastrada pelo título, sem o ISBN.
        rows = run_select(columns + "google_books_id = %(gid)s LIMIT 1", {"gid": found["google_books_id"]})
    return {"status": "ok", "owned": rows[0] if rows else None, "found": None if rows else found}


def _parse_volume(volume_id: str, info: dict) -> dict:
    """Extrai os metadados de um `volumeInfo` da Google Books API para o formato interno.

    Compartilhado por _fetch_google_books (busca textual) e add_book (busca direta por
    ID) — mesma extração de título, autor, ISBN, capa, categorias e ano em um só lugar,
    para os dois caminhos nunca divergirem.
    """
    # Título do livro — fallback para string vazia se ausente
    title = info.get("title", "")

    # Autores podem ser uma lista; juntamos com vírgula para um único campo de texto
    authors = info.get("authors", [])
    author = ", ".join(authors) if authors else ""

    # Número total de páginas — None se não informado pela Google Books
    total_pages = info.get("pageCount", None)

    # ISBN: preferimos o ISBN-13 (mais moderno e universal) ao ISBN-10 (legado)
    isbn = None
    for identifier in info.get("industryIdentifiers", []):
        if identifier.get("type") == "ISBN_13":
            isbn = identifier.get("identifier")
            break
        elif identifier.get("type") == "ISBN_10" and isbn is None:
            isbn = identifier.get("identifier")

    # URLs de capa: preferimos 'thumbnail' (maior) sobre 'smallThumbnail' (menor)
    image_links = info.get("imageLinks", {})
    cover_url = image_links.get("thumbnail") or image_links.get("smallThumbnail")

    # Descrição truncada em 500 caracteres para não ocupar espaço excessivo no banco
    description_full = info.get("description", "")
    description = description_full[:500] if description_full else ""

    # Categorias/gêneros podem ser uma lista; juntamos com vírgula
    categories = info.get("categories", [])
    genre = ", ".join(categories) if categories else ""

    # Idioma do livro (ex.: "pt", "en")
    language = info.get("language", "")

    # Ano de publicação: extraímos apenas os 4 primeiros caracteres da data
    published_date = info.get("publishedDate", "")
    published_year = None
    if published_date and len(published_date) >= 4:
        try:
            published_year = int(published_date[:4])
        except ValueError:
            published_year = None

    return {
        "google_books_id": volume_id,
        "title": title,
        "author": author,
        "total_pages": total_pages,
        "isbn": isbn,
        "cover_url": cover_url,
        "description": description,
        "genre": genre,
        "language": language,
        "published_year": published_year,
    }


def _fetch_google_books(query: str, max_results: int = 5) -> list[dict]:
    """Busca metadados de livros na Google Books API.

    Sem restrição de idioma — busca em qualquer língua para não perder livros
    japoneses, ingleses ou de outras origens que o usuário leia.

    Parâmetros:
        query       — Termo de busca (título, autor, ISBN, etc.)
        max_results — Número máximo de resultados (padrão: 5, máximo da API: 40)

    Retorna:
        Lista de dicionários com os metadados extraídos, ou [] em caso de erro.
    """
    # Monta os parâmetros da requisição HTTP para a Google Books API.
    # Repare que NÃO enviamos "langRestrict": a busca é feita em qualquer idioma
    # de propósito, para não perder livros japoneses, ingleses ou de outras origens
    # que o usuário leia (é o comportamento descrito no docstring acima).
    request_params = {
        "q": query,                    # Termo de busca
        "maxResults": max_results,     # Limita a quantidade de resultados
        "printType": "books",          # Filtra apenas livros (exclui revistas/periódicos)
    }

    # Adiciona a chave de API se disponível — aumenta o limite de requisições diárias
    api_key = os.environ.get("GOOGLE_BOOKS_API_KEY", "")
    if api_key:
        request_params["key"] = api_key

    import logging as _logging
    _log = _logging.getLogger(__name__)
    _log.info(f"[books_api] GET {_BOOKS_API_URL} params={request_params}")

    try:
        # Faz a requisição GET para a API com timeout de 10 segundos
        response = requests.get(_BOOKS_API_URL, params=request_params, timeout=10)
        _log.info(f"[books_api] status={response.status_code} body={response.text[:500]!r}")
        response.raise_for_status()  # Lança exceção se o status HTTP for erro (4xx/5xx)
        data = response.json()
    except requests.RequestException as e:
        # Qualquer erro de rede ou HTTP — retorna lista vazia sem quebrar o agente
        _log.warning(f"[books_api] erro na requisição: {e}")
        return []

    # 'items' pode estar ausente se a API não encontrou nenhum resultado
    items = data.get("items", [])
    _log.info(f"[books_api] {len(items)} item(s) retornados para query={query!r}")

    # Lista que acumula os dicionários de metadados extraídos de cada item
    results = []

    for item in items:
        # Cada item tem um 'id' único na Google Books e um objeto 'volumeInfo' com metadados
        volume_id = item.get("id", "")
        info = item.get("volumeInfo", {})
        results.append(_parse_volume(volume_id, info))

    return results


def _fetch_google_book_by_id(volume_id: str) -> dict | None:
    """Busca um volume específico da Google Books API pelo seu ID exato.

    Ao contrário de _fetch_google_books (busca textual), este endpoint retorna
    exatamente a edição pedida — essencial quando o usuário já escolheu um
    resultado específico numa lista (ex.: seleção no modal "Adicionar livro" do
    webapp) e não pode receber uma edição diferente por engano.

    Retorna o dict de metadados (mesmo formato de _fetch_google_books) ou None
    em caso de erro de rede/HTTP/parsing — nunca lança exceção.
    """
    request_params = {}
    api_key = os.environ.get("GOOGLE_BOOKS_API_KEY", "")
    if api_key:
        request_params["key"] = api_key

    import logging as _logging
    _log = _logging.getLogger(__name__)
    _log.info(f"[books_api] GET {_BOOKS_API_URL}/{volume_id} params={request_params}")

    try:
        response = requests.get(
            f"{_BOOKS_API_URL}/{volume_id}",
            params=request_params,
            timeout=10,
        )
        _log.info(f"[books_api] status={response.status_code} body={response.text[:500]!r}")
        response.raise_for_status()
        item = response.json()
    except (requests.RequestException, ValueError) as e:
        # RequestException cobre rede/HTTP; ValueError cobre resp.json() com corpo inválido
        _log.warning(f"[books_api] erro ao buscar volume {volume_id!r}: {e}")
        return None

    return _parse_volume(volume_id, item.get("volumeInfo", {}))


# ─────────────────────────────────────────────────────────────────────────────
# FERRAMENTAS PÚBLICAS — chamadas diretamente pelo agente Frieren
# ─────────────────────────────────────────────────────────────────────────────

def search_book(query: str, publisher: str | None = None) -> str:
    """
    Busca livros na Google Books API pelo título, autor ou ISBN.
    Use antes de add_book para confirmar o google_books_id do livro correto.

    Nota: para localizar um livro JÁ CADASTRADO no catálogo pelo ISBN, use as
    ferramentas que aceitam book_query (log_reading, finish_book, etc.) passando
    o ISBN diretamente — _find_book_by_query detecta ISBNs automaticamente.

    Args:
        query:     título, autor, ISBN ou qualquer termo de busca
        publisher: editora do livro (opcional) — filtra usando inpublisher: para
                   resultados mais precisos quando há múltiplas edições
    """
    # Monta a query final: se a editora for informada, usa o filtro estruturado
    full_query = f"{query} inpublisher:{publisher}" if publisher else query

    # Chama o helper privado para buscar até 5 resultados na Google Books API
    results = _fetch_google_books(full_query, max_results=5)

    # Se a API não retornou nada, orienta o usuário sobre como adicionar manualmente
    if not results:
        return (
            "Nenhum livro encontrado para esse termo. "
            "Você pode adicionar manualmente informando título, autor e número de páginas."
        )

    # Monta uma lista HTML numerada com os dados de cada livro encontrado
    linhas = []
    for i, livro in enumerate(results, start=1):
        # Formata o ano de publicação — mostra apenas se disponível
        ano = f" ({livro['published_year']})" if livro.get("published_year") else ""

        # Formata o número de páginas — mostra apenas se disponível
        paginas = f" — {livro['total_pages']} páginas" if livro.get("total_pages") else ""

        # Autor: usa o valor extraído ou indica que não foi informado
        autor = livro["author"] if livro.get("author") else "autor desconhecido"

        # Monta o bloco de texto deste resultado com as três linhas de informação
        bloco = (
            f"{i}. <b>{livro['title']}</b>{ano}\n"          # Linha 1: título e ano
            f"   {autor}{paginas}\n"                          # Linha 2: autor e páginas
            f"   ID Google Books: <code>{livro['google_books_id']}</code>"  # Linha 3: ID
        )
        linhas.append(bloco)

    # Une todos os blocos separados por linha em branco para facilitar a leitura
    return "\n\n".join(linhas)


def add_book(
    title: str,
    status: str = "quero_ler",
    google_books_id: str | None = None,
    author: str | None = None,
    total_pages: int | None = None,
    person_ids: list[str] | None = None,
    isbn: str | None = None,
    cover_url: str | None = None,
    description: str | None = None,
    genre: str | None = None,
    language: str | None = None,
    published_year: int | None = None,
    format: str | None = None,
    progress_unit: str | None = None,
    first_unit: int | None = None,
) -> str:
    """Adiciona um livro ao catálogo. Enriquece metadados via Google Books API automaticamente.

    Se google_books_id for fornecido junto com os demais metadados (isbn, cover_url,
    description, genre, language, published_year), eles são usados diretamente — sem
    nenhuma chamada à Google Books API. É o caminho do webapp: o modal de busca já tem
    todos esses campos do resultado que o usuário selecionou, então reenviá-los evita um
    round-trip que, se falhasse, faria o livro cair silenciosamente para outra edição.

    Se google_books_id for fornecido SOZINHO (sem os demais metadados — caminho do
    agente do Telegram, que só conhece o ID), busca aquele volume específico na API.

    Args:
        title: Título do livro.
        status: Estado de leitura (padrão: ``quero_ler``).
        google_books_id: ID Google Books da edição exata (opcional).
        author: Autor manual — sobrescreve o retornado pela API.
        total_pages: Total de páginas manual — sobrescreve o da API.
        person_ids: Lista de UUIDs de pessoas a vincular ao livro (spec 014 / FR-009).
        isbn: ISBN da edição — junto com google_books_id, evita busca na API.
        cover_url: URL da capa — junto com google_books_id, evita busca na API.
        description: Sinopse — junto com google_books_id, evita busca na API.
        genre: Gênero/categorias — junto com google_books_id, evita busca na API.
        language: Código do idioma — junto com google_books_id, evita busca na API.
        published_year: Ano de publicação — junto com google_books_id, evita busca na API.
        format: Formato do livro — ``fisico`` (padrão), ``ebook``, ``audiobook`` ou ``quadrinho``
            (mangá/HQ). Sugere a unidade de progresso.
        progress_unit: Unidade em que o progresso é contado — ``pages``, ``chapters`` ou ``volumes``.
            Sem valor, usa a sugerida pelo formato (audiobook e mangá → capítulos). Com unidade
            diferente de páginas, o ``total_pages`` é o total NESSA unidade (ex.: 120 capítulos).
        first_unit: Número do capítulo/volume em que o livro começa (padrão 1). Serve para mangás
            de numeração contínua: o Vol. 2 pode começar no capítulo 24 e ``total_pages`` ser 36
            (o último). Ignorado quando a unidade é páginas.
    """
    return add_book_entry(
        title, status, google_books_id=google_books_id, author=author, total_pages=total_pages, person_ids=person_ids,
        isbn=isbn, cover_url=cover_url, description=description, genre=genre, language=language,
        published_year=published_year, format=format, progress_unit=progress_unit, first_unit=first_unit,
    )["message"]


def add_book_entry(
    title: str, status: str = "quero_ler", *, google_books_id: str | None = None, author: str | None = None,
    total_pages: int | None = None, person_ids: list[str] | None = None, isbn: str | None = None,
    cover_url: str | None = None, description: str | None = None, genre: str | None = None,
    language: str | None = None, published_year: int | None = None, format: str | None = None,
    progress_unit: str | None = None, first_unit: int | None = None,
) -> dict:
    """Adicionar um livro e devolver também o ID dele (o webapp precisa do ID para oferecer o Desfazer).

    Args: os mesmos de `add_book`.

    Returns:
        ``{"status": "ok", "id", "message"}`` ou ``{"status": "error", "message"}`` (inclusive se o livro já existia).
    """
    # ── 0. Valida formato, unidade e capítulo inicial ─────────────────────────
    book_format, progress_unit, erro_fmt = _resolve_format_unit(format, progress_unit)
    if erro_fmt:
        return _log_error(erro_fmt)
    erro_inicio = _check_first_unit(first_unit)
    if erro_inicio:
        return _log_error(erro_inicio)
    # Em páginas não existe "capítulo inicial": o livro sempre começa do zero.
    first_unit = 1 if progress_unit == "pages" else (first_unit or 1)

    # ── 1. Valida o status informado ──────────────────────────────────────────
    if status not in VALID_STATUSES:
        return _log_error(
            f"Status inválido: <b>{status}</b>. "
            f"Use um dos seguintes: {', '.join(VALID_STATUSES)}."
        )

    # ── 2. Verifica duplicatas no catálogo ────────────────────────────────────
    # Com google_books_id: só bloqueia se a MESMA edição exata já estiver cadastrada —
    # edições diferentes do mesmo título podem coexistir (ex.: capa dura e brochura).
    # Sem google_books_id (adição manual pelo título): mantém o fuzzy match por título.
    if google_books_id:
        existentes = run_select(
            "SELECT id, title, status FROM books "
            "WHERE google_books_id = %(gid)s AND deleted = FALSE LIMIT 1",
            {"gid": google_books_id},
        )
        if existentes:
            existente = existentes[0]
            return _log_error(
                f"<b>{existente['title']}</b> já está no catálogo "
                f"com status <b>{existente['status']}</b>."
            )
    else:
        existente = _find_book_by_query(title)
        if existente and _norm(existente["title"]) == _norm(title):
            return _log_error(
                f"<b>{existente['title']}</b> já está no catálogo "
                f"com status <b>{existente['status']}</b>."
            )

    # ── 3. Obtém metadados do livro ───────────────────────────────────────────
    meta: dict = {}

    # Metadados já vieram prontos (webapp) — usa direto, sem chamar a API de novo.
    # A presença de qualquer um desses campos é o sinal de que o chamador já tem o
    # resultado completo (ex.: o item selecionado na lista de busca do modal).
    if google_books_id and any(
        v is not None for v in (isbn, cover_url, description, genre, language, published_year)
    ):
        meta = {
            "google_books_id": google_books_id,
            "title": title,
            "author": author or "",
            "total_pages": total_pages,
            "isbn": isbn,
            "cover_url": cover_url,
            "description": description or "",
            "genre": genre or "",
            "language": language or "",
            "published_year": published_year,
        }
    elif google_books_id:
        # Só o ID foi informado (caminho do agente) — busca aquele volume específico.
        meta = _fetch_google_book_by_id(google_books_id) or {}
        # Importante: se a busca direta falhar, NÃO cai para busca textual por título —
        # isso devolveria a primeira edição encontrada, que pode não ser a que o
        # usuário escolheu. Prefere-se o cadastro manual (menos completo, mas correto).

    # Sem google_books_id (adição manual pelo título): tenta enriquecer via busca textual.
    if not meta and not google_books_id:
        resultados = _fetch_google_books(title, max_results=1)
        if resultados:
            meta = resultados[0]

    # Se nada retornou metadados, monta um dict manual só com o que foi informado
    if not meta:
        meta = {
            "google_books_id": google_books_id,
            "title": title,
            "author": author or "",
            "total_pages": total_pages,
            "isbn": isbn,
            "cover_url": cover_url,
            "description": description or "",
            "genre": genre or "",
            "language": language or "",
            "published_year": published_year,
        }

    # ── 4. Sobrescreve campos se o usuário forneceu manualmente ───────────────
    # O pageCount do Google Books é a contagem de páginas IMPRESSAS: não serve como total de
    # capítulos/volumes, então é descartado quando a unidade do livro não é página.
    if progress_unit != "pages":
        meta["total_pages"] = None
    # A edição física do usuário pode ter número de páginas diferente do cadastrado na API
    if total_pages is not None:
        meta["total_pages"] = total_pages

    # O autor fornecido manualmente tem precedência sobre o retornado pela API
    if author is not None:
        meta["author"] = author

    # ── 5. Gera ID único para o livro ─────────────────────────────────────────
    book_id = str(uuid.uuid4())

    # ── 6. Define data de início de leitura ───────────────────────────────────
    # Só registra date_started se o livro já está sendo lido
    date_started = str(_today()) if status == "lendo" else None

    # ── 7. Insere o livro na tabela books do PostgreSQL ───────────────────────
    # Usa parâmetros nomeados %(placeholder)s para todos os valores variáveis.
    agora = _now()

    sql = """
        INSERT INTO books (
            id, google_books_id, title, author, total_pages,
            isbn, cover_url, description, genre, language, published_year,
            status, date_started, date_finished, rating, notes,
            source, created_at, updated_at, deleted, format, progress_unit, first_unit
        ) VALUES (
            %(id)s, %(google_books_id)s, %(title)s, %(author)s, %(total_pages)s,
            %(isbn)s, %(cover_url)s, %(description)s, %(genre)s, %(language)s, %(published_year)s,
            %(status)s, %(date_started)s, NULL, NULL, NULL,
            %(source)s, %(created_at)s, %(updated_at)s, FALSE, %(format)s, %(progress_unit)s, %(first_unit)s
        )
    """

    params = {
        "id":              book_id,
        "google_books_id": meta.get("google_books_id"),
        "title":           meta.get("title", title),
        "author":          meta.get("author") or None,
        "total_pages":     meta.get("total_pages"),
        "isbn":            meta.get("isbn"),
        "cover_url":       meta.get("cover_url"),
        "description":     meta.get("description") or None,
        "genre":           meta.get("genre") or None,
        "language":        meta.get("language") or None,
        "published_year":  meta.get("published_year"),
        "status":          status,
        "date_started":    date_started,
        "source":          "telegram",
        "created_at":      agora,
        "updated_at":      agora,
        "format":          book_format,
        "progress_unit":   progress_unit,
        "first_unit":      first_unit,
    }

    # Executa o INSERT e grava vínculos de pessoas na mesma transação (spec 014 / FR-009).
    # Usa get_conn em vez de run_dml para poder compartilhar o cursor com link_person_on_cursor.
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if person_ids:
                from agents.komi.integration import link_people  # noqa: PLC0415
                link_people(cur, "book", book_id, person_ids)

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    # ── 8. Monta a mensagem de confirmação ────────────────────────────────────
    titulo_final = meta.get("title", title)
    autor_final  = meta.get("author") or "autor desconhecido"
    paginas_txt  = f" ({unit_label(progress_unit, meta.get('total_pages'))})" if meta.get("total_pages") else ""

    return {"status": "ok", "id": book_id, "message": (
        f"<b>{titulo_final}</b> de {autor_final}{paginas_txt} "
        f"adicionado ao catálogo com status <b>{status}</b>."
    )}


def _get_last_logged_book() -> dict | None:
    """
    Retorna o livro com o log de leitura mais recente (por date DESC, created_at DESC).
    Usado como fallback quando o usuário não especifica qual livro está logando.
    Retorna None se não houver nenhum log ainda.
    """
    # Traz o livro inteiro (b.*): sem os campos de releitura, cada "li até a página 80" durante uma
    # releitura abriria outra. Livros excluídos ficam de fora: ninguém registra leitura neles.
    sql = """
        SELECT b.*
        FROM reading_logs rl
        JOIN books b ON b.id = rl.book_id
        WHERE b.deleted = FALSE
        ORDER BY rl.date DESC, rl.created_at DESC
        LIMIT 1
    """
    rows = run_select(sql)
    return rows[0] if rows else None


def log_reading(
    book_query: str = "",
    current_page: int = 0,
    session_notes: str | None = None,
    log_date: str | None = None,
    reread: bool | None = None,
) -> str:
    """
    Registra o progresso de leitura de um livro (incluindo rodadas de releitura).
    'Li o Duna até a página 80' → loga a sessão calculando delta desde o último registro da rodada.
    'Ouvi até o capítulo 12' / 'terminei o volume 5' → o mesmo, na unidade em que o livro é contado.

    Parâmetros:
        book_query    — Título parcial ou completo do livro (ex: "Duna", "Harry Potter").
                        Se vazio ou omitido, usa automaticamente o livro com o log mais recente.
        current_page  — POSIÇÃO atual do leitor após a sessão, na unidade do livro: página, capítulo
                        ou volume (mangás e audiobooks costumam ser contados em capítulos/volumes).
                        O nome é histórico; o livro diz a unidade (campo progress_unit).
        session_notes — Anotações opcionais sobre a sessão (impressões, citações, etc.)
        log_date      — Data da leitura no formato YYYY-MM-DD (padrão: hoje)
        reread        — Se True/False força ou impede início automático de releitura quando o livro
                        já está com status 'lido'. Quando None, infere automaticamente.
    """

    # ── 1. Localiza o livro pelo termo de busca ───────────────────────────────
    if book_query.strip():
        book = _find_book_by_query(book_query)
        if book is None:
            return (
                f"Nenhum livro encontrado para '<b>{book_query}</b>'. "
                "Adicione o livro ao catálogo primeiro com o comando de adicionar livro."
            )
    else:
        book = _get_last_logged_book()
        if book is None:
            return (
                "Nenhum log de leitura anterior encontrado. "
                "Informe o título do livro para registrar o progresso."
            )

    return _log_reading_in(book, current_page, session_notes, log_date, reread)["message"]


def log_reading_by_id(
    book_id: str,
    current_page: int,
    session_notes: str | None = None,
    log_date: str | None = None,
    reread: bool | None = None,
) -> dict:
    """Registrar uma sessão no livro de um ID exato (usado pelo webapp).

    Pelo título, registrar em "Duna" com "Duna: Messias" em leitura gravava no Messias: a busca aceita
    pedaço de título e prefere quem está sendo lido.

    Args:
        book_id: UUID do livro.
        current_page: Posição ao fim da sessão, na unidade do livro.
        session_notes: Anotações da sessão (opcional).
        log_date: Data da sessão YYYY-MM-DD (padrão: hoje).
        reread: Força (True) ou impede (False) o início automático de releitura em livro já lido.

    Returns:
        ``{"status": "ok", "message", "log_id"}`` com o ID da sessão gravada, ou ``{"status": "error", "message"}``.
    """
    book = get_book_by_id(book_id)
    if book is None:
        return _log_error("Livro não encontrado.")
    return _log_reading_in(book, current_page, session_notes, log_date, reread)


def _log_error(message: str) -> dict:
    """Montar a resposta de uma leitura recusada (nada foi gravado)."""
    return {"status": "error", "message": message}


def _log_reading_in(
    book: dict, current_page: int, session_notes: str | None, log_date: str | None, reread: bool | None,
) -> dict:
    """Validar e gravar a sessão no livro já escolhido. Mesmos parâmetros e retorno de `log_reading_by_id`."""
    unidade = normalize_unit(book.get("progress_unit"))

    # ── 2. Valida que a posição informada é um número não-negativo ────────────
    if current_page < 0:
        return _log_error("A posição de leitura não pode ser negativa.")

    # ── 3. Valida que a posição não ultrapassa o total do livro ───────────────
    total_pages = book.get("total_pages")
    if total_pages and current_page > total_pages:
        return _log_error(
            f"{stopped_label(unidade).capitalize()} <b>{current_page}</b> ultrapassa o total de "
            f"<b>{book['title']}</b> ({unit_label(unidade, total_pages)}). "
            "Se você terminou o livro, use o comando de finalizar leitura."
        )

    # ── 4. Determina a rodada (1ª leitura vs releitura) e último log da rodada ─
    book_id = book["id"]
    base = base_position(book.get("first_unit"), unidade)
    already_rereading = bool(book.get("is_rereading") or False)
    current_cycle = int(book.get("current_cycle") or 1)

    last_logs = run_select(
        """
        SELECT page_end
        FROM reading_logs
        WHERE book_id = %(book_id)s AND cycle = %(cycle)s
        ORDER BY date DESC, created_at DESC
        LIMIT 1
        """,
        {"book_id": book_id, "cycle": current_cycle},
    )
    last_in_cycle = last_logs[0]["page_end"] if last_logs else None

    starting_new_cycle = False
    if already_rereading:
        target_cycle = current_cycle
        is_reread_log = True
        page_start = last_in_cycle if last_in_cycle is not None else base
    elif book.get("status") == "lido" and reread is not False:
        # Livro já lido fora de releitura: inicia nova rodada automaticamente
        # (evita erro de delta negativo quando a posição informada é menor que a da 1ª leitura).
        if reread is True or last_in_cycle is None or current_page <= last_in_cycle or (
            total_pages and last_in_cycle >= total_pages
        ):
            starting_new_cycle = True
            max_rows = run_select(
                "SELECT COALESCE(MAX(cycle), 1) AS mc FROM reading_logs WHERE book_id = %(book_id)s",
                {"book_id": book_id},
            )
            max_logged = int((max_rows[0]["mc"] if max_rows else 1) or 1)
            target_cycle = max(current_cycle, max_logged) + 1
            is_reread_log = True
            page_start = base
        else:
            target_cycle = current_cycle
            is_reread_log = current_cycle > 1
            page_start = last_in_cycle
    else:
        target_cycle = current_cycle
        is_reread_log = current_cycle > 1
        page_start = last_in_cycle if last_in_cycle is not None else base

    if current_page < base:
        return _log_error(
            f"A posição <b>{current_page}</b> vem antes do início de <b>{book['title']}</b>, "
            f"que começa {stopped_label(unidade)} <b>{base + 1}</b>."
        )

    # ── 5. Calcula as unidades lidas nesta sessão ─────────────────────────────
    pages_read = current_page - page_start

    if pages_read < 0:
        return _log_error(
            f"A posição <b>{current_page}</b> é menor que a última registrada "
            f"(<b>{page_start}</b>) para <b>{book['title']}</b> "
            f"(contado em {unit_label(unidade)}). Verifique se informou o número certo."
        )

    if pages_read == 0:
        return _log_error(
            f"<b>{book['title']}</b> já estava registrado {stopped_label(unidade)} <b>{page_start}</b>. "
            "Nenhum progresso novo para registrar."
        )

    # ── 6. Data, ID e gravação ────────────────────────────────────────────────
    entry_date = log_date if log_date else str(_today())
    log_id = str(uuid.uuid4())
    agora = _now()

    if starting_new_cycle:
        run_dml(
            """
            UPDATE books
            SET is_rereading = TRUE,
                current_cycle = %(cycle)s,
                updated_at = %(now)s
            WHERE id = %(book_id)s
            """,
            {"cycle": target_cycle, "now": agora, "book_id": book_id},
        )

    run_dml(
        """
        INSERT INTO reading_logs (
            id, book_id, book_title, date,
            page_start, page_end, pages_read,
            session_notes, cycle, is_reread, created_at
        ) VALUES (
            %(id)s, %(book_id)s, %(book_title)s, %(date)s,
            %(page_start)s, %(page_end)s, %(pages_read)s,
            %(session_notes)s, %(cycle)s, %(is_reread)s, %(created_at)s
        )
        """,
        {
            "id":            log_id,
            "book_id":       book_id,
            "book_title":    book["title"],
            "date":          entry_date,
            "page_start":    page_start,
            "page_end":      current_page,
            "pages_read":    pages_read,
            "session_notes": session_notes,
            "cycle":         target_cycle,
            "is_reread":     is_reread_log,
            "created_at":    agora,
        },
    )

    # ── 7. Atualiza status ou conclui a releitura se chegou ao fim ────────────
    reread_completed = False
    if is_reread_log:
        if total_pages and current_page >= total_pages:
            run_dml(
                """
                UPDATE books
                SET is_rereading = FALSE,
                    reread_count = reread_count + 1,
                    reread_dates = array_append(reread_dates, %(d)s::date),
                    updated_at = %(now)s
                WHERE id = %(book_id)s
                """,
                {"d": entry_date, "now": agora, "book_id": book_id},
            )
            reread_completed = True
    elif book.get("status") != "lendo":
        today_str = str(_today())
        run_dml(
            """
            UPDATE books
            SET status = 'lendo',
                date_started = COALESCE(date_started, %(today)s),
                updated_at = %(now)s
            WHERE id = %(book_id)s
            """,
            {"today": today_str, "now": agora, "book_id": book_id},
        )

    _after_local_change(book_id)

    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    # ── 8. Monta a mensagem de confirmação com o progresso ────────────────────
    titulo = book["title"]
    rr_tag = " · releitura concluída!" if reread_completed else (f" · releitura ({target_cycle}ª vez)" if is_reread_log else "")

    if total_pages:
        percent = round(progress_fraction(current_page, total_pages, book.get("first_unit"), unidade) * 100, 1)
        remaining = total_pages - current_page

        message = (
            f"<b>{titulo}</b>{rr_tag} — <b>{percent}%</b> concluído "
            f"({current_page}/{unit_label(unidade, total_pages)}, {remaining} restantes)\n"
            f"📖 {unit_label(unidade, pages_read)} nesta sessão."
        )
    else:
        message = (
            f"<b>{titulo}</b>{rr_tag} — {unit_label(unidade, 1).split(' ', 1)[1]} <b>{current_page}</b>\n"
            f"📖 {unit_label(unidade, pages_read)} nesta sessão."
        )
    return {"status": "ok", "message": message, "log_id": log_id}


def start_reread_by_id(book_id: str) -> dict:
    """Iniciar uma nova rodada de releitura para um livro já lido (pelo ID).

    Mantém `status='lido'` (preserva `date_finished` e metas da Kaguya), liga
    `is_rereading=TRUE` e avança `current_cycle` para que o progresso recomece do zero.
    """
    book = get_book_by_id(book_id)
    if book is None:
        return {"status": "error", "message": "Livro não encontrado."}
    if book.get("is_rereading"):
        return {"status": "error", "message": f"'{book['title']}' já está em releitura."}
    if book.get("status") != "lido":
        return {"status": "error", "message": f"Só é possível reler livros já lidos ('{book['title']}' está como '{book.get('status')}')."}

    current_cycle = int(book.get("current_cycle") or 1)
    max_rows = run_select(
        "SELECT COALESCE(MAX(cycle), 1) AS mc FROM reading_logs WHERE book_id = %(id)s",
        {"id": book_id},
    )
    max_logged = int((max_rows[0]["mc"] if max_rows else 1) or 1)
    new_cycle = max(current_cycle, max_logged) + 1

    run_dml(
        """
        UPDATE books
        SET is_rereading = TRUE,
            current_cycle = %(cycle)s,
            updated_at = %(now)s
        WHERE id = %(id)s
        """,
        {"cycle": new_cycle, "now": _now(), "id": book_id},
    )
    _after_local_change(book_id)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {
        "status": "ok",
        "id": book_id,
        "current_cycle": new_cycle,
        "is_rereading": True,
        "message": f"Releitura de '{book['title']}' iniciada ({new_cycle}ª vez)!",
    }


def start_reread(book_query: str) -> str:
    """Inicia uma nova rodada de releitura para um livro já concluído (tool do agente)."""
    book = _find_book_by_query(book_query)
    if book is None:
        return f"Nenhum livro encontrado para '<b>{book_query}</b>'."
    res = start_reread_by_id(book["id"])
    if res["status"] == "error":
        return f"❌ {res['message']}"
    return f"🔁 Releitura de <b>{book['title']}</b> iniciada ({res['current_cycle']}ª vez)."


def cancel_reread_by_id(book_id: str) -> dict:
    """Cancelar uma releitura em andamento sem incrementar `reread_count` nem apagar sessões."""
    book = get_book_by_id(book_id)
    if book is None:
        return {"status": "error", "message": "Livro não encontrado."}
    if not book.get("is_rereading"):
        return {"status": "error", "message": f"'{book['title']}' não está em releitura."}

    run_dml(
        """
        UPDATE books
        SET is_rereading = FALSE,
            updated_at = %(now)s
        WHERE id = %(id)s
        """,
        {"now": _now(), "id": book_id},
    )
    _after_local_change(book_id)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {
        "status": "ok",
        "id": book_id,
        "is_rereading": False,
        "message": f"Releitura de '{book['title']}' cancelada. As sessões já registradas foram preservadas.",
    }


def cancel_reread(book_query: str) -> str:
    """Cancela uma releitura em andamento sem perder os registros no diário (tool do agente)."""
    book = _find_book_by_query(book_query)
    if book is None:
        return f"Nenhum livro encontrado para '<b>{book_query}</b>'."
    res = cancel_reread_by_id(book["id"])
    if res["status"] == "error":
        return f"❌ {res['message']}"
    return f"✅ {res['message']}"


def get_current_reading() -> str:
    """
    Retorna todos os livros em leitura ativa (status 'lendo' OU `is_rereading = TRUE`),
    com o progresso atual baseado no último log da rodada ativa (`current_cycle`).
    """
    sql = """
        SELECT
            b.id,
            b.title,
            b.author,
            b.total_pages,
            b.progress_unit,
            b.first_unit,
            b.date_started,
            b.is_rereading,
            b.current_cycle,
            MAX(rl.page_end)  AS current_page,
            COUNT(rl.id)      AS total_sessions
        FROM books b
        LEFT JOIN reading_logs rl ON rl.book_id = b.id AND rl.cycle = b.current_cycle
        WHERE (b.status = 'lendo' OR b.is_rereading = TRUE) AND b.deleted = FALSE
        GROUP BY b.id, b.title, b.author, b.total_pages, b.progress_unit, b.first_unit,
                 b.date_started, b.is_rereading, b.current_cycle
        ORDER BY b.updated_at DESC
    """

    rows = run_select(sql)

    # Caso não haja nenhum livro em leitura no momento
    if not rows:
        return "Nenhum livro em leitura no momento."

    # Constrói a mensagem formatada para cada livro encontrado
    linhas = []
    for row in rows:
        titulo       = row["title"]
        autor        = row.get("author") or "autor desconhecido"
        total_pages  = row.get("total_pages")
        current_page = row.get("current_page")
        date_started = row.get("date_started")

        # Formata a data de início como string legível, ou omite se ausente
        inicio_txt = f" · começou em {date_started}" if date_started else ""

        unidade = normalize_unit(row.get("progress_unit"))
        if total_pages and current_page is not None:
            fracao = progress_fraction(current_page, total_pages, row.get("first_unit"), unidade) or 0
            percent = round(fracao * 100, 1)
            progresso_txt = f"{percent}% ({current_page}/{unit_label(unidade, total_pages)})"
        elif current_page is not None:
            progresso_txt = f"{unit_label(unidade, 1).split(' ', 1)[1]} {current_page}"
        else:
            progresso_txt = "não iniciado"

        bloco = (
            f"📖 <b>{titulo}</b>\n"
            f"   {autor} · {progresso_txt}{inicio_txt}"
        )
        linhas.append(bloco)

    return "\n\n".join(linhas)


def get_reading_list(status: str | None = None) -> str:
    """
    Lista todos os livros do catálogo, opcionalmente filtrados por status.
    Agrupa os resultados por status com cabeçalhos visuais com emoji.

    Parâmetros:
        status — Filtra por um status específico (ex.: 'lendo', 'lido').
                 Se None, retorna todos os livros agrupados por status.
    """
    # Mapeamento de status para emoji de cabeçalho
    STATUS_EMOJI = {
        "lendo":      "📖",
        "lido":       "✅",
        "quero_ler":  "📚",
        "pausado":    "⏸️",
        "abandonado": "❌",
    }

    # Monta a query base — WHERE deleted=FALSE exclui livros removidos logicamente
    sql = """
        SELECT title, author, total_pages, status, date_started, date_finished, rating
        FROM books
        WHERE deleted = FALSE
    """
    params = None

    if status is not None:
        # Filtra por status específico se informado pelo usuário
        sql += " AND status = %(status)s"
        params = {"status": status}

    # Ordena por status primeiro (agrupamento), depois por data de atualização mais recente
    sql += " ORDER BY status, updated_at DESC"

    rows = run_select(sql, params)

    # Lista vazia: nenhum livro cadastrado ou nenhum com o status solicitado
    if not rows:
        if status:
            return f"Nenhum livro com status <b>{status}</b> encontrado."
        return "Nenhum livro no catálogo ainda."

    # Agrupa as linhas por status usando um dicionário ordenado
    grupos: dict[str, list[dict]] = {}
    for row in rows:
        s = row["status"]
        if s not in grupos:
            grupos[s] = []
        grupos[s].append(row)

    # Constrói o texto de saída agrupado por status
    secoes = []
    for s, livros in grupos.items():
        # Cabeçalho da seção: emoji + nome do status em negrito
        emoji = STATUS_EMOJI.get(s, "📗")
        cabecalho = f"{emoji} <b>{s.upper()}</b>"

        itens = []
        for livro in livros:
            titulo = livro["title"]
            paginas_txt = f" ({livro['total_pages']}p.)" if livro.get("total_pages") else ""
            rating_txt = f" · ⭐ {livro['rating']}" if livro.get("rating") is not None else ""
            itens.append(f"• {titulo}{paginas_txt}{rating_txt}")

        secoes.append(cabecalho + "\n" + "\n".join(itens))

    return "\n\n".join(secoes)


def finish_book(
    book_query: str,
    rating: float | None = None,
    notes: str | None = None,
    date_finished: str | None = None,
    date_started: str | None = None,
) -> str:
    """
    Marca um livro como lido, registra as datas e opcionalmente salva avaliação e notas.
    Aceita datas retroativas — útil quando o usuário já terminou o livro mas registra depois.

    Parâmetros:
        book_query    — Título parcial ou completo do livro a concluir
        rating        — Nota de 0.5 a 5.0 em passos de 0.5 (opcional)
        notes         — Anotações finais sobre o livro (opcional)
        date_finished — Data de conclusão no formato YYYY-MM-DD (padrão: hoje)
        date_started  — Data de início no formato YYYY-MM-DD (opcional — sobrescreve se informado)
    """
    # ── 1. Localiza o livro no catálogo ───────────────────────────────────────
    book = _find_book_by_query(book_query)
    if book is None:
        return (
            f"Nenhum livro encontrado para '<b>{book_query}</b>'. "
            "Verifique o título e tente novamente."
        )
    return finish_book_by_id(book["id"], rating, notes, date_finished, date_started)


def finish_book_by_id(
    book_id: str,
    rating: float | None = None,
    notes: str | None = None,
    date_finished: str | None = None,
    date_started: str | None = None,
) -> str:
    """Marcar como lido o livro de um ID exato (usado pelo webapp e por `finish_book`).

    Pelo ID não há risco de cair em outra edição com o mesmo título — o catálogo permite
    edições diferentes do mesmo livro, e a busca por título pegaria só uma delas.

    Args:
        book_id: UUID do livro.
        rating: Nota de 0.5 a 5.0 em passos de 0.5 (opcional).
        notes: Anotações finais (None preserva as existentes).
        date_finished: Data de conclusão YYYY-MM-DD (padrão: hoje).
        date_started: Data de início YYYY-MM-DD (opcional — sobrescreve se informada).

    Returns:
        Mensagem HTML de confirmação, ou de erro.
    """
    book = get_book_by_id(book_id)
    if book is None:
        return f"❌ Livro com ID '{book_id}' não encontrado."

    # ── 2. Valida a avaliação se fornecida ────────────────────────────────────
    erro = _rating_error(rating)
    if erro:
        return erro

    # ── 3. Calcula o total de páginas lidas nos logs ───────────────────────────
    book_id = book["id"]
    sql_sum = """
        SELECT COALESCE(SUM(pages_read), 0) AS total_pages_read
        FROM reading_logs
        WHERE book_id = %(book_id)s
    """
    sum_params = {"book_id": book_id}
    sum_rows = run_select(sql_sum, sum_params)

    # COALESCE garante que retorne 0 mesmo se não houver nenhum log
    total_pages_read = sum_rows[0]["total_pages_read"] if sum_rows else 0

    # ── 4. Atualiza o registro do livro no PostgreSQL ─────────────────────────
    finished_str = date_finished if date_finished else str(_today())
    agora        = _now()

    if book.get("is_rereading"):
        # Conclui a releitura em andamento preservando date_finished original da 1ª leitura
        run_dml(
            """
            UPDATE books
            SET
                is_rereading  = FALSE,
                reread_count  = reread_count + 1,
                reread_dates  = array_append(reread_dates, %(date_finished)s::date),
                rating        = COALESCE(%(rating)s, rating),
                notes         = COALESCE(%(notes)s, notes),
                updated_at    = %(updated_at)s
            WHERE id = %(book_id)s
            """,
            {
                "date_finished": finished_str,
                "rating":        rating,
                "notes":         notes,
                "updated_at":    agora,
                "book_id":       book_id,
            },
        )
        _after_local_change(book_id)
        titulo     = book["title"]
        rating_txt = f" · ⭐ {rating}/5.0" if rating is not None else ""
        return f"🔁 Releitura de <b>{titulo}</b> concluída em {finished_str}{rating_txt}."

    # Monta SET dinâmico: date_started só é atualizado se o usuário informou
    # (COALESCE preservaria o valor existente, mas se o usuário quer sobrescrever
    # uma data errada, precisamos de SET condicional via parâmetro)
    set_date_started = (
        "date_started = %(date_started)s,"
        if date_started
        else "date_started = COALESCE(date_started, %(date_started)s),"
    )

    # COALESCE(%(notes)s, notes) preserva as anotações já existentes se não informadas.
    # date_abandoned = NULL: um livro terminado deixa de contar como abandonado.
    sql_update = f"""
        UPDATE books
        SET
            status        = 'lido',
            date_abandoned = NULL,
            date_finished = %(date_finished)s,
            {set_date_started}
            -- sem nota nova, mantém a que já existia (antes a nota era apagada)
            rating        = COALESCE(%(rating)s, rating),
            notes         = COALESCE(%(notes)s, notes),
            updated_at    = %(updated_at)s
        WHERE id = %(book_id)s
    """
    update_params = {
        "date_finished": finished_str,
        "date_started":  date_started,
        "rating":        rating,
        "notes":         notes,
        "updated_at":    agora,
        "book_id":       book_id,
    }
    run_dml(sql_update, update_params)

    # Carimba a mudança local e leva status/nota/posição ao MyAnimeList (best-effort).
    _after_local_change(book_id)

    # ── 5. Monta a mensagem de confirmação ────────────────────────────────────
    titulo      = book["title"]
    rating_txt  = f" · ⭐ {rating}/5.0" if rating is not None else ""
    started_txt = f"\n   Início: {date_started}" if date_started else ""

    return (
        f"✅ <b>{titulo}</b> concluído em {finished_str}"
        f"{rating_txt} · {total_pages_read} páginas lidas no total."
        f"{started_txt}"
    )


def update_book_status(book_query: str, status: str) -> str:
    """
    Atualiza o status de um livro no catálogo.
    Se o novo status for 'lendo' e o livro ainda não tem date_started, registra hoje.
    Se for 'lido' e ainda não há data de término, registra hoje (para outra data ou nota, use finish_book).

    Parâmetros:
        book_query — Título parcial ou completo do livro a atualizar
        status     — Novo status (deve ser um dos VALID_STATUSES)
    """
    # ── 1. Valida o status antes de qualquer acesso ao banco ──────────────────
    if status not in VALID_STATUSES:
        return (
            f"Status inválido: <b>{status}</b>. "
            f"Use um dos seguintes: {', '.join(VALID_STATUSES)}."
        )

    # ── 2. Localiza o livro no catálogo ───────────────────────────────────────
    book = _find_book_by_query(book_query)
    if book is None:
        return (
            f"Nenhum livro encontrado para '<b>{book_query}</b>'. "
            "Verifique o título e tente novamente."
        )

    # ── 3. Atualiza o status pelo ID do livro encontrado ──────────────────────
    return update_book_status_by_id(book["id"], status)


def update_book_status_by_id(book_id: str, status: str) -> str:
    """Trocar o status do livro de um ID exato (usado pelo webapp e por `update_book_status`).

    As datas acompanham o status (ver `_status_set_sql`): 'lendo' sem início começa hoje,
    'abandonado' grava o dia do abandono, sair de 'abandonado' apaga essa data, e virar 'lido' sem
    data de término grava hoje.

    Args:
        book_id: UUID do livro.
        status: Novo status (um dos VALID_STATUSES).

    Returns:
        Mensagem HTML de confirmação, ou de erro.
    """
    if status not in VALID_STATUSES:
        return (
            f"Status inválido: <b>{status}</b>. "
            f"Use um dos seguintes: {', '.join(VALID_STATUSES)}."
        )
    book = get_book_by_id(book_id)
    if book is None:
        return f"❌ Livro com ID '{book_id}' não encontrado."

    sql = f"""
        UPDATE books
        SET {_status_set_sql()},
            updated_at = %(updated_at)s
        WHERE id = %(book_id)s
    """
    params = {
        "status":     status,
        "today":      str(_today()),
        "finished":   str(_today()),
        "updated_at": _now(),
        "book_id":    book_id,
    }
    run_dml(sql, params)

    # Carimba a mudança local e leva o status ao MyAnimeList (best-effort).
    _after_local_change(book_id)

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    return f"<b>{book['title']}</b> → status atualizado para <b>{status}</b>."


def update_book_pages(book_query: str, total_pages: int) -> str:
    """
    Atualiza o total de um livro no catálogo, NA UNIDADE em que ele é contado
    (páginas, capítulos ou volumes). Útil quando a Google Books API retornou um
    número errado, a edição física tem outra contagem ou o mangá ganhou novos volumes.

    Args:
        book_query: título ou trecho do título do livro
        total_pages: total correto, na unidade do livro (o nome é histórico)

    Returns:
        Confirmação com título e novo total.
    """
    # Busca o livro no catálogo pelo título (fuzzy match)
    book = _find_book_by_query(book_query)
    if not book:
        return f"Não encontrei '{book_query}' no catálogo."
    return update_book_pages_by_id(book["id"], total_pages)


def update_book_pages_by_id(book_id: str, total_pages: int) -> str:
    """Corrigir o total do livro de um ID exato (usado pelo webapp e por `update_book_pages`).

    Args:
        book_id: UUID do livro.
        total_pages: Total correto, na unidade do livro.

    Returns:
        Mensagem HTML com o novo total e o progresso recalculado, ou de erro.
    """
    # Valida que o total faz sentido
    if total_pages <= 0:
        return "Total inválido. Deve ser maior que zero."
    book = get_book_by_id(book_id)
    if book is None:
        return f"❌ Livro com ID '{book_id}' não encontrado."

    now = _now()
    # Unidade em que o livro é contado (o total acima está NELA).
    unidade = normalize_unit(book.get("progress_unit"))

    # Atualiza o total e o timestamp de atualização
    sql = """
        UPDATE books
        SET
            total_pages = %(total_pages)s,
            updated_at  = %(now)s
        WHERE id = %(book_id)s
    """
    run_dml(sql, {
        "total_pages": total_pages,
        "now":         now,
        "book_id":     book["id"],
    })

    # Calcula o progresso atualizado se houver logs de leitura
    last_log_sql = """
        SELECT page_end
        FROM reading_logs
        WHERE book_id = %(book_id)s
        ORDER BY date DESC, created_at DESC
        LIMIT 1
    """
    last_logs = run_select(last_log_sql, {"book_id": book["id"]})

    # Monta a resposta com o novo progresso percentual, se aplicável
    if last_logs and last_logs[0]["page_end"]:
        current = last_logs[0]["page_end"]
        percent = round((progress_fraction(current, total_pages, book.get("first_unit"), unidade) or 0) * 100, 1)
        progress = f" · progresso recalculado: {percent}% ({current}/{unit_label(unidade, total_pages)})"
    else:
        progress = ""

    return (
        f"<b>{book['title']}</b> → total de {unit_label(unidade)} atualizado para "
        f"<b>{total_pages}</b>{progress}."
    )


def get_reading_stats(year: int | None = None) -> str:
    """
    Retorna estatísticas de leitura para um ano específico.
    Se year não for informado, usa o ano corrente.

    Métricas calculadas:
    - Livros concluídos no ano
    - Total de páginas lidas (pela soma dos logs)
    - Total de sessões de leitura
    - Ritmo médio de leitura (páginas/dia nos últimos 30 dias com leitura)
    - Avaliação média dos livros concluídos
    """
    # Usa o ano atual se não for informado pelo usuário
    if year is None:
        year = _today().year

    # ── Query 1: Livros concluídos e avaliação média no ano ───────────────────
    # EXTRACT(YEAR FROM ...) funciona igual no PostgreSQL e no BigQuery
    sql_books = """
        SELECT
            COUNT(*)     AS books_finished,
            AVG(rating)  AS avg_rating
        FROM books
        WHERE status = 'lido'
          AND EXTRACT(YEAR FROM date_finished) = %(year)s
          AND deleted = FALSE
    """
    rows_books = run_select(sql_books, {"year": year})

    # ── Query 2: Total de páginas e sessões de leitura no ano ────────────────
    sql_logs = """
        SELECT
            COALESCE(SUM(pages_read), 0) AS total_pages,
            COUNT(*)                     AS total_sessions
        FROM reading_logs
        WHERE EXTRACT(YEAR FROM date) = %(year)s
    """
    rows_logs = run_select(sql_logs, {"year": year})

    # ── Query 3: Ritmo de leitura — últimos 30 dias com leitura no ano ────────
    sql_pace = """
        SELECT
            date,
            SUM(pages_read) AS daily_pages
        FROM reading_logs
        WHERE EXTRACT(YEAR FROM date) = %(year)s
        GROUP BY date
        ORDER BY date DESC
        LIMIT 30
    """
    rows_pace = run_select(sql_pace, {"year": year})

    # ── Extrai os valores das queries ─────────────────────────────────────────
    books_finished = int(rows_books[0]["books_finished"]) if rows_books else 0
    avg_rating = rows_books[0]["avg_rating"] if rows_books else None
    total_pages = int(rows_logs[0]["total_pages"]) if rows_logs else 0
    total_sessions = int(rows_logs[0]["total_sessions"]) if rows_logs else 0

    avg_daily = None
    if rows_pace:
        soma_diaria = sum(r["daily_pages"] for r in rows_pace)
        avg_daily   = round(soma_diaria / len(rows_pace), 1)

    # ── Monta a mensagem de estatísticas ─────────────────────────────────────
    linhas = [f"<b>Estatísticas de leitura — {year}</b>\n"]

    linhas.append(f"📚 Livros concluídos: <b>{books_finished}</b>")

    if total_pages > 0:
        linhas.append(f"📄 Páginas lidas: <b>{total_pages:,}</b>")

    if total_sessions > 0:
        linhas.append(f"📖 Sessões de leitura: <b>{total_sessions}</b>")

    if avg_daily is not None:
        linhas.append(f"⚡ Ritmo médio: <b>{avg_daily} páginas/dia</b> (últimos 30 dias com leitura)")

    if avg_rating is not None:
        linhas.append(f"⭐ Avaliação média: <b>{avg_rating:.1f}/5.0</b>")

    return "\n".join(linhas)


def get_book_history(book_query: str) -> str:
    """
    Retorna o histórico completo de sessões de leitura de um livro específico.
    Mostra data, intervalo (páginas, capítulos ou volumes, conforme o livro), avanço e anotações.

    Parâmetros:
        book_query — Título parcial ou completo do livro
    """
    # ── 1. Localiza o livro no catálogo ───────────────────────────────────────
    book = _find_book_by_query(book_query)
    if book is None:
        return (
            f"Nenhum livro encontrado para '<b>{book_query}</b>'. "
            "Verifique o título e tente novamente."
        )

    # ── 2. Busca todas as sessões de leitura do livro ─────────────────────────
    book_id = book["id"]
    sql = """
        SELECT
            date,
            page_start,
            page_end,
            pages_read,
            session_notes
        FROM reading_logs
        WHERE book_id = %(book_id)s
        ORDER BY date ASC, created_at ASC
    """
    params = {"book_id": book_id}
    logs = run_select(sql, params)

    # ── 3. Trata o caso de nenhum log registrado ──────────────────────────────
    if not logs:
        return f"<b>{book['title']}</b> — nenhuma sessão de leitura registrada ainda."

    # ── 4. Calcula totais para o cabeçalho do histórico ───────────────────────
    total_sessoes = len(logs)
    # Soma o avanço na unidade do livro; sessões sem avanço gravado contam como 0.
    unidade = normalize_unit(book.get("progress_unit"))
    total_paginas = sum(r["pages_read"] or 0 for r in logs)

    # ── 5. Monta o cabeçalho ──────────────────────────────────────────────────
    cabecalho = (
        f"<b>{book['title']}</b> — histórico de leitura\n\n"
        f"Total: {total_sessoes} sessões · {unit_label(unidade, total_paginas)}\n"
    )

    # ── 6. Formata cada sessão como um item da lista ──────────────────────────
    itens = []
    for log in logs:
        data       = log["date"]
        page_start = log["page_start"]
        page_end   = log["page_end"]
        pages_read = log["pages_read"]
        notas      = log.get("session_notes")

        notas_txt = f" — {notas}" if notas else ""

        itens.append(
            f"• {data}: {_abbr(unidade)}{page_start} → {_abbr(unidade)}{page_end} "
            f"({unit_label(unidade, pages_read)}){notas_txt}"
        )

    return cabecalho + "\n".join(itens)


# ─────────────────────────────────────────────────────────────────────────────
# MENU INTERATIVO — usadas pelo coordinator para montar botões inline Telegram
# ─────────────────────────────────────────────────────────────────────────────

def get_book_menu_data(book_query: str) -> str:
    """
    Retorna dados estruturados de um livro como JSON para o coordinator montar
    um menu interativo com botões inline no Telegram.
    Use quando o usuário quiser gerenciar, atualizar ou ver detalhes de um livro.

    Retorna APENAS o JSON — sem texto adicional. O coordinator detecta esse JSON
    e constrói os botões automaticamente.
    """
    import json as _json

    # Busca o livro no catálogo pelo título (fuzzy match)
    book = _find_book_by_query(book_query)
    if not book:
        return f"Não encontrei '{book_query}' no catálogo."

    # Busca a última página registrada nos logs de leitura
    sql_last = """
        SELECT page_end
        FROM reading_logs
        WHERE book_id = %(book_id)s
        ORDER BY date DESC, created_at DESC
        LIMIT 1
    """
    last_logs = run_select(sql_last, {"book_id": book["id"]})
    current_page = int(last_logs[0]["page_end"]) if last_logs else 0

    # Monta o dicionário com todos os dados necessários para o menu.
    # cover_url é incluído para que o coordinator possa enviar a capa do livro junto com o menu.
    data = {
        "type":          "book_menu",
        "book_id":       book["id"],
        "title":         book["title"],
        "author":        book.get("author") or "",
        "status":        book["status"],
        "rating":        book.get("rating"),
        "current_page":  current_page,
        "total_pages":   book.get("total_pages"),
        # Unidade em que current_page/total_pages estão (pages | chapters | volumes).
        "progress_unit": normalize_unit(book.get("progress_unit")),
        "format":        book.get("format") or "fisico",
        # Número da primeira unidade (capítulo/volume inicial); 1 na maioria dos livros.
        "first_unit":    book.get("first_unit") or 1,
        "date_started":  str(book["date_started"]) if book.get("date_started") else None,
        "date_finished": str(book["date_finished"]) if book.get("date_finished") else None,
        "cover_url":     book.get("cover_url"),
    }
    # ensure_ascii=False preserva caracteres UTF-8 (acentos, etc.)
    return _json.dumps(data, ensure_ascii=False)


def delete_book(book_id: str) -> str:
    """Apaga um livro do catálogo com soft delete (marca deleted=TRUE).

    Preserva o registro no banco para histórico — o livro some das listagens
    mas os dados ficam intactos para auditoria.

    Args:
        book_id: UUID do livro na tabela books.

    Returns:
        Mensagem de confirmação com o título do livro removido, ou erro se não encontrado.
    """
    # Busca o título antes de deletar para exibir na confirmação
    title_rows = run_select(
        "SELECT title FROM books WHERE id = %(book_id)s AND deleted = FALSE",
        {"book_id": book_id},
    )
    if not title_rows:
        return f"❌ Livro com ID '{book_id}' não encontrado ou já foi removido."

    titulo = title_rows[0]["title"]

    # Lê o vínculo com o MAL ANTES de apagar (depois o livro some das consultas normais).
    mal_manga_id = None
    try:
        vinc = run_select("SELECT mal_manga_id FROM books WHERE id = %(id)s", {"id": book_id})
        mal_manga_id = vinc[0].get("mal_manga_id") if vinc else None
    except Exception:
        pass

    # Soft delete: marca deleted=TRUE e atualiza o timestamp
    run_dml(
        "UPDATE books SET deleted = TRUE, updated_at = %(now)s WHERE id = %(book_id)s",
        {"book_id": book_id, "now": _now()},
    )

    # Livro vinculado ao MAL: tira o mangá da lista de lá também (best-effort, 404 conta como ok).
    if mal_manga_id:
        try:
            from agents.frieren.mal_sync import push_manga_delete
            push_manga_delete(mal_manga_id)
        except Exception:
            pass

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    return f"🗑️ <b>{titulo}</b> removido do catálogo."


def delete_reading_log(log_id: str) -> str:
    """Remove permanentemente um registro de sessão de leitura pelo ID.

    Usado para corrigir logs errados (página errada, data errada, etc.).
    Diferente de livros, logs são apagados fisicamente pois não há motivo
    de auditoria para manter sessões incorretas.

    Args:
        log_id: UUID do log na tabela reading_logs.

    Returns:
        Mensagem de confirmação com data e páginas do log removido, ou erro se não encontrado.
    """
    # Busca detalhes do log (e estado de releitura do livro) antes de deletar
    log_rows = run_select(
        """
        SELECT rl.book_id, rl.book_title, rl.date, rl.pages_read, rl.cycle,
               b.current_cycle, b.is_rereading, b.total_pages, b.reread_count
        FROM reading_logs rl
        LEFT JOIN books b ON b.id = rl.book_id
        WHERE rl.id = %(log_id)s
        """,
        {"log_id": log_id},
    )
    if not log_rows:
        return f"❌ Log de leitura '{log_id}' não encontrado."

    log = log_rows[0]
    book_id = log.get("book_id")
    log_cycle = int(log.get("cycle") or 1)
    book_cycle = int(log.get("current_cycle") or 1)
    was_rereading = bool(log.get("is_rereading") or False)
    total_pages = log.get("total_pages")

    # Hard delete: remove permanentemente o registro
    run_dml("DELETE FROM reading_logs WHERE id = %(log_id)s", {"log_id": log_id})

    # Se apagou o log final de uma releitura recém-concluída, reverte a conclusão
    if book_id and log_cycle == book_cycle and book_cycle > 1 and not was_rereading and total_pages:
        pos_rows = run_select(
            "SELECT COALESCE(MAX(page_end), 0) AS pos FROM reading_logs WHERE book_id = %(b)s AND cycle = %(c)s",
            {"b": book_id, "c": book_cycle},
        )
        new_pos = int((pos_rows[0]["pos"] if pos_rows else 0) or 0)
        if new_pos < int(total_pages):
            run_dml(
                """
                UPDATE books
                SET is_rereading = TRUE,
                    reread_count = GREATEST(0, reread_count - 1),
                    reread_dates = CASE WHEN COALESCE(array_length(reread_dates, 1), 0) > 0
                                        THEN reread_dates[1:array_length(reread_dates, 1) - 1]
                                        ELSE reread_dates END,
                    updated_at = %(now)s
                WHERE id = %(b)s
                """,
                {"now": _now(), "b": book_id},
            )

    # A posição do livro mudou: carimba e leva a nova posição ao MyAnimeList (best-effort).
    if book_id:
        _after_local_change(book_id)

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    return (
        f"🗑️ Log removido: <b>{log['book_title']}</b> — "
        f"{log['date']} · {log['pages_read']} páginas."
    )


def get_book_by_id(book_id: str) -> dict | None:
    """Busca um livro pelo ID exato — usado pelo coordinator para re-exibir o menu."""
    sql = "SELECT * FROM books WHERE id = %(book_id)s AND deleted = FALSE"
    rows = run_select(sql, {"book_id": book_id})
    return rows[0] if rows else None


def update_book_by_id(
    book_id: str,
    status: str | None = None,
    rating: float | None = None,
    notes: str | None = None,
    date_finished: str | None = None,
    date_started: str | None = None,
) -> None:
    """
    Atualiza campos específicos de um livro pelo ID exato.
    Usado pelo coordinator ao processar callbacks de botões inline —
    não é exposto como tool do agente, só importado diretamente.
    Só atualiza os campos que não forem None.
    """
    sets: list[str] = []
    params: dict = {
        "book_id": book_id,
        "now":     _now(),
    }

    # Adiciona cada campo apenas se foi fornecido
    if status is not None:
        sets.append("status = %(status)s")
        params["status"] = status
        # Data de abandono acompanha o status (mesma regra de _status_set_sql):
        # grava ao abandonar, apaga ao sair de 'abandonado'.
        sets.append(
            "date_abandoned = CASE WHEN %(status)s = 'abandonado' "
            "THEN COALESCE(date_abandoned, %(today)s::date) ELSE NULL END"
        )
        params["today"] = str(_today())
        # Se marcando como lido, garante que date_started não fique nulo
        if status == "lido" and date_finished is None:
            date_finished = str(_today())

    if rating is not None:
        sets.append("rating = %(rating)s")
        params["rating"] = rating

    if notes is not None:
        # CASE WHEN preserva notas anteriores, separando com quebra de linha
        sets.append("notes = CASE WHEN notes IS NULL THEN %(notes)s ELSE notes || E'\\n' || %(notes)s END")
        params["notes"] = notes

    if date_finished is not None:
        sets.append("date_finished = %(date_finished)s")
        params["date_finished"] = date_finished

    if date_started is not None:
        sets.append("date_started = %(date_started)s")
        params["date_started"] = date_started

    if not sets:
        return  # Nada para atualizar

    sets.append("updated_at = %(now)s")
    sql = f"UPDATE books SET {', '.join(sets)} WHERE id = %(book_id)s"
    run_dml(sql, params)

    # Carimba a mudança local e leva status/nota ao MyAnimeList (best-effort).
    _after_local_change(book_id)

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass


def update_book_metadata_by_id(
    book_id: str,
    title: str | None = None,
    author: str | None = None,
    cover_url: str | None = None,
    total_pages: int | None = None,
    genre: str | None = None,
    published_year: int | None = None,
    isbn: str | None = None,
    language: str | None = None,
    description: str | None = None,
    notes: str | None = None,
    store_url: str | None = None,
    price: float | None = None,
    rating: float | None = None,
    date_started: str | None = None,
    date_finished: str | None = None,
    clear: list[str] | None = None,
    format: str | None = None,
    progress_unit: str | None = None,
    allow_unit_change: bool = False,
    first_unit: int | None = None,
) -> str:
    """Atualiza campos de metadados de um livro pelo ID exato.

    Recebe apenas os campos que devem ser sobrescritos — campos com valor None
    são ignorados e permanecem inalterados no banco. Para APAGAR um campo opcional
    (ex.: tirar a nota ou o link da loja), passe o nome dele em `clear`.
    Sempre atualiza `updated_at` para o momento da chamada.

    Diferente de `update_book_by_id`, esta função trata campos de metadados
    bibliográficos (título, autor, capa, páginas, gênero, ano, ISBN, idioma,
    descrição) e anotações pessoais do leitor.

    Args:
        book_id: UUID do livro na tabela `books` (campo `id`).
        title: Novo título do livro.
        author: Autor(es) separados por vírgula.
        cover_url: URL da imagem de capa.
        total_pages: Total de páginas da edição física do usuário.
        genre: Gênero(s) separados por vírgula.
        published_year: Ano de publicação (inteiro).
        isbn: ISBN-13 (preferido) ou ISBN-10 como fallback.
        language: Código do idioma (ex.: "pt", "en").
        description: Sinopse do livro (recomendado truncar em 500 chars).
        notes: Anotações pessoais / resenha (sobrescreve o valor anterior).
        store_url: URL do anúncio na loja (Amazon, Estante Virtual, etc.).
        price: Preço visto na loja (principalmente wishlist).
        rating: Avaliação pessoal de 0.5 a 5.0, em passos de 0.5.
        date_started: Data de início da leitura no formato YYYY-MM-DD.
        date_finished: Data de conclusão no formato YYYY-MM-DD.
        clear: Campos a gravar como NULL. Só aceita os de `_CLEARABLE_FIELDS`
            (o título, por exemplo, nunca pode ficar vazio).
        format: Formato do livro (``fisico``, ``ebook``, ``audiobook`` ou ``quadrinho``).
            Trocar o formato nunca mexe na unidade — ela é escolhida à parte.
        progress_unit: Unidade do progresso (``pages``, ``chapters`` ou ``volumes``). Com sessões de
            leitura, só muda se ``allow_unit_change`` for True (os números antigos mudariam de sentido).
        allow_unit_change: Confirma a troca de unidade de um livro que já tem sessões.
        first_unit: Capítulo/volume em que o livro começa (inteiro >= 1), para mangás de numeração
            contínua entre volumes. Ignorado (volta a 1) quando a unidade é páginas.

    Returns:
        Mensagem de confirmação em caso de sucesso, ou mensagem de erro
        descrevendo o que falhou.

    Example:
        >>> update_book_metadata_by_id("uuid-aqui", title="Duna", total_pages=896)
        "✅ Livro atualizado com sucesso."
    """
    # Lista de cláusulas SET que serão inseridas no UPDATE (ex.: "title = %(title)s")
    sets: list[str] = []

    # Parâmetros obrigatórios presentes em toda execução:
    # - book_id: identifica qual linha será atualizada (cláusula WHERE)
    # - now: timestamp atual para preencher updated_at
    params: dict = {
        "book_id": book_id,
        "now":     _now(),
    }

    # Para cada campo de metadados, só adicionamos ao SET se o valor foi fornecido.
    # Isso evita sobrescrever dados existentes com None acidentalmente.

    if format is not None:
        fmt = format.strip().lower()
        if fmt not in VALID_FORMATS:
            return f"Formato inválido: <b>{format}</b>. Use: {', '.join(VALID_FORMATS)}."
        sets.append("format = %(format)s")
        params["format"] = fmt

    if progress_unit is not None:
        unidade_nova = progress_unit.strip().lower()
        if unidade_nova not in VALID_UNITS:
            return f"Unidade inválida: <b>{progress_unit}</b>. Use: {', '.join(VALID_UNITS)}."
        atual = run_select(
            "SELECT progress_unit FROM books WHERE id = %(id)s AND deleted = FALSE", {"id": book_id}
        )
        # Só é mudança de verdade se a unidade nova difere da gravada — repetir a mesma é inofensivo.
        if atual and atual[0]["progress_unit"] != unidade_nova:
            # Com sessões, só troca se quem chamou confirmou (allow_unit_change): os números antigos
            # são mantidos e passam a ser lidos na unidade nova.
            if _book_has_logs(book_id) and not allow_unit_change:
                return _UNIT_LOCKED_ERROR
            sets.append("progress_unit = %(progress_unit)s")
            params["progress_unit"] = unidade_nova

    # ── Capítulo/volume inicial ───────────────────────────────────────────────
    # Vale só para capítulos e volumes; em páginas o livro sempre começa do zero (first_unit = 1).
    erro_inicio = _check_first_unit(first_unit)
    if erro_inicio:
        return erro_inicio
    if first_unit is not None or "progress_unit" in params:
        unidade_efetiva = params.get("progress_unit")
        if unidade_efetiva is None:
            # A unidade não mudou agora: vale a que está gravada.
            gravada = run_select(
                "SELECT progress_unit FROM books WHERE id = %(id)s AND deleted = FALSE", {"id": book_id}
            )
            unidade_efetiva = normalize_unit(gravada[0]["progress_unit"]) if gravada else DEFAULT_UNIT
        if unidade_efetiva == "pages":
            # Trocar para páginas (ou editar um livro em páginas) zera o capítulo inicial.
            sets.append("first_unit = 1")
        elif first_unit is not None:
            sets.append("first_unit = %(first_unit)s")
            params["first_unit"] = first_unit

    if title is not None:
        sets.append("title = %(title)s")
        params["title"] = title

    if author is not None:
        sets.append("author = %(author)s")
        params["author"] = author

    if cover_url is not None:
        sets.append("cover_url = %(cover_url)s")
        params["cover_url"] = cover_url

    if total_pages is not None:
        sets.append("total_pages = %(total_pages)s")
        params["total_pages"] = total_pages

    if genre is not None:
        sets.append("genre = %(genre)s")
        params["genre"] = genre

    if published_year is not None:
        sets.append("published_year = %(published_year)s")
        params["published_year"] = published_year

    if isbn is not None:
        sets.append("isbn = %(isbn)s")
        params["isbn"] = isbn

    if language is not None:
        sets.append("language = %(language)s")
        params["language"] = language

    if description is not None:
        sets.append("description = %(description)s")
        params["description"] = description

    if notes is not None:
        # Sobrescreve por completo o valor anterior (diferente de update_book_by_id que appenda)
        sets.append("notes = %(notes)s")
        params["notes"] = notes

    if store_url is not None:
        sets.append("store_url = %(store_url)s")
        params["store_url"] = store_url

    if price is not None:
        sets.append("price = %(price)s")
        params["price"] = price

    if rating is not None:
        # Valida o intervalo antes de gravar (mesmo critério de finish_book)
        erro = _rating_error(rating)
        if erro:
            return erro
        sets.append("rating = %(rating)s")
        params["rating"] = rating

    if date_started is not None:
        sets.append("date_started = %(date_started)s")
        params["date_started"] = date_started

    if date_finished is not None:
        sets.append("date_finished = %(date_finished)s")
        params["date_finished"] = date_finished

    # Campos a apagar (NULL). O nome vem de uma lista fixa — nunca entra texto do usuário no SQL.
    for field in clear or []:
        if field not in _CLEARABLE_FIELDS:
            return f"❌ Campo que não pode ser apagado: {field}."
        sets.append(f"{field} = NULL")

    # Se nenhum campo foi fornecido, não há nada a atualizar — retorna feedback claro
    if not sets:
        return "⚠️ Nenhum campo para atualizar foi informado."

    # Sempre atualiza updated_at para registrar o momento da modificação
    sets.append("updated_at = %(now)s")

    # Monta a query UPDATE com os campos dinâmicos e executa no PostgreSQL
    sql = f"UPDATE books SET {', '.join(sets)} WHERE id = %(book_id)s"

    try:
        # run_dml retorna o número de linhas afetadas — 0 significa que o ID não existe
        affected = run_dml(sql, params)
    except Exception as e:
        # Captura erros de rede, permissão ou SQL e retorna mensagem legível ao agente
        return f"❌ Erro ao atualizar metadados: {e}"

    # Se nenhuma linha foi afetada, o book_id informado não existe na tabela
    if affected == 0:
        return f"❌ Livro com ID '{book_id}' não encontrado."

    # Mudou a nota (ou a unidade/total, que alteram o que vai ao MAL): carimba e propaga (best-effort).
    if rating is not None or "rating" in (clear or []) or "progress_unit" in params:
        _after_local_change(book_id)       # já reflete a resenha na nota (_push_note)
    elif notes is not None or "notes" in (clear or []):
        # Resenha mexida pelo "Editar livro": sem isto a nota do Caderno ficava com o texto velho e o próximo save
        # dela sobrescrevia a resenha nova no livro. Só a nota — nada vai ao MyAnimeList por causa de texto.
        _push_note(book_id)

    # Espelho Calendar Hub → Google Calendar (spec 069) — reconcilia "Frieren — Livros"
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass

    return "✅ Livro atualizado com sucesso."


# ═══════════════════════════════════════════════════════════════════════════
# Coração, vitrine de favoritos e "Desfazer" (spec 073 — webapp)
# Retornam dicts {"status": "ok"|"error"} como as funções de estantes.
# ═══════════════════════════════════════════════════════════════════════════

# Tamanho máximo da vitrine de favoritos da tela Início.
MAX_FAVORITES = 4


def set_book_like(book_id: str, liked: bool) -> dict:
    """Marcar ou desmarcar o coração ("Curti") de um livro.

    Args:
        book_id: UUID do livro.
        liked: True para curtir, False para tirar o coração.

    Returns:
        {"status": "ok", "liked": bool} ou {"status": "error", "message": ...}.
    """
    affected = run_dml(
        "UPDATE books SET liked = %(liked)s, updated_at = %(now)s WHERE id = %(id)s AND deleted = FALSE",
        {"liked": liked, "now": _now(), "id": book_id},
    )
    if affected == 0:
        return {"status": "error", "message": "Livro não encontrado."}
    return {"status": "ok", "liked": liked}


def get_book_favorites() -> dict:
    """Listar a vitrine de favoritos na ordem escolhida.

    Returns:
        {"status": "ok", "favorites": [{id, title, author, cover_url, position}]}.
    """
    rows = run_select(
        """
        SELECT b.id, b.title, b.author, b.cover_url, f.position
          FROM book_favorites f JOIN books b ON b.id = f.book_id
         WHERE b.deleted = FALSE
         ORDER BY f.position
        """
    )
    return {"status": "ok", "favorites": rows}


def set_book_favorites(ids: list[str]) -> dict:
    """Substituir a vitrine de favoritos inteira (no máximo 4 livros, na ordem dada).

    Apaga tudo e reinsere numa única transação: ou a vitrine nova entra inteira, ou nada muda.

    Args:
        ids: IDs dos livros na ordem desejada (posição 0, 1, 2, 3). Lista vazia esvazia a vitrine.

    Returns:
        A vitrine nova (mesmo formato de `get_book_favorites`), ou {"status": "error", ...}.
    """
    if len(ids) > MAX_FAVORITES:
        return {"status": "error", "message": f"A vitrine aceita no máximo {MAX_FAVORITES} livros."}
    if len(set(ids)) != len(ids):
        return {"status": "error", "message": "O mesmo livro apareceu duas vezes na vitrine."}

    if ids:
        found = run_select(
            "SELECT id FROM books WHERE id = ANY(%(ids)s) AND deleted = FALSE",
            {"ids": ids},
        )
        if len(found) != len(ids):
            return {"status": "error", "message": "Algum livro da vitrine não foi encontrado."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM book_favorites")
            for pos, book_id in enumerate(ids):
                cur.execute(
                    "INSERT INTO book_favorites (book_id, position) VALUES (%(id)s, %(pos)s)",
                    {"id": book_id, "pos": pos},
                )
    return get_book_favorites()


def restore_book(book_id: str) -> dict:
    """Desfazer a exclusão de um livro (o soft delete só marcou `deleted = TRUE`).

    Args:
        book_id: UUID do livro excluído.

    Returns:
        {"status": "ok"} ou {"status": "error", "message": ...}.
    """
    affected = run_dml(
        "UPDATE books SET deleted = FALSE, updated_at = %(now)s WHERE id = %(id)s AND deleted = TRUE",
        {"now": _now(), "id": book_id},
    )
    if affected == 0:
        return {"status": "error", "message": "Livro não encontrado entre os excluídos."}
    # Excluir tirou o mangá da lista do MyAnimeList: devolve também lá, com situação, nota e posição.
    _after_local_change(book_id, undo=True)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {"status": "ok"}


def restore_deleted_book(book_query: str) -> str:
    """Traz de volta ao catálogo um livro apagado com delete_book, com sessões, nota, estantes e marcações.

    Use quando o usuário se arrepender de apagar um livro. Se mais de um livro apagado combinar com o título, nada é
    restaurado: a resposta lista as opções com o ID, e basta chamar de novo passando o ID escolhido pelo usuário.

    Args:
        book_query: Título (inteiro ou parte) do livro apagado, ou o ID dele.

    Returns:
        Confirmação com o título, a lista de opções, ou aviso de que não há livro apagado com esse título.
    """
    rows = run_select(
        f"""
        SELECT id, title, author, to_char(updated_at AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY') AS day
          FROM books
         WHERE deleted = TRUE AND (id = %(id)s OR {_norm_sql_col("title")} LIKE %(like)s)
         ORDER BY updated_at DESC
        """,
        {"id": book_query.strip(), "like": f"%{_norm(book_query)}%"},
    )
    # O título exato (ou o ID) ganha do parecido: "Duna" não fica em dúvida com "Duna: Messias".
    exact = [r for r in rows if r["id"] == book_query.strip() or _norm(r["title"]) == _norm(book_query)]
    found = exact or rows
    if not found:
        return f"Nenhum livro apagado combina com '<b>{book_query}</b>'."
    if len(found) > 1:
        options = "\n".join(
            f"• <b>{r['title']}</b> — {r['author'] or 'autor desconhecido'}, apagado em {r['day']} (ID {r['id']})" for r in found[:5]
        )
        return f"Há mais de um livro apagado com esse título. Qual deles?\n{options}"
    result = restore_book(found[0]["id"])
    if result["status"] == "error":
        return f"❌ {result['message']}"
    return f"↩️ <b>{found[0]['title']}</b> voltou ao catálogo."


def restore_reading_log(
    book_id: str,
    log_id: str,
    log_date: str,
    page_start: int | None,
    page_end: int | None,
    pages_read: int | None,
    session_notes: str | None = None,
    cycle: int = 1,
    is_reread: bool = False,
) -> dict:
    """Desfazer a exclusão de uma sessão de leitura, regravando-a exatamente como era.

    A sessão é apagada de verdade (hard delete), então o "Desfazer" do webapp guarda a linha
    inteira e a devolve aqui, com o mesmo ID.
    """
    book = get_book_by_id(book_id)
    if book is None:
        return {"status": "error", "message": "Livro não encontrado."}
    exists = run_select("SELECT 1 FROM reading_logs WHERE id = %(id)s", {"id": log_id})
    if exists:
        return {"status": "error", "message": "Essa sessão já existe."}
    run_dml(
        """
        INSERT INTO reading_logs (id, book_id, book_title, date, page_start, page_end, pages_read,
                                  session_notes, cycle, is_reread, created_at)
        VALUES (%(id)s, %(book_id)s, %(title)s, %(date)s, %(start)s, %(end)s, %(read)s, %(notes)s, %(cycle)s, %(rr)s, %(now)s)
        """,
        {"id": log_id, "book_id": book_id, "title": book["title"], "date": log_date,
         "start": page_start, "end": page_end, "read": pages_read, "notes": session_notes,
         "cycle": cycle, "rr": bool(is_reread or cycle > 1), "now": _now()},
    )
    if cycle > 1 and book.get("is_rereading") and book.get("total_pages") and page_end and page_end >= int(book["total_pages"]):
        run_dml(
            """
            UPDATE books
            SET is_rereading = FALSE,
                reread_count = reread_count + 1,
                reread_dates = array_append(reread_dates, %(d)s::date),
                updated_at = %(now)s
            WHERE id = %(id)s
            """,
            {"d": log_date, "now": _now(), "id": book_id},
        )
    _after_local_change(book_id)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {"status": "ok"}


# ═══════════════════════════════════════════════════════════════════════════
# Estantes de livros
# ═══════════════════════════════════════════════════════════════════════════

def get_shelves() -> dict:
    """Retorna todas as estantes com contagem de livros em cada uma.

    Returns:
        dict com status e lista de estantes (id, name, description, accent, book_count).
    """
    # Faz LEFT JOIN com book_shelves para contar livros sem excluir estantes vazias
    rows = run_select("""
        SELECT s.id::text, s.name, s.description, s.accent,
               COUNT(bs.book_id)::int AS book_count
        FROM shelves s
        LEFT JOIN book_shelves bs ON bs.shelf_id = s.id
        GROUP BY s.id, s.name, s.description, s.accent
        ORDER BY s.name
    """)
    return {"status": "ok", "shelves": rows}


def create_shelf(name: str, description: str = "", accent: str = "oklch(0.58 0.085 195)") -> dict:
    """Cria uma nova estante.

    Args:
        name: Nome da estante.
        description: Descrição opcional.
        accent: Cor oklch da estante (ex: 'oklch(0.58 0.06 160)').

    Returns:
        dict com status e id da estante criada.
    """
    # Insere a estante e retorna o UUID gerado pelo PostgreSQL
    rows = run_select(
        "INSERT INTO shelves(name, description, accent) VALUES(%s, %s, %s) RETURNING id::text",
        [name, description, accent]
    )
    return {"status": "ok", "id": rows[0]["id"]}


def update_shelf(shelf_id: str, name: str = None, description: str = None, accent: str = None) -> dict:
    """Atualiza campos de uma estante.

    Args:
        shelf_id: UUID da estante.
        name: Novo nome (opcional).
        description: Nova descrição (opcional).
        accent: Nova cor oklch (opcional).

    Returns:
        dict com status e mensagem.
    """
    # Monta a lista de cláusulas SET dinamicamente — só inclui campos fornecidos
    updates = []
    params = []
    if name is not None:
        updates.append("name = %s")
        params.append(name)
    if description is not None:
        updates.append("description = %s")
        params.append(description)
    if accent is not None:
        updates.append("accent = %s")
        params.append(accent)
    if not updates:
        return {"status": "error", "message": "Nenhum campo fornecido para atualizar."}
    # O shelf_id vai como último parâmetro para o WHERE
    params.append(shelf_id)
    run_dml(f"UPDATE shelves SET {', '.join(updates)} WHERE id = %s::uuid", params)
    return {"status": "ok", "message": "Estante atualizada com sucesso."}


def delete_shelf(shelf_id: str) -> dict:
    """Remove uma estante (e seus vínculos com livros via CASCADE).

    Args:
        shelf_id: UUID da estante.

    Returns:
        dict com status e mensagem.
    """
    # CASCADE no book_shelves cuida de apagar os vínculos automaticamente
    affected = [r["book_id"] for r in run_select("SELECT book_id FROM book_shelves WHERE shelf_id = %s::uuid", [shelf_id])]
    run_dml("DELETE FROM shelves WHERE id = %s::uuid", [shelf_id])
    for bid in affected:
        _push_note(bid)
    return {"status": "ok", "message": "Estante removida com sucesso."}


def add_book_to_shelf(book_id: str, shelf_id: str) -> dict:
    """Adiciona um livro a uma estante (idempotente — ON CONFLICT DO NOTHING).

    Args:
        book_id: UUID do livro.
        shelf_id: UUID da estante.

    Returns:
        dict com status e mensagem.
    """
    # ON CONFLICT DO NOTHING evita erro se o vínculo já existir
    run_dml(
        "INSERT INTO book_shelves(book_id, shelf_id) VALUES(%s, %s::uuid) ON CONFLICT DO NOTHING",
        [book_id, shelf_id]
    )
    _push_note(book_id)
    return {"status": "ok", "message": "Livro adicionado à estante."}


def remove_book_from_shelf(book_id: str, shelf_id: str) -> dict:
    """Remove um livro de uma estante.

    Args:
        book_id: UUID do livro.
        shelf_id: UUID da estante.

    Returns:
        dict com status e mensagem.
    """
    run_dml(
        "DELETE FROM book_shelves WHERE book_id = %s AND shelf_id = %s::uuid",
        [book_id, shelf_id]
    )
    _push_note(book_id)
    return {"status": "ok", "message": "Livro removido da estante."}


# ═══════════════════════════════════════════════════════════════════════════
# Marcações coloridas por livro (book_bullets)
# ═══════════════════════════════════════════════════════════════════════════

# Cores válidas para uma marcação. Qualquer valor fora dessa lista é rejeitado
# (o CHECK do banco também protege, mas validamos antes para dar erro amigável).
BULLET_COLORS = ["rosa", "amarelo", "verde", "azul", "laranja"]


def list_book_bullets(book_id: str) -> dict:
    """Lista todas as marcações de um livro, ordenadas por posição.

    Args:
        book_id: UUID do livro.

    Returns:
        dict com status e lista de marcações (id, content, color, page_number, position).
    """
    rows = run_select("""
        SELECT id, book_id, content, color, page_number, position,
               created_at::text AS created_at
        FROM book_bullets
        WHERE book_id = %s
        ORDER BY position ASC, created_at ASC
    """, [book_id])
    return {"status": "ok", "bullets": rows}


def create_book_bullet(
    book_id: str,
    content: str,
    color: str,
    page_number: int | None = None,
    position: int | None = None,
) -> dict:
    """Cria uma marcação para um livro.

    Args:
        book_id: UUID do livro.
        content: Texto da marcação (não pode ser vazio).
        color: Uma das cores válidas (rosa, amarelo, verde, azul, laranja).
        page_number: Número da página de referência (opcional).
        position: Lugar na lista. Só o Desfazer da exclusão informa; sem ele, a marcação vai para o fim.

    Returns:
        dict com status e a marcação criada (ou mensagem de erro).
    """
    # Valida o conteúdo — marcação vazia não faz sentido
    if not content or not content.strip():
        return {"status": "error", "message": "A marcação não pode ser vazia."}

    # Valida a cor contra a lista permitida (espelha o CHECK do banco)
    if color not in BULLET_COLORS:
        return {"status": "error", "message": f"Cor inválida. Use uma de: {', '.join(BULLET_COLORS)}."}

    # Confirma que o livro existe e não foi removido antes de anexar a marcação
    book = run_select("SELECT id FROM books WHERE id = %s AND deleted = FALSE", [book_id])
    if not book:
        return {"status": "error", "message": f"Livro com ID '{book_id}' não encontrado."}

    bullet_id = str(uuid.uuid4())
    # position = MAX+1 do livro (0 se for a primeira marcação) — ordenação estável
    pos_row = run_select(
        "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM book_bullets WHERE book_id = %s",
        [book_id],
    )
    next_pos = pos_row[0]["next_pos"] if position is None else position

    rows = run_select("""
        INSERT INTO book_bullets(id, book_id, content, color, page_number, position)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id, book_id, content, color, page_number, position,
                  created_at::text AS created_at
    """, [bullet_id, book_id, content.strip(), color, page_number, next_pos])
    _push_note(book_id)
    return {"status": "ok", "bullet": rows[0]}


def update_book_bullet(
    bullet_id: str,
    content: str | None = None,
    color: str | None = None,
    page_number: int | None = None,
    clear_page: bool = False,
) -> dict:
    """Atualiza uma marcação existente (só os campos informados).

    Args:
        bullet_id: UUID da marcação.
        content: Novo texto (opcional).
        color: Nova cor (opcional; deve ser válida).
        page_number: Novo número de página (opcional).
        clear_page: True tira a página (None em `page_number` quer dizer "não mexer").

    Returns:
        dict com status e a marcação atualizada (ou mensagem de erro).
    """
    updates = []
    params = []

    if content is not None:
        if not content.strip():
            return {"status": "error", "message": "A marcação não pode ser vazia."}
        updates.append("content = %s")
        params.append(content.strip())

    if color is not None:
        if color not in BULLET_COLORS:
            return {"status": "error", "message": f"Cor inválida. Use uma de: {', '.join(BULLET_COLORS)}."}
        updates.append("color = %s")
        params.append(color)

    if page_number is not None:
        updates.append("page_number = %s")
        params.append(page_number)
    elif clear_page:
        updates.append("page_number = NULL")

    if not updates:
        return {"status": "error", "message": "Nenhum campo fornecido para atualizar."}

    # Sempre atualiza updated_at; bullet_id vai por último para o WHERE
    updates.append("updated_at = NOW()")
    params.append(bullet_id)

    rows = run_select(f"""
        UPDATE book_bullets SET {', '.join(updates)}
        WHERE id = %s
        RETURNING id, book_id, content, color, page_number, position,
                  created_at::text AS created_at
    """, params)
    if not rows:
        return {"status": "error", "message": f"Marcação com ID '{bullet_id}' não encontrada."}
    _push_note(rows[0]["book_id"])
    return {"status": "ok", "bullet": rows[0]}


def delete_book_bullet(bullet_id: str) -> dict:
    """Remove uma marcação pelo ID.

    Args:
        bullet_id: UUID da marcação.

    Returns:
        dict com status e mensagem.
    """
    old = run_select("SELECT book_id, content FROM book_bullets WHERE id = %s", [bullet_id])
    run_dml("DELETE FROM book_bullets WHERE id = %s", [bullet_id])
    if old:
        try:
            from agents.frieren.notes_bridge import forget_quote
            forget_quote(old[0]["book_id"], old[0]["content"], quote_id=bullet_id)
        except Exception:
            pass
    return {"status": "ok", "message": "Marcação removida."}


# ═══════════════════════════════════════════════════════════════════════════
# Feed de atividade global e heatmap
# ═══════════════════════════════════════════════════════════════════════════

def get_activity_feed(limit: int = 50) -> dict:
    """Retorna as entradas mais recentes do diário de leitura (todos os livros).

    Infere o tipo de cada entrada:
    - 'started': primeiro log de um livro (page_start <= 1)
    - 'finished': livro concluído (finished_at bate com a data do log)
    - 'progress': demais logs

    Args:
        limit: Número máximo de entradas a retornar.

    Returns:
        dict com status e lista de ActivityEntry.
    """
    # CASE classifica cada log automaticamente sem campo extra no banco
    rows = run_select("""
        SELECT
            rl.id::text,
            rl.date::text AS date,
            rl.book_id AS book_id,
            b.title,
            b.author,
            rl.pages_read AS pages,
            rl.page_end AS page,
            rl.cycle,
            rl.is_reread,
            b.progress_unit AS unit,
            rl.session_notes AS note,
            b.rating,
            CASE
                WHEN (b.date_finished IS NOT NULL AND b.date_finished = rl.date AND rl.cycle = 1)
                     OR (rl.is_reread = TRUE AND rl.date = ANY(b.reread_dates)) THEN 'finished'
                WHEN rl.page_start <= 1 THEN 'started'
                ELSE 'progress'
            END AS type
        FROM reading_logs rl
        JOIN books b ON b.id = rl.book_id
        WHERE b.deleted = FALSE
        ORDER BY rl.date DESC, rl.created_at DESC
        LIMIT %s
    """, [limit])
    return {"status": "ok", "activity": rows}


def get_heatmap_data(year: int = None) -> dict:
    """Retorna o total de páginas lidas por dia para o heatmap de leitura.

    Agrega reading_logs por data. Se year for especificado, filtra pelo ano.

    Args:
        year: Ano para filtrar (ex: 2026). Se None, retorna todos os registros.

    Returns:
        dict com status e lista de {date: YYYY-MM-DD, pages: int}.

    Example:
        >>> get_heatmap_data(2026)
        {"status": "ok", "heatmap": [{"date": "2026-01-01", "pages": 42}, ...]}
    """
    if year:
        # Filtra pelo ano informado via EXTRACT para evitar conversão de string
        rows = run_select("""
            -- só livros contados em páginas somam: capítulos/volumes não são a mesma régua
            SELECT rl.date::text AS date,
                   COALESCE(SUM(CASE WHEN b.progress_unit = 'pages' THEN rl.pages_read ELSE 0 END), 0)::int AS pages
            FROM reading_logs rl
            JOIN books b ON b.id = rl.book_id
            WHERE b.deleted = FALSE AND EXTRACT(YEAR FROM rl.date) = %s
            GROUP BY rl.date
            ORDER BY rl.date
        """, [year])
    else:
        # Sem filtro de ano — retorna todos os registros históricos
        rows = run_select("""
            -- só livros contados em páginas somam: capítulos/volumes não são a mesma régua
            SELECT rl.date::text AS date,
                   COALESCE(SUM(CASE WHEN b.progress_unit = 'pages' THEN rl.pages_read ELSE 0 END), 0)::int AS pages
            FROM reading_logs rl
            JOIN books b ON b.id = rl.book_id
            WHERE b.deleted = FALSE
            GROUP BY rl.date
            ORDER BY rl.date
        """)
    return {"status": "ok", "heatmap": rows}


# ═══════════════════════════════════════════════════════════════════════════
# Sincronização de mangás com o MyAnimeList
# A lógica vive em agents/frieren/mal_sync.py; aqui ficam só as tools expostas ao agente/webapp.
# ═══════════════════════════════════════════════════════════════════════════

def sync_mal_manga(full: bool = False) -> str:
    """Sincroniza os mangás da Frieren com a lista de mangás do MyAnimeList (pull).

    Traz para a Frieren o que mudou no MyAnimeList: mangás novos viram livros (Mangá/HQ, contados em
    capítulos), e nos que já existem o progresso avança, e status/nota seguem a mudança mais recente.
    O envio no sentido contrário (Frieren → MyAnimeList) é automático a cada leitura registrada.

    Args:
        full: Se True, processa a lista inteira (primeira importação ou correção); por padrão só o que
            mudou desde o último sync.

    Returns:
        Resumo em HTML: quantos mangás foram criados, atualizados e pulados, e erros, se houver.
    """
    try:
        from agents.frieren.mal_sync import sync_manga_mal
        r = sync_manga_mal(full=full)
    except Exception as exc:
        return f"❌ Não consegui sincronizar com o MyAnimeList: {exc}"
    if not r["ok"]:
        return "❌ O MyAnimeList não respondeu agora. Tente de novo em instantes."
    erros = f"\n⚠️ {len(r['errors'])} entrada(s) com erro (veja o log)." if r["errors"] else ""
    return (
        f"🔄 MyAnimeList (mangás) — {r['mal_entries_fetched']} verificados: "
        f"<b>{r['created']}</b> novos, <b>{r['updated']}</b> atualizados, {r['skipped']} sem mudança.{erros}"
    )


def link_book_to_mal(book_query: str, mal_manga_id: int) -> str:
    """Vincula um livro já cadastrado a um mangá do MyAnimeList (para sincronizar os dois).

    Use quando o livro já existe na Frieren e você quer espelhá-lo com a lista do MyAnimeList em vez de
    deixar o sync criar um livro novo. O ID é o número da URL do mangá (myanimelist.net/manga/<ID>).
    Livros de volume avulso (capítulo inicial maior que 1) não devem ser vinculados: o MyAnimeList
    conta a série inteira.

    Args:
        book_query: Título (ou parte) do livro na Frieren.
        mal_manga_id: ID da série no MyAnimeList.

    Returns:
        Mensagem HTML de confirmação ou de erro.
    """
    if not isinstance(mal_manga_id, int) or mal_manga_id <= 0:
        return f"ID do MyAnimeList inválido: <b>{mal_manga_id}</b>."
    book = _find_book_by_query(book_query)
    if book is None:
        return f"Nenhum livro encontrado para '<b>{book_query}</b>'."
    outro = run_select(
        "SELECT title FROM books WHERE mal_manga_id = %(m)s AND id <> %(id)s AND deleted = FALSE",
        {"m": mal_manga_id, "id": book["id"]},
    )
    if outro:
        return f"O mangá {mal_manga_id} do MyAnimeList já está vinculado a <b>{outro[0]['title']}</b>."
    run_dml("UPDATE books SET mal_manga_id = %(m)s, updated_at = %(now)s WHERE id = %(id)s",
            {"m": mal_manga_id, "now": _now(), "id": book["id"]})
    return (
        f"<b>{book['title']}</b> vinculado ao mangá {mal_manga_id} do MyAnimeList. "
        "No próximo sync os dois lados se alinham."
    )
