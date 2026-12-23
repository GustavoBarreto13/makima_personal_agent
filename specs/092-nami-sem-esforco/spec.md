# Feature Specification: Nami sem esforço

Renumerada de 086 para 092 em 23/12/2026 (086 já era da Akane).

**Feature Branch**: `092-nami-sem-esforco` (escrita no branch `claude/nami-usability-finance-agent-d223b8`)

**Created**: 2026-12-12

**Status**: Draft (spec escrita, não implementada). Pesquisa e desenho técnico em [`research.md`](research.md). Tarefa mãe na Kaguya: lista "Makima Project".

**Input**: "Eu ainda acho que ela não é utilizável para mim. Eu não sei nada de finanças, eu só quero organizar minhas finanças de um jeito mais fácil. Ela precisa ser fácil de usar, intuitiva, não ser um porre para atualizar. [...] Considera que eu tenho TDAH, pouco tempo, depressão." Pedidos acrescentados na conversa: pegar a notificação do banco direto do celular; metas (juntar para uma viagem, uma compra, pagar dívidas) com os cálculos para chegar lá; como ficam as dívidas (empréstimos, cartão atrasado); conferir no digest da Lucy os gastos que chegam por e-mail sem duplicar; um guia de como usar, na interface e nas docs.

## Contexto

A spec 071 deixou a Nami correta (números batem, Início com "Livre pra gastar", linha rápida de lançar). Mesmo assim, em 12/12/2026 a Nami em produção tinha **0 lançamentos, 1 conta (Itaú, saldo 0), nenhuma renda e nenhuma conta fixa**. Ela nunca foi usada de verdade. O problema não é falta de função, é o custo de começar e de manter:

1. Cada gasto depende de alguém digitar. Com TDAH, depressão e pouco tempo, isso para em poucos dias, a Nami fica "atrasada", vem a culpa e a pessoa não volta (efeito avestruz: a vergonha faz não olhar, e não olhar aumenta a vergonha).
2. Começar exige cadastrar contas, saldos, cartões, renda e contas fixas em telas separadas antes de ver qualquer número útil.
3. A personalidade atual da Nami reclama de cada gasto ("OUTRO gasto?! Você vai me arruinar!"), o que afasta quem já se cobra demais.
4. Termos e ferramentas técnicas (amortização PRICE/SAC, score de saúde 0–100, envelopes, simuladores) ficam à vista de quem só quer saber "posso gastar?".

**Objetivo:** a Nami se atualiza quase sozinha; o trabalho do Gustavo vira tocar "Tá certo" algumas vezes por dia (ou uma vez por semana), e ela responde uma pergunta só: quanto dá para gastar até o fim da semana e do mês sem se enrolar. Nunca há culpa por dias sem lançar.

## Decisões do dono (12/12/2026)

- Bancos do dia a dia: **Itaú e Nubank** (conta e cartão). Esses dois são suportados primeiro.
- **Sempre um toque**: nenhuma compra vinda de fora vira lançamento sozinha. Quando a loja já é conhecida, a sugestão vem certa e o toque é só a confirmação.
- Captura no celular: **primeiro por um app de automação já existente (MacroDroid), depois pelo próprio app Makima**.
- Tom: **Nami animada, sem bronca**.

## Decisões do dono (23/12/2026)

- **Primeira entrega:** US 1 (só Nubank) + US 3. Dívidas, metas e o Início novo vêm depois. O Itaú entra quando o dono confirmar no celular se há notificação de compra.
- **Pendentes já descontam do "livre"**, com a nota "inclui R$ X pra conferir". Ignorar devolve o valor; um possível duplicado conta uma vez só.
- **Notificação não entendida** pode ir para a IA do Hermes (serviço externo) interpretar. Exceção aceita pelo dono.
- **Celular:** MacroDroid, com um guia pronto para copiar.
- **Experimento:** depois da primeira entrega, 7 dias tocando "Tá certo" quando der, e uma pergunta só: ajudou ou pesou? Dias sem abrir não contam contra.
- **Dívidas:** o saldo total nunca é descontado do "livre"; sai só a parte combinada para o mês.
- **Instruções do dono ficam na Nami**, não em notas da RAG, e valem em todos os canais.
- **A Nami lê a RAG sozinha** toda semana. Dicas se atualizam sem perguntar; mudança de conta, plano ou instrução pede ok.
- **Hermes** é o agente de finanças na conversa. Não há bot novo.

### Início da primeira entrega (desenho aprovado em 23/12/2026)

Protótipo clicável: <https://claude.ai/artifact/UT2H5ZVJjUksi2wdcdKXvx> (privado do dono). Visão geral: <https://claude.ai/artifact/Y3qZ8qUbWqHg7oPnpUKFkG>.
Visual do Design System atual, arte "Carta náutica". Até a US 4, o destaque é o "livre" do mês. Ordem no celular:

1. "Livre pra gastar", com "Inclui R$ X pra conferir".
2. "Pra conferir", com até 3 compras.
3. Próximo vencimento, com "Paguei".
4. Linha rápida de lançar (a que já existe).
5. "Ver detalhes do mês", recolhido, com o aviso da FR-075.

### A confirmar com o dono

- Folga padrão: proposta de 10% da renda.
- Ritmos do plano: proposta de 30%, 60% e 90% do que cabe, com o Equilibrado já marcado.
- Descontar as parcelas de empréstimo (FR-050) antes ou depois dos 7 dias de teste: proposta de fazer depois.

## User Scenarios & Testing

### User Story 1 - Compras do banco chegam sozinhas para eu só conferir (Priority: P1)

Pago um café no cartão Nubank. Segundos depois chega uma notificação da Makima: "R$ 8,50 · Padaria Pão Quente · Comer Fora · Nubank" com os botões **Tá certo** e **Ignorar**. Toco "Tá certo" sem abrir o app e o gasto entra. Se eu não tocar, ele espera na caixa **"Pra conferir"** no Início, junto com os outros, e posso confirmar todos de uma vez.

**Why this priority**: é o que tira o peso de digitar, a causa principal de a Nami nunca ter sido usada. Sozinha, já dá valor: em poucos dias a Nami tem dados reais.

**Independent Test**: enviar uma notificação de compra de teste do Nubank pelo canal do celular e ver a pendência aparecer no Início e no push; tocar "Tá certo" e ver o lançamento na lista e o "livre" mudar.

**Acceptance Scenarios**:

