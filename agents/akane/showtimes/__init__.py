"""Sessões de cinema da Akane (spec 086): "quais sessões do filme X?".

Módulos:
    models   — o formato de uma sessão (`Sessao`).
    text     — normalização de texto (sem acento, minúsculo).
    filters  — filtros PUROS (filme, hora mínima, cinemas), sem rede e sem banco.
    ingresso — fonte de dados: API pública da Ingresso.com.
    sources  — interface de fontes + registro (espaço para SerpApi/Playwright).
    cache    — cache em memória para não repetir chamadas no mesmo dia.
    cinemas  — cinemas favoritos (tabela `akane_cinemas`).
    service  — orquestra tudo: `buscar_sessoes`, `em_cartaz_da_watchlist`, `agendar_sessao`.
    alerts   — aviso "entrou em cartaz" (job `akane_em_cartaz`).

Usage:
    from agents.akane.showtimes.service import buscar_sessoes
    buscar_sessoes("duna", hora_minima="18:00")
"""
