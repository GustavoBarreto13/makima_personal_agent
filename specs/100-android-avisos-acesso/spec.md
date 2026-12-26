# Feature Specification: Avisos, acesso rápido e proteção no Android

**Feature Branch**: `100-android-avisos-acesso`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Etapas 11 e 12 da [proposta do Mobile Rework](../../docs/planos/097-mobile-rework/spec.md). Kaguya: #1192 e #1193. O código próprio da Makima foi pedido pelo Gustavo em 26/12/2026.

## Resumo

Resolver um aviso sem abrir o app, ver o foco correndo na barra do Android, chegar a uma ação pelo painel rápido, entrar com um código que é só da Makima e trancar os agentes que a pessoa escolher, em todos os lugares onde eles aparecem.

### O que já existe

- Avisos com botões para tarefas, compras e contas. Um canal do Android por agente.
- Central de Avisos com filtro por agente, arquivar com Desfazer e canais por tipo.
- Cinco atalhos fixos ao segurar o ícone. Links `makima://`.
- O app inteiro pede biometria ao abrir e depois de 2 minutos fora. Se a digital falha, aceita o PIN do celular: quem sabe o PIN do celular entra na Makima. Diário e finanças não deixam tirar print.

### Decisões propostas (a confirmar com o Gustavo)

- **Três tipos de código próprio, um de cada vez:** PIN, padrão de pontos ou senha com letras. O PIN vem sugerido.
- **A digital continua como atalho**, e pode ser desligada para usar só o código.
- **Esqueci o código:** libero pelo computador já conectado ou com um código de recuperação mostrado na criação.
- **Proteção por agente começa desligada.** O app inteiro já é trancado. Quem quiser liga uma segunda trava por agente, com Violet, Maomao e Nami como sugestão.
- **Só o foco vira atividade em andamento.** Leitura, estudo e jogo passam a poder usar o foco com o nome da atividade, em vez de cada um ter um relógio próprio.
- **Print bloqueado também na Maomao e na Lucy**, que hoje ficam de fora.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Resolver pelo aviso (Priority: P1)

Chega "Revisar a proposta". Toco em Focar no próprio aviso e o foco começa.

**Independent Test**: Receber um aviso de cada agente com botão, agir com o celular bloqueado e repetir a ação pelo computador.

**Acceptance Scenarios**:

1. **Given** um aviso da Kaguya, **When** ele chega, **Then** posso concluir, focar ou adiar. Dividir fica no detalhe.
2. **Given** um aviso da Kurisu, da Nami ou da Komi, **When** ele chega, **Then** posso abrir a revisão curta, a conta ou o contato, ou pedir para lembrar depois.
3. **Given** uma tarefa já concluída no computador, **When** olho o celular, **Then** o aviso dela saiu.
4. **Given** um aviso antigo, **When** toco num botão cujo item mudou, **Then** a Makima diz que já foi resolvido e não grava de novo.
5. **Given** que concluí pelo aviso, **When** me arrependo, **Then** o próprio aviso oferece Desfazer.
6. **Given** o celular bloqueado, **When** chega aviso de agente privado, **Then** o texto é neutro, sem nome, valor ou assunto.

---

### User Story 2 - Acompanhar o foco (Priority: P1)

**Independent Test**: Começar no celular, bloquear a tela, pausar pelo aviso, retomar pelo computador e concluir.

**Acceptance Scenarios**:

1. **Given** um foco começado, **When** saio do app, **Then** um aviso fixo e silencioso mostra o tempo, com Pausar e Concluir.
2. **Given** um foco pausado em outro aparelho, **When** olho o aviso, **Then** ele aparece pausado.
3. **Given** o fim do tempo, **When** o app está fechado, **Then** o celular avisa na hora e oferece concluir ou mais 5 minutos.
4. **Given** que o foco terminou ou foi cancelado, **When** olho a barra, **Then** o aviso fixo saiu.
5. **Given** um foco ligado a um livro ou jogo, **When** concluo, **Then** a Makima oferece registrar a página ou a sessão, sem obrigar.

---

### User Story 3 - Trancar o que é meu (Priority: P1)

Ligo a proteção da Violet. Agora ela pede a digital ou o meu código mesmo com o app aberto, e nada dela aparece fora.

**Independent Test**: Com um agente protegido, tentar vê-lo por busca, fixados, recentes, aviso, widget, atalho, link, compartilhamento e apps recentes.

**Acceptance Scenarios**:

1. **Given** um agente protegido, **When** tento abri-lo por qualquer caminho, **Then** a trava (digital ou código da Makima) vem antes de qualquer conteúdo.
2. **Given** um agente protegido e trancado, **When** busco, **Then** nem título nem quantidade dele aparecem.
3. **Given** que cancelei a trava, **When** a tela volta, **Then** estou onde estava antes.
4. **Given** que a digital falhou, **When** tento de outro jeito, **Then** uso o código da Makima. Só quem não criou um usa o PIN do celular.
5. **Given** a troca de conta, **When** a nova conta entra, **Then** nada da anterior aparece.

