"""Token dos widgets da tela inicial do Android.

O widget roda código nativo (Glance + WorkManager) **fora do WebView**, sem a sessão do app. O refresh
token do app é de uso único (reusar revoga o aparelho, ver `mobile_auth.py`), então um widget não pode
renová-lo por conta própria. Este módulo emite um token próprio:

* **só vale em `/api/widgets/*`**: salt `makima-widget`, diferente do token de acesso (`makima-mobile`),
  do cookie (`makima-session`) e do botão de notificação (`makima-push-action`) — nenhum dos outros
  aceita este token, e ele não abre o resto da API;
* **atrelado ao aparelho** (`did`): revogar o aparelho em "aparelhos conectados" derruba os widgets;
* **longo** (`WIDGET_MAX_AGE_SECONDS`): o app renova sozinho toda vez que é aberto
  (`POST /api/widgets/token`), então só expira se o app ficar meses sem abrir.

Usage:
    token = issue_widget_token("eu@example.com", device_id)
    payload = read_widget_token(token)   # {"email", "did"} ou levanta WidgetAuthError
"""

import itsdangerous

from webapp.backend.config import ALLOWED_EMAIL, SESSION_SECRET
from webapp.backend.mobile_auth import is_device_active

_serializer = itsdangerous.URLSafeTimedSerializer(SESSION_SECRET, salt="makima-widget")

# 120 dias: o app renova a cada abertura; sem abrir por 4 meses o widget pede para entrar de novo.
WIDGET_MAX_AGE_SECONDS = 120 * 24 * 3600


class WidgetAuthError(Exception):
    """Token de widget inválido, vencido ou de aparelho revogado.

    Attributes:
        status: Código HTTP que o router deve devolver.
        message: Texto seguro para mostrar no widget.
    """

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def issue_widget_token(email: str, device_id: str) -> str:
    """Gerar o token dos widgets de um aparelho.

    Args:
        email: E-mail do usuário (já validado contra `ALLOWED_EMAIL`).
        device_id: Aparelho dono do token (permite revogar tudo de uma vez).

    Returns:
        Token assinado, seguro para guardar no armazenamento do app.
    """
    return _serializer.dumps({"email": email, "did": device_id})


def read_widget_token(token: str) -> dict:
    """Validar o token do widget.

    Args:
        token: Valor depois de `Bearer ` no cabeçalho `Authorization`.

    Returns:
        Dicionário com `email` e `did`.

    Raises:
        WidgetAuthError: 401 se o token for inválido, vencido ou o aparelho estiver revogado;
            403 se o e-mail do token não for mais o autorizado.
    """
    try:
        payload: dict = _serializer.loads(token, max_age=WIDGET_MAX_AGE_SECONDS)
    except itsdangerous.SignatureExpired as exc:
        raise WidgetAuthError(401, "Sessão do widget expirou. Abra o app.") from exc
    except itsdangerous.BadData as exc:
        raise WidgetAuthError(401, "Token do widget inválido.") from exc

    device_id = payload.get("did", "")
    if not device_id or not is_device_active(device_id):
        raise WidgetAuthError(401, "Aparelho desconectado. Entre de novo no app.")
    if ALLOWED_EMAIL and payload.get("email", "").lower() != ALLOWED_EMAIL.lower():
        raise WidgetAuthError(403, "Acesso negado.")
    return payload