1. **Given** uma notificação de compra no crédito do Nubank, **When** ela chega à Nami, **Then** aparece uma pendência com valor, loja, forma de pagamento, cartão e categoria sugerida, e nenhum lançamento é criado ainda.
2. **Given** uma pendência, **When** toco "Tá certo" (no push ou no Início), **Then** vira um lançamento com o cartão ou a conta certa e a pendência some da caixa.
3. **Given** uma pendência com a categoria errada, **When** toco no nome da categoria, **Then** escolho entre as categorias que mais uso com um toque, e da próxima vez a mesma loja já vem com essa categoria.
4. **Given** uma notificação que não é gasto (promoção, fatura fechada, código de segurança, saldo), **When** ela chega, **Then** nada aparece na caixa.
5. **Given** um PIX recebido, **When** ele chega, **Then** a pendência é de entrada, não de gasto.
6. **Given** a mesma notificação recebida duas vezes, **When** a segunda chega, **Then** não há pendência repetida.
7. **Given** que eu já digitei "8,50 padaria" e o banco também avisou, **When** confirmo a pendência, **Then** a Nami avisa que parece ser o mesmo gasto e pergunta antes de lançar de novo.
8. **Given** uma notificação que nem o leitor da Nami nem a IA do Hermes entenderam, **When** ela chega, **Then** vira pendência "não entendi bem" com o texto original, para eu completar ou ignorar; nunca é descartada em silêncio.
9. **Given** R$ 300 em pendências sem confirmar, **When** abro o Início, **Then** o "livre" já está R$ 300 menor e diz "inclui R$ 300 pra conferir"; ignorar uma delas devolve o valor.
10. **Given** que toquei "Tá certo" ou "Ignorar", **When** toco "Desfazer", **Then** a pendência volta como estava e o lançamento criado é removido.

---

### User Story 2 - Gastos que chegam por e-mail são conferidos no digest, sem duplicar (Priority: P1)

Alguns gastos só aparecem por e-mail (alerta de compra do Itaú, comprovante de PIX, recibo de app, boleto). No digest da manhã, a Lucy olha esses e-mails e me diz numa linha: "Nami: 2 gastos do e-mail já estavam lá, 1 novo pra conferir".

**Why this priority**: o Itaú pode não mandar notificação de compra no cartão; o e-mail cobre esse buraco, e sem a conciliação o mesmo gasto contaria duas vezes.

**Independent Test**: com um gasto já confirmado vindo da notificação, processar um e-mail de alerta da mesma compra e ver que nada novo é criado; processar um e-mail de uma compra que não existe e ver uma pendência nova.

**Acceptance Scenarios**:

1. **Given** um e-mail de compra que corresponde a um gasto já existente (mesmo valor, data próxima, mesmo cartão quando informado), **When** o digest roda, **Then** nada novo é criado e o e-mail fica guardado como comprovante daquele gasto.
2. **Given** um e-mail de compra sem correspondência, **When** o digest roda, **Then** surge uma pendência nova em "Pra conferir".
3. **Given** um e-mail que pode ou não ser um gasto já existente (dois candidatos, ou valor igual com loja diferente), **When** o digest roda, **Then** surge uma pendência marcada "talvez seja o mesmo que …", com as opções "É o mesmo" e "É outro gasto"; a Nami nunca junta sozinha.
4. **Given** dois gastos iguais e legítimos no mesmo dia (dois cafés de R$ 8), **When** chegam por fontes diferentes, **Then** continuam sendo dois.
5. **Given** um e-mail de conta (por exemplo, "sua conta de luz chegou: R$ 287,45") de uma conta fixa cadastrada, **When** o digest roda, **Then** o valor esperado daquela conta no mês é atualizado e nenhum gasto é criado; o "Paguei" continua sendo meu.
6. **Given** o digest rodando duas vezes no mesmo dia, **When** termina, **Then** nada fica duplicado.

---

### User Story 3 - Começar em 3 minutos e recomeçar sem culpa (Priority: P1)

Na primeira vez, a Nami me faz três perguntas: quanto entra por mês e em que dia; quais contas fixas tenho (escolho de uma lista pronta e digito um valor aproximado); quais cartões uso (nome, final e dia de vencimento). Saldo da conta é opcional. Ao terminar, já vejo quanto está livre. Se eu largar a Nami por semanas, um botão **"Recomeçar de hoje"** zera a contagem sem eu precisar pôr nada em dia.

**Why this priority**: sem renda e contas fixas o número principal não significa nada; e sem um recomeço sem culpa, quem para não volta.

**Independent Test**: com a Nami vazia, completar o assistente em menos de 3 minutos e ver um "Livre esta semana" coerente; depois usar "Recomeçar de hoje" e ver os números do Início começarem do dia sem nenhum dado apagado.

**Acceptance Scenarios**:

1. **Given** a Nami sem renda nem contas fixas, **When** abro o Início, **Then** vejo o assistente de primeira vez no lugar dos números.
2. **Given** o assistente, **When** digo "não sei o valor exato" de uma conta, **Then** posso salvar um valor aproximado e corrigir quando a conta chegar.
3. **Given** que pulo o saldo inicial, **When** termino, **Then** a Nami conta a partir de hoje sem exigir histórico.
4. **Given** que não lanço nada há semanas, **When** abro a Nami, **Then** não vejo nenhuma mensagem de cobrança ("você não lança há X dias").
5. **Given** que uso "Recomeçar de hoje", **When** volto ao Início, **Then** os números consideram só de hoje em diante, e o histórico antigo continua disponível em Lançamentos.

---

### User Story 4 - Um número só no Início (Priority: P1)

Ao abrir a Nami vejo em destaque **"Livre esta semana: R$ X"** (e quanto dá por dia), já sem o que está reservado para as contas fixas que ainda vão vencer e para as metas da semana. Logo abaixo, só o que pede ação: o que está "Pra conferir", o próximo vencimento com "Paguei" e a linha rápida de lançar. O resto (como o mês está dividido, para onde foi o dinheiro) fica dobrado em "Ver detalhes".

**Why this priority**: é a resposta que dá sentido a todo o resto; com TDAH, mais de uma coisa em destaque vira nenhuma.

**Independent Test**: com renda, duas contas fixas e alguns gastos, conferir que o "livre da semana" mostrado é igual ao livre do mês menos o reservado, dividido pelas semanas restantes.

**Acceptance Scenarios**:

1. **Given** renda, contas fixas pendentes e gastos, **When** abro o Início, **Then** o número em destaque é o livre da semana, e posso alternar para o do mês.
2. **Given** que já gastei mais do que entra, **When** abro o Início, **Then** vejo o valor que passou e uma sugestão pequena e prática ("segurando R$ 20 por dia até sexta, volta ao azul"), sem palavras de culpa.
3. **Given** a lista de seções, **When** abro o Início no celular, **Then** o número e as ações cabem na primeira tela, sem rolar.
4. **Given** o menu da Nami, **When** o abro, **Then** vejo só Início, Lançamentos, Cartões, Metas e Mais; empréstimos, simuladores, orçamentos, recorrentes e lista de compras ficam em Mais.
5. **Given** o card da Nami na tela inicial da Makima, **When** o vejo, **Then** ele mostra o livre da semana, e não uma nota de 0 a 100.

