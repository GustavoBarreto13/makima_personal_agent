"""Guardar boletos numa pasta privada do Google Drive (spec 092, FR-062 e FR-064).

Fala direto com a API do Google, sem intermediário, com o escopo mínimo `drive.file`: a Nami só enxerga os arquivos que ela
mesma criou. A credencial é própria (não é a do Calendar) e vem do ambiente; sem ela, `cliente()` devolve None e o resto
da Nami funciona igual, com o PDF guardado só na Makima.

    GOOGLE_DRIVE_BOLETOS_CLIENT_ID, GOOGLE_DRIVE_BOLETOS_CLIENT_SECRET, GOOGLE_DRIVE_BOLETOS_REFRESH_TOKEN

Para gerar os valores: `python scripts/authorize_drive.py`.

Usage:
    if drive := cliente():
        arquivo = drive.enviar(boleto_id, "boleto.pdf", conteudo)
"""

from __future__ import annotations

import io
import os
from typing import Any, Protocol

ESCOPOS = ["https://www.googleapis.com/auth/drive.file"]
PASTA = "Boletos da Makima"
_VARIAVEIS = ("GOOGLE_DRIVE_BOLETOS_CLIENT_ID", "GOOGLE_DRIVE_BOLETOS_CLIENT_SECRET", "GOOGLE_DRIVE_BOLETOS_REFRESH_TOKEN")
_TEMPO = 20      # segundos: o Drive lento não pode segurar a tela


class Drive(Protocol):
    """O que a Nami precisa do Drive; os testes usam um falso com as mesmas duas funções"""

    def enviar(self, boleto_id: str, nome: str, conteudo: bytes) -> dict:
        """Guardar o PDF e devolver ``{id, link}``; repetir com o mesmo boleto não cria outro arquivo"""

    def para_lixeira(self, file_id: str) -> None:
        """Mandar o arquivo para a lixeira do Drive (dá para recuperar por 30 dias)"""


class DriveGoogle:
    """Cliente de verdade, sobre a API v3 do Google Drive"""

    def __init__(self, servico: Any) -> None:
        self._arquivos = servico.files()

    def _achar(self, filtro: str) -> dict | None:
        """Buscar um arquivo nosso que não esteja na lixeira"""
        achados = self._arquivos.list(q=f"{filtro} and trashed = false", fields="files(id, webViewLink)", pageSize=1).execute()
        return next(iter(achados.get("files", [])), None)

    def _pasta(self) -> str:
        """Achar a pasta de boletos, ou criá-la na primeira vez; ela nasce privada"""
        marca = {"makima": "pasta-boletos"}
        achada = self._achar("appProperties has { key='makima' and value='pasta-boletos' }")
        return (achada or self._arquivos.create(
            body={"name": PASTA, "mimeType": "application/vnd.google-apps.folder", "appProperties": marca}, fields="id").execute())["id"]

    def enviar(self, boleto_id: str, nome: str, conteudo: bytes) -> dict:
        """Ver `Drive.enviar`"""
        from googleapiclient.http import MediaIoBaseUpload

        # O id do boleto vai junto do arquivo: se a Makima caiu depois de enviar, a próxima tentativa acha o mesmo.
        feito = self._achar(f"appProperties has {{ key='makima_boleto' and value='{boleto_id}' }}") or self._arquivos.create(
            body={"name": nome, "parents": [self._pasta()], "appProperties": {"makima_boleto": boleto_id}},
            media_body=MediaIoBaseUpload(io.BytesIO(conteudo), mimetype="application/pdf"), fields="id, webViewLink").execute()
        return {"id": feito["id"], "link": feito.get("webViewLink")}

    def para_lixeira(self, file_id: str) -> None:
        """Ver `Drive.para_lixeira`"""
        self._arquivos.update(fileId=file_id, body={"trashed": True}).execute()


def ligado() -> bool:
    """Dizer se a credencial do Drive está configurada"""
    return all(os.environ.get(v) for v in _VARIAVEIS)


def cliente() -> Drive | None:
    """Montar o cliente do Drive, ou None se ele ainda não foi ligado"""
    if not ligado():
        return None
    import httplib2
    from google.oauth2.credentials import Credentials
    from google_auth_httplib2 import AuthorizedHttp
    from googleapiclient.discovery import build

    id_, segredo, renovar = (os.environ[v] for v in _VARIAVEIS)
    credencial = Credentials(None, refresh_token=renovar, client_id=id_, client_secret=segredo,
                             token_uri="https://oauth2.googleapis.com/token", scopes=ESCOPOS)
    return DriveGoogle(build("drive", "v3", http=AuthorizedHttp(credencial, http=httplib2.Http(timeout=_TEMPO)), cache_discovery=False))
