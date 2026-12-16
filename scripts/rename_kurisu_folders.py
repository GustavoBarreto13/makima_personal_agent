"""Mover as pastas da Kurisu no Caderno para o layout novo do vault (spec 080, vault_layout).

O Caderno não tem tela para renomear pasta; este script chama `notes.rename_folder`, que move todas as notas da
pasta numa transação, reescreve os links que apontam para elas e deixa o espelho Git propagar o movimento
(arquivo movido, não apagado e recriado). Nunca use `git mv` no vault para isso.

O destino de cada pasta vem das mesmas variáveis que o serviço usa (`KURISU_FOLDER_<CHAVE>`, ver
`agents/kurisu/notes/vault_layout.py`); a origem é o nome atual (`vault_layout.DEFAULTS`). Pasta cuja variável não
está definida (ou é igual ao padrão) não é tocada.

Garantias:
  - Dry-run por padrão: conta as notas de cada pasta e avisa de choque de nome, sem gravar nada.
  - Idempotente: depois de movida, a pasta de origem está vazia e rodar de novo move 0 notas.
  - Aborta no primeiro erro (por exemplo, nota com o mesmo nome já existente no destino); o que já foi movido fica.

Usage (as variáveis valem só para este comando; depois defina-as também nos serviços e reinicie):
    python -m scripts.rename_kurisu_folders            # dry-run
    python -m scripts.rename_kurisu_folders --apply    # grava

No VPS, de dentro do container (o host do banco não resolve fora do Swarm):
    docker exec -e KURISU_FOLDER_FILMES="50 Mídia/Filmes" -e KURISU_FOLDER_LIVROS="50 Mídia/Livros" \\
        -e KURISU_FOLDER_SERIES="50 Mídia/Séries" -e KURISU_FOLDER_DIARIO="10 Diário" \\
        makima-web sh -c "cd /app && python -m scripts.rename_kurisu_folders --apply"
"""

import argparse
import sys

from agents.kurisu.notes import vault_layout


def plano() -> list[tuple[str, str, str]]:
    """``[(chave, origem, destino)]`` só das pastas cujo destino configurado difere do nome atual.

    Usage:
        >>> import os; os.environ["KURISU_FOLDER_FILMES"] = "50 Mídia/Filmes"
        >>> plano()
        [('filmes', 'Filmes', '50 Mídia/Filmes')]
    """
    return [(k, origem, vault_layout.folder(k)) for k, origem in vault_layout.DEFAULTS.items()
            if vault_layout.folder(k) != origem]


def main(apply: bool = False) -> dict:
    """Mover as pastas do plano.

    Args:
        apply: False = dry-run (só relata); True = grava.

    Returns:
        ``{"apply", "pastas": [{"chave", "de", "para", "notas", "resultado"}], "erros"}``.
    """
    # Relatório devolvido (e testável): o que faria/fez em cada pasta e quantos erros houve.
    saida: dict = {"apply": apply, "pastas": [], "erros": 0}
    pastas = plano()
    if not pastas:                                  # sem nada a mover, nem abre o banco
        print("Nada a fazer: nenhuma variável KURISU_FOLDER_* difere do nome atual da pasta.")
        return saida
    # Imports só aqui, depois do `return` acima: o dry-run vazio não precisa nem de banco configurado.
    from agents.kurisu.notes import schema  # noqa: PLC0415
    from agents.kurisu.notes import tools as T  # noqa: PLC0415

    # Garante as tabelas do Caderno antes de contar/mover notas (idempotente).
    schema.ensure_schema()
    for chave, origem, destino in pastas:
        with T._cursor() as cur:  # noqa: SLF001 — leitura, como nos outros scripts de migração
            n_origem = len(T._notes_in_folder(cur, origem))  # noqa: SLF001
            n_destino = len(T._notes_in_folder(cur, destino))  # noqa: SLF001
        # Mostra o tamanho do destino: se já tem notas, pode haver choque de nome ao mover.
        item = {"chave": chave, "de": origem, "para": destino, "notas": n_origem, "resultado": "dry-run"}
        print(f"{origem!r} -> {destino!r}: {n_origem} nota(s)" + (f" (o destino já tem {n_destino})" if n_destino else ""))
        if apply:
            # rename_folder move tudo numa transação e reescreve os [[links]]; nunca troque por `git mv` no vault.
            res = T.rename_folder(origem, destino)
            item["resultado"] = res
            if res.get("status") != "ok":
                saida["erros"] += 1
                saida["pastas"].append(item)
                print(f"  ERRO: {res.get('message') or res}")
                break  # para no primeiro erro: continuar poderia deixar o vault meio migrado e mais confuso
            print(f"  ok: {res.get('moved', 0)} movida(s), {res.get('rewritten_links', 0)} link(s) reescrito(s)")
        saida["pastas"].append(item)
    return saida


# Sem --apply é só simulação (dry-run). Sai com 1 se alguma pasta falhou.
if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="grava (sem isto, só simula)")
    sys.exit(1 if main(apply=ap.parse_args().apply)["erros"] else 0)
