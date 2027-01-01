# Feature Specification: Metas que combinam com os meus valores

**Feature Branch**: `113-metas-com-valores`

**Created**: 2027-01-01

**Status**: Draft

**Input**: "A meta nova vai ter que ler tudo que a gente fez [a Avaliação dos Valores]. Separar as metas SMART ali. Propor tiny experiments. E colocar uma opção de dia ruim." Corrigido em seguida: "Eu não quero que ela faça a meta para mim, não. Eu quero que quando eu estiver fazendo a meta, ela consiga me ajudar a saber se essa meta tá boa e se vai de encontro aos valores."

## Resumo

Eu escrevo a minha meta na Kaguya. Enquanto escrevo, ela me ajuda a ver duas coisas: se a meta está clara e cabe na minha vida (SMART) e se ela combina com o que eu disse que importa na Avaliação dos Valores da Violet. Toda meta pode ter uma versão mínima para a semana ruim, que conta como semana cuidada. Quando um experimento acaba, ela me ajuda a entender o que aconteceu, e eu decido o que fazer.

### A regra que vale para tudo

**A meta é minha.** A Kaguya pergunta, aponta e mostra o que eu já escrevi. Ela não escreve, não preenche, não reescreve, não cria e não impede de salvar.

### Decisões do Gustavo (2027-01-01)

- Ele escreve a meta. A Kaguya só ajuda a conferir.
- A comparação com os valores é feita por IA, e só quando ele pedir.
- Quer ajuda também para analisar os experimentos quando acabarem.
- Entram as ideias que vieram da leitura da base: perguntas melhores na conferência, começo de 2 minutos, "se travar, então", mostrar o que já foi feito e revisão leve.

### Como é hoje

- A tela "Nova meta" tem título, porquê, área, prazo e um número. Nada ajuda a saber se a meta está boa.
- A "área da vida" é um texto livre, sem ligação com as 12 áreas dos valores.
- A meta só mede um total ("12 livros"). Não existe "3 vezes por semana".
- Não existe versão para semana ruim: ou fiz, ou falhei.
- Criar um experimento é um passo separado, depois da meta pronta.
- No fim do experimento há só um campo em branco obrigatório e três botões ("Persistir", "Pausar", "Pivotar"). A Kaguya não mostra o que aconteceu, e encerrar não tem Desfazer.

### De onde vem o método

Da aula "Como montar seu planejamento e metas para o próximo ano": primeiro os valores, depois a meta escrita em SMART, e desde o começo um comportamento mínimo para a semana de caos. O exemplo de lá é "durante 4 meses, treinar 3 vezes por semana, por pelo menos 40 minutos".

Outras fontes da base de conhecimento:

- "Metas SMART e ACT": meta escrita como ação, não como "não fazer"; medir o que se faz, não só o resultado; cumprir sem gostar é sinal para trocar a atividade.
- "Se você quer alcançar suas metas em 2026" e "Hub de Pequenos Experimentos": começo de 2 minutos e as perguntas do fim do experimento. Não dar certo é informação, não fracasso.
- "Autocontrole e impulsividade" e "Como planejar 2026 em 26 minutos": "se… então…" e começar depois de algo que já se faz.
- "Como recompensar o processo": valorizar o que já foi feito, não só a chegada.
- "Quando desistir é uma boa opção": mudar de rota é uma escolha válida.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Saber se a minha meta está boa (Priority: P1)

Escrevo a meta com as minhas palavras e vejo, ponto a ponto, o que já está claro e o que falta.

**Why this priority**: é o pedido central. Sozinha, já melhora qualquer meta nova.

**Independent Test**: escrever "melhorar a saúde", ver o que falta, ajustar com as próprias palavras até ficar claro e salvar.

**Acceptance Scenarios**:

1. **Given** a meta "melhorar a saúde", **When** confiro, **Then** vejo que falta dizer o que vou fazer, como vou saber que fiz e até quando, cada falta com uma pergunta curta.
2. **Given** a meta "treinar 3 vezes por semana, 40 minutos, até abril", **When** confiro, **Then** esses pontos aparecem como claros, e a Kaguya diz que já está bom, sem inventar mais pedidos.
3. **Given** que eu disse fazer 1 vez por semana hoje e a meta pede 6, **When** confiro, **Then** ela pergunta se cabe na minha semana e lembra que dá para começar menor e aumentar depois.
4. **Given** qualquer resultado, **When** olho o texto da meta, **Then** ele está exatamente como eu escrevi.
5. **Given** pontos ainda em aberto, **When** salvo, **Then** a meta é salva normalmente.
6. **Given** uma meta "não ficar no celular à noite", **When** confiro, **Then** ela pergunta o que vou fazer no lugar.
7. **Given** uma meta só de resultado ("terminar 12 livros"), **When** confiro, **Then** ela pergunta qual ação minha leva até lá.

