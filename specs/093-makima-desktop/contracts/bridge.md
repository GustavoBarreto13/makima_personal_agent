# Contrato: ponte entre o site e o Windows

O site chama a ponte só por `webapp/frontend/src/native/desktop.ts`. Fora do programa, tudo responde "não disponível" e a tela segue o caminho web.

## Marco 1

| Comando | Argumentos | Efeito |
|---|---|---|
| `desktop_info` | — | `version` e lista `features` |
| `open_agent_window` | `path` | Abre ou traz à frente a janela do agente |
| `lock_now` | — | Oculta todas as janelas até a identificação |
| `sign_out` | — | Revoga, limpa WebView e cofre, volta ao login |
| `get_prefs`, `set_pref` | `key`, `value` | Só chaves conhecidas; devolve o valor anterior para o Desfazer |

## Regras

- Liberada só para o endereço exato da Makima, por `capabilities/site.json`.
- `path` precisa começar com `/`, ser interno e estar entre as rotas de agente conhecidas.
- Nunca expõe token, arquivo, processo, terminal nem área de transferência.
- Navegação para outro endereço abre no navegador padrão, sem ponte.
- `features` decide a tela, não a versão: recurso ausente é oferecido como atualização. Nome publicado não muda de sentido.
- Comando novo exige linha nesta tabela e versão nova do programa.

## Telas do próprio programa

| Comando | Argumentos | Efeito |
|---|---|---|
| `connect` | — | Confere o servidor e abre o site. Falha: `{code, status}`, com `code` em `sem-conexao`, `demorou` ou `servidor` |

Só as telas locais podem usar. O site é recusado.

## Previsto

`tray` (US5), `updates` (US6), `notices` (US7), `quick` (US8), `mini` (US9), `imports` (US10), `widgets` (US11), `handoff` (US12), `voice` (US13), `routines` (US14).
