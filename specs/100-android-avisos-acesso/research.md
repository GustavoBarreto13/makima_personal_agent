# Pesquisa e decisões: Avisos, acesso e proteção

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Foco como aviso fixo com cronômetro do sistema, **sem** serviço em segundo plano | O Android conta sozinho. Serviço exige tipo declarado, gasta bateria e o fabricante mata | Serviço em primeiro plano do tipo "uso especial" |
| D2 | Pedir destaque (Live Update) quando o Android oferecer | É para atividade com começo e fim, como o foco. Exige título, aviso fixo e a permissão própria. Sem suporte, fica o aviso comum | Exigir Android 16 |
| D3 | Viagem, compromisso e gravação não viram atividade fixa | O Android diz que compromisso futuro não é uso adequado. Gravar é segurar o botão, com a tela aberta | Aviso fixo de viagem |
| D4 | Fim do foco por alarme do aparelho, marcado ao começar e refeito ao pausar | Funciona sem internet e com o app fechado | Push do servidor na hora exata |
| D5 | Pausa ou fim em outro aparelho chega por push silencioso `focus_changed` | Mesmo caminho de `widgets_changed` (spec 098) | Consultar sempre |
| D6 | Retirar aviso resolvido com push silencioso `notice_done`, usando a mesma etiqueta do aviso | O Android remove pelo par etiqueta e número | Deixar vencer |
| D7 | Botões novos entram em `ACTIONS_BY_KIND`, com token preso ao item | Já é o caminho seguro usado hoje | Usar a sessão do app no botão |
| D8 | Preferência por aparelho em tabela nova; silêncio em coluna de `mobile_devices` | O servidor precisa saber antes de enviar | Filtrar só no celular, que não vale para o Windows |
| D9 | Proteção guardada no armazenamento seguro do Android e lida pelo código nativo | Widget, aviso e atalho rodam sem a tela web | Só na web |
| D10 | A busca recebe a lista de agentes liberados e nem consulta os trancados | Esconder depois ainda vazaria contagem | Filtrar o resultado na tela |
| D11 | Blocos do painel abrem tela por `PendingIntent`, com desbloqueio antes | A forma antiga falha em apps para Android 14 ou mais novo | Agir com o celular bloqueado |
| D12 | Atividade do foco em duas colunas opcionais da sessão | Leitura e jogo ganham relógio sem tabela nova | Uma tabela de atividades |
| D13 | Com código próprio, a digital é pedida sem aceitar o PIN do celular (`allowDeviceCredential: false`) | O app hoje aceita, em `AppLock.tsx`. O Android também recomenda não cair para o PIN em app sensível | Manter o PIN do celular como saída |
| D14 | Conferência do código no nativo: PBKDF2 com sal, selado por uma chave do cofre do Android. Erros e espera no mesmo lugar | Copiar o arquivo para outro aparelho não permite testar códigos | Guardar o código ou conferir na web |
| D15 | Digital ligada a uma chave que o Android invalida quando uma digital nova é cadastrada | Sem isso, quem sabe o PIN do celular cadastra a própria digital e entra | Confiar em qualquer digital do celular |
| D16 | Três tipos, um ativo | PIN é rápido, padrão é visual e senha é a mais forte. Mais que isso vira escolha demais | Dois códigos seguidos |
| D17 | Liberação por outro aparelho: permissão de 10 minutos no servidor, usada uma vez, que só serve para criar outro código | O servidor nunca conhece o código | Mandar código por e-mail, que está no mesmo celular |
| D18 | Reentrar com o Google não libera o código esquecido | O celular já está na conta Google: um toque anularia a proteção | Login do Google como recuperação |

**Fontes**: [autenticação no app](https://developer.android.com/security/fraud-prevention/authentication), [chave e digital nova](https://developer.android.com/reference/android/security/keystore/KeyGenParameterSpec.Builder), [Live Updates](https://developer.android.com/develop/ui/views/notifications/live-update), [tipos de serviço](https://developer.android.com/develop/background-work/services/fgs/service-types), [blocos do painel](https://developer.android.com/develop/ui/views/quicksettings-tiles).

**A conferir em T001**: se a chave da digital é invalidada como esperado no celular do Gustavo; se o cronômetro regressivo aparece no aviso do celular do Gustavo e qual permissão o alarme exato exige na versão dele.
