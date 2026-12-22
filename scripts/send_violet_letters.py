"""Aviso diário "chegou uma carta sua" (Violet, carta para o futuro).

Procura as cartas lacradas cuja data de entrega já chegou e cria o aviso delas (Central de
Avisos + canais configurados), sem nenhuma palavra do texto. Se o envio falhar, a carta fica
pendente e é tentada de novo na próxima execução, sem repetir o aviso na central.

Código de saída 1 só quando sobra carta sem aviso nenhum, nem na Central — o wrapper do
scheduler (`run_violet_future_letters`) transforma isso em alerta. Se o aviso está na Central
e só o envio pelos canais falhou, fica um registro no log, sem alerta repetido todo dia.

Usage:
    python -m scripts.send_violet_letters
"""

import logging
import sys

from agents.journal import tools
from notifications import store

log = logging.getLogger("violet-letters")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def main() -> int:
    """Executar o job de entrega das cartas

    Returns:
        0 quando toda carta que chegou tem aviso (entregue ou ao menos na Central), 1 quando
        alguma ficou sem aviso nenhum.
    """
    entregues = tools.deliver_due_letters()
    # O que ainda aparece como pendente depois da rodada é o que falhou.
    pendentes = tools.list_due_letters()
    print(f"[violet-letters] {len(entregues)} carta(s) entregue(s), {len(pendentes)} pendente(s)")
    sem_aviso = []
    for carta in pendentes:
        # Já está na Central: o dono consegue ver. Alertar todo dia só viraria cobrança.
        if store.dedup_exists(f"violet_carta:{carta['id']}"):
            log.warning("Carta %s avisada só na Central; o envio será tentado de novo.", carta["id"])
        else:
            sem_aviso.append(str(carta["id"]))
    if sem_aviso:
        log.error("Cartas sem aviso nenhum (ids): %s", ", ".join(sem_aviso))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