---

### User Story 2 - Saber se ela combina com os meus valores (Priority: P1)

Escolho a qual área dos meus valores a meta serve e vejo, ao lado, o que eu mesmo escrevi sobre ela.

**Why this priority**: é a outra metade do pedido, e o que liga a Kaguya ao que já foi feito na Violet.

**Independent Test**: com uma avaliação preenchida, escrever uma meta, escolher a área e ver a própria frase de direção ao lado.

**Acceptance Scenarios**:

1. **Given** a avaliação preenchida, **When** escolho a área, **Then** vejo a minha frase de direção (ou o texto da área) e o quanto disse que ela importa.
2. **Given** uma meta e uma área escolhida, **When** confiro, **Then** a Kaguya aponta onde a meta encosta no valor, ou pergunta qual é a ligação quando ela não está clara.
3. **Given** que a meta não serve a nenhuma área, **When** confiro, **Then** ela pergunta de quem é essa vontade, sem dizer que a meta é errada.
4. **Given** uma área que pulei, **When** a escolho, **Then** a meta segue normalmente, sem cobrança para preencher.
5. **Given** que nunca fiz a avaliação, **When** crio uma meta, **Then** a parte SMART funciona igual, com um convite discreto para a Violet.
6. **Given** uma meta pronta, **When** abro o detalhe dela, **Then** vejo a qual valor ela serve, com link para a Violet.

---

### User Story 3 - Ter um plano para a semana ruim (Priority: P1)

Ao criar a meta, escrevo também a versão mínima. Quando a semana desanda, troco por ela com um toque.

**Why this priority**: sem isso, a meta vira tudo ou nada, e a primeira semana difícil a derruba.

**Independent Test**: criar "treinar 3 vezes por semana" com o mínimo "caminhar 10 minutos", marcar a semana como difícil, fazer a caminhada e ver a semana contada.

**Acceptance Scenarios**:

1. **Given** uma meta com ritmo, **When** a escrevo, **Then** há uma pergunta "E numa semana ruim, qual é o mínimo?", com exemplos genéricos que não entram no campo sozinhos.
2. **Given** uma meta com mínimo, **When** toco em "Semana difícil", **Then** a meta passa a pedir só o mínimo até domingo, com Desfazer.
3. **Given** a semana difícil ligada, **When** faço o mínimo, **Then** a semana conta como cuidada, do mesmo jeito que a normal.
4. **Given** que fiz só o mínimo sem ter avisado antes, **When** registro, **Then** também conta. Posso marcar a semana como difícil depois.
5. **Given** uma nova semana, **When** ela começa, **Then** a meta volta ao ritmo normal sozinha, sem acumular o que não foi feito.
6. **Given** que nada foi feito na semana, **When** abro a meta, **Then** não há contagem de falhas: só a pergunta do que atrapalhou e a opção de diminuir o passo.
7. **Given** uma meta, **When** abro "Para facilitar", **Then** posso escrever o começo de 2 minutos ("depois do café, abro o livro") e o "se travar" ("se eu chegar tarde, então leio 1 página"). Os dois são opcionais.
8. **Given** que escrevi um desses, **When** abro a meta, **Then** ele aparece junto do botão de registrar.

---

### User Story 4 - Testar antes de assumir (Priority: P2)

Se eu não tiver certeza da meta, vejo ideias de experimento curto e escolho se quero alguma.

**Why this priority**: experimento antes da meta é a preferência do Gustavo, mas as três histórias acima já entregam valor sem isso.

**Independent Test**: a partir de uma meta, abrir as ideias, escolher uma, ajustar o texto e começar o experimento já ligado à meta.

**Acceptance Scenarios**:

