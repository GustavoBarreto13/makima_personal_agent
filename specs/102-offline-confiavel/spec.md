# Feature Specification: Tudo sem internet

**Feature Branch**: `102-offline-confiavel`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapa 14 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1195.

## Resumo

Levar a Makima inteira no celular: ler, registrar e editar sem internet, em todos os agentes, e saber exatamente o que já chegou ao servidor.

### Decisão do Gustavo (26/12/2026)

**Tudo fica offline**, inclusive o diário e a Maomao. Substitui a proposta anterior, que deixava os dois de fora.

### O que já existe

- O app abre sem internet, porque leva as telas dentro dele. Mas elas ficam sem dados.
- Os cartões da Kurisu já funcionam offline, com cópia no aparelho, mídia por baralho e envio das respostas.
- Registros novos (tarefa, conclusão, hábito, gasto, nota, bullet, sessão de jogo) entram numa fila e são enviados uma única vez.
- Uma tela mostra pendências e falhas. Notas com duas versões podem ser comparadas.
- O app já fica fora do backup do Google.

### O que não funciona sem internet

Dependem de um serviço de fora: responder no Chat, busca por significado, procurar filme, livro ou jogo novo, e sincronizar banco, MyAnimeList e Steam. A tela diz isso e oferece deixar anotado.

### Decisões propostas (a confirmar com o Gustavo)

- **Textos e números: tudo, sem escolher.** Fotos, capas e anexos usam até 1 GB, com os mais recentes primeiro. O limite pode mudar.
- **E-mail entra junto** quando a Lucy tiver tela (spec 095).
- **Só no app do Android.** No navegador e no Windows continua o que existe hoje.
- **Widgets não mudam:** a Violet segue como botão sem conteúdo, e a Maomao mostra só o que a spec 098 permite (refeição anotada e água), porque a tela inicial aparece para qualquer pessoa.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Consultar qualquer agente sem internet (Priority: P1)

No metrô, abro a Violet e releio o que escrevi em março. Depois vejo as refeições da semana.

**Why this priority**: Hoje o app abre vazio sem rede.

**Independent Test**: Usar com rede, ligar o modo avião, reiniciar o celular e abrir todos os agentes, incluindo itens nunca abertos neste aparelho.

**Acceptance Scenarios**:

1. **Given** modo avião, **When** abro qualquer agente, **Then** vejo os últimos dados com o horário deles.
2. **Given** um item que nunca abri neste celular, **When** o abro sem rede, **Then** ele está lá.
3. **Given** a busca sem rede, **When** procuro uma palavra, **Then** encontro pelo texto o que está guardado. Diário e saúde continuam fora da busca geral.
4. **Given** algo que precisa da internet, **When** toco, **Then** a tela explica e oferece deixar anotado.
5. **Given** que a internet voltou, **When** estou na tela, **Then** ela se atualiza sem perder minha posição.

---

### User Story 2 - Registrar em qualquer agente e saber o que chegou (Priority: P1)

**Independent Test**: Sem rede, escrever no diário, registrar refeição, tarefa e gasto, editar um, cancelar outro, reiniciar e reconectar duas vezes.

**Acceptance Scenarios**:

1. **Given** um registro sem rede, **When** olho a lista, **Then** ele aparece marcado como "salvo no aparelho".
2. **Given** uma pendência, **When** edito ou cancelo antes do envio, **Then** só a versão final é enviada, ou nada.
3. **Given** um envio cuja resposta se perdeu, **When** a rede volta, **Then** a Makima confere antes de repetir.
4. **Given** um cancelamento no meio do envio, **When** o servidor já gravou, **Then** a Makima oferece desfazer.
5. **Given** uma falha, **When** abro a pendência, **Then** leio a causa em português e posso corrigir e tentar de novo.

---

### User Story 3 - Dados protegidos se eu perder o celular (Priority: P1)

**Independent Test**: Com tudo guardado, tentar ler os arquivos do app, desconectar o aparelho pelo computador e ligar o celular à rede.

**Acceptance Scenarios**:

1. **Given** dados guardados, **When** alguém copia os arquivos do app, **Then** só encontra conteúdo cifrado.
2. **Given** o app trancado, **When** alguém tenta entrar sem internet, **Then** a mesma trava vale.
3. **Given** que desconectei o celular pelo computador, **When** ele volta à rede, **Then** tudo que estava guardado é apagado.

---

### User Story 4 - Editar sem medo de perder (Priority: P2)

**Independent Test**: Editar a mesma tarefa, a mesma nota e o mesmo dia do diário nos dois aparelhos, e reconectar.

**Acceptance Scenarios**:

1. **Given** um item mudado só no celular, **When** reconecto, **Then** a mudança entra.
2. **Given** campos diferentes mudados nos dois lados, **When** reconecto, **Then** as duas mudanças ficam.
3. **Given** o mesmo campo mudado nos dois lados, **When** reconecto, **Then** comparo e escolho uma versão, com Desfazer.
4. **Given** um texto do diário ou uma nota em conflito, **When** escolho guardar as duas, **Then** nenhum texto se perde.
5. **Given** um gasto em conflito, **When** comparo, **Then** escolho uma versão, e nunca nasce um lançamento a mais.

---

### User Story 5 - Cuidar do espaço (Priority: P2)