---

### User Story 4 - Chegar em um toque (Priority: P2)

**Independent Test**: Colocar blocos no painel rápido, fixar uma lista na tela inicial, abrir ambos com o celular bloqueado e testar um link inválido.

**Acceptance Scenarios**:

1. **Given** o painel rápido, **When** toco em Registrar, Gasto, Nota, Foco ou Falar, **Then** abre o lugar certo, com o desbloqueio antes.
2. **Given** o bloco Silêncio, **When** toco, **Then** os avisos da Makima param por 1 hora e o bloco mostra até quando.
3. **Given** uma lista, conta, caderno, baralho, obra ou viagem, **When** escolho fixar na tela inicial, **Then** ganho um ícone que abre direto nela.
4. **Given** um atalho para algo que foi apagado, **When** toco, **Then** a Makima explica e me leva a um lugar seguro.
5. **Given** qualquer link ou atalho, **When** ele abre, **Then** nada é gravado sem eu confirmar.

---

### User Story 5 - Uma Central mais fácil (Priority: P3)

**Independent Test**: Receber três avisos do mesmo assunto, filtrar os que pedem decisão e silenciar um tipo só no celular.

**Acceptance Scenarios**:

1. **Given** avisos do mesmo assunto, **When** abro a Central, **Then** eles aparecem juntos.
2. **Given** avisos que pedem uma decisão, **When** abro a Central, **Then** até três ficam em destaque.
3. **Given** um tipo silenciado neste celular, **When** ele chega, **Then** continua na Central e nos outros aparelhos, sem aparecer aqui nem mudar de canal.

### User Story 6 - Um código só da Makima (Priority: P1)

Crio um PIN para a Makima, diferente do PIN do celular. Quem conhece o do celular não entra mais.

**Independent Test**: Criar cada tipo de código, entrar sem a digital, errar várias vezes, reiniciar, trocar, esquecer e recuperar, tudo também em modo avião, menos a liberação pelo computador.

**Acceptance Scenarios**:

1. **Given** Preferências, Segurança, **When** crio um código, **Then** escolho PIN, padrão ou senha, repito para conferir e recebo o código de recuperação.
2. **Given** um código criado, **When** abro o app, **Then** entro com a digital ou com ele, e o PIN do celular não serve.
3. **Given** que prefiro não usar a digital, **When** a desligo, **Then** só o código abre.
4. **Given** cinco erros, **When** tento de novo, **Then** espero 30 segundos, com o tempo na tela. Nada é apagado.
5. **Given** uma digital nova cadastrada no celular, **When** abro a Makima, **Then** ela pede o código antes de aceitar a digital outra vez.
6. **Given** que esqueci, **When** toco em "Esqueci", **Then** libero pelo computador ou com o código de recuperação e crio outro.
7. **Given** que quero trocar ou remover, **When** confirmo o código atual, **Then** a mudança vale na hora, com Desfazer.

### Edge Cases

- A Makima não consegue comparar o código com o do celular, porque o Android não mostra o dele a nenhum app. A tela pede para escolher outro.
- Celular sem digital nem bloqueio de tela: o código próprio passa a proteger a Makima, o que hoje não é possível.
- Esqueceu o código, sem computador e sem recuperação: só reinstalando. O que não tinha sido enviado se perde, e a criação do código avisa isso.
- TalkBack ligado: o padrão de pontos não é oferecido como sugestão, porque é difícil de desenhar sem ver.
- Android que não mostra atividade em destaque: aviso fixo comum, com os mesmos botões.
- Celular reiniciado durante o foco: o aviso fixo volta ao abrir o app ou na próxima atualização.
- Permissão de avisos negada: o foco continua, e a Makima explica uma vez.
- Alarme exato não permitido: o fim do foco pode atrasar alguns minutos, e a tela diz isso.
- Silêncio ligado: lembretes com hora marcada continuam, se a pessoa deixar.
- Tela inicial que não aceita fixar: a opção some.

## Requirements *(mandatory)*

**Avisos**

- **FR-001**: Os avisos DEVEM oferecer até três botões, conforme o agente, reaproveitando as ações que já existem.
- **FR-002**: O servidor DEVE conferir o estado atual do item antes de agir e responder se já foi resolvido.
- **FR-003**: Aviso resolvido em um aparelho DEVE sair dos outros.
- **FR-004**: O mesmo acontecimento NÃO DEVE gerar dois avisos no mesmo aparelho.
- **FR-005**: Toda ação de aviso que grava DEVE oferecer Desfazer.
- **FR-006**: "Lembrar depois" DEVE repetir o aviso uma vez, sem mudar a data do item.
- **FR-007**: A Central DEVE agrupar por assunto, destacar até três decisões e filtrar por agente, assunto e situação.
- **FR-008**: A pessoa DEVE poder ligar ou desligar cada tipo de aviso por aparelho.
- **FR-009**: Um canal silenciado NÃO DEVE ser compensado por outro.