1. **Given** uma meta escrita, **When** peço ideias, **Then** vejo no máximo 3, no formato "Eu vou [ação pequena] por [N dias]".
2. **Given** uma ideia, **When** a escolho, **Then** abre o formulário de experimento, que eu edito e confirmo. Nada é criado antes disso.
3. **Given** uma meta ainda não salva, **When** prefiro só testar, **Then** posso começar pelo experimento e deixar a meta como rascunho.
4. **Given** que o experimento terminou, **When** faço a revisão dele, **Then** posso voltar à meta e ajustá-la com o que aprendi.

---

### User Story 5 - Entender o que o experimento mostrou (Priority: P2)

Quando um experimento acaba, a Kaguya junta o que eu registrei, compara com o que eu imaginava e me faz perguntas curtas. Eu escolho o próximo passo.

**Why this priority**: é pedido direto do Gustavo. Sem entender o fim, o experimento vira só mais uma tarefa.

**Independent Test**: com um experimento terminado e registros variados, abrir a análise, conferir os números com os registros, responder uma pergunta, escolher "Mudar" e ver o próximo experimento aberto para eu editar.

**Acceptance Scenarios**:

1. **Given** um experimento que chegou ao fim, **When** abro a Kaguya, **Then** vejo um convite discreto para olhar o resultado, sem "atrasado". Posso deixar para depois.
2. **Given** a análise aberta, **When** olho o topo, **Then** vejo quantas vezes fiz, como me senti do começo ao fim e as minhas anotações, ao lado da hipótese que escrevi.
3. **Given** registros suficientes, **When** há uma diferença clara (como sensação melhor em certos dias da semana), **Then** ela aparece com os registros que a mostram, como algo a observar, não como causa.
4. **Given** poucos registros, **When** abro a análise, **Then** ela diz que há pouco para concluir, mostra o que existe e não inventa padrão.
5. **Given** a análise, **When** chego às perguntas, **Then** vejo no máximo 3 (o que aprendi, o que me surpreendeu, fazer foi melhor ou pior do que imaginar), todas opcionais.
6. **Given** que quero mais ajuda, **When** peço a leitura por IA, **Then** ela aponta o que notou, citando os meus registros, e termina com uma pergunta. Ela não escolhe por mim.
7. **Given** o fim da análise, **When** escolho "Continuar", "Mudar" ou "Deixar ir", **Then** o experimento é encerrado com Desfazer. Nos dois primeiros casos, o próximo abre com os dados do anterior para eu editar e confirmar.
8. **Given** um experimento ligado a uma meta, **When** encerro, **Then** vejo o que aprendi ao lado da meta e posso ajustá-la, sem que nada mude sozinho.
9. **Given** um experimento já encerrado, **When** o abro depois, **Then** ainda vejo a análise e as minhas respostas.

---

### User Story 6 - Acompanhar sem cobrança (Priority: P2)

Vejo o que já fiz e, de vez em quando, penso se a meta ainda me faz bem.

**Why this priority**: mantém a meta viva depois de criada, mas depende das histórias anteriores.

**Independent Test**: registrar 5 vezes, ver o total feito, abrir a revisão, escolher "Deixar ir" e desfazer.

**Acceptance Scenarios**:

1. **Given** uma meta com registros, **When** registro mais um, **Then** vejo quantas vezes já fiz desde o começo. Esse número não zera.
2. **Given** uma meta ativa há um mês, **When** a abro, **Then** vejo uma pergunta opcional: "Está te fazendo bem? Ainda faz sentido?". Se eu dispensar, ela só volta no mês seguinte.
3. **Given** que cumpro a meta, mas digo que não está me fazendo bem, **When** respondo, **Then** ela pergunta se outra atividade serviria ao mesmo valor.
4. **Given** a revisão ou o fim do prazo, **When** escolho "Continuar", "Mudar" ou "Deixar ir", **Then** a escolha vale com Desfazer, sem "não atingida".

---

### Edge Cases

