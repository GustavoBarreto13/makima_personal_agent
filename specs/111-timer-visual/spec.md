# Feature Specification: Timer visual do Foco

**Feature Branch**: `111-timer-visual`

**Created**: 2026-12-30

**Status**: Em execução

**Input**: "Quero melhorar o timer de foco e o widget dele", com o conceito do Time Timer (faixa colorida que diminui e alarme claro), usado contra a cegueira do tempo do TDAH.

## Resumo

O timer do Foco vira um **disco de 60 minutos** nas cores do arco-íris. A cor que sobra é o tempo que falta: ela some até acabar. No fim do foco e no fim da pausa toca o **sinal de escola japonesa**.

### Como é hoje

- O anel **enche** com o tempo, ao contrário do que se quer ver.
- 15 e 50 minutos dão a mesma volta inteira: o tamanho não diz quanto tempo é.
- O fim da pausa não avisa em lugar nenhum. No site e no computador, nada toca.

### Decisões do Gustavo (2026-12-30)

- Disco arco-íris, com faixas de 10 minutos. Uma cor só fica como opção.
- Quer som. Os toques gerados por computador foram recusados; o sinal de escola de anime foi ouvido e aprovado.
- Poder trocar por um som próprio.
- Ao ver os prints: números e cor no **sentido horário**, como num relógio.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ver o tempo que falta (Priority: P1)

Começo um foco e, só de olhar, percebo quanto falta, sem ler número.

**Why this priority**: É o motivo do pedido.

**Independent Test**: Comparar focos de 15 e 50 minutos na janela de foco e no timer flutuante.

**Acceptance Scenarios**:

1. **Given** um foco de 15 minutos, **When** ele começa, **Then** um quarto do disco está colorido; com 50 minutos, quase todo.
2. **Given** o foco correndo, **When** o tempo passa, **Then** a cor diminui na direção do zero, no alto, e nunca volta a crescer sozinha.
3. **Given** que o foco virou pausa, **When** olho o disco, **Then** ele está todo em verde, com o tempo da pausa.
4. **Given** o foco pausado, **When** olho, **Then** o disco fica parado, e está escrito "Pausado".
5. **Given** que ainda não comecei, **When** escolho 15, 25 ou 50 minutos, **Then** o disco já mostra o tamanho desse tempo.

---

### User Story 2 - Ouvir que acabou (Priority: P1)

Quando o foco ou a pausa acaba, o sinal de escola toca, e eu volto sem precisar vigiar o relógio.

**Why this priority**: Sem aviso no fim, a pausa de 5 minutos vira horas.

**Independent Test**: Com a Makima aberta em qualquer tela, deixar acabar um foco de 1 minuto com pausa de 1 minuto.

**Acceptance Scenarios**:

1. **Given** a Makima aberta no computador, **When** o foco acaba, **Then** toca a primeira metade do sinal; no fim da pausa, a segunda.
2. **Given** o sinal tocando, **When** toco em "Parar" ou mexo no timer, **Then** ele para. Sem isso, repete só mais uma vez.
3. **Given** a Makima aberta em duas janelas, **When** o tempo acaba, **Then** só uma toca.
4. **Given** o som desligado no timer, **When** o tempo acaba, **Then** aparece só o aviso escrito.
5. **Given** que pausei, encerrei ou pedi mais tempo, **When** chega a hora antiga, **Then** nada toca.

---

### User Story 3 - No celular (Priority: P2)

O widget Agora mostra o mesmo disco, e o celular toca o sinal mesmo com o app fechado.

**Why this priority**: O widget é onde o timer fica à vista o dia todo.

**Independent Test**: Começar 15 minutos pelo widget, bloquear a tela e esperar o fim do foco e da pausa.

**Acceptance Scenarios**:

1. **Given** um foco correndo, **When** olho o widget, **Then** vejo o disco com as mesmas cores, a mesma escala e o tempo em números.
2. **Given** o app fechado, **When** o foco acaba, **Then** o celular toca o sinal; no fim da pausa, toca o outro e avisa "A pausa acabou".
3. **Given** o celular no silencioso, **When** o tempo acaba, **Then** ele não toca, e o aviso aparece.

