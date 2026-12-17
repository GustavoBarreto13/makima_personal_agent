"""Imprime a memória do usuário para os crons do Hermes, SÓ PARA LEITURA (spec 082).

O cron do Hermes roda com `skip_memory=True` (cron/scheduler.py): ele não enxerga `USER.md`,
`MEMORY.md` nem o `fact_store`. Este script, passado com `--script` ao `hermes cron create`, tem
a saída injetada no prompt de cada execução. Assim o cron conhece as preferências do Gustavo sem
poder alterá-las: o script só lê, e o banco é aberto em modo somente leitura.

Usage:
    python3 /opt/data/scripts/memoria_leitura.py
    HERMES_HOME=/tmp/teste python3 memoria_leitura.py   # outra pasta de dados (testes)

Sem arquivos e sem banco, não imprime nada e sai com código 0: a rotina roda do mesmo jeito.
"""

import os
import sqlite3
import sys
from pathlib import Path

# Teto de caracteres de cada bloco: a memória cresce, mas o prompt do cron não pode crescer junto.
MAX_ARQUIVO = 3000
MAX_FATOS = 4000
# Só entram fatos com alguma confiança; os de confiança baixa são palpite do próprio modelo.
CONFIANCA_MINIMA = 0.3


def _home() -> Path:
    """Pasta de dados do Hermes (`HERMES_HOME`, padrão `/opt/data` no container).

    Returns:
        O caminho da pasta que tem `memories/` e `memory_store.db`.
    """
    return Path(os.environ.get("HERMES_HOME", "/opt/data"))


def _ler_arquivo(caminho: Path) -> str:
    """Ler um arquivo de texto da memória, cortando no limite e sem nunca falhar.

    Args:
        caminho: Arquivo a ler (ex.: `memories/USER.md`).

    Returns:
        O texto (até `MAX_ARQUIVO` caracteres), ou vazio se não existe ou não dá para ler.
    """
    try:
        return caminho.read_text(encoding="utf-8").strip()[:MAX_ARQUIVO]
    except OSError:
        return ""


def _ler_fatos(banco: Path) -> list[str]:
    """Ler os fatos do `fact_store` (SQLite) em modo somente leitura.

    O modo `mode=ro` da URI faz o próprio SQLite recusar qualquer escrita: mesmo um bug aqui
    não consegue alterar a memória.

    Args:
        banco: Caminho do `memory_store.db`.

    Returns:
        Os fatos mais confiáveis primeiro, cortados em `MAX_FATOS` caracteres no total. Lista
        vazia se o banco não existe ou não pôde ser lido.
    """
    if not banco.exists():
        return []
    try:
        # Abre via URI com mode=ro e timeout curto para nunca bloquear escritas concorrentes do Hermes
        conn = sqlite3.connect(f"file:{banco}?mode=ro", uri=True, timeout=2)
        try:
            linhas = conn.execute(
                "SELECT content FROM facts WHERE trust_score >= ? ORDER BY trust_score DESC, updated_at DESC",
                (CONFIANCA_MINIMA,),
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    # Acumula fatos em ordem de confiança até atingir o teto MAX_FATOS de caracteres
    fatos: list[str] = []
    usado = 0
    for (conteudo,) in linhas:
        # Achata quebras de linha para manter cada fato em um único bullet no prompt
        texto = (conteudo or "").strip().replace("\n", " ")
        if not texto:
            continue
        if usado + len(texto) > MAX_FATOS:
            break
        fatos.append(texto)
        usado += len(texto)
    return fatos


def montar_bloco(home: Path | None = None) -> str:
    """Montar o bloco de texto com tudo o que se sabe do usuário.

    Args:
        home: Pasta de dados do Hermes; por padrão `HERMES_HOME` (ou `/opt/data`).

    Returns:
        O bloco pronto para o prompt, ou string vazia se não há memória nenhuma.
    """
    home = home or _home()
    partes: list[str] = []
    # Reúne arquivos de perfil/instruções e fatos do SQLite; omite seções vazias
    for rotulo, nome in (("Perfil (USER.md)", "USER.md"), ("Como trabalhar com ele (MEMORY.md)", "MEMORY.md")):
        texto = _ler_arquivo(home / "memories" / nome)
        if texto:
            partes.append(f"### {rotulo}\n{texto}")
    fatos = _ler_fatos(home / "memory_store.db")
    if fatos:
        partes.append("### Fatos guardados\n" + "\n".join(f"- {f}" for f in fatos))
    if not partes:
        return ""
    cabecalho = (
        "## O que você sabe do Gustavo (SOMENTE LEITURA)\n"
        "Use para personalizar o texto. Não tente gravar memória nesta rotina: ela não tem essa permissão."
    )
    return cabecalho + "\n\n" + "\n\n".join(partes)


def main() -> int:
    """Imprimir o bloco de memória (vazio se não houver) e sair com sucesso.

    Returns:
        Sempre 0: falta de memória não pode derrubar o cron.
    """
    bloco = montar_bloco()
    if bloco:
        print(bloco)
    return 0


if __name__ == "__main__":
    sys.exit(main())