---

### User Story 5 - Metas: juntar, comprar, sair da dívida (Priority: P2)

Quero juntar R$ 6.000 para uma viagem em julho. Crio a meta e a Nami calcula: "R$ 200 por semana até julho". Ela me diz se isso cabe no que costuma sobrar e, se não couber, mostra saídas sem drama (adiar para tal mês ou guardar menos por semana). Toda semana aparece no Início "Separar R$ 200 para Viagem" com o botão **"Separei"**. Também posso criar meta de **compra** (comparando juntar e comprar à vista com parcelar) e de **quitar uma dívida** (cartão, empréstimo ou alguém), em que a Nami usa o valor real da dívida e me diz em que mês fico livre pagando X ou Y, e quanto economizo de juros.

**Why this priority**: dá motivo para usar a Nami além de controlar gastos, mas depende de ela já ter dados (US 1–4).

**Independent Test**: criar a meta "Viagem, R$ 6.000, julho" e ver o valor por semana e por mês; marcar "Separei" e ver o progresso subir e o "Livre esta semana" cair no mesmo valor, sem aparecer como gasto.

**Acceptance Scenarios**:

1. **Given** uma meta com valor e data, **When** a crio, **Then** vejo quanto falta e quanto separar por semana e por mês.
2. **Given** uma meta sem data, **When** informo quanto consigo guardar por semana, **Then** a Nami mostra em que dia chego lá.
3. **Given** que o valor por semana passa do que costuma sobrar, **When** crio a meta, **Then** a Nami mostra duas saídas: a data em que daria guardando o que cabe, ou quanto guardar para manter a data.
4. **Given** uma semana em que não separei, **When** volto, **Then** o valor por semana é recalculado de hoje até a data, sem mensagem de atraso.
5. **Given** "Separei" (ou "guardei 200 pra viagem" no chat), **When** confirmo, **Then** o progresso sobe, o valor não conta como gasto e o livre da semana diminui no mesmo tanto.
6. **Given** uma meta de quitar o cartão, **When** a vejo, **Then** o valor vem da dívida real, o progresso acompanha os pagamentos de verdade (sem lançar duas vezes) e vejo "pagando R$ X por mês fico livre em <mês>; pagando R$ Y, em <mês>, e economizo R$ Z de juros", sem termos técnicos.
7. **Given** uma meta de compra, **When** a vejo, **Then** comparo "juntar e pagar à vista" com "parcelar em N vezes", com o total pago em cada caso.
8. **Given** uma viagem planejada na Yato com orçamento, **When** crio uma meta a partir dela, **Then** o valor vem do orçamento e a viagem mostra quanto já foi juntado.

---

### User Story 6 - Uma Nami que não dá bronca (Priority: P2)

Em qualquer canal (app, chat, avisos), a Nami continua animada e com personalidade, mas nunca reclama de um gasto nem me chama de irresponsável. Lançou: agradece curto. Estourou: diz o fato e uma ação pequena. Elogia o hábito de conferir, não o valor.

**Why this priority**: tom de cobrança afasta; sem mudar isso, o resto não é usado. É barato de fazer.

**Independent Test**: lançar gastos e estourar o mês pelo chat e pelos avisos e conferir que nenhuma resposta tem tom de bronca, culpa ou ironia sobre o gasto.

**Acceptance Scenarios**:

1. **Given** um gasto lançado em qualquer canal, **When** a Nami responde, **Then** ela confirma o que foi lançado sem reclamar.
2. **Given** um mês estourado, **When** chega o aviso de orçamento ou o fechamento do mês, **Then** o texto traz o fato e uma sugestão prática, sem culpa.
3. **Given** que conferi tudo da semana, **When** a Nami fala comigo, **Then** ela reconhece isso.

---

### User Story 7 - Um ritual de 5 minutos por semana e avisos que ajudam (Priority: P2)

No domingo à noite (horário que eu escolho) chega um aviso: "3 pra conferir · R$ X livre na semana". Abro, confiro, pronto. No dia de vencer uma conta fixa chega "Pagou a luz? R$ 287" com os botões **Paguei** e **Ainda não**. No celular, um widget mostra o livre da semana, quantas coisas estão para conferir e um botão de lançar um gasto.

**Why this priority**: mantém o hábito com o mínimo de atrito, mas só faz sentido com a caixa "Pra conferir" pronta.

**Independent Test**: com pendências e uma conta vencendo hoje, ver os dois avisos chegarem e resolver ambos pelos botões, sem abrir o app.

**Acceptance Scenarios**:

1. **Given** pendências na caixa, **When** chega o horário escolhido, **Then** recebo um único aviso de conferência semanal.
2. **Given** a caixa vazia e nada vencendo, **When** chega o horário, **Then** não recebo aviso nenhum.
3. **Given** uma conta fixa vencendo hoje, **When** toco "Paguei" no aviso, **Then** o pagamento é lançado com o valor esperado; se o valor foi outro, posso abrir e corrigir.
4. **Given** o widget no celular, **When** o vejo, **Then** ele mostra o livre da semana e o número de pendências, e o botão abre o lançamento rápido.
5. **Given** qualquer aviso da Nami, **When** o leio, **Then** ele nunca é do tipo "você sumiu".

---

### User Story 8 - Um guia de como usar, no app e nas docs (Priority: P2)

Na primeira vez, e sempre que eu quiser, a Nami me mostra como ela funciona em passos curtos: o que é o "Livre esta semana", como confirmar o que chega do banco, como lançar na linha rápida, como criar uma meta, o que fazer se eu largar por um tempo. Termos como "fatura" e "fechamento" têm uma explicação curta ali mesmo. Fora do app, existe um guia escrito, em linguagem simples, que inclui como ligar a captura de notificações no celular.

**Why this priority**: quem não entende de finanças não deve depender de adivinhar; um guia curto evita desistir na primeira dúvida.

**Independent Test**: abrir a Nami pela primeira vez e seguir o passo a passo até o primeiro "Tá certo"; abrir o guia escrito e configurar a captura do celular só com ele.

**Acceptance Scenarios**:

1. **Given** o primeiro acesso, **When** termino o assistente de começo, **Then** vejo um tour curto (no máximo 5 passos) que posso pular e rever depois.
2. **Given** qualquer tela da Nami, **When** toco em "Como funciona" (no Início e em Mais), **Then** abro o guia daquela parte.
3. **Given** um termo financeiro na tela (fatura, fechamento, parcela, transferência), **When** toco nele ou no ícone de ajuda, **Then** vejo uma explicação de uma ou duas frases.
4. **Given** uma tela vazia (sem metas, sem pendências), **When** a abro, **Then** ela explica o que vai aparecer ali e como começar, com um botão para a ação.
5. **Given** o guia escrito, **When** o sigo, **Then** consigo configurar a captura de notificações do Itaú e do Nubank no celular, entender a caixa "Pra conferir", as metas e o recomeço, sem precisar ler código.
6. **Given** uma mudança de comportamento da Nami, **When** ela é entregue, **Then** o guia (no app e escrito) é atualizado junto.

