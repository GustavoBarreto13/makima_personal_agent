"""Chave de motor por job: quem escreve o aviso, o Python de sempre ou o Hermes (spec 082).

Os jobs do `scheduler/` que estão migrando para o Hermes têm três modos, escolhidos por uma
variável de ambiente `MOTOR_<JOB>` (ex.: `MOTOR_BUDGET_ALERT`):

- `python` (padrão): só o job Python roda. O Hermes não manda nada deste job.
- `shadow` (sombra): os dois rodam. O aviso do Hermes sai com "(beta)" e NÃO grava estado
  (assim não nasce um segundo digest pendente nem uma revisão duplicada).
- `hermes`: só o Hermes escreve. O job Python não escreve o aviso.

Jobs cuja migração já terminou ficam em `JOBS_SO_HERMES`: para eles a variável de ambiente é
ignorada e o modo é sempre `hermes` (o código antigo de envio foi apagado, não há como voltar por env).

Usage:
    from agents.motor import motor
    if motor("budget_alert") == "hermes":
        return  # o Hermes cuida deste job

Voltar atrás é só trocar a variável e recriar o container: nada é apagado na migração.
"""

import os
from typing import Literal

Motor = Literal["python", "shadow", "hermes"]

#: Jobs 100% migrados: o aviso é sempre do Hermes e `MOTOR_<JOB>` não tem mais efeito.
JOBS_SO_HERMES: frozenset[str] = frozenset({"lucy_digest", "kaguya_digest"})

# Valores aceitos. Qualquer outra coisa vira "python": na dúvida, o comportamento antigo.
_VALIDOS: tuple[str, ...] = ("python", "shadow", "hermes")


def motor(job: str) -> Motor:
    """Dizer quem escreve o aviso de um job: `python`, `shadow` ou `hermes`.

    Args:
        job: Nome do job, igual ao do `scheduler/registry.py` (ex.: "budget_alert").

    Returns:
        `hermes` para os jobs de `JOBS_SO_HERMES`; para os demais, o modo lido de `MOTOR_<JOB>`
        (maiúsculo). Sem a variável, ou com valor desconhecido, `python`.

    Example:
        >>> os.environ["MOTOR_TESTE_DOC"] = "shadow"
        >>> motor("teste_doc")
        'shadow'
        >>> motor("job_sem_variavel")
        'python'
        >>> motor("lucy_digest")
        'hermes'
    """
    # Job já migrado: ignora a variável de ambiente (um valor antigo, como `shadow`, não pode reativar o "(beta)").
    if job in JOBS_SO_HERMES:
        return "hermes"
    # strip/lower: tolera espaço e maiúscula no valor digitado no painel do Dokploy.
    valor = os.environ.get(f"MOTOR_{job.upper()}", "python").strip().lower()
    return valor if valor in _VALIDOS else "python"  # type: ignore[return-value]


def python_deve_rodar(job: str) -> bool:
    """Dizer se o job Python do scheduler ainda deve rodar.

    Args:
        job: Nome do job no `scheduler/registry.py`.

    Returns:
        `False` só no modo `hermes`; em `python` e `shadow` o job antigo continua valendo.

    Example:
        >>> python_deve_rodar("job_sem_variavel")
        True
    """
    return motor(job) != "hermes"
