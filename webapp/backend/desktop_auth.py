"""Login do Makima Desktop (Windows): código de uso único com PKCE.

O programa abre o navegador padrão, porque o Google recusa login dentro da janela de um programa.
Depois do login, o site precisa entregar o acesso ao programa certo. O caminho é:

1. o programa inventa um segredo e manda ao site só o *resumo* dele (`challenge`);
2. o Google confirma quem é a pessoa, e o site devolve um código que vale 60 segundos;
3. o programa troca o código + o segredo pelos tokens do aparelho.

Isso se chama PKCE. Quem interceptar o código não consegue usá-lo, porque não tem o segredo.
Contrato: `specs/093-makima-desktop/contracts/auth.md`.

Usage:
    from webapp.backend import desktop_auth
    codigo = desktop_auth.create_code(challenge, email, nome, "PC de casa")
    dados = desktop_auth.redeem_code(codigo, segredo)
"""

import base64
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import urlencode

from webapp.backend.mobile_auth import MobileAuthError

# Vida do código entregue ao programa. Curta: o programa o troca na mesma hora.
CODE_MAX_AGE = 60  # segundos
# Tempo para a pessoa terminar o login no navegador (o programa espera o mesmo).
ATTEMPT_MAX_AGE = 5 * 60  # segundos

# Um resumo SHA-256 em base64url sem "=" tem sempre 43 caracteres.
_CHALLENGE_RE = re.compile(r"[A-Za-z0-9_-]{43}")
_STATE_RE = re.compile(r"[A-Za-z0-9._~-]{16,128}")
_VERIFIER_RE = re.compile(r"[A-Za-z0-9._~-]{43,128}")


def challenge_for(verifier: str) -> str:
    """Calcular o resumo PKCE (S256) de um segredo.

    Args:
        verifier: Segredo criado pelo programa.

    Returns:
        SHA-256 do segredo em base64url, sem o preenchimento "=".

    Example:
        >>> challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'
    """
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def new_attempt(challenge: str, state: str, port: int, device_name: str) -> dict:
    """Validar o pedido do programa e montar a tentativa guardada na sessão do navegador.

    Args:
        challenge: Resumo PKCE do segredo.
        state: Valor que o programa confere na volta, para reconhecer a própria tentativa.
        port: Porta local em que o programa está esperando.
        device_name: Nome do computador.

    Returns:
        Dicionário simples, que cabe na sessão assinada.

    Raises:
        MobileAuthError: 400 se algum valor estiver fora do formato.
    """
    # fullmatch exige que o texto INTEIRO siga o formato (sem quebra de linha escondida no fim)
    if not _CHALLENGE_RE.fullmatch(challenge) or not _STATE_RE.fullmatch(state):
        raise MobileAuthError(400, "Pedido de login inválido.")
    # Portas abaixo de 1024 são reservadas ao sistema
    if not 1024 <= port <= 65535:
        raise MobileAuthError(400, "Pedido de login inválido.")
    return {
        "challenge": challenge,
        "state": state,
        "port": port,
        "device_name": device_name.strip()[:80] or "Windows",
        "started_at": int(time.time()),
    }


def is_attempt_alive(attempt: dict) -> bool:
    """Dizer se a tentativa ainda está dentro do prazo."""
    return time.time() - attempt["started_at"] <= ATTEMPT_MAX_AGE


def return_url(attempt: dict, **params: str) -> str:
    """Montar o endereço de volta ao programa.

    O destino é sempre `127.0.0.1` (o próprio computador); da tentativa só vem a porta.

    Example:
        >>> return_url({"port": 5000, "state": "abc"}, error="denied")
        'http://127.0.0.1:5000/callback?error=denied&state=abc'
    """
    return f"http://127.0.0.1:{attempt['port']}/callback?" + urlencode(
        {**params, "state": attempt["state"]}
    )


def _hash(code: str) -> str:
    """Calcular o SHA-256 do código (é o que fica no banco)."""
    return hashlib.sha256(code.encode()).hexdigest()


# ─── Banco de dados (funções finas, fáceis de simular nos testes) ─────────────

def _db_insert_code(code_hash: str, challenge: str, email: str, name: str, device_name: str) -> None:
    """Apaga os códigos vencidos e grava o novo."""
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM desktop_login_codes WHERE expires_at < NOW()")
        cur.execute(
            "INSERT INTO desktop_login_codes (code_hash, challenge, email, name, device_name, expires_at) "
            "VALUES (%s, %s, %s, %s, %s, NOW() + make_interval(secs => %s))",
            (code_hash, challenge, email, name, device_name, CODE_MAX_AGE),
        )


def _db_take_code(code_hash: str) -> dict | None:
    """Marca o código como usado e o devolve; `None` se não existe, venceu ou já foi usado.

    Conferir e marcar no MESMO comando impede que dois pedidos simultâneos usem o mesmo código.
    """
    import psycopg2.extras

    from agents.db import get_conn

    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "UPDATE desktop_login_codes SET used_at = NOW() "
            "WHERE code_hash = %s AND used_at IS NULL AND expires_at > NOW() "
            "RETURNING challenge, email, name, device_name",
            (code_hash,),
        )
        row = cur.fetchone()
    return dict(row) if row else None


# ─── Operações de alto nível ──────────────────────────────────────────────────

def create_code(challenge: str, email: str, name: str, device_name: str) -> str:
    """Criar um código de uso único para uma conta que o Google já confirmou.

    Returns:
        O código em texto. Só o resumo dele é gravado.
    """
    code = secrets.token_urlsafe(32)
    _db_insert_code(_hash(code), challenge, email, name, device_name)
    return code


def redeem_code(code: str, verifier: str) -> dict:
    """Trocar o código + segredo pelos dados do login.

    O código é gasto mesmo quando o segredo está errado, para ninguém tentar por adivinhação.

    Returns:
        Dicionário com `email`, `name` e `device_name`.

    Raises:
        MobileAuthError: 401 se o código não vale mais ou o segredo não confere.
    """
    # Uma mensagem só para todos os casos: não dá pistas a quem estiver tentando adivinhar.
    recusa = MobileAuthError(401, "Este login não vale mais. Tente entrar de novo.")
    row = _db_take_code(_hash(code))
    if row is None or not _VERIFIER_RE.fullmatch(verifier):
        raise recusa
    if not hmac.compare_digest(row["challenge"], challenge_for(verifier)):
        raise recusa
    return {k: row[k] for k in ("email", "name", "device_name")}
