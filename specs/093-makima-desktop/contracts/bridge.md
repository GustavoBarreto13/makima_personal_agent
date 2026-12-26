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
| `toggle_fullscreen` | — | Liga ou desliga a tela cheia da janela que pediu |

## Marco 2

| Comando | Argumentos | Efeito |
|---|---|---|
| `open_in_main` | `path` | Mostra uma tela na janela principal e a traz à frente. Mesmas regras de `open_agent_window` |
| `check_update` | — | `{version, notes, skipped}` ou nada |
| `install_update`, `restore_previous` | — | Baixa, confere a assinatura e reinicia. Falha não muda nada |
| `close_quick` | — | Esconde o Quick e devolve o foco ao programa anterior |
| `open_mini` | `kind`, `id` | `foco`, `nota` ou `conversa`. `id` só com letras, números, `-` e `_` |
| `toggle_pin` | — | Liga ou desliga "por cima" na mini janela que pediu. Devolve como ficou |

`set_pref` aceita também `close_action` (`ask`, `tray`, `quit`), `start_with_windows`, `start_minimized`, `open_at`, `quick_shortcut`, `notices` e `notices_text`. Atalho de outro programa falha com `atalho-em-uso` e mantém o anterior. `get_prefs` informa também `shortcuts`.

## Marco 3

| Comando | Argumentos | Efeito |
|---|---|---|
| `open_import` | — | Abre a janela Enviar, ou avisa a que já existe |
| `take_import` | — | Só a janela `enviar`. Entrega o próximo arquivo escolhido no Windows, uma vez: `{name, data, left}`, com `data` em base64, ou nada. Falha: `formato`, `conteudo`, `grande`, `vazio`, `sumiu` ou `janela` |
| `capture_region` | — | Só a janela `enviar`. Abre o recorte do Windows e volta quando a pessoa recortar. Devolve se houve recorte; a imagem só entra quando ela cola |

| `widgets_list` | — | `{widgets: [{id, kind, reveal}], hidden}` |
| `widget_add` | `kind` | Cria e abre. Falha com `limite` a partir de oito |
| `widget_remove`, `widget_restore` | `id`; `widget` | Remove e devolve o widget; o Desfazer recoloca o mesmo, no mesmo lugar |
| `widget_reveal` | `id`, `reveal` | Mostra ou esconde os itens privados daquele widget |
| `widgets_hide` | `hidden` | Esconde ou mostra todos |
| `drag_widget` | — | Só um widget: começa a arrastar a própria janela |

| `voice_start` | — | Liga o microfone. Falha com `desligada`, `microfone`, `politica` (reconhecimento online desligado no Windows), `idioma` ou `curto` (soltou antes de ligar) |
| `voice_stop` | — | Desliga e devolve o texto falado |
| `voice_cancel` | — | Desliga e joga fora |

`character_open`, `character_drag` e `character_hide` são só da janela da personagem, que é local.

| `routines_get` | — | Programas (`id`, `name`) e rotinas; `routines: null` = nunca mudadas |
| `routines_save` | `routines` | Guarda a lista inteira. Recusa passo com tela ou programa desconhecido |
| `program_add` | — | Abre a escolha do Windows. Devolve `id` e `name`, ou `null` se a pessoa desistiu |
| `program_remove` / `program_restore` | `id` | Tira do cadastro ou desfaz, até fechar o programa |
| `program_open` | `id` | Abre um programa cadastrado, sem argumentos vindos do site |

### Links `makima://`

| Link | Abre |
|---|---|
| `capturar`, `foco`, `enviar` | Registrar rápido, foco em janela pequena, Enviar |
| `makima`, `<agente>/…`, `avisos/<id>` | A tela, na janela principal |

Outro destino, `..`, `%` ou mais de 300 letras: não abre nada. Com um link nos argumentos, qualquer arquivo junto é ignorado.

### Avisos do programa para o site

| Evento na janela | Efeito |
|---|---|
| `makima:go` | `detail` é um caminho interno ou um link `makima://` conhecido. O site confere e navega sem recarregar |
| `makima:import` | Chegou mais um arquivo: a janela Enviar chama `take_import` |
| `makima:widgets` | A lista mudou: ler de novo |
| `makima:quick-open` | O Quick reapareceu: pôr o cursor no campo |

## Regras

- Liberada só para o endereço exato da Makima, por `capabilities/site.json`.
- `path` precisa começar com `/`, ser interno e estar entre as rotas de agente conhecidas.
- Nunca expõe token, caminho de arquivo, processo, terminal nem área de transferência.
- Navegação para outro endereço abre no navegador padrão, sem ponte.
- `features` decide a tela, não a versão: recurso ausente é oferecido como atualização. Nome publicado não muda de sentido.
- `login` em `features` indica `sign_in`, `cancel_sign_in`, `sign_out` e `clear_local_data`.
- `lock` em `features` indica `lock_now`, `get_prefs` e `set_pref`.
- `windows`, `tray`, `updates`, `notices`, `quick` e `mini` indicam os recursos das histórias 4 a 9.
- `imports` indica os três comandos da história 10. Arquivo só chega ao site quando a pessoa o escolheu no Windows.
- `widgets` indica os comandos da história 11.
- `glass` indica que a janela do widget é transparente. Sem ele, o site pinta o fundo inteiro.
- `routines` indica rotinas e programas cadastrados.
- `voice` indica a voz e a personagem.
- Comando novo exige linha nesta tabela e versão nova do programa.

## Telas do próprio programa

| Comando | Argumentos | Efeito |
|---|---|---|
| `connect` | — | Confere o servidor e abre o site. Falha: `{code, status}`, com `code` em `sem-conexao`, `demorou` ou `servidor` |
| `lock_info`, `unlock`, `cancel_unlock` | — | Só a janela de bloqueio, por `capabilities/lock.json` |
| `close_choice` | escolha | Só a pergunta do primeiro fechamento, por `capabilities/close.json` |

Só as telas locais podem usar. O site é recusado.