**Foco em andamento**

- **FR-010**: O foco ativo DEVE aparecer como aviso fixo e silencioso, com tempo, Pausar ou Retomar e Concluir.
- **FR-011**: O tempo DEVE vir da sessão real e se corrigir após suspensão.
- **FR-012**: O fim do foco DEVE avisar mesmo com o app fechado e sem internet.
- **FR-013**: Uma sessão de foco DEVE poder ter o nome de uma leitura, estudo ou jogo e oferecer o registro no fim.

**Acesso**

- **FR-014**: DEVEM existir blocos no painel rápido para Registrar, Gasto, Nota, Foco, Falar e Silêncio.
- **FR-015**: Os atalhos do ícone DEVEM manter os destinos atuais, e a pessoa DEVE poder escolher os próprios.
- **FR-016**: Lista, projeto, conta, caderno, baralho, obra, viagem e formulário DEVEM poder virar ícone na tela inicial.
- **FR-017**: Todo link DEVE ter destino, conta e acesso conferidos antes de abrir. Nenhum link grava.
- **FR-018**: Os links já distribuídos DEVEM continuar valendo.

**Proteção**

- **FR-019**: A pessoa DEVE poder proteger cada agente com a mesma trava do app (digital ou código próprio), pedida de novo ao entrar nele.
- **FR-020**: A proteção DEVE valer em busca, fixados, recentes, histórico, avisos, widgets, atalhos, compartilhamento e apps recentes.
- **FR-021**: Área protegida DEVE trancar de novo após 2 minutos fora dela ou quando o app sai da tela.
- **FR-022**: Desligar a proteção DEVE exigir a trava.
- **FR-023**: Violet, Maomao, Nami e Lucy NÃO DEVEM permitir print nem prévia nos apps recentes.

**Código da Makima**

- **FR-024**: A pessoa DEVE poder criar um código próprio: PIN de 6 a 12 números, padrão de pelo menos 5 pontos ou senha de pelo menos 8 caracteres.
- **FR-025**: Com o código criado, o PIN, o padrão e a senha do celular NÃO DEVEM abrir a Makima nem um agente protegido.
- **FR-026**: A digital ou o rosto DEVEM poder continuar como atalho ou ser desligados.
- **FR-027**: O app DEVE recusar códigos fáceis, como 123456 e linha reta, e pedir que seja diferente do código do celular.
- **FR-028**: Depois de 5 erros, a espera DEVE começar em 30 segundos e dobrar até 15 minutos, valendo após reiniciar. Erros NUNCA apagam dados.
- **FR-029**: O código DEVE ser pedido no lugar da digital depois de reiniciar o celular, a cada 3 dias e quando as digitais do celular mudarem.
- **FR-030**: O código NUNCA DEVE sair do aparelho, ser guardado de forma legível, aparecer em registro nem em print.
- **FR-031**: Quem esquecer DEVE poder liberar por outro aparelho conectado ou pelo código de recuperação, criando outro em seguida.
- **FR-032**: Trocar ou remover DEVE exigir o código atual. A trava DEVE funcionar sem internet.

### Key Entities

- **Código da Makima**: tipo, conferência que não revela o código, erros seguidos e espera. Só neste aparelho.
- **Preferência de aviso por aparelho**: tipo, ligado ou não, e silêncio até quando.
- **Área protegida**: agente, protegido ou não, neste aparelho.
- **Atalho fixado**: destino e nome neutro quando a área é protegida.

## Success Criteria *(mandatory)*

- **SC-001**: Concluir, focar ou adiar por um aviso leva um toque.
- **SC-002**: Aviso resolvido em outro aparelho some do celular em até 2 minutos em 9 de 10 tentativas.
- **SC-003**: O tempo do foco no aviso difere no máximo 2 segundos do app após 25 minutos com a tela apagada.
- **SC-004**: Em 10 caminhos testados, nenhum revela conteúdo de um agente protegido antes da trava.
- **SC-005**: Nenhum link ou atalho grava algo sozinho.
- **SC-006**: Com o código criado, o PIN do celular não abre a Makima em nenhum dos 10 caminhos.
- **SC-007**: Entrar com o PIN da Makima leva até 5 segundos.

## Assumptions

- O código protege o que está no app. Quem conhece o PIN do celular ainda pode chegar à conta Google dele, e isso se resolve nas configurações do Google e do Android.
- As preferências de proteção ficam no aparelho. Outro celular começa com a sugestão desligada.
- Widgets respeitam a proteção a partir da spec 098. Se ela ainda não existir, vale para os cinco widgets atuais.

## Fora do escopo

Código próprio no Windows, que usa o Windows Hello, um código diferente por agente, tela de bloqueio personalizada do celular, resposta por texto no aviso, avisos por presença em outro aparelho (spec 103) e relógio (spec 104).