---

### User Story 4 - Deixar do meu jeito (Priority: P3)

Troco as cores ou o som quando enjoar.

**Independent Test**: Mudar para uma cor, enviar um áudio, ouvir e voltar ao sinal de escola.

**Acceptance Scenarios**:

1. **Given** os ajustes do timer, **When** escolho "Uma cor", **Then** o foco usa a cor da Kaguya, e a pausa continua verde.
2. **Given** um arquivo de áudio meu, **When** o envio para o fim do foco ou da pausa, **Then** é ele que toca neste computador. O arquivo não sai do aparelho.
3. **Given** que troquei ou tirei um som, **When** toco em Desfazer, **Then** o anterior volta.
4. **Given** o app do celular, **When** abro os ajustes, **Then** um botão leva aos sons do aviso no Android.

### Edge Cases

- **Mais de 60 minutos**: o disco fica cheio até faltar uma hora; o número mostra o total.
- **O navegador bloqueia o som** porque ainda não houve toque na página: o aviso escrito aparece, e o timer oferece "Ativar som".
- **O computador estava dormindo**: passados mais de 2 minutos do fim, não toca.
- **Pausa de zero minuto**: só existe o sinal do fim do foco.
- **Arquivo que não é áudio, com mais de 5 MB ou que não toca**: explica e mantém o som atual.
- **"Reduzir animações" ligado**: o disco muda de segundo em segundo, sem movimento extra.
- **Leitor de tela**: o disco não repete o tempo; o número já é lido.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O disco DEVE usar sempre a escala de 60 minutos, com o zero no alto e os minutos crescendo no sentido horário, como num relógio.
- **FR-002**: No foco, DEVE haver seis faixas de 10 minutos, cada uma com sua cor; na pausa, uma cor só, verde.
- **FR-003**: O tempo em números e a fase ("Foco", "Pausa" ou "Pausado") DEVEM continuar escritos. A cor nunca é a única pista.
- **FR-004**: O disco DEVE aparecer na janela e no widget de foco do computador, no timer flutuante da Kaguya, no foco em andamento do Hoje e no widget Agora do Android.
- **FR-005**: O sinal DEVE tocar no fim do foco e no fim da pausa, com sons diferentes, em qualquer tela da Makima aberta.
- **FR-006**: No site e no computador, o sinal DEVE tocar no máximo duas vezes e parar com um toque. No celular, toca uma vez por fim.
- **FR-007**: Só uma janela DEVE tocar por vez no mesmo computador. No app Android, quem toca é o aviso do sistema.
- **FR-008**: O som DEVE poder ser desligado no próprio timer. A escolha vale para o aparelho.
- **FR-009**: Cores e sons DEVEM ficar guardados no aparelho, e trocar ou tirar um som DEVE ter Desfazer.
- **FR-010**: O tempo DEVE continuar sendo o do servidor. Nada muda nas estatísticas, nas árvores nem no que fica gravado.
- **FR-011**: Os textos NÃO DEVEM cobrar: "O foco acabou" e "A pausa acabou", sem dizer o que a pessoa deveria ter feito.
- **FR-012**: O som padrão DEVE ter licença livre, com a origem registrada no repositório.

### Fora do escopo

- Registro do que foi feito a cada hora.
- Timer avulso só de pausa.
- Mudar como a sessão não encerrada é contada nas estatísticas.

## Success Criteria *(mandatory)*

- **SC-001**: Com o número coberto, dá para dizer se faltam mais ou menos de 10, 30 ou 50 minutos em até 2 segundos.
- **SC-002**: Com a Makima aberta, o sinal começa em até 2 segundos depois do fim.
- **SC-003**: Um foco com pausa gera exatamente dois sinais por aparelho.
- **SC-004**: Desligar o som ou parar o sinal leva um toque.
- **SC-005**: O timer cabe sem rolar na menor janela em que já cabia (300 × 320).

## Assumptions

- O sinal é a melodia de Westminster, em domínio público, tocada com gravações de sinos da biblioteca VCSL (CC0).
- Cada toque tem 12 segundos.
- No Android, o disco do widget anda de minuto em minuto; os números, de segundo em segundo.
