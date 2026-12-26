# Feature Specification: Captura de fora do app e exportação

**Feature Branch**: `099-captura-externa`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapas 8, 9 e 10 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1167, #1168 e #1191. Fotos da galeria e exportação foram pedidas pelo Gustavo em 26/12/2026.

## Resumo

Mandar para a Makima o que aparece em outro app, o que a câmera vê e o que a voz diz. Tudo passa por uma prévia, e o que ainda não tem destino fica guardado numa caixa de entrada. E o caminho contrário: levar fotos, notas e listas da Makima para o celular ou para outro app.

### O que já existe

- Compartilhar no Android aceita só texto. Links de filme, série, anime, livro e jogo abrem o agente certo. Outros links são perdidos.
- No Windows, a janela Enviar já leva PDF, imagem, texto e extrato para a Kurisu, a Nami ou o Registrar, com a opção "É assunto de saúde".
- O microfone do Registrar abre a janela de voz do Android. O "segurar para falar" existe só no Windows.
- O Registrar separa dois pedidos numa linha e salva um de cada vez.
- Escolher foto da galeria já existe em telas soltas (refeição, pessoa, jogo, cartão), uma por vez. O Registrar e o Chat não aceitam foto.
- A foto de refeição da Maomao já é lida pelo Gemini, fora da Makima.
- Alguns botões de baixar existem (extrato, boleto, relatório, baralho), feitos para o navegador. No app, falta conferir se salvam mesmo.

### Decisões propostas (a confirmar com o Gustavo)

- **Recibos, códigos e documentos são lidos dentro do celular**, sem mandar a imagem para nenhum serviço.
- **Foto no Chat é a exceção:** quem responde é uma IA de fora, então a foto vai para ela. A Makima avisa na primeira vez.
- **Foto de refeição passa a ter escolha:** "Só guardar" vira o padrão, e ler com o Gemini, como é hoje, só com um toque.
- **Exportar diário ou saúde é permitido, com um aviso a cada vez**, porque o arquivo sai da proteção da Makima. Serve, por exemplo, para levar o relatório à consulta.
- **Voz sem internet primeiro.** Se o celular não tiver o português baixado, a Makima avisa que a fala passa pelo Google e pergunta antes.
- **Diário e Maomao não usam** voz que saia do aparelho nem leitura de imagem.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Compartilhar qualquer coisa (Priority: P1)

Vejo um vídeo no YouTube, toco em Compartilhar e escolho a Makima. Ela mostra o que chegou, sugere "Assistir depois" e me deixa trocar o destino ou cancelar.

**Why this priority**: Hoje um link que a Makima não conhece se perde.

**Independent Test**: Compartilhar vídeo, lugar do Maps, trecho de texto, PDF e imagem, cancelando dois deles.

**Acceptance Scenarios**:

1. **Given** um conteúdo compartilhado, **When** a Makima abre, **Then** vejo origem, prévia, um destino sugerido, até duas alternativas e "Guardar para depois".
2. **Given** a prévia aberta, **When** cancelo, **Then** nada foi enviado ao servidor.
3. **Given** um link sem título, **When** guardo, **Then** ele é salvo do mesmo jeito.
4. **Given** um trecho selecionado em outro app, **When** uso o menu de texto e escolho Makima, **Then** posso criar nota, flashcard ou tarefa, ou levar ao Chat para explicar ou traduzir.
5. **Given** um livro que já está na biblioteca, **When** compartilho o link, **Then** a Makima abre o que existe em vez de duplicar.
6. **Given** um arquivo grande demais ou de tipo não aceito, **When** compartilho, **Then** vejo o motivo e o original continua no lugar.

---

### User Story 2 - Guardar para decidir depois (Priority: P1)

Estou na rua e só quero não perder o link. Guardo e, à noite, abro a caixa e dou um destino.

**Independent Test**: Guardar três itens, um deles sem internet, reiniciar o celular, encaminhar um, arquivar outro e desfazer os dois.

**Acceptance Scenarios**:

1. **Given** itens guardados, **When** abro a caixa, **Then** vejo os mais recentes, sem contagem de dias nem cobrança.
2. **Given** um item, **When** escolho o destino, **Then** o registro é criado no agente, o item sai da caixa e há Desfazer.
3. **Given** um item guardado sem internet, **When** a conexão volta, **Then** ele é enviado uma única vez.
4. **Given** o mesmo link guardado de novo, **When** confirmo, **Then** a Makima mostra o que já existe.
5. **Given** um item de saúde, **When** guardo, **Then** ele fica protegido e só pode ir para a Maomao ou para a pasta Privado.

