# Nami: guia de uso

Rascunho da spec 092. Vale depois que a primeira entrega estiver publicada.

## A Nami em 5 linhas

1. **Livre esta semana** é quanto dá para gastar nesta semana. Contas fixas do mês e o que está em "Pra conferir" já saíram dessa conta.
2. **Pra conferir** mostra o que o banco avisou, até 3 por vez. Nada é lançado sozinho.
3. **Tá certo** lança. **Ignorar** tira da lista e devolve o valor ao livre.
4. **Desfazer** vale por 10 minutos: no aviso, na linha "Desfazer · …" do Início ou com Ctrl+Z no computador.
5. **Recomeçar de hoje** fica em "Ver detalhes do mês". Os números passam a contar de hoje, e nada é apagado.

Ficou uns dias sem abrir? Tudo bem. Comece por uma compra só.

## Primeira vez: 3 passos

1. **Quanto entra por mês?** Pode ser aproximado. O saldo da conta é opcional.
2. **Quais contas são fixas?** Toque nas suas e ponha um valor aproximado.
3. **Qual cartão você usa?** Nome, final e dia do vencimento.

Toque em **Continuar** e, no fim, em **Ver quanto está livre**. Em qualquer passo dá para usar **Pular por agora** ou **Voltar**. No mês em que você começa, o número é uma estimativa.

## O Início

- **Livre esta semana:** o número grande, com quanto dá por dia. É a parte do livre do mês que cabe nos próximos 7 dias. Toque em **Mês** para ver o mês inteiro.
- **Se passou do que entra:** o número mostra quanto passou no mês. O passo é pequeno: até o fim do mês, só o que já está previsto. No mês seguinte a conta começa de novo.
- **Pra conferir:** para mudar a categoria, toque nela (aparece como "… · trocar"). Se faltar algo, o botão é **Completar**. Com mais de uma pronta, há **Tudo certo nestas N**.
- Se parecer repetido, a Nami pergunta: **É o mesmo** ou **É outro gasto**. Se parecer uma conta sua: **É essa** ou **É outra**.
- **Próximo vencimento:** **Paguei** lança o valor esperado. Se foi outro, **Outro valor**. Fatura de cartão: **Pagar**.
- **Lançar:** escreva numa linha, por exemplo `45 ifood @nubank`.
- O livre já desconta a parcela de empréstimo do mês e a parte combinada no plano de dívidas. O total que você deve nunca sai do livre.
- Se um débito parecer a parcela de um empréstimo, a Nami pergunta: **É essa** abate o empréstimo, **É outro gasto** lança separado.
- **Menu:** Início, Lançamentos e Cartões ficam à vista. O resto (recorrentes, resumo, contas, parcelamentos, empréstimos, orçamentos e lista de compras) está em **Mais**, junto com **Minhas dívidas**.
- **Botão +:** no celular, ele fica nas outras telas. No Início, use a linha **Lançar**; ao tocar nela aparece o formulário completo.

## Minhas dívidas

Fica em **Mais**. Quando há parcela no mês ou algo atrasado, o Início também mostra o caminho. Tudo ali tem **Desfazer**.

- **O passo de agora:** uma coisa só. Toque em **Paguei** e confira o valor.
- **Como sair delas:** três ritmos, Leve, Equilibrado (já marcado) ou Rápido. Cada um diz quanto vai por mês, quanto sobra, quando acaba e os juros. Se um ritmo não vence os juros, ele não aparece e a tela diz o mínimo por mês que faz a dívida cair. Se nada couber, o caminho é renegociar, com o valor que dá para oferecer.
- **Pagou por outro lugar?** Vale igual. A fatura paga em **Cartões** também conta como a parte do mês.
- **Quando uma dívida zera:** toque em **Passar para ela** e o valor que sobrou vai para a próxima.
- **Este mês só o mínimo:** para um mês difícil. A previsão se ajusta e o plano segue no mês seguinte.
- **Parcelei com o banco:** diga em quantas vezes e o valor. A fatura sai do atraso e as parcelas vão para os próximos meses.
- **Já acertei:** para dívida com pessoa perdoada ou paga por fora. Não lança gasto.
- **Se precisar:** o que pagar primeiro num mês apertado e a comparação de uma proposta do banco.

