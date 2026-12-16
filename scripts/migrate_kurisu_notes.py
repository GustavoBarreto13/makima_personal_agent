"""Levar os textos que os agentes já guardam para o Caderno da Kurisu (spec 080, fatia 3).

O que faz, por agente que já tem ponte (hoje: Frieren): cria UMA nota por item que tem texto
(`Livros/<Título>.md`), com a resenha em `## Resenha`, cada sessão com texto em `### <data>` e cada marcação como
citação em `## Marcações`. Depois disso a nota é a fonte e o campo do agente é o espelho.

Garantias:
  - Dry-run por padrão: só conta o que seria feito, sem gravar nada (nem criar tabela).
  - Idempotente: item que já tem nota é pulado; rodar de novo não muda nada.
  - Não altera o que o agente guarda: só LÊ os campos dele e GRAVA notas novas.

Usage:
    python -m scripts.migrate_kurisu_notes            # dry-run
    python -m scripts.migrate_kurisu_notes --apply    # grava

No VPS, rodar de dentro do container (o host do banco não resolve fora do Swarm):
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_kurisu_notes --apply"
"""

import argparse
import importlib

import psycopg2.extras

from agents.db import get_conn, run_select


def _linked_table_exists() -> bool:
    """Dizer se a tabela de vínculos nota↔item já existe (em dry-run num banco novo ela pode não existir)."""
    return bool(run_select("SELECT to_regclass('public.kurisu_note_entities') IS NOT NULL AS ok")[0]["ok"])


def main(apply: bool = False) -> dict:
    """Rodar a migração.

    Args:
        apply: False = dry-run (só relata); True = cria as notas que faltam.

    Returns:
        Por agente: ``{"candidatos", "ja_tem_nota", "criaria" ou "criadas", "erros"}``.
    """
    from agents.kurisu.notes import entities  # noqa: PLC0415

    # Em dry-run não criamos tabela: se ela não existe, nenhum item tem nota ainda.
    has_table = _linked_table_exists()
    report: dict = {"apply": apply}
    # Cada ponte (agente + tipo de item) sabe listar seus candidatos; aqui só orquestramos.
    for (agent, entity_type), module in entities.BRIDGES.items():
        bridge = importlib.import_module(module)
        with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            ids = bridge.candidates(cur)
            linked: set[str] = set()
            if has_table:
                cur.execute("SELECT entity_id FROM kurisu_note_entities WHERE agent = %s AND entity_type = %s", (agent, entity_type))
                linked = {r["entity_id"] for r in cur.fetchall()}
        # Idempotência: só entram os itens que ainda não têm nota (ids como texto, pois entity_id é TEXT no banco).
        todo = [i for i in ids if str(i) not in linked]
        entry = {"candidatos": len(ids), "ja_tem_nota": len(ids) - len(todo), "erros": []}
        if not apply:
            entry["criaria"] = len(todo)
        else:
            created = 0
            for item_id in todo:
                # push() monta a nota a partir dos campos do agente; um erro num item não interrompe os demais.
                res = entities.push(agent, entity_type, str(item_id), source="agent")
                if res.get("created"):
                    created += 1
                elif res.get("status") == "error":
                    entry["erros"].append({"id": item_id, "mensagem": res.get("message")})
            entry["criadas"] = created
        report[f"{agent}/{entity_type}"] = entry
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="grava (sem isso é só uma prévia)")
    result = main(apply=parser.parse_args().apply)
    print(f"{'APLICADO' if result.pop('apply') else 'PRÉVIA (nada foi gravado)'}")
    for name, entry in result.items():
        print(f"  {name}: {entry}")
