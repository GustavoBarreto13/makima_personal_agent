"""CLI das sessões de cinema da Akane (spec 086) — para testar rápido no terminal.

Exemplos:
    python -m scripts.akane_sessoes --descobrir cinemark          # lista cinemas da cidade
    python -m scripts.akane_sessoes --adicionar 409 --alias eldorado
    python -m scripts.akane_sessoes --favoritos
    python -m scripts.akane_sessoes --filme "Duna" --depois-de 18:00
    python -m scripts.akane_sessoes --perto-de "região da Paulista" --depois-de 19:00
    python -m scripts.akane_sessoes --lat -23.561 --lng -46.656 --raio-km 2
    python -m scripts.akane_sessoes --filme "Duna" --data 2026-12-20 --cinema eldorado --json

No VPS rode de dentro do container (o banco só é visível por lá):
    docker exec makima-web sh -c "cd /app && python -m scripts.akane_sessoes --favoritos"
"""

import argparse
import json
import sys

from agents.akane.showtimes import cinemas
from agents.akane.showtimes.service import buscar_sessoes
from agents.akane.showtimes.sources import FonteIndisponivel


def _parser() -> argparse.ArgumentParser:
    """Montar o leitor de argumentos da linha de comando."""
    p = argparse.ArgumentParser(description="Sessões de cinema (Akane)")
    p.add_argument("--filme", default="", help="parte do título (sem acento/caixa)")
    p.add_argument("--data", default="", help="AAAA-MM-DD (padrão: hoje)")
    p.add_argument("--depois-de", dest="hora_minima", default="", help="HH:MM — só sessões a partir daí")
    p.add_argument("--cinema", action="append", default=[], help="apelido/nome do favorito (pode repetir)")
    p.add_argument("--perto-de", dest="perto_de", default="", help='lugar em texto, ex.: "região da Paulista"')
    p.add_argument("--lat", type=float, default=None, help="latitude (com --lng)")
    p.add_argument("--lng", type=float, default=None, help="longitude (com --lat)")
    p.add_argument("--raio-km", dest="raio_km", type=float, default=3.0, help="raio da busca por proximidade (padrão 3)")
    p.add_argument("--json", action="store_true", help="saída em JSON")
    p.add_argument("--sem-cache", action="store_true", help="ignorar o cache")
    p.add_argument("--favoritos", action="store_true", help="listar cinemas favoritos")
    p.add_argument("--descobrir", metavar="BUSCA", nargs="?", const="", help="procurar cinemas da cidade")
    p.add_argument("--adicionar", metavar="ID", help="favoritar o cinema (id do --descobrir)")
    p.add_argument("--alias", default="", help="apelido para o --adicionar")
    p.add_argument("--remover", metavar="REF", help="tirar dos favoritos (apelido/nome/id)")
    return p


def _imprimir(obj: dict, como_json: bool, texto: str) -> None:
    """Imprimir como JSON ou como o texto legível já montado."""
    print(json.dumps(obj, ensure_ascii=False, indent=2) if como_json else texto)


def main(argv: list[str] | None = None) -> int:
    """Executar o CLI. Returns 0 em sucesso, 1 em erro."""
    # argv=None faz o argparse ler a linha de comando real; os testes podem passar uma lista.
    a = _parser().parse_args(argv)

    # Cada bloco abaixo é um "modo" do CLI; o primeiro que casar responde e encerra (return).

    if a.favoritos:
        lista = cinemas.listar()
        _imprimir({"ok": True, "cinemas": lista}, a.json,
                  "\n".join(f"{c['external_id']:>6}  {c['name']}  ({c['alias'] or '-'})" for c in lista) or "Nenhum favorito.")
        return 0

    # `--descobrir` sem texto vale "" (lista tudo); por isso a checagem é `is not None`, não `if a.descobrir`.
    if a.descobrir is not None:
        try:
            achados = cinemas.descobrir(a.descobrir)
        except FonteIndisponivel as exc:
            # Site fora do ar não é bug nosso: mensagem curta no stderr e código 1, sem traceback.

            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        _imprimir({"ok": True, "cinemas": achados}, a.json,
                  "\n".join(f"{'★' if c['favorito'] else ' '} {c['external_id']:>6}  {c['name']} — {c['bairro']}"
                            + ("" if c["tem_sessao"] else "  [sem sessões]") for c in achados) or "Nada encontrado.")
        return 0

    if a.adicionar:
        r = cinemas.adicionar(a.adicionar, a.alias or None)
        _imprimir(r, a.json, f"Favoritado: {r['cinema']['name']}" if r["ok"] else f"Erro: {r['erro']} ({r['hint']})")
        return 0 if r["ok"] else 1

    if a.remover:
        r = cinemas.remover(a.remover)
        _imprimir(r, a.json, f"Removido: {', '.join(r['removidos'])}" if r["ok"] else f"Erro: {r['erro']} ({r['hint']})")
        return 0 if r["ok"] else 1

    # Nenhum modo de gestão foi pedido: é uma busca de sessões. Vazio vira None (= "sem filtro").
    r = buscar_sessoes(a.filme or None, a.data or None, a.hora_minima or None, a.cinema or None,
                       perto_de=a.perto_de or None, latitude=a.lat, longitude=a.lng, raio_km=a.raio_km,
                       usar_cache=not a.sem_cache)
    if not r["ok"]:
        print(f"Erro: {r['erro']} ({r['hint']})", file=sys.stderr)
        return 1
    # Monta a saída legível: cabeçalho de proximidade (se houve), uma linha por sessão e os avisos no fim.
    linhas = []
    if r.get("perto"):
        linhas.append(f"📍 {r['perto']['centro']} — raio {r['perto']['raio_km']:g} km: "
                      + ", ".join(f"{c['nome']} ({c['distancia_km']} km)" for c in r["perto"]["cinemas"]))
    linhas += [f"{s['data']} {s['horario']}  {s['filme']} — {s['cinema']} · {s['sala']} · {s['idioma_formato']}"
              + ("" if s["disponivel"] else "  [LOTADA]") for s in r["sessoes"]]
    linhas += [f"⚠ {aviso}" for aviso in r["avisos"]]
    _imprimir(r, a.json, "\n".join(linhas) or "Nenhuma sessão encontrada.")
    return 0


# O código de retorno de main() vira o código de saída do processo (0 = ok), útil em scripts e cron.
if __name__ == "__main__":
    sys.exit(main())
