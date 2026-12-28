# Pesquisa e decisões: Continuidade

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Uma tabela `resume_points`, com um registro por item | Oferta precisa da posição mais recente, sem histórico | Colunas em cada agente |
| D2 | Posição da nota pelo texto (`pos` e trecho curto), como em `navMemory.ts` | Funciona em telas de tamanhos diferentes | Pixels de rolagem |
| D3 | Gravar o ponto ao sair da tela ou a cada 30 s de leitura | Poucas gravações, sem perder muito | A cada rolagem |
| D4 | Ampliar `device_handoffs` com `kind` e a referência ao item da caixa | Aceite, recusa e validade já existem | Fila nova de envios |
| D5 | Conteúdo é gravado como `inbox_items` já no envio. A resposta decide se abre ou fica guardado | Nada se perde se o destino sumir | Guardar o conteúdo no próprio envio |
| D6 | Push silencioso para o celular olhar na hora. No Windows continua a checagem de 1 minuto | Reusa o que existe | Conexão sempre aberta |
| D7 | Em uso = pedido autenticado com a tela visível nos últimos 2 minutos. Só hora, sobrescrita | Informação mínima | Registrar telas ou programas |
| D8 | Aviso segurado por 5 minutos pelo scheduler, que já entrega avisos | Um lugar só decide | Cada aparelho decidir |

**A conferir em T001**: se o leitor de PDF atual informa e aceita a página, e se o chat já guarda a conversa certa nos dois lados.

## O que T001 e T006 acharam (27/12/2026)

- **PDF**: a Makima não tem leitor próprio. O arquivo abre em outra aba, então não há página para lembrar. O servidor já aceita `pdf`, para quando houver um.
- **Chat**: o ponto guardado é a mensagem no topo da tela e se a pessoa estava no fim (`end`). No fim, nada é oferecido.
- **Foco**: a sessão é única no servidor, que recusa começar outra.
- **Cartões, leituras, jogos e viagem**: o andamento já vem só do servidor. No aparelho ficam apenas preferências de visual e rascunhos. Nada a corrigir.
