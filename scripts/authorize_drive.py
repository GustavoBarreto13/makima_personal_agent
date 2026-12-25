"""Autorizar a Nami a guardar boletos no Google Drive. Rodar uma única vez, num computador com navegador.

Abre o navegador para o dono autorizar e imprime as variáveis de ambiente para copiar no .env e no Dokploy. O acesso
pedido é o menor que existe (`drive.file`): a Nami só vê os arquivos que ela mesma criar, nunca o resto do Drive.

Pré-requisito:
    No Google Cloud Console, ativar a "Google Drive API", criar uma credencial OAuth 2.0 do tipo "Desktop App", baixar o
    JSON e salvá-lo como scripts/client_secret_drive.json (não vai para o git).

Usage:
    python scripts/authorize_drive.py
"""

import os

from google_auth_oauthlib.flow import InstalledAppFlow

# O mesmo escopo de agents/nami/drive_boletos.py.
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CLIENT_SECRET_FILE = os.path.join(os.path.dirname(__file__), "client_secret_drive.json")


def main() -> None:
    """Executar a autorização e imprimir os valores das variáveis de ambiente"""
    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET_FILE, SCOPES)
    # "offline" + "consent" garantem o refresh_token, que é o que mantém o acesso sem pedir de novo.
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    print("\n=== Copie os valores abaixo para o .env e para o Dokploy (makima-web) ===\n")
    print(f"GOOGLE_DRIVE_BOLETOS_CLIENT_ID={flow.client_config['client_id']}")
    print(f"GOOGLE_DRIVE_BOLETOS_CLIENT_SECRET={flow.client_config['client_secret']}")
    print(f"GOOGLE_DRIVE_BOLETOS_REFRESH_TOKEN={creds.refresh_token}")


if __name__ == "__main__":
    main()