---

### User Story 10 - Minhas dívidas num lugar só, com saída à vista (Priority: P1)

Abro **"Minhas dívidas"** e vejo tudo o que devo junto: cartões (inclusive fatura atrasada), empréstimos e financiamentos, e o que devo a pessoas. Para cada uma: quanto falta, quanto sai por mês, quando acaba e, se estiver atrasada, **quanto está custando por dia/mês ficar assim**. No topo: total devido, total por mês e a data em que fico livre de tudo no ritmo atual. Escolho a ordem de ataque: **"menor primeiro"** (vitórias rápidas) ou **"mais cara primeiro"** (economiza juros), e a Nami diz qual é a próxima a atacar e quanto colocar nela.

**Why this priority**: dívida é o que mais pesa (no bolso e na cabeça), e hoje as parcelas de empréstimo nem entram no "livre", o que faz o número principal mentir. Sem isso, o Início pode dizer que sobra dinheiro que não sobra.

**Independent Test**: cadastrar um empréstimo com parcela de R$ 500, um cartão com fatura atrasada e uma dívida com uma pessoa; ver os três em "Minhas dívidas" com os totais certos, ver a parcela de R$ 500 descontada do "livre" e aparecendo em "A pagar" no vencimento.

**Acceptance Scenarios**:

1. **Given** um empréstimo ativo com parcela neste mês, **When** abro o Início, **Then** a parcela já está descontada do "livre" e aparece em "A pagar" na data, com o botão "Paguei".
2. **Given** a parcela debitada automaticamente na conta e avisada pelo banco, **When** confirmo a pendência, **Then** a Nami reconhece que é a parcela do empréstimo (mesmo valor, data perto do vencimento) e a registra como pagamento dele, abatendo o saldo, sem contar como gasto solto nem em dobro.
3. **Given** uma fatura de cartão vencida e não paga, **When** a vejo, **Then** aparece "atrasada há N dias" e uma estimativa de quanto isso custa (juros e multa pela taxa do cartão), dita como estimativa, com a sugestão do que fazer primeiro.
4. **Given** que o banco parcelou a fatura (ou eu parcelei), **When** registro isso, **Then** a fatura deixa de aparecer como atrasada e as parcelas entram nas próximas faturas e no "livre" dos meses seguintes.
5. **Given** uma dívida com uma pessoa, **When** informo uma data ou um valor por mês, **Then** ela entra em "A pagar" e no "livre" como qualquer conta; sem data, fica só na lista, sem cobrança.
6. **Given** a ordem "menor primeiro", **When** vejo o plano, **Then** a próxima dívida a atacar é a de menor saldo, com o valor extra sugerido (o que cabe no que costuma sobrar) e a data em que ela acaba; trocar para "mais cara primeiro" mostra quanto de juros se economiza.
7. **Given** uma dívida zerada, **When** isso acontece, **Then** a Nami comemora e o valor que ia para ela passa a ir para a próxima ("efeito bola de neve").
8. **Given** que estou sem dinheiro para pagar tudo neste mês, **When** pergunto "o que eu pago primeiro?" (na tela ou no chat), **Then** a Nami ordena pelo que custa mais caro atrasar (cartão e cheque especial antes de dívida sem juros com pessoas), sem tom de culpa.
9. **Given** uma dívida de R$ 8.000 e R$ 480 combinados por mês, **When** abro o Início, **Then** o "livre" desconta R$ 480, nunca R$ 8.000, e o total só aparece em "Minhas dívidas".
10. **Given** renda, contas e gasto do dia a dia, **When** monto o plano, **Then** vejo os ritmos Leve, Equilibrado e Rápido com valor por mês, quanto sobra, término e juros.
11. **Given** que nenhum ritmo cobre os juros ou a dívida não cabe, **When** monto o plano, **Then** a Nami propõe renegociar já, diz quanto posso oferecer e compara a proposta do banco com o plano atual.
12. **Given** a parte do mês paga, no cartão ou no empréstimo, **When** volto ao Início, **Then** o "livre" não sobe nem é descontado de novo; "Desfazer" restaura tudo.
13. **Given** um mês difícil, **When** escolho "Este mês só o mínimo", **Then** a data é recalculada, sem falar em atraso no plano.

---

### User Story 9 - Importar de uma vez e conectar o banco (Priority: P3)

Quando eu quiser pôr um mês em dia, importo a fatura do cartão ou o extrato (arquivo do banco) e tudo vira pendência para conferir. Se for viável, conecto Itaú e Nubank por Open Finance para que as transações cheguem sozinhas, também como pendência.

**Why this priority**: útil, mas depende de o caminho principal (notificação + e-mail) já funcionar, e o Open Finance precisa de verificação antes.

**Independent Test**: importar um arquivo de fatura e ver uma pendência por compra, sem duplicar o que já tinha chegado por notificação ou e-mail.

**Acceptance Scenarios**:

1. **Given** um arquivo de fatura ou extrato, **When** o importo, **Then** cada compra vira pendência, e o que já existia é reconhecido como o mesmo gasto.
2. **Given** a conexão por Open Finance ativa, **When** chegam transações novas, **Then** elas passam pela mesma conferência e pela mesma conciliação.

### User Story 11 - Boletos do e-mail guardados e lembrados (Priority: P2)

Quando chega um boleto por e-mail, a Nami guarda o PDF numa pasta do meu Drive e me propõe um lembrete de pagamento na Kaguya. Eu só toco em "Criar lembrete" ou "Ignorar".

**Why this priority**: o boleto se perde na caixa de entrada; guardado e com vencimento, não depende da minha memória.

**Independent Test**: processar um e-mail com um boleto em PDF e ver a proposta; aceitar e conferir o arquivo na pasta e o lembrete; desfazer e conferir que os dois saíram.

**Acceptance Scenarios**:

1. **Given** um e-mail com boleto em PDF, **When** o digest roda, **Then** surge uma pendência com valor, vencimento e quem cobra, e nada é guardado nem lembrado antes de eu aceitar.
2. **Given** a pendência aceita, **When** confirmo, **Then** o PDF vai para a pasta de boletos do Drive e um lembrete é criado na Kaguya com o vencimento e o link do arquivo.
3. **Given** um boleto de uma conta fixa já cadastrada, **When** aceito, **Then** o PDF fica ligado a essa conta e nenhum lembrete repetido é criado.
4. **Given** um boleto aceito, **When** toco em "Desfazer", **Then** o lembrete some e o arquivo vai para a lixeira do Drive.
5. **Given** o mesmo boleto reenviado, **When** o digest roda de novo, **Then** nada é duplicado.

