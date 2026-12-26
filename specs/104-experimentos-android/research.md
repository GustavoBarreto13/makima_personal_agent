# Pesquisa e decisões: Experimentos

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Levar `src/routines/` ao Android sem os passos de programa e mini janela | Prévia, parar e desfazer já existem e têm teste | Motor novo |
| D2 | Etiqueta com `makima://t/<código>` | O Android não lê etiquetas com a tela bloqueada, e link web em etiqueta mudou de comportamento no Android 16 | Gravar o destino ou um link https |
| D3 | Código aleatório resolvido na lista da conta, no aparelho | Etiqueta copiada não revela nada | Assinar o conteúdo |
| D4 | Bolha pela conversa do Android (`MessagingStyle` e atalho com `Person`) | É o caminho oficial. Janela por cima de tudo pede permissão ampla | Sobreposição de tela |
| D5 | Assistente por uma tela que atende `ACTION_ASSIST` | Basta para poder ser escolhida. O serviço completo de voz ficaria sempre ativo | `VoiceInteractionService` |
| D6 | Relógio em dois passos: primeiro os avisos que o Android já espelha, depois, se valer, um app Wear | O primeiro quase não custa | App no relógio direto |
| D7 | App do relógio falaria com o celular pela Data Layer, com o mesmo pacote e assinatura | Exigência do Google, e a sessão fica só no celular | Login no relógio |
| D8 | Localização por cerca virtual (geofence), raio a partir de 150 m | O sistema avisa a chegada. Pode atrasar de 2 a 6 minutos | Acompanhar a posição |
| D9 | Tasker por um receptor com chave própria e lista de ações liberadas | Revogar é trocar a chave | Aceitar qualquer link |
| D10 | Preferências e dados dos experimentos ficam no aparelho | Desligar apaga tudo de uma vez | Tabela no servidor |

**Limites confirmados**

- Localização em segundo plano exige duas permissões, e a segunda é dada nas configurações do Android.
- Só um app por vez é o assistente. Escolher a Makima tira o atual, o que a tela precisa avisar.
- O relógio pode não mostrar o foco como atividade viva: cada fabricante decide.

**Fontes**: [cercas virtuais](https://developer.android.com/develop/sensors-and-location/location/geofencing), [NFC](https://developer.android.com/develop/connectivity/nfc/nfc), [bolhas](https://developer.android.com/develop/ui/compose/notifications/bubbles), [papel de assistente](https://developer.android.com/reference/androidx/core/role/RoleManagerCompat), [avisos no relógio](https://developer.android.com/training/wearables/notifications), [Data Layer](https://developer.android.com/training/wearables/data/overview).

**A conferir em cada protótipo**: comportamento na versão do Android e no Galaxy Watch do Gustavo.
