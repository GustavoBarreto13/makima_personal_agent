# Módulo: desktop

Programa Tauri 2 (Rust + WebView2) que mostra o site publicado da Makima no Windows. Spec, plano e contratos: `specs/093-makima-desktop/`.

## Arquivos

| Arquivo | Papel |
|---|---|
| `src-tauri/src/lib.rs` | Abre a janela e decide para onde vão os links |
| `src-tauri/src/bridge.rs` | Endereço da Makima, regras de origem e comandos liberados ao site |
| `src-tauri/src/auth.rs` | Entrar pelo navegador, renovar ao abrir e sair. Usa o token uma vez só: repetir desconecta o aparelho |
| `src-tauri/src/vault.rs` | Token no Gerenciador de Credenciais. Fora do Windows, só na memória |
| `src-tauri/src/lock.rs` | Esconde a janela e mostra `lock.html`: botão, suspensão, inatividade, minimizar e ao abrir |
| `src-tauri/src/hello.rs` | Pedido do Windows Hello. Com Hello disponível, o navegador não desbloqueia |
| `src-tauri/src/prefs.rs` | `prefs.json`. Arquivo estragado liga o bloqueio, nunca desliga |
| `src-tauri/src/startup.rs` | Confere o servidor antes de abrir o site e explica a falha |
| `src-tauri/src/diagnostics.rs` | `makima.log`: só códigos fixos, nunca texto livre |
| `src-tauri/build.rs` | Lista dos comandos que exigem permissão |
| `src-tauri/capabilities/` | `local.json` (telas do programa) e `site.json` (site publicado) |
| `src/` | Telas locais "conectando" e "sem conexão", que abrem sem internet. As telas dos agentes ficam em `webapp/frontend/` |

No site, só `webapp/frontend/src/native/desktop.ts` conversa com o programa.

## Regras

- **Comando novo** entra em cinco lugares: função em `bridge.rs`, `generate_handler!`, `build.rs`, arquivo de `capabilities/` e tabela de `contracts/bridge.md`. Fora do `build.rs`, ele ficaria liberado a todas as janelas.
- O endereço da Makima está em `bridge.rs` e em `site.json`. Um teste avisa se só um mudar.
- Nunca expor ao site token, arquivo, processo, terminal ou área de transferência.
- Nunca registrar endereço completo, código de login, token ou cookie.
- No Windows, ler cookies na linha principal trava o programa. Usar outra linha (`std::thread`) ou comando `async`.
- `*.json` é ignorado pelo Git no repositório. Arquivo JSON novo aqui precisa de exceção no `.gitignore`.
- O Google recusa login dentro da janela. Até a história 2, a janela mostra o site, mas não entra na conta.