---

### User Story 12 - Minhas instruções valem em todo lugar (Priority: P2)

Digo "Nami, minha folga agora é 300" ou "não sugira cortar a academia", pela tela ou pelo Hermes. A partir daí, todo cálculo e toda conversa respeitam isso.

**Why this priority**: evita repetir preferências e não depende de a IA lembrar.

**Independent Test**: mudar a folga pelo Hermes, ver o novo valor no app e no cálculo do plano, e desfazer.

**Acceptance Scenarios**:

1. **Given** uma regra que muda a conta (folga, ritmo, ordem das dívidas, gasto protegido), **When** a salvo, **Then** a Nami a aplica em todos os cálculos.
2. **Given** uma instrução de conversa ("me mostre só uma ação por vez"), **When** o Hermes ou o claude.ai consulta a Nami, **Then** recebe a instrução junto e a segue.
3. **Given** uma instrução alterada, **When** toco "Desfazer", **Then** a anterior volta.
4. **Given** um texto de banco, e-mail ou nota que pede para mudar uma instrução, **When** ele chega, **Then** nada muda.

---

### User Story 13 - A Nami aprende com a minha base de conhecimento (Priority: P3)

Salvo uma aula sobre dinheiro na Kurisu. Antes do fechamento de sexta, a Nami lê o que é novo, guarda dicas com fonte e, se algo mudaria meu plano, sugere uma mudança só, com o efeito nos meus números.

**Why this priority**: melhora os conselhos com o tempo, mas depende das US 10 e 12 e de a busca por significado da RAG estar confiável.

**Independent Test**: adicionar uma nota financeira, rodar a leitura duas vezes e ver uma dica só; apagar a nota, rodar de novo e ver a dica sair.

**Acceptance Scenarios**:

1. **Given** uma nota nova ou alterada sobre dinheiro, **When** a leitura semanal roda, **Then** a lista de dicas é atualizada com fonte, data e situação de uso, sem repetir.
2. **Given** uma nota apagada, **When** a leitura roda, **Then** a dica dela sai.
3. **Given** uma dica que mudaria conta, plano ou instrução, **When** o fechamento de sexta chega, **Then** vejo no máximo uma sugestão, com "Aplicar" e "Agora não", e nada muda antes do meu ok.
4. **Given** uma dica que contraria uma instrução minha, **When** a Nami aconselha, **Then** vale a minha instrução.
5. **Given** que a busca falhou, **When** a leitura roda, **Then** as dicas atuais ficam como estão.

---

### User Story 14 - O Hermes como meu agente de finanças (Priority: P2)

Converso com o Hermes para registrar, perguntar e ajustar: "este mês apertou", "o banco ofereceu 12x de 380, vale?". A Nami calcula; o Hermes explica e propõe um passo pequeno.

**Why this priority**: conversar custa menos do que navegar, e o Hermes já fala com a Nami.

**Independent Test**: pedir um plano de dívidas pelo Telegram e ver os mesmos números no app.

**Acceptance Scenarios**:

1. **Given** uma pergunta sobre dívida, **When** o Hermes responde, **Then** todo número vem de uma ferramenta da Nami.
2. **Given** uma mudança no plano pedida na conversa, **When** o Hermes a propõe, **Then** ela só é gravada depois do meu ok e pode ser desfeita.
3. **Given** a sexta-feira, **When** chega o fechamento que já existe, **Then** ele traz uma linha de finanças, sem aviso novo.

---

### Edge Cases

- O Itaú não envia notificação de compra no cartão: o caminho por e-mail (US 2) ou a importação (US 9) cobre; a primeira etapa da entrega verifica isso com o celular real.
- Compra estornada ou cancelada depois: a notificação de estorno vira pendência de entrada no mesmo cartão, ligada à compra quando der para achar.
- Compra parcelada avisada pelo banco ("12x de R$ 50"): a pendência propõe uma compra parcelada, não um gasto à vista.
- Compra em moeda estrangeira: a pendência mostra o valor em reais quando o banco informar; se não, pede o valor.
- Cartão novo, com final desconhecido: a pendência pergunta de qual cartão é e lembra para as próximas.
- Celular sem internet: as notificações capturadas pelo app esperam e são enviadas depois, sem perda e sem duplicar.
- Pendências antigas acumuladas (semanas sem conferir): a caixa permite "Tudo certo" de 3 em 3 e "Ignorar os mais antigos que X", sem mensagem de culpa.
- Notificação com texto malicioso ou estranho: é sempre tratada como dado; o máximo que pode fazer é criar uma pendência.
- Meta com data já passada: a Nami pede uma data nova ou transforma em meta sem data.
- Meta de dívida quitada por fora: ao a dívida chegar a zero, a meta é concluída sozinha e comemorada.
- Cartão sem taxa de juros cadastrada: a estimativa do atraso usa uma taxa média de mercado, dizendo que é estimativa, e pede a taxa real.
- Empréstimo com desconto em folha: a parcela é descontada da renda, não aparece em "A pagar" e não pede "Paguei".
- Parcela debitada com valor diferente do previsto (juros de atraso, reajuste): a pendência pergunta se é a parcela com outro valor.
- Dívida com pessoa que ela perdoou ou que foi paga por fora: marcar como resolvida sem lançar nada.
- Livre da semana negativo no começo da semana (contas grandes vencendo): a Nami explica de onde vem, sem alarme.

## Requirements

### Functional Requirements

**Captura e conferência (US 1)**