---

### User Story 3 - Livro pelo código de barras (Priority: P2)

**Independent Test**: Ler o código de um livro novo e de um que já tenho, e digitar um código à mão.

**Acceptance Scenarios**:

1. **Given** o Registrar aberto, **When** escolho Câmera e Livro e aponto para o código, **Then** vejo título, autor, edição e se já tenho.
2. **Given** um livro sem código, **When** fotografo a capa, **Then** a Makima usa o texto da capa para sugerir até três livros.
3. **Given** nada encontrado, **When** escolho digitar, **Then** posso informar o código ou o título.

---

### User Story 4 - Gasto pela foto do recibo (Priority: P2)

**Independent Test**: Fotografar um recibo legível, um borrado e um repetido.

**Acceptance Scenarios**:

1. **Given** um recibo legível, **When** fotografo, **Then** vejo loja, valor e data preenchidos, com conta e categoria sugeridas, e nada foi lançado.
2. **Given** um valor lido errado, **When** corrijo e salvo, **Then** o lançamento usa o valor corrigido.
3. **Given** um gasto com mesmo valor, data e loja, **When** vou salvar, **Then** a Makima pergunta se é o mesmo.
4. **Given** uma foto borrada, **When** falta o valor, **Then** ela pede só o valor.
5. **Given** que salvei ou cancelei, **When** termino, **Then** a foto temporária é apagada, a não ser que eu escolha guardar.

---

### User Story 5 - Digitalizar um documento (Priority: P2)

**Independent Test**: Digitalizar três páginas, refazer a segunda, trocar a ordem e guardar numa nota e numa viagem.

**Acceptance Scenarios**:

1. **Given** várias páginas, **When** termino, **Then** posso ordenar, refazer e conferir o PDF antes de guardar.
2. **Given** o PDF pronto, **When** escolho o destino, **Then** ele vai para uma nota da Kurisu ou para a viagem no Yato.
3. **Given** que pedi o texto do documento, **When** ele é lido, **Then** posso corrigir antes de salvar.
4. **Given** um documento de saúde, **When** marco essa opção, **Then** ele vai para a pasta Privado, sem leitura de texto.

---

### User Story 6 - Falar vários pedidos de uma vez (Priority: P2)

Seguro o botão e digo "gastei 45 reais de Uber, comprar café amanhã e pesquisar um livro". Vejo três cartões, tiro um, corrijo outro e confirmo.

**Independent Test**: Ditar os três, retirar um, provocar falha em outro e desfazer o que entrou.

**Acceptance Scenarios**:

1. **Given** que seguro o botão, **When** falo, **Then** vejo que está ouvindo, e soltar encerra o microfone.
2. **Given** a fala transcrita, **When** solto, **Then** o texto fica editável e nada foi gravado.
3. **Given** vários pedidos, **When** vejo a prévia, **Then** cada um tem agente, campos e uma marca para incluir ou não.
4. **Given** que um dos três falha, **When** tento de novo, **Then** só o que falhou é reenviado.
5. **Given** que neguei o microfone, **When** toco no botão, **Then** continuo escrevendo, sem insistência.
6. **Given** o português não baixado no celular, **When** uso a voz pela primeira vez, **Then** a Makima explica que a fala passa pelo Google e oferece baixar o idioma, usar assim mesmo ou escrever.

---

### User Story 7 - Ditar uma nota e ouvir a resposta (Priority: P3)

**Independent Test**: Ditar uma nota com lista, criar uma tarefa ligada a ela e interromper a leitura de uma resposta.

**Acceptance Scenarios**:

1. **Given** uma nota aberta, **When** dito "vírgula", "nova linha" ou "item", **Then** a nota recebe a pontuação ou a lista.
2. **Given** um trecho ditado, **When** digo ou toco em "virar tarefa", **Then** a prévia da tarefa aparece ligada à nota.
3. **Given** a leitura em voz alta ligada, **When** toco na tela ou saio, **Then** ela para.
4. **Given** uma nota privada ou o diário, **When** abro, **Then** o ditado que sai do aparelho não é oferecido.

### User Story 8 - Mandar fotos da galeria (Priority: P1)

Escolho quatro fotos da viagem e mando todas para uma nota, sem sair da Makima.

**Independent Test**: Pelo Registrar, pelo Chat e por uma nota, escolher várias fotos, tirar uma, mandar sem internet e desfazer.

**Acceptance Scenarios**:

