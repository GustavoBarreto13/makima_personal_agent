"""Filtro do webhook `infra-alerta` (spec 082, Fase 6): traduz o payload do Uptime Kuma e descarta o ruído óbvio.

O Hermes passa o JSON do webhook na entrada padrão. O que sair na saída padrão vira o payload usado no prompt da
rota; saída vazia = ignora a chamada (sem custo de LLM). Roda no container do Hermes, por isso usa só a biblioteca
padrão.

Formato do Kuma 1.23 (provider "webhook"): ``{"heartbeat": {...}, "monitor": {...}, "msg": "..."}``. O campo
``heartbeat.status`` é um NÚMERO (0 = caiu, 1 = voltou, 2 = pendente, 3 = manutenção). O botão "Test" do Kuma manda
``monitor`` e ``heartbeat`` vazios, só com ``msg``; tratamos isso como um teste de ponta a ponta.

Usage:
    echo '{"monitor":{"name":"makima-web"},"heartbeat":{"status":0,"msg":"timeout"},"msg":"[makima-web] [Down] timeout"}' \
        | python infra_filtro.py
"""

from __future__ import annotations

import json
import sys

# Significado dos códigos de status do Kuma, na ordem em que ele os define.
_CAIU, _VOLTOU, _PENDENTE, _MANUTENCAO = 0, 1, 2, 3


def traduzir(payload: dict) -> dict | None:
    """Converter o payload do Kuma num formato simples, ou devolver None quando é ruído.

    Args:
        payload: JSON recebido do Uptime Kuma (`monitor`, `heartbeat`, `msg`).

    Returns:
        Dicionário com `monitor`, `estado` ("CAIU", "VOLTOU" ou "TESTE"), `mensagem`, `horario`, `url` e `tipo`;
        ou None quando o evento deve ser ignorado (checagem pendente, manutenção ou status desconhecido).

    Example:
        >>> traduzir({"monitor": {"name": "web", "type": "http", "url": "https://x"},
        ...           "heartbeat": {"status": 0, "msg": "timeout", "time": "2026-12-14 10:00:00"}, "msg": "x"})["estado"]
        'CAIU'
        >>> traduzir({"monitor": {"name": "web"}, "heartbeat": {"status": 1}, "msg": "x"})["estado"]
        'VOLTOU'
        >>> traduzir({"monitor": {"name": "web"}, "heartbeat": {"status": 2}, "msg": "x"}) is None
        True
        >>> traduzir({"monitor": {"name": "web"}, "heartbeat": {"status": 3}, "msg": "x"}) is None
        True
        >>> traduzir({"monitor": None, "heartbeat": None, "msg": "Testing"})["estado"]
        'TESTE'
    """
    monitor = payload.get("monitor") or {}
    heartbeat = payload.get("heartbeat") or {}
    mensagem = str(heartbeat.get("msg") or payload.get("msg") or "")[:500]  # corta: o texto vem de fora

    # Sem monitor nem heartbeat é o botão "Test" do Kuma: deixamos passar como teste para validar o caminho todo.
    if not monitor and not heartbeat:
        return {"monitor": "(teste do Kuma)", "estado": "TESTE", "mensagem": mensagem,
                "horario": "", "url": "", "tipo": ""}

    status = heartbeat.get("status")
    if status == _CAIU:
        estado = "CAIU"
    elif status == _VOLTOU:
        estado = "VOLTOU"
    else:
        # Pendente (2), manutenção (3) ou desconhecido: não é um problema confirmado, o Kuma ainda vai decidir.
        return None

    return {
        "monitor": str(monitor.get("name") or "(sem nome)")[:120],
        "estado": estado,
        "mensagem": mensagem,
        "horario": str(heartbeat.get("time") or "")[:40],
        "url": str(monitor.get("url") or monitor.get("hostname") or "")[:200],
        "tipo": str(monitor.get("type") or "")[:20],
    }


def main() -> int:
    """Ler o JSON da entrada padrão e imprimir o payload traduzido, ou nada se for ruído."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0  # JSON inválido: silêncio (o Hermes ignora a chamada)
    if isinstance(payload, dict):
        saida = traduzir(payload)
        if saida is not None:
            print(json.dumps(saida, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