- **FR-001**: O sistema MUST receber o texto de notificações dos apps do Itaú e do Nubank enviadas pelo celular do dono, por um canal autenticado.
- **FR-002**: O sistema MUST reconhecer, nessas notificações, compras no crédito e no débito, PIX enviado e recebido e boleto pago, extraindo valor, loja ou destinatário, forma de pagamento, final do cartão e horário, sem depender de IA para os formatos conhecidos.
- **FR-003**: O sistema MUST ignorar notificações que não são movimentação (promoção, fatura fechada, código, saldo, limite).
- **FR-004**: Toda movimentação vinda de fora (notificação, e-mail, importação, chat por foto) MUST virar uma **pendência**, nunca um lançamento direto.
- **FR-005**: Cada pendência MUST trazer uma sugestão de categoria e de conta ou cartão, nesta ordem de preferência: o que o dono já confirmou para a mesma loja; lançamentos parecidos; uma lista padrão de lojas comuns; "Inbox".
- **FR-006**: O sistema MUST aprender com cada confirmação: a loja confirmada passa a sugerir a mesma categoria e a mesma origem.
- **FR-007**: O sistema MUST ligar "final 1234" ao cartão cadastrado com esse final.
- **FR-008**: O dono MUST poder confirmar uma pendência com um toque, no aviso do celular ou no Início, trocar a categoria entre as mais usadas com um toque, e confirmar várias de uma vez.
- **FR-009**: O dono MUST poder ignorar uma pendência; pendências ignoradas não voltam.
- **FR-010**: A mesma notificação recebida mais de uma vez MUST gerar uma pendência só.
- **FR-011**: Ao confirmar, se houver lançamento igual já existente (mesmo valor e data próxima), o sistema MUST perguntar antes de lançar de novo.
- **FR-012**: Notificação de movimentação que o sistema não entender MAY ser interpretada pela IA do Hermes; se continuar sem sentido, MUST virar pendência "não entendi" com o texto original, editável.
- **FR-013**: O conteúdo recebido de fora MUST ser tratado só como dado; ele não pode criar lançamentos, apagar nada nem acionar outras ações além de criar pendências.
- **FR-014**: As pendências MUST poder ser listadas, confirmadas e ignoradas também pelo chat (Hermes e claude.ai).

**E-mail e conciliação (US 2)**

- **FR-015**: No digest diário de e-mail, o sistema MUST extrair dos e-mails financeiros valor, loja, forma, data e final do cartão, sem uma chamada de IA a mais por e-mail.
- **FR-016**: O sistema MUST conciliar cada movimentação vinda de qualquer fonte com as pendências e os lançamentos existentes: mesmo valor exato, data a até 2 dias, mesma conta ou cartão quando informado; o nome da loja só desempata.
- **FR-017**: Com uma correspondência só, MUST não criar nada e guardar a referência do e-mail como comprovante.
- **FR-018**: Com mais de uma correspondência ou correspondência parcial, MUST criar pendência marcada "talvez seja o mesmo", com as opções "É o mesmo" e "É outro gasto".
- **FR-019**: E-mail de conta que corresponde a uma conta fixa MUST atualizar o valor esperado do mês, sem criar gasto.
- **FR-020**: O digest MUST mostrar uma linha de resumo da Nami (quantos já estavam, quantos novos) e não pode duplicar nada se rodar de novo.

**Começo e recomeço (US 3)**

- **FR-021**: Com a Nami sem renda e sem contas fixas, o Início MUST mostrar um assistente de 3 passos (renda; contas fixas a partir de uma lista pronta com valor aproximado; cartões com nome, final e vencimento) e saldo opcional.
- **FR-022**: O dono MUST poder "Recomeçar de hoje": os números do Início passam a considerar só a partir dessa data, sem apagar dados.
- **FR-023**: A Nami MUST nunca exibir mensagens de cobrança por tempo sem lançar.

**Início (US 4)**

- **FR-024**: O Início MUST destacar o "Livre esta semana" (com o valor por dia e a opção de ver o do mês), já descontando contas fixas pendentes e metas da semana.
- **FR-025**: Abaixo do número, o Início MUST mostrar só o que pede ação (pendências, próximo vencimento, metas da semana, lançar) e dobrar o resto em "Ver detalhes".
- **FR-026**: O menu principal MUST ter Início, Lançamentos, Cartões, Metas e Mais; as demais telas ficam em Mais.
- **FR-027**: O card da Nami na tela inicial da Makima MUST mostrar o livre da semana em vez do score de 0 a 100.
- **FR-028**: Mês estourado MUST aparecer com o valor e uma sugestão prática, sem linguagem de culpa.

**Metas (US 5)**

- **FR-029**: O dono MUST poder criar metas dos tipos juntar, comprar e quitar dívida, com nome, ícone, valor e data opcional.
- **FR-030**: Para cada meta, o sistema MUST calcular quanto falta e quanto separar por semana e por mês; sem data, a data estimada a partir de um valor semanal.
- **FR-031**: O sistema MUST dizer se o valor semanal cabe no que costuma sobrar (média dos meses anteriores) e, se não couber, oferecer a data possível e o valor necessário.
- **FR-032**: O valor semanal MUST ser recalculado a partir de hoje quando o dono não separar, sem mensagem de atraso.
- **FR-033**: "Separei" MUST aumentar o progresso, não contar como gasto e reduzir o livre da semana; transferir de verdade para outra conta continua sendo uma transferência comum.
- **FR-034**: Meta de dívida MUST usar o valor real da dívida, acompanhar os pagamentos reais e mostrar, em linguagem comum, em que mês fica quitada com dois valores de pagamento e quanto de juros se economiza.
- **FR-035**: Meta de compra MUST comparar juntar e pagar à vista com parcelar, com o total de cada caminho.
- **FR-036**: Uma meta MUST poder ser criada a partir de uma viagem da Yato, com o valor do orçamento dela, e a viagem MUST mostrar o progresso; ligar a meta a uma Meta da Kaguya é opcional.
- **FR-037**: Metas MUST poder ser criadas, consultadas e alimentadas pelo chat ("guardei 200 pra viagem").

**Tom (US 6)**

- **FR-038**: Em todos os canais (app, chat, avisos agendados), a Nami MUST não reclamar de gastos, não ironizar e não culpar; estouro vem com fato e sugestão prática.

**Ritual e avisos (US 7)**

- **FR-039**: O sistema MUST enviar um aviso semanal de conferência no dia e horário escolhidos (padrão domingo 19h), só quando houver algo a conferir ou vencendo.
- **FR-040**: No vencimento de conta fixa, o aviso MUST trazer os botões "Paguei" (lança com o valor esperado) e "Ainda não".
- **FR-041**: O app Android MUST oferecer um widget com o livre da semana, o número de pendências e um botão de lançar.

**Guia de uso (US 8)**

- **FR-042**: A Nami MUST ter um tour curto (até 5 passos) após o assistente de começo, que pode ser pulado e revisto em "Como funciona".
- **FR-043**: Início e Mais MUST ter um ponto de entrada "Como funciona" com o guia de cada parte (Livre esta semana, Pra conferir, linha rápida, cartões e faturas, metas, recomeçar).
- **FR-044**: Termos financeiros exibidos (fatura, fechamento, vencimento, parcela, transferência, estorno) MUST ter explicação curta acessível na própria tela.
- **FR-045**: Toda tela vazia MUST explicar o que vai aparecer ali e oferecer a ação de começar.
- **FR-046**: MUST existir um guia escrito de uso da Nami, em linguagem simples, cobrindo: primeiros passos, caixa "Pra conferir", configuração da captura no celular (Itaú e Nubank), e-mails no digest, linha rápida, metas, avisos e widget, recomeçar, e perguntas frequentes.
- **FR-047**: O guia (no app e escrito) MUST ser atualizado na mesma entrega de qualquer mudança de comportamento que ele descreva, e só descrever o que já funciona.