- Meta sem ritmo semanal ("ler 12 livros"): o mínimo é opcional e vale como "o menor passo da semana" ("ler 5 páginas").
- Meta que é um jeito de ser ("ser mais paciente"): a Kaguya diz que isso parece um valor, não uma meta, e pergunta qual ação mostraria isso.
- Meta que depende de outra pessoa ("que me promovam"): pergunta qual é a minha parte.
- Muitas metas: com 3 ativas, ao criar a quarta, uma frase lembra disso. Não bloqueia.
- Avaliação dos Valores ainda em rascunho: vale o que já está escrito.
- Avaliação refeita: as metas antigas continuam ligadas à mesma área e mostram o texto atual.
- Metas antigas, sem área ligada nem ritmo: continuam funcionando, e nada é mudado nelas sozinho.
- Experimento encerrado antes do prazo ou com pausas: a análise considera só os dias que valeram.
- Experimento sem nenhum registro: pergunta o que dificultou começar e oferece um teste menor.
- Experimento sem sensação anotada: mostra só o que foi feito, sem supor como foi.
- Experimento sem hipótese: a análise funciona igual, sem a comparação.
- Experimentos que terminaram antes desta entrega e não foram revisados: também podem ser analisados.
- Vários experimentos terminados: um convite só, com a lista recolhida.
- A IA não respondeu: a análise com os registros continua ali, e dá para encerrar.
- A conferência não respondeu: a meta pode ser salva do mesmo jeito, e o aviso é curto.

## Requirements *(mandatory)*

### Functional Requirements

**A meta é minha**

- **FR-001**: O sistema NÃO PODE escrever, completar, reescrever ou substituir nenhum campo da meta.
- **FR-002**: O sistema NÃO PODE criar meta ou experimento sem que o usuário confirme o texto.
- **FR-003**: Nenhum resultado da conferência pode impedir de salvar.

**A meta está boa? (SMART)**

- **FR-004**: A conferência DEVE cobrir cinco pontos, com nome simples: o que vou fazer, como sei que fiz, cabe na minha semana, por que importa e até quando.
- **FR-005**: Cada ponto DEVE aparecer como "claro" ou "falta", e toda falta DEVE vir com uma pergunta curta.
- **FR-006**: Os resultados NÃO PODEM usar nota, porcentagem ou palavra de reprovação.
- **FR-007**: O usuário DEVE poder dizer o ritmo por semana (quantas vezes) e quanto já faz hoje, ambos opcionais.
- **FR-008**: Quando os cinco pontos estiverem claros, o sistema DEVE dizer que já está bom e parar de sugerir.

**Combina com os meus valores?**

- **FR-009**: O usuário DEVE poder ligar a meta a uma das 12 áreas da Avaliação dos Valores.
- **FR-010**: O sistema DEVE mostrar, ao lado da meta, a frase de direção da área escolhida ou, sem ela, o texto da área.
- **FR-011**: Quando o usuário pedir, e só então, o sistema DEVE comparar por IA a meta com o que ele escreveu na área escolhida, apontando onde combina e perguntando sobre o que não aparece. Só a meta e o texto daquela área são enviados.
- **FR-012**: O sistema DEVE ler os valores sem nunca alterar a avaliação.
- **FR-013**: O texto da área de saúde NÃO PODE sair da Makima para nenhum serviço externo. Nessa área, a ajuda é só o texto ao lado e perguntas.

**Semana ruim**

- **FR-014**: Toda meta DEVE poder ter uma versão mínima, escrita pelo usuário.
- **FR-015**: O usuário DEVE poder marcar e desmarcar a semana atual ou a anterior como difícil, com um toque e Desfazer.
- **FR-016**: Uma semana em que o mínimo foi feito DEVE contar igual a uma semana normal.
- **FR-017**: O sistema NÃO PODE mostrar sequência, contagem de falhas ou dívida de uma semana para a outra.

**Experimentos**

- **FR-018**: O sistema DEVE oferecer no máximo 3 ideias de experimento, só quando o usuário pedir.
- **FR-019**: O experimento escolhido DEVE nascer ligado à meta ou, se ela ainda não foi salva, ao rascunho dela.
- **FR-019a**: Na área de saúde, as ideias DEVEM ser exemplos prontos e genéricos, sem enviar nada para fora da Makima.

**Fim do experimento**

