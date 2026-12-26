# Contrato: ponte entre o site e o Windows

O site chama a ponte só por `webapp/frontend/src/native/desktop.ts`. Fora do programa, tudo responde "não disponível" e a tela segue o caminho web.

## Marco 1

| Comando | Argumentos | Efeito |
|---|---|---|
| `desktop_info` | — | `version` e lista `features` |
| `open_agent_window` | `path` | Abre ou traz à frente a janela do agente |
| `lock_now` | — | Oculta todas as janelas até a identificação. Recusado com o bloqueio desligado |
| `sign_in` | — | Renova pelo cofre ou entra pelo navegador, e põe a sessão na janela. Falha: `{code}`, com `code` em `desistiu`, `cancelado`, `expirou`, `negado`, `sem-conexao`, `servidor`, `navegador`, `cofre` ou `programa` |
| `cancel_sign_in` | — | Desiste do login em andamento e fecha a porta |
| `sign_out` | — | Revoga no servidor e apaga cofre e cookie. Sem conexão, falha sem apagar nada |
| `clear_local_data` | — | Limpa o WebView. Último passo da saída; recusado com a conta aberta |
| `get_prefs`, `set_pref` | `key`, `value` | Só `lock_enabled`, `lock_on_minimize` e `lock_idle_minutes` (0, 5, 15 ou 30). `set_pref` devolve o valor anterior para o Desfazer; `get_prefs` informa também `hello` |

## Regras

- Liberada só para o endereço exato da Makima, por `capabilities/site.json`.
- `path` precisa começar com `/`, ser interno e estar entre as rotas de agente conhecidas.
- Nunca expõe token, arquivo, processo, terminal nem área de transferência.
- Navegação para outro endereço abre no navegador padrão, sem ponte.
- `features` decide a tela, não a versão: recurso ausente é oferecido como atualização. Nome publicado não muda de sentido.
- `login` em `features` indica `sign_in`, `cancel_sign_in`, `sign_out` e `clear_local_data`.
- `lock` em `features` indica `lock_now`, `get_prefs` e `set_pref`.
- Comando novo exige linha nesta tabela e versão nova do programa.

## Telas do próprio programa

| Comando | Argumentos | Efeito |
|---|---|---|
| `connect` | — | Confere o servidor e abre o site. Falha: `{code, status}`, com `code` em `sem-conexao`, `demorou` ou `servidor` |
| `lock_info`, `unlock`, `cancel_unlock` | — | Só a janela de bloqueio, por `capabilities/lock.json` |

Só as telas locais podem usar. O site é recusado.

## Previsto

`tray` (US5), `updates` (US6), `notices` (US7), `quick` (US8), `mini` (US9), `imports` (US10), `widgets` (US11), `handoff` (US12), `voice` (US13), `routines` (US14).