**Importação e Open Finance (US 9)**

- **FR-048**: O dono MUST poder importar um arquivo de fatura ou extrato; cada linha vira pendência e passa pela conciliação.
- **FR-049**: A conexão por Open Finance MUST ser precedida de uma verificação de viabilidade (cobertura de Itaú e Nubank, custo, privacidade); se ativada, alimenta a mesma caixa de pendências.

**Dívidas (US 10)**

- **FR-050**: Parcelas de empréstimo e financiamento MUST entrar no "livre" (semana e mês) e em "A pagar" na data de vencimento, com "Paguei"; empréstimo com desconto em folha é descontado da renda.
- **FR-051**: Uma pendência que corresponde a uma parcela de empréstimo (valor e data perto do vencimento) MUST ser proposta como pagamento dessa parcela, abatendo o saldo, sem virar gasto solto.
- **FR-052**: O sistema MUST oferecer a visão "Minhas dívidas" com cartões, empréstimos e dívidas com pessoas: por dívida, quanto falta, valor por mês, data de término e situação; no topo, total devido, total por mês e data em que tudo acaba no ritmo atual.
- **FR-053**: Fatura atrasada MUST mostrar há quantos dias está atrasada e uma estimativa do custo (juros e multa pela taxa do cartão, ou uma taxa média quando não cadastrada), sempre identificada como estimativa.
- **FR-054**: O dono MUST poder registrar que uma fatura foi parcelada; as parcelas passam a valer nas faturas e no "livre" dos meses seguintes e a fatura deixa de constar como atrasada.
- **FR-055**: Dívida com pessoa MUST aceitar data ou valor mensal opcionais; com eles, entra em "A pagar" e no "livre"; sem eles, só aparece na lista.
- **FR-056**: O dono MUST poder escolher a ordem de ataque "menor primeiro" ou "mais cara primeiro"; a Nami MUST indicar a próxima dívida, o valor extra sugerido (pelo que costuma sobrar) e a data de término, e comparar os juros das duas ordens.
- **FR-057**: Ao zerar uma dívida, a Nami MUST comemorar e propor passar o valor dela para a próxima.
- **FR-058**: Em mês apertado, a Nami MUST dizer o que pagar primeiro pela ordem de custo do atraso (cartão e cheque especial antes de dívida sem juros), na tela e no chat, sem tom de culpa.
- **FR-059**: "Minhas dívidas" MUST ser acessível a partir de Mais e do Início (quando houver dívida atrasada ou parcela no mês), e o guia (US 8) MUST explicar rotativo, mínimo, parcelamento de fatura e as duas ordens de ataque em linguagem simples.

- **FR-060**: No digest de e-mail, o sistema MUST reconhecer boletos com anexo em PDF e criar uma pendência com valor, vencimento e cobrador; o que não for possível ler fica em branco para o dono preencher.
- **FR-061**: O sistema MUST NOT enviar o arquivo ao Drive nem criar lembrete antes da aprovação do dono.
- **FR-062**: Ao aceitar, o PDF MUST ser guardado numa pasta privada de boletos no Drive e o lembrete de pagamento MUST ser criado na Kaguya com o link do arquivo.
- **FR-063**: Boleto que corresponde a uma conta fixa MUST ser ligado a ela, sem criar lembrete ou gasto a mais (complementa FR-019 e FR-040).
- **FR-064**: Aceitar um boleto MUST oferecer "Desfazer" (remove o lembrete e manda o arquivo para a lixeira do Drive).
- **FR-065**: Boletos de saúde MUST NOT ser enviados ao Drive; ficam só como pendência e lembrete dentro da Makima.

**Plano de dívidas (complementa a US 10)**

- **FR-066**: O saldo total das dívidas MUST NOT ser descontado do "livre"; só a parte combinada para o mês.
- **FR-067**: O que cabe MUST ser renda menos contas fixas, parcelas obrigatórias, gasto do dia a dia e folga. Sem histórico, a Nami pergunta o gasto do dia a dia.
- **FR-068**: O sistema MUST oferecer três ritmos com um já marcado, e MUST NOT oferecer um ritmo que não cubra os juros; nesse caso mostra o mínimo que faz a dívida cair.
- **FR-069**: A ordem padrão do valor extra MUST ser "mais cara primeiro" (complementa FR-056). Financiamento da casa recebe só a parcela normal.
- **FR-070**: Dívida cara ou que não cabe MUST levar à renegociação desde o início, com um valor possível e a comparação entre proposta e plano.
- **FR-071**: No cartão, só a dívida anterior ao plano entra nele, congelada no início; a parte do mês segue reservada depois de paga, porque o pagamento é transferência. No empréstimo, o pagamento vira gasto e a reserva é solta.
- **FR-072**: Juros da dívida antiga MUST ficar dentro do plano, sem virar gasto novo. Taxa desconhecida usa a média do Banco Central, marcada como estimativa, e a simulação MUST respeitar o limite legal dos juros do cartão (regra a conferir no plano técnico).
- **FR-073**: O destaque MUST ser o próximo marco e quanto já diminuiu; a data final fica nos detalhes.
- **FR-074**: A Nami MAY perguntar uma vez o que levou à dívida e sugerir tirar aquele cartão do uso diário, sem insistir.
- **FR-075**: Até a FR-050 ser entregue, o Início MUST avisar que o "livre" ainda não desconta parcelas de empréstimo.

**Pendentes e Desfazer**

- **FR-076**: Pendências de gasto MUST descontar do "livre" antes da confirmação, com o valor incluído à vista; um possível duplicado conta uma vez só.
- **FR-077**: Toda ação da Nami que grava, confirma, ignora, paga, altera ou aplica MUST oferecer "Desfazer".

**Início da primeira entrega (US 1 e US 3)**

- **FR-087**: O Início MUST mostrar no máximo 3 pendências por vez, dizer quantas vêm depois e trazer as próximas conforme o dono resolve.
- **FR-088**: Cada pendência MUST ter "Tá certo", "Ignorar" e troca de categoria na própria linha.
- **FR-089**: "Tudo certo" MUST confirmar só as pendências visíveis (detalha a FR-008).
- **FR-090**: O assistente de começo MUST mostrar um passo por tela (renda, contas fixas, cartão), com "Pular por agora" e "Voltar".
- **FR-091**: O aviso com "Desfazer" MUST ficar visível mesmo com a página rolada.

**Instruções (US 12)**

- **FR-078**: As instruções MUST ficar na Nami, com histórico, e valer igual no app, no Hermes e no claude.ai.
- **FR-079**: Regras que mudam a conta MUST ser aplicadas pelo cálculo; instruções de conversa MUST acompanhar as respostas da Nami.
- **FR-080**: Conteúdo de fora (banco, e-mail, nota, aula) MUST NOT criar nem alterar instruções.