Empréstimo que **já sai do salário** não pede conta nem "Paguei": a parcela já vem descontada da renda.

Dívida com pessoa sem data fica só na lista. Com dia certo, entra em "A pagar".

### As palavras

- **Rotativo:** quando a fatura não é paga inteira, o que faltou vira dívida com juros, dos mais altos que existem.
- **Mínimo:** o menor valor que o banco aceita para a fatura não atrasar. O resto vai para o rotativo.
- **Parcelar a fatura:** o banco divide em parcelas fixas. Quase sempre custa menos que o rotativo e tem data para acabar.
- **Mais cara primeiro:** o extra vai para a de juros maiores. Você paga menos no total.
- **Menor primeiro:** o extra vai para a menor. Ela some logo, mas pode custar um pouco mais.

O custo do atraso é sempre uma estimativa. Para chegar mais perto, abra o cartão, toque em **Editar** e preencha **Juros ao mês**.

## A notificação no celular

Cada compra nova gera um aviso da Nami.

- **Tá certo** lança e **Ignorar** tira da lista, sem abrir o app.
- Depois do toque, o aviso mostra **Desfazer**.
- Os botões só aparecem com a **versão nova do app** instalada. Sem ela, o aviso chega sem eles.
- Se houver algo a responder (parece repetido, pode ser uma conta, falta o cartão), toque no aviso: o app abre.
- A partir da 3ª compra em 10 minutos, vem um aviso só. Todas continuam em "Pra conferir".

### Esconder o valor na tela bloqueada

O aviso da Nami já é marcado como privado. Para o Android esconder o conteúdo, abra **Configurações → Notificações → Notificações na tela de bloqueio** e escolha **ocultar conteúdo sensível** **(a confirmar no aparelho: os nomes mudam)**.

---

## Ligar os avisos do Nubank (MacroDroid)

O MacroDroid é um app que repete tarefas no celular. Aqui ele lê o aviso do Nubank e manda para a sua Makima.

Tenha à mão:

- `<endereço-da-sua-Makima>`
- `<token-do-banco>`: a senha desse canal. É o que vem depois de `banco=` na variável `HOOK_TOKENS`, no servidor.

Os nomes abaixo estão em inglês. No seu aparelho podem aparecer traduzidos. O que está marcado **(a confirmar)** ainda não foi visto na documentação oficial nem no aparelho.

Pode fazer um passo por vez e parar no meio.

### 1. Gatilho (quando a tarefa começa)

