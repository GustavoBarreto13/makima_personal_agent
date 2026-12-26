# Quickstart: conferir o Makima Desktop

## Preparo

- Windows 11 x64 limpo (computador ou máquina virtual), de preferência com dois monitores para a história 4.
- Instalador baixado da execução manual de `desktop.yml`.
- Servidor com as rotas de [auth.md](contracts/auth.md) publicadas.

## Verificações automáticas

```bash
python -m pytest tests/test_auth_desktop.py tests/test_auth_mobile.py tests/test_auth_oauth_next.py
cd webapp/frontend && npx vitest run src/native      # Node 22
cd desktop/src-tauri && cargo test                    # roda no GitHub Actions
```

## Marco 1

**História 1**
1. Instalar e abrir pelo Iniciar, sem terminal. Anotar tempo de abertura e memória.
2. Desligar a rede e abrir: tela de recuperação. Religar e tentar de novo: segue sem reinstalar.

**História 2**
1. Entrar pelo navegador, reiniciar o Windows e abrir: já conectado.
2. Cancelar um login e abrir de novo o endereço de retorno: recusado.
3. Revogar o aparelho pelo site: em até 1 minuto o programa pede login.
4. Bloquear, sair e abrir de novo: nenhum dado anterior.
5. Procurar `token`, `code=` e o e-mail nos registros do programa: nada.

**História 3**
1. Publicar duas mudanças visíveis: as duas aparecem sem reinstalar.
2. Com uma nota aberta e foco ligado, adiar e depois atualizar: texto e foco preservados.
3. Conferir as duas versões em Ajuda.
4. Criar tarefa no programa, ver no Android e desfazer no programa.
5. Repetir login e criação de tarefa no navegador comum e no Android.

**História 4**
1. Abrir Kaguya e Kurisu lado a lado e percorrer os atalhos de [ui.md](contracts/ui.md) sem mouse.
2. Desconectar um monitor: as duas janelas continuam visíveis.
3. Ctrl + Z dentro e fora de um editor.
4. Abrir de novo pelo Iniciar: a mesma janela vem à frente.

## Marcos 2 e 3

Cada história usa o "Independent Test" e os cenários da [spec](spec.md). O roteiro detalhado entra aqui quando ela for escolhida.