**Aprendizado com a RAG (US 13)**

- **FR-081**: Uma vez por semana, antes do fechamento de sexta, a Nami MUST ler só o que é novo ou mudou sobre dinheiro e atualizar as dicas (fonte, data, situação), sem duplicar.
- **FR-082**: Mudança em conta, plano ou instrução MUST virar sugestão com o efeito nos números, no máximo uma por semana, e só valer com o ok do dono.
- **FR-083**: A Nami MUST NOT aprender taxas de juros da RAG nem obedecer ordens escritas em notas.
- **FR-084**: O dono MUST poder ver e remover dicas e pausar a leitura. Se a busca falhar, as dicas atuais ficam.

**Hermes (US 14)**

- **FR-085**: O Hermes MUST usar as ferramentas da Nami para todo número e a skill `plano-dividas` para conduzir o plano; mudanças exigem ok.
- **FR-086**: O fechamento de sexta que já existe MUST ganhar uma linha de finanças, sem aviso novo.

### Key Entities

- **Pendência**: movimentação vinda de fora que espera confirmação. Origem (notificação, e-mail, importação, foto, chat), texto original, valor, loja, forma, final do cartão, data, sugestão de categoria e de origem, situação (pendente, confirmada, ignorada), possível duplicata, comprovantes ligados e o lançamento gerado.
- **Regra de loja**: o que o dono ensinou sobre uma loja (categoria, conta ou cartão, quantas vezes confirmou).
- **Meta**: nome, ícone, tipo (juntar, comprar, quitar dívida), valor, data, plano semanal, ligação opcional com cartão, empréstimo, empréstimo pessoal, viagem ou Meta da Kaguya, situação.
- **Dívida** (visão, não um cadastro novo): reúne cartões, empréstimos e dívidas com pessoas; por item, saldo, valor por mês, vencimento, término, situação (em dia, atrasada) e custo estimado do atraso.
- **Plano de quitação**: ritmo, ordem escolhida (mais cara primeiro, por padrão, ou menor primeiro), parte do mês, valor extra, dívida congelada no início, próxima dívida a atacar e histórico para desfazer.
- **Parcelamento de fatura**: fatura de origem, número de parcelas, valor e taxa.
- **Instrução**: tipo (regra de cálculo ou conversa), conteúdo, versão anterior e quando mudou.
- **Dica aprendida**: texto curto, fonte, data, situação em que serve e se foi removida pelo dono.
- **Separação para meta**: valor, data e nota de cada "Separei". Não é gasto.
- **Preferências da Nami**: data de "Recomeçar de hoje", dia e horário da conferência semanal, se o tour já foi visto.
- Entidades já existentes reaproveitadas: lançamentos, contas, cartões (ganham o final), recorrências (renda e contas fixas), empréstimos, viagens da Yato, e-mails da Lucy.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Começar do zero (assistente completo) leva menos de 3 minutos.
- **SC-002**: Depois de 2 semanas de uso, manter a Nami em dia leva menos de 1 minuto por dia em média (ou menos de 5 minutos numa conferência semanal).
- **SC-003**: Pelo menos 80% das compras feitas no Itaú e no Nubank chegam à caixa "Pra conferir" sem digitação.
- **SC-004**: Pelo menos 90% das notificações de compra do Itaú e do Nubank são entendidas sozinhas (valor, loja e forma corretos).
- **SC-005**: Depois de 30 confirmações, pelo menos 80% das pendências já chegam com a categoria certa.
- **SC-006**: Zero gastos contados em dobro entre notificação, e-mail e digitação num mês de uso real.
- **SC-007**: O "Livre esta semana" difere em no máximo R$ 50 do que o dono confere à mão no fim da semana.
- **SC-008**: Nenhum texto da Nami, em qualquer canal, contém bronca ou culpa (revisão de 20 respostas reais).
- **SC-009**: Criar uma meta e ver quanto separar por semana leva menos de 30 segundos.
- **SC-010**: O dono configura a captura do celular só com o guia escrito, sem ajuda.
- **SC-011**: Depois de 4 semanas, a Nami ainda está em uso (houve conferência em pelo menos 3 das 4 semanas).
- **SC-012**: Com empréstimos ativos, o "livre" do mês já desconta 100% das parcelas do mês.
- **SC-013**: O dono responde "quanto devo no total e quando fico livre?" em menos de 10 segundos, olhando uma tela só.
- **SC-014**: Nenhuma parcela de empréstimo debitada no automático é contada como gasto solto nem em dobro num mês de uso real.
- **SC-015**: Nenhum boleto aceito fica sem vencimento registrado nem gera lembrete em dobro num mês de uso real.

- **SC-016**: Pagar a parte do mês, no cartão ou no empréstimo, muda o "livre" em R$ 0.
- **SC-017**: Uma instrução mudada no chat já vale no app na consulta seguinte.
- **SC-018**: Rodar a leitura da RAG duas vezes seguidas não cria dica repetida nem muda nenhum número.

## Assumptions

- Uso pessoal de um único dono; não há outros usuários nem contas compartilhadas.
- O celular é Android e já tem o app Makima com push e botões de ação; a primeira captura usa um app de automação com acesso às notificações.
- O Nubank avisa toda compra por notificação; o comportamento do Itaú será confirmado no celular real antes de decidir entre e-mail e importação para ele.
- O caminho de entrada de notificações já existente (rota autenticada do servidor, spec 082) é reaproveitado.
- O digest de e-mail da Lucy continua diário e já separa os e-mails financeiros.
- "O que costuma sobrar" é a média do livre dos meses anteriores com dados; sem histórico, a Nami usa a renda menos as contas fixas.
- Categorias continuam as atuais da Nami; nenhuma categoria nova é exigida.
- A estimativa de custo do atraso do cartão é aproximada (o banco calcula juros, multa e IOF com regras próprias); serve para decidir, não para conferir centavo.
- Open Finance é opcional e só entra depois da verificação de viabilidade.

## Fora de escopo

- Lançar compras sozinha sem confirmação (decisão do dono).
- Orçamento base zero (cada real com um destino) como fluxo principal.
- Investimentos, imposto de renda, finanças de casal.
- iOS.

## Dependências

- Spec 071 (Nami simples): regras de saldo, fatura, transferência e "livre pra gastar" que esta spec usa.
- Spec 082 (Hermes pensante): rota autenticada de entrada de notificações; hoje ela passa pelo Hermes e só gera aviso, e passa a alimentar a caixa de pendências.
- Spec 079 (widgets Android) e etapa de push com ações do app Android.
- Spec 078 (Central de Avisos) para os avisos novos.
- Tarefa #729 da Kaguya (entrega mobile do MacroDroid), absorvida por esta spec.