1. Instale o MacroDroid e crie uma **macro** (uma tarefa automática) chamada `Nami Nubank`.
2. Adicione o gatilho **Notification** e escolha **Notification Received** (notificação recebida). [Documentação](https://wiki.macrodroid.com/wiki/index.php/Trigger:_Notification)
3. Filtre pelo app **Nubank** (`com.nu.production`). Não filtre por palavras: a Nami já separa o que é compra.
4. Quando o Android pedir, libere o **acesso às notificações** para o MacroDroid.

Se o Android disser que a opção é restrita: abra as informações do app MacroDroid, toque no menu de três pontos e em "Permitir configurações restritas" **(a confirmar)**.

### 2. Limpar o texto

Aspas ou uma quebra de linha no aviso estragam o envio. Por isso o texto passa por uma limpeza antes.

1. Crie duas **variáveis locais** (caixinhas para guardar texto) do tipo texto: `titulo` e `texto`. [Documentação](https://wiki.macrodroid.com/wiki/index.php?title=Variables)
2. Ação **Set Variable** (definir variável): em `titulo`, coloque `{not_title}`, o título do aviso.
3. Outra **Set Variable**: em `texto`, coloque `{notification}`, o corpo do aviso. [Os dois nomes](https://wiki.macrodroid.com/wiki/index.php/Magic_text2)
4. Ação **Text Manipulation** (mexer no texto), opção **Replace all** (trocar tudo). [Documentação](https://wiki.macrodroid.com/wiki/index.php/Action:_Text_Manipulation)

Faça duas trocas em `titulo` e as mesmas duas em `texto`, guardando o resultado na própria variável.

**Troca 1:** junta as linhas. Procure o que está abaixo e troque por **um espaço**.

```text
\s+
```

**Troca 2:** tira aspas e barras invertidas. Procure o que está abaixo e troque por um apóstrofo (`'`).

```text
"|\\
```

O valor continua igual. No nome da loja, só as aspas viram apóstrofo.

### 3. Enviar

Adicione a ação **HTTP Request** (enviar para um endereço da internet). [Documentação](https://wiki.macrodroid.com/wiki/index.php/Action:_HTTP_Request)

| Onde | O que colocar |
|---|---|
| Método | `POST` |
| URL | `https://<endereço-da-sua-Makima>/api/hooks/banco` |
| Aba **Header Params** (cabeçalhos) | nome `X-Hook-Token`, valor `<token-do-banco>` |
| Aba **Content Body** (corpo), tipo | `application/json` **(a confirmar na lista)** |
| Corpo | o bloco abaixo |

```json
{"app": "com.nu.production", "titulo": "{lv=titulo}", "texto": "{lv=texto}"}
```

Não digite `{lv=titulo}` e `{lv=texto}` de memória: insira as variáveis pelo botão de inserir texto automático do MacroDroid **(a confirmar o formato)**. [Sobre o texto automático](https://wiki.macrodroid.com/wiki/index.php?title=Magic_text)

**Horário (opcional).** Sem ele, a Nami usa a hora em que o aviso chega, o que já serve. Se a lista de texto automático tiver a hora em segundos **(a confirmar)**, acrescente `"quando": "..."` no corpo.

Salve a macro e deixe ligada.

### 4. Não deixar o Android fechar o app

Nas configurações do Android, abra o MacroDroid, vá em **Bateria** e escolha **Sem restrições** **(a confirmar: o nome muda entre aparelhos)**.

Cuidado: "Forçar parada" desliga o acesso às notificações. Se fizer isso, libere de novo. [Solução de problemas](https://wiki.macrodroid.com/wiki/index.php?title=Troubleshooting)

O token fica guardado dentro da macro. Se for compartilhar ou exportar a macro, apague o token antes.

---

## Testar sem comprar nada

**Primeiro, o caminho até a Nami.** No computador, troque os dois marcadores e rode:

```bash
curl -i -X POST "https://<endereço-da-sua-Makima>/api/hooks/banco" \
  -H "X-Hook-Token: <token-do-banco>" \
  -H "Content-Type: application/json" \
  -d '{"app":"com.nu.production","titulo":"Compra aprovada","texto":"Compra de R$ 1,00 em TESTE"}'
```

Deu certo se vier `202` e, no Início da Nami, aparecer a compra de R$ 1,00. Toque em **Ignorar** para tirar.

**Depois, o envio pelo celular.** Faça uma cópia da macro, troque o gatilho por um toque manual e, no lugar de `{not_title}` e `{notification}`, escreva `Compra aprovada` e `Compra de R$ 2,00 em "TESTE"`. Rode. Deve aparecer a compra de R$ 2,00. Ignore e apague a cópia.

A leitura do aviso de verdade só se confirma na próxima compra.

### Se não chegar

A resposta `202` só diz que a entrega foi aceita. Promoção, fatura e saldo são aceitos e não aparecem na lista.

| O que apareceu | O que olhar |
|---|---|
| `401` | o token está diferente |
| `404` | o endereço está errado, ou o token `banco` não está configurado no servidor |
| `400` | o corpo não é um JSON válido: confira as trocas do passo 2 e as aspas do corpo |
| `429` | muitos envios seguidos: espere um minuto |
| `503` | a Nami não conseguiu gravar: tente de novo daqui a pouco |
| nada chega ao servidor | macro ligada, acesso às notificações, bateria e internet |

O registro do MacroDroid (**System Log**) mostra se a macro rodou **(a confirmar)**.

Repetir o mesmo teste em menos de 2 minutos não cria outra compra.

---

## Pausar e desligar

- **Pausar:** desligue a chave da macro `Nami Nubank`. Para voltar, ligue.
- **Desligar de vez:** apague a macro e retire o acesso às notificações do MacroDroid nas configurações do Android.

As compras feitas durante a pausa não chegam depois. Se quiser, lance pela linha rápida, ou não lance.

---

## Itaú

Por enquanto, o aviso do Itaú **não é lido** pela Nami.

Só observe: na próxima compra com o Itaú, chega alguma notificação no celular? Se chegar, anote como o texto aparece, sem número de cartão ou conta. Isso decide o próximo passo.
