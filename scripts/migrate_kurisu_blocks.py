"""Converter as seções antigas das notas de item em cartões (spec 080, fatia 7).

Antes, a nota de um livro/filme/anime/série/pessoa guardava o que vem do agente em seções fixas
(`## Marcações`, `## Sessões`, e `## Anotações` na Komi). Agora isso vive em cartões arrastáveis
(`> [!marcacoes]`, `> [!sessoes]`, `> [!anotacoes]`). O texto de dentro é o mesmo; só muda a moldura.

A leitura continua aceitando as seções antigas, então rodar isto não é urgente: uma nota antiga vira cartão
sozinha na próxima vez que algo nela mudar. O script converte todas de uma vez.

Garantias:
  - Dry-run por padrão: só conta o que seria convertido, sem gravar nada.
  - Idempotente: nota que já tem cartão não muda; rodar de novo não faz nada.
  - Cada nota convertida ganha uma versão (origem `agent`), então dá para voltar pelo histórico.
  - Não toca no que os agentes guardam: o texto é o mesmo, a próxima sincronização não muda nada.

Usage:
    python -m scripts.migrate_kurisu_blocks            # dry-run
    python -m scripts.migrate_kurisu_blocks --apply    # grava

No VPS, rodar de dentro do container (o host do banco não resolve fora do Swarm):
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_kurisu_blocks --apply"
"""

import argparse
import importlib


def main(apply: bool = False) -> dict:
    """Converter as notas ligadas a itens de agentes.

    Args:
        apply: False = dry-run (só relata); True = grava.

    Returns:
        ``{"apply", "notas", "converteria" ou "convertidas", "erros"}``.
    """
    from agents.kurisu.notes import entities, rules, schema, sections  # noqa: PLC0415
    from agents.kurisu.notes import tools as T  # noqa: PLC0415

    # Garante as tabelas do Caderno antes de ler os vínculos.
    schema.ensure_schema()
    report: dict = {"apply": apply, "notas": 0, "erros": []}
    count = 0
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT note_id, agent, entity_type FROM kurisu_note_entities")
        links = cur.fetchall()
    report["notas"] = len(links)
    for link in links:
        module = entities.BRIDGES.get((link["agent"], link["entity_type"]))
        # Cada ponte pode declarar cartões extras (CARD_KEYS) além dos três padrões.
        extra = tuple(getattr(importlib.import_module(module), "CARD_KEYS", ())) if module else ()
        try:
            with T._cursor() as cur:  # noqa: SLF001
                row = T._fetch(cur, link["note_id"], lock=True)  # noqa: SLF001 — nota na lixeira fica como está
                if not row:
                    continue
                # to_cards converte as seções antigas em cartões; se nada muda, a nota já está no formato novo.
                body = sections.to_cards(row["body_md"], extra)
                if body == row["body_md"]:
                    continue
                count += 1
                if apply:
                    # Guarda uma versão antes de gravar, para dar para voltar pelo histórico da nota.
                    now = rules.now_utc()
                    T._snapshot(cur, row, "agent", now)  # noqa: SLF001
                    T._index(cur, row["id"], body, "agent", now)  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            report["erros"].append({"nota": link["note_id"], "mensagem": str(exc)})
    report["convertidas" if apply else "converteria"] = count
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="grava (sem isso é só uma prévia)")
    result = main(apply=parser.parse_args().apply)
    print("APLICADO" if result.pop("apply") else "PRÉVIA (nada foi gravado)")
    for name, value in result.items():
        print(f"  {name}: {value}")