**Independent Test**: Ver o espaço de cada agente, baixar um baralho com áudio, mudar o limite de imagens e limpar.

**Acceptance Scenarios**:

1. **Given** Preferências, Armazenamento, **When** abro, **Then** vejo o espaço por agente e a hora da última atualização.
2. **Given** pouco espaço, **When** o limite chega, **Then** saem primeiro as imagens antigas, nunca textos nem pendências.
3. **Given** que quero economizar dados, **When** escolho "imagens só no Wi-Fi", **Then** os textos continuam se atualizando.

---

### User Story 6 - Sair sem perder nada (Priority: P2)

**Independent Test**: Sair com duas pendências, cancelar a saída, sincronizar e sair de novo.

**Acceptance Scenarios**:

1. **Given** pendências, **When** toco em Sair, **Then** posso sincronizar, voltar ou descartar, com confirmação de que não tem volta.
2. **Given** que saí, **When** outra conta entra, **Then** não há dado, pendência nem conflito da anterior.

### Edge Cases

- Primeira vez: a cópia inicial mostra o andamento, pode ser interrompida e continua de onde parou.
- Celular sem espaço: a Makima para de baixar imagens, avisa e mantém textos e pendências.
- Relógio do celular errado: vale o horário da ação para o registro e o do servidor para decidir versões.
- Atualização do app com pendências: a fila continua, no formato novo.
- Item apagado no servidor e editado no celular: a tela pergunta se recria ou descarta.
- Dados com mais de 7 dias: continuam disponíveis, com aviso mais visível.

## Requirements *(mandatory)*

**Ler**

- **FR-001**: O app DEVE guardar textos e números de todos os agentes com tela, incluindo diário, Maomao, finanças e a pasta Privado, mesmo de itens nunca abertos.
- **FR-002**: Toda tela com dados guardados DEVE mostrar de quando são.
- **FR-003**: O que depende da internet DEVE dizer isso e oferecer deixar anotado.
- **FR-004**: A busca DEVE funcionar por palavra no que está guardado, com as mesmas exclusões de hoje.
- **FR-005**: A atualização DEVE baixar só o que mudou.
- **FR-006**: Fotos, capas e anexos DEVEM respeitar um limite de espaço, com os recentes primeiro e opção de só baixar no Wi-Fi.

**Proteger**

- **FR-007**: Dados guardados e pendências DEVEM ficar cifrados, separados por conta e fora de qualquer backup do celular.
- **FR-008**: Dados guardados SÓ DEVEM abrir depois da trava do app e respeitar a proteção por agente da spec 100.
- **FR-009**: Diário e saúde NÃO DEVEM aparecer, por causa do offline, em nenhum lugar onde hoje não aparecem.
- **FR-010**: Sair, desconectar o aparelho ou perder o acesso DEVE apagar dados, anexos e pendências daquela conta.

**Registrar e editar**

- **FR-011**: A ação principal e as edições comuns de cada agente DEVEM funcionar sem rede, incluindo diário, carta, não dito, registro emocional, refeição, sintoma, hidratação e suplemento.
- **FR-012**: O estado de cada registro DEVE ser visível: rascunho, salvo no aparelho, enviando, conferindo, sincronizado, falha ou conflito.
- **FR-013**: Pendência DEVE poder ser editada, cancelada e reenviada.
- **FR-014**: Cada intenção DEVE gerar no máximo um registro. Se a resposta se perder, o app DEVE conferir com a mesma chave antes de repetir.
- **FR-015**: Mudanças em campos diferentes DEVEM se juntar. No mesmo campo, a pessoa escolhe, com Desfazer.
- **FR-016**: Conflito em texto DEVE permitir guardar as duas versões. Em finanças, NÃO DEVE criar lançamento novo.
- **FR-017**: Sair com pendências DEVE oferecer sincronizar, voltar ou descartar com confirmação.

### Key Entities

- **Dado guardado**: conteúdo de uma tela ou item, com versão, data, conta e agente.
- **Arquivo guardado**: foto, capa ou anexo, com tamanho e último uso.
- **Pendência**: intenção com chave estável, conta, versão de origem e estado.
- **Conflito**: as duas versões e a escolha.

## Success Criteria *(mandatory)*

- **SC-001**: Em modo avião, qualquer agente abre com dados em até 2 segundos.
- **SC-002**: 20 itens sorteados entre todos os agentes, nunca abertos no aparelho, abrem sem rede.
- **SC-003**: Em 30 registros com quedas forçadas, há exatamente 30 no servidor.
- **SC-004**: Nenhum texto some em 10 conflitos provocados.
- **SC-005**: Nenhum texto legível é encontrado nos arquivos do app, e nada resta depois de sair.
- **SC-006**: Com a cópia pronta, a atualização diária dos textos gasta menos de 10 MB.

## Assumptions

- O servidor continua sendo a fonte da verdade. O celular guarda cópias.
- Guardar saúde e diário no app da Makima, cifrados, cumpre a regra de que esses dados ficam só na Makima.
- A Nami sem rede mostra a data em destaque: o saldo pode ter mudado.

## Fora do escopo

Chat e busca por significado sem internet, leitura offline completa no navegador e no Windows, e atualizar em segundo plano com horário garantido.