1. **Given** o Registrar, o Chat ou um formulário com foto, **When** toco em Foto, **Then** posso abrir a galeria ou a câmera e escolher até 10.
2. **Given** as fotos escolhidas, **When** vejo a prévia, **Then** posso tirar, ordenar e escolher o destino: nota, refeição, gasto, pessoa, viagem ou Chat.
3. **Given** a primeira foto no Chat, **When** vou enviar, **Then** a Makima explica que ela vai para a IA que responde, e eu decido.
4. **Given** uma foto de refeição, **When** salvo, **Then** ela só é guardada, a não ser que eu toque em "Ler a foto".
5. **Given** que estou sem internet, **When** envio, **Then** as fotos esperam no aparelho e chegam uma única vez.
6. **Given** que enviei por engano, **When** desfaço, **Then** as fotos saem da Makima, e as da galeria continuam lá.

---

### User Story 9 - Exportar (Priority: P1)

Abro uma nota e mando em PDF para um amigo. Salvo na galeria uma foto que estava na Makima.

**Independent Test**: Salvar uma foto na galeria, compartilhar uma nota em PDF, baixar o extrato em planilha e exportar um relatório da Maomao.

**Acceptance Scenarios**:

1. **Given** uma ou várias fotos na Makima, **When** toco em Exportar, **Then** posso salvar na galeria ou compartilhar com outro app.
2. **Given** uma nota, carta ou receita, **When** exporto, **Then** escolho PDF ou texto, e depois salvar ou compartilhar.
3. **Given** uma lista de qualquer agente, **When** exporto, **Then** recebo uma planilha com o que está filtrado na tela.
4. **Given** algo do diário ou de saúde, **When** exporto, **Then** a Makima avisa que o arquivo sai da proteção e pede confirmação.
5. **Given** que salvei um arquivo, **When** toco em Desfazer, **Then** ele é apagado do celular.
6. **Given** que estou sem internet, **When** exporto algo guardado no aparelho, **Then** funciona do mesmo jeito.

### Edge Cases

- Android 7 a 9: "Salvar na galeria" vira "Salvar como", para não pedir acesso a todos os arquivos.
- Compartilhado com outro app: não dá para desfazer. A janela do Android já é a confirmação.
- Foto em formato que o servidor não aceita: o celular converte para JPEG.
- App bloqueado ao receber algo: nada aparece antes do desbloqueio, e o conteúdo espera.
- Permissão do arquivo vencida: o app copia o arquivo ao receber. Se não conseguir, pede para compartilhar de novo.
- Vários arquivos juntos: até 10, um de cada vez.
- Conversa inteira exportada: tratada como texto comum, sem ler outras mensagens.
- Celular sem os serviços do Google: leitura de código e digitalização somem, e a galeria e a digitação continuam.
- Boleto fotografado como recibo: a Makima oferece o fluxo de boletos da Nami.
- Quadro, ingresso, cartaz e receita: entram como imagem ou documento, sem leitura própria nesta spec.

## Requirements *(mandatory)*

**Compartilhar e guardar**

- **FR-001**: O app DEVE receber texto, link, PDF, imagem, CSV e OFX de outros apps, um ou vários.
- **FR-002**: Nada DEVE ser transmitido antes da confirmação da pessoa.
- **FR-003**: A prévia DEVE mostrar origem, conteúdo, um destino sugerido, até duas alternativas e Guardar para depois.
- **FR-004**: O sistema DEVE reconhecer, além dos links atuais, YouTube, artigo, rede social, Amazon, mangá do MyAnimeList e Google Maps.
- **FR-005**: O trecho selecionado em outro app DEVE poder virar nota, flashcard, tarefa ou mensagem revisável no Chat.
- **FR-006**: O sistema DEVE validar tipo e tamanho (20 MB) pelo conteúdo, e nunca executar o que recebe.
- **FR-007**: A caixa de entrada DEVE permitir ver, encaminhar, vincular a um projeto, arquivar e apagar, tudo com Desfazer.
- **FR-008**: Link ou arquivo repetido DEVE levar ao item existente.
- **FR-009**: Item guardado sem internet DEVE sobreviver a reinício e ser enviado uma única vez.

**Câmera**

- **FR-010**: A câmera DEVE abrir pelo Registrar, com Livro, Recibo e Documento, e alternativa pela galeria e pela digitação.
- **FR-011**: A leitura de código e texto DEVE acontecer no aparelho.
- **FR-012**: Livro DEVE ser procurado primeiro na biblioteca e depois fora dela.
- **FR-013**: Valor lido NUNCA DEVE lançar sozinho. Cada campo é editável, e campo incerto fica vazio.
- **FR-014**: Gasto parecido DEVE gerar uma pergunta antes de salvar.
- **FR-015**: Fotos temporárias DEVEM ser apagadas ao salvar, cancelar ou em até 24 horas.
- **FR-016**: Documento DEVE aceitar várias páginas, com ordem, repetição e conferência do PDF.

