"""Filtro do webhook `github` (spec 082, Fase 6): deixa passar só falha de workflow na branch principal.

O Hermes passa o JSON do webhook na entrada padrão (o evento `workflow_run` do GitHub, já com a assinatura
validada). Saída vazia = ignora (sem custo de LLM). Roda no container do Hermes: só biblioteca padrão.

Usage:
    cat workflow_run.json | python github_filtro.py
"""

from __future__ import annotations

import json
import sys

# Só falha de verdade interessa; "cancelled" e "skipped" são ruído (cancelamento por push novo, por exemplo).
_FALHAS = {"failure", "timed_out"}
# A branch que vai para produção. Falha em branch de teste não vira aviso.
_BRANCH = "master"


def reduzir(payload: dict) -> dict | None:
    """Reduzir o evento `workflow_run` ao essencial, ou devolver None se não for uma falha na branch principal.

    Args:
        payload: JSON do evento `workflow_run` enviado pelo GitHub.

    Returns:
        Dicionário com `workflow`, `conclusao`, `branch`, `commit`, `mensagem_commit`, `url` e `tentativa`;
        ou None para `ping`, execução ainda em andamento, sucesso, cancelamento e outras branches.

    Example:
        >>> run = {"action": "completed", "workflow_run": {"name": "Testes", "conclusion": "failure",
        ...        "head_branch": "master", "head_sha": "abcdef1234567", "run_attempt": 1,
        ...        "html_url": "https://github.com/x/y/actions/runs/1",
        ...        "head_commit": {"message": "fix: algo\\n\\ncorpo"}}}
        >>> reduzir(run)["mensagem_commit"]
        'fix: algo'
        >>> run["workflow_run"]["conclusion"] = "success"
        >>> reduzir(run) is None
        True
        >>> reduzir({"zen": "Keep it logically awesome."}) is None
        True
    """
    execucao = payload.get("workflow_run")
    if not isinstance(execucao, dict):
        return None  # `ping` de configuração e qualquer outro evento
    if payload.get("action") != "completed" or execucao.get("conclusion") not in _FALHAS:
        return None
    if execucao.get("head_branch") != _BRANCH:
        return None

    commit = execucao.get("head_commit") or {}
    primeira_linha = str(commit.get("message") or "").split("\n", 1)[0]
    return {
        "workflow": str(execucao.get("name") or "(sem nome)")[:120],
        "conclusao": str(execucao.get("conclusion")),
        "branch": str(execucao.get("head_branch")),
        "commit": str(execucao.get("head_sha") or "")[:7],
        "mensagem_commit": primeira_linha[:200],
        "url": str(execucao.get("html_url") or "")[:300],
        "tentativa": int(execucao.get("run_attempt") or 1),
    }


def main() -> int:
    """Ler o JSON da entrada padrão e imprimir o resumo da falha, ou nada se não interessar."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0  # JSON inválido: silêncio
    if isinstance(payload, dict):
        saida = reduzir(payload)
        if saida is not None:
            print(json.dumps(saida, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