- **FR-022**: Quando um experimento terminar sem revisão, o sistema DEVE mostrar um único convite discreto na Kaguya, que pode ser dispensado e não usa palavra de atraso.
- **FR-023**: A análise DEVE mostrar, a partir dos registros, quantas vezes foi feito, como a sensação mudou, as anotações e a hipótese escrita. Isso funciona sem IA.
- **FR-024**: Um padrão só PODE ser apontado com registros suficientes, sempre com os registros que o mostram e sem afirmar causa. Com poucos registros, o sistema DEVE dizer isso.
- **FR-025**: A análise DEVE fazer no máximo 3 perguntas, todas opcionais. Encerrar NÃO PODE exigir texto.
- **FR-026**: Quando o usuário pedir, e só então, o sistema DEVE oferecer uma leitura por IA dos registros daquele experimento. Ela cita os registros, não dá nota e não escolhe o próximo passo.
- **FR-027**: Experimento ligado à área de saúde NÃO PODE ter dados enviados para fora da Makima. Se não houver área ligada, o sistema DEVE perguntar, antes do primeiro envio, se ele é sobre saúde.
- **FR-028**: As saídas DEVEM ser "Continuar", "Mudar" e "Deixar ir". Nas duas primeiras, o próximo experimento abre preenchido com os dados do anterior e só existe depois que o usuário confirmar.
- **FR-029**: Encerrar e reabrir um experimento DEVEM ter Desfazer, sem perder registros nem a tarefa ligada.
- **FR-030**: A análise e as respostas DEVEM continuar visíveis depois do encerramento e, quando houver, na meta ligada.

**Para facilitar**

- **FR-031**: A conferência DEVE perguntar qual ação fazer quando a meta for escrita só como "não fazer" ou só como resultado.
- **FR-032**: O usuário DEVE poder escrever, se quiser, um começo de 2 minutos com o momento em que ele acontece, e um "se travar, então". Os dois aparecem junto do registro.

**Acompanhar**

- **FR-033**: A meta DEVE mostrar quantas vezes já foi feita desde o começo, sem destacar o que falta.
- **FR-034**: O sistema DEVE oferecer a revisão da meta no máximo uma vez por mês e no fim do prazo, sempre podendo ser dispensada.
- **FR-035**: Encerrar uma meta DEVE usar "Continuar", "Mudar" e "Deixar ir", no lugar de "não atingida".

**Geral**

- **FR-020**: Criar, editar, excluir e encerrar meta DEVEM ter Desfazer.
- **FR-021**: O essencial da tela DEVE ser o texto da meta. O resto fica recolhido até ser necessário.

### Key Entities

- **Meta**: o texto do usuário, prazo, ritmo por semana, quanto já faz hoje, versão mínima, começo de 2 minutos, "se travar, então" e área de valor.
- **Área de valor**: uma das 12 da avaliação, com a frase de direção e as notas. Pertence à Violet e aqui só é lida.
- **Semana da meta**: a semana de calendário, se foi difícil e o que foi feito.
- **Experimento**: o que já existe na Kaguya, ligado à meta.
- **Análise do experimento**: o que os registros mostram, as respostas do usuário, a leitura por IA (se pedida) e a escolha final.

## Success Criteria *(mandatory)*

- **SC-001**: O usuário escreve, confere e salva uma meta em menos de 5 minutos.
- **SC-002**: Em 100% dos casos, o texto salvo é igual ao que o usuário digitou.
- **SC-003**: Trocar para o mínimo numa semana ruim leva no máximo 2 toques.
- **SC-004**: Na conferência de "melhorar a saúde", pelo menos três faltas são apontadas. Na do exemplo da aula, com ritmo, prazo e área preenchidos, nenhuma.
- **SC-005**: Depois de 4 semanas de uso, o Gustavo diz que pelo menos uma semana difícil não o fez abandonar a meta.
- **SC-006**: O usuário entende e encerra um experimento em menos de 3 minutos, mesmo sem escrever nada.
- **SC-007**: Em 100% das análises, os números batem com os registros do experimento.

## Assumptions

- "Ir de encontro aos valores", no pedido, quer dizer combinar com eles.
- A semana vai de segunda a domingo, no horário de São Paulo, como nos experimentos de hoje.
- O prazo sugerido continua o de hoje (90 dias), sempre editável.
- A primeira versão é na tela da Kaguya (computador e celular). O chat do Hermes fica para depois.
- "Registros suficientes" quer dizer pelo menos 6 registros, com 2 ou mais em cada grupo comparado. O número pode ser ajustado com o uso.
- As escolhas antigas dos experimentos continuam valendo: "Persistir" vira "Continuar", "Pivotar" vira "Mudar" e "Pausar" vira "Deixar ir".
- Ficam de fora: outros métodos de metas, nota ou chance de sucesso, sequência de dias e relatório semanal para outra pessoa.
- As metas de dinheiro da Nami não mudam.
- Os exemplos mostrados são genéricos, porque o repositório é público.
- Hoje não há nenhuma meta criada na Kaguya, então nada precisa ser convertido.
