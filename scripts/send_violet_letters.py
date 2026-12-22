"""Aviso diário "chegou uma carta sua" (Violet, carta para o futuro).

Procura as cartas lacradas cuja data de entrega já chegou e cria o aviso delas (Central de
Avisos + canais configurados), sem nenhuma palavra do texto. Se o envio falhar, a carta fica
pendente e é tentada de novo na próxima execução, sem repetir o aviso na central.

Código de saída 1 quando sobra carta sem entregar — o wrapper do scheduler
(`run_violet_future_letters`) transforma isso em alerta.

Usage:
    python -m scripts.send_violet_letters
"""

import logging
import sys

from agents.journal import tools

log = logging.getLogger("violet-letters")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def main() -> int:
    """Executar o job de entrega das cartas

    Returns:
        0 quando não sobrou carta pendente, 1 quando alguma não pôde ser entregue.
    """
    entregues = tools.deliver_due_letters()
    # O que ainda aparece como pendente depois da rodada é o que falhou.
    pendentes = tools.list_due_letters()
    print(f"[violet-letters] {len(entregues)} carta(s) entregue(s), {len(pendentes)} pendente(s)")
    if pendentes:
        log.error("Cartas sem aviso entregue (ids): %s", ", ".join(str(c["id"]) for c in pendentes))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
