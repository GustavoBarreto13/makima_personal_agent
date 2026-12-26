"""Motor PURO de caminhos do Caderno (sem banco, sem rede): normalização, pastas e nomes de arquivo.

O caminho (``Pasta/Sub/Título.md``) é a identidade da nota no espelho Git/Obsidian, então tudo aqui
precisa ser determinístico e seguro (nada de ``..``, barra invertida ou caractere de controle).

Usage:
    >>> safe_filename('Cálculo: limites / 1')
    'Cálculo- limites - 1'
    >>> unique_path({'inbox/ideias.md'}, 'Inbox/Ideias.md')
    'Inbox/Ideias (2).md'
"""

from __future__ import annotations

import re
import unicodedata

# Limites pensados para o Windows/Obsidian (caminho total e nome do arquivo) — o vault é espelhado no Git.
MAX_PATH = 240
MAX_FILENAME = 120
# Caracteres que o Windows não aceita em nome de arquivo (e controles); viram "-" ou invalidam o nome.
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# Nomes reservados do Windows (CON, NUL, COM1…): um arquivo com esse nome quebra o vault no Obsidian.
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def normalize(text: str) -> str:
    """Minúsculo e sem acento (chave de busca e de comparação por título)."""
    # NFD separa a letra do acento; descartar as marcas combinantes deixa só a letra base.
    decomposed = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


def fold_preserving(text: str) -> str:
    """Como ``normalize``, mas com o MESMO comprimento do texto (para achar a posição do trecho)."""
    # Letra a letra para manter o comprimento: ``normalize`` pode encurtar o texto e deslocar as posições.
    out = []
    for c in text:
        base = unicodedata.normalize("NFD", c)[:1]
        out.append(base.lower() if base else c.lower())
    return "".join(out)


def safe_filename(title: str, max_len: int = MAX_FILENAME) -> str:
    """Nome de arquivo (sem ``.md``) a partir do título: caracteres proibidos viram ``-``."""
    # Ponto e espaço no fim também não valem no Windows, por isso o ``strip(" .")``.
    name = _FORBIDDEN.sub("-", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name[:max_len].strip(" .")
    if not name:
        return "Sem título"
    # Reservado ganha "_" no fim em vez de ser recusado: o título continua legível.
    if name.lower() in _RESERVED:
        name = f"{name}_"
    return name


# Assunto de saúde e outros que não podem sair da Makima (spec 093, história 10). O que está aqui não vai para o espelho do
# GitHub, para o índice de conhecimento, para a busca geral nem para o chat. Continua visível no próprio Caderno.
PRIVATE_FOLDER = "Privado"


def is_private(path: str) -> bool:
    """Dizer se o caminho (de nota ou de pasta) está na pasta privada

    Example:
        >>> is_private("Privado/Exame.md"), is_private("privado"), is_private("Privado e mais/a.md")
        (True, True, False)
    """
    low, private = (path or "").strip("/").lower(), PRIVATE_FOLDER.lower()
    return low == private or low.startswith(private + "/")


ATTACH_PREFIX = "anexos/"   # pasta virtual dos anexos (imagem/PDF): ``![[anexos/x.png]]`` é um arquivo, não uma nota


def is_attachment_target(target: str) -> bool:
    """O alvo de um ``![[…]]`` é um anexo (e não uma nota)?"""
    return (target or "").strip().lower().startswith(ATTACH_PREFIX)


def split_path(path: str) -> list[str]:
    """Quebra o caminho em pedaços pela barra, ignorando barras vazias (``a//b`` → ``[a, b]``)."""
    return [p for p in (path or "").split("/") if p != ""]


def folder_of(path: str) -> str:
    """Pasta onde a nota mora (``Faculdade/Cálculo``) ou ``''`` na raiz."""
    i = (path or "").rfind("/")
    return "" if i < 0 else path[:i]


def filename_of(path: str) -> str:
    """Devolve só o nome do arquivo (o que vem depois da última barra)."""
    i = (path or "").rfind("/")
    return path if i < 0 else path[i + 1:]


def title_from_path(path: str) -> str:
    """Deduz o título da nota a partir do nome do arquivo, sem o ``.md``."""
    name = filename_of(path)
    return name[:-3] if name.lower().endswith(".md") else name


def join_path(folder: str, filename: str) -> str:
    """Junta pasta e arquivo num caminho; pasta vazia (raiz) devolve só o arquivo."""
    folder = "/".join(split_path(folder))
    return f"{folder}/{filename}" if folder else filename


def with_md(stem: str) -> str:
    """Garante a extensão ``.md`` no nome (sem duplicar se já existir)."""
    return stem if stem.lower().endswith(".md") else f"{stem}.md"


def validate_folder(folder: str) -> str | None:
    """Mensagem de erro (pt-BR) se a pasta for inválida; ``None`` se estiver ok. ``''`` (raiz) é válido."""
    if folder is None:
        return None
    # Barra invertida e controles são recusados (a barra normal é o separador de pastas).
    if "\\" in folder or any(ord(c) < 32 for c in folder):
        return "O nome da pasta tem caracteres que não são permitidos."
    if folder.startswith("/") or folder.endswith("/") or "//" in folder:
        return "O caminho da pasta é inválido."
    # Cada pedaço é checado: ``..`` e pasta oculta (começa com ponto) fugiriam do vault ou seriam ignoradas pelo espelho Git.
    for part in split_path(folder):
        if part in {".", ".."} or part != part.strip() or part.startswith("."):
            return "O nome da pasta é inválido."
        if _FORBIDDEN.search(part):
            return "O nome da pasta tem caracteres que não são permitidos."
    return None


def validate_path(path: str) -> str | None:
    """Mensagem de erro (pt-BR) se o caminho da nota for inválido; ``None`` se estiver ok."""
    if not path or not path.strip():
        return "O caminho da nota não pode ser vazio."
    if len(path) > MAX_PATH:
        return "O caminho da nota é longo demais."
    if not path.lower().endswith(".md"):
        return "O arquivo da nota precisa terminar em .md."
    err = validate_folder(folder_of(path))
    if err:
        return err
    name = filename_of(path)
    # ``<= 3`` = só ".md" (nome vazio); nome que começa com ponto é oculto e o espelho Git o ignoraria.
    if len(name) <= 3 or _FORBIDDEN.search(name) or name != name.strip() or name.startswith("."):
        return "O nome da nota é inválido."
    return None


def unique_path(taken: set[str], wanted: str) -> str:
    """Primeiro caminho livre: ``X.md``, ``X (2).md``, ``X (3).md``… (comparação sem diferenciar maiúsculas).

    Args:
        taken: Caminhos já usados, em minúsculas (``str.lower``).
        wanted: Caminho desejado.
    """
    if wanted.lower() not in taken:
        return wanted
    folder, name = folder_of(wanted), filename_of(wanted)
    stem = name[:-3] if name.lower().endswith(".md") else name
    # Conta a partir de 2 ("Nota (2).md"), igual ao que o Obsidian faz com nomes repetidos.
    n = 2
    while True:
        candidate = join_path(folder, f"{stem} ({n}).md")
        if candidate.lower() not in taken:
            return candidate
        n += 1