**Voz**

- **FR-017**: O "segurar para falar" DEVE existir no celular no Hoje, no Registrar e no Chat, sempre com o texto editável antes de qualquer ação.
- **FR-018**: O microfone DEVE ficar desligado fora do botão pressionado.
- **FR-019**: O sistema DEVE preferir o reconhecimento no aparelho e só usar o do Google com autorização, que pode ser retirada.
- **FR-020**: Uma fala DEVE poder virar até cinco pedidos, cada um com destino, campos e seleção.
- **FR-021**: Falha parcial DEVE repetir só o pendente, e cada pedido DEVE ter o próprio Desfazer.
- **FR-022**: O ditado em nota DEVE entender pontuação, linha, item e tarefa.
- **FR-023**: A leitura em voz alta DEVE começar desligada e parar com um toque.

**Galeria**

- **FR-026**: Registrar, Chat e todo formulário que aceita foto DEVEM oferecer galeria e câmera, com até 10 fotos, prévia e destino.
- **FR-027**: O app DEVE ver só as fotos escolhidas, sem pedir acesso à galeria inteira.
- **FR-028**: O local gravado dentro da foto DEVE ser retirado antes do envio. A original não muda.
- **FR-029**: Foto SÓ DEVE ir para uma IA de fora no Chat, ou na leitura de refeição pedida por toque, sempre com aviso antes da primeira vez.
- **FR-030**: Fotos DEVEM poder ser enviadas sem internet depois, uma única vez, e ter Desfazer.

**Exportar**

- **FR-031**: Foto e anexo DEVEM poder ser salvos no celular ou compartilhados com outro app, um ou vários.
- **FR-032**: Nota, carta, receita e relatório DEVEM sair em PDF ou texto. Listas DEVEM sair em planilha (CSV), com o filtro da tela.
- **FR-033**: Exportar diário ou saúde DEVE exigir confirmação a cada vez e respeitar a proteção por agente.
- **FR-034**: Os botões de baixar que já existem DEVEM funcionar dentro do app Android.
- **FR-035**: Arquivo salvo DEVE ter Desfazer, e cópias temporárias DEVEM sumir em até 24 horas.

**Privacidade**

- **FR-024**: Conteúdo de saúde recebido, fotografado ou falado DEVE ficar só na Makima: sem leitura de texto, sem Chat, sem busca geral e sem fala enviada para fora. As saídas são só as pedidas pela pessoa em FR-029 e FR-033.
- **FR-025**: Permissões DEVEM ser pedidas no momento do uso, com alternativa se negadas.

### Key Entities

- **Item da caixa**: o que chegou, de onde, tipo, prévia, destino sugerido e situação.
- **Rascunho lido**: campos tirados de uma foto ou fala, com o que é certo e o que é dúvida.

## Success Criteria *(mandatory)*

- **SC-001**: Guardar um conteúdo compartilhado leva dois toques depois de escolher a Makima.
- **SC-002**: Nenhum conteúdo compartilhado se perde em 20 tentativas, incluindo links desconhecidos.
- **SC-003**: 9 em 10 códigos de barras de livro são lidos em até 5 segundos.
- **SC-004**: Em 20 recibos comuns, valor e data saem certos em pelo menos 14, e nenhum lança sozinho.
- **SC-005**: Em 20 frases com dois ou três pedidos, pelo menos 16 são separadas certo.
- **SC-006**: Em nenhum teste uma foto ou fala vai para um serviço de terceiros sem a autorização prevista em FR-019 e FR-029.
- **SC-007**: Mandar cinco fotos da galeria para uma nota leva até quatro toques, além de escolher as fotos.
- **SC-008**: Os cinco botões de baixar atuais salvam um arquivo que abre, no celular.

## Assumptions

- A foto que a pessoa decide guardar usa o mesmo armazenamento dos anexos da Kurisu, que já é da Makima.
- A busca de livro fora da biblioteca envia só o código ou o título, como hoje.

## Fora do escopo

Ler conversas de outros apps, palavra de ativação, novas leituras de comida em foto, exportar a conta inteira de uma vez, copiar a galeria automaticamente, gravação de áudio longa e leitura de receita médica.
