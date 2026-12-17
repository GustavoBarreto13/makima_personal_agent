"""Configuração comum da suíte que usa bancos PostgreSQL descartáveis."""

import os

# Os testes trocam DATABASE_URL para bancos temporários. Um pool global manteria
# conexões para o banco anterior e impediria a remoção do banco temporário.
# Os testes específicos do pool habilitam o comportamento que exercitam.
os.environ["DB_POOL_ENABLED"] = "false"
# Integrações de tarefas não devem enviar eventos a calendários reais.
# Os testes específicos do espelho habilitam o comportamento que exercitam.
os.environ["GCAL_SYNC_ENABLED"] = "false"
