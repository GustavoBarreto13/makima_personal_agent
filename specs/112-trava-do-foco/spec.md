# Feature Specification: Trava do Foco no celular

**Feature Branch**: `111-timer-visual` (continua a spec 111)

**Created**: 2026-12-31

**Status**: Em execução

**Input**: "Tem como fazer uma opção de travar o celular na tela de foco? Não dar pra sair do app sem perder o gamezinho do foco?" e "pode fazer, com a tela sempre ligada".

## Resumo

Uma opção no celular prende a Makima na tela enquanto o foco corre. Quem sai tem 15 segundos para voltar; depois disso, a árvore daquele foco se perde, com Desfazer. A tela fica acesa com o tempo grande.

### Como é hoje

- Sair do app no meio do foco não muda nada: a árvore cresce igual.
- Quem chega ao fim do foco e não toca em "Concluir" fica com a árvore murcha.
- A tela do celular apaga sozinha no meio do foco.

### Decisões do Gustavo (2026-12-31)

- A trava é uma opção, e vem desligada.
- Sair faz perder só a árvore daquele foco. As antigas nunca mudam.
- 15 segundos para voltar, e Desfazer depois.
- Tela sempre ligada com a trava, no foco e na pausa.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ficar no foco (Priority: P1)

Ligo "Travar o celular", começo, e o celular fica só na tela do foco.

**Independent Test**: No app Android, começar 15 minutos com a trava e tentar sair.

**Acceptance Scenarios**:

1. **Given** a opção ligada, **When** começo o foco, **Then** a tela mostra só o disco grande, o tempo, o nome, Pausar e Desistir, e o Android fixa o app.
2. **Given** a trava ligada, **When** passa 1 minuto sem toque, **Then** o brilho cai, a tela continua acesa, e o primeiro toque só traz o brilho de volta.
3. **Given** a trava ligada, **When** pauso, **Then** posso sair à vontade; ao retomar, ela volta.
4. **Given** um foco já correndo sem trava, **When** toco no cadeado do timer, **Then** a trava liga.

---

### User Story 2 - Sair e voltar (Priority: P1)

Se eu escapar, o celular me chama, e dá tempo de voltar.

**Independent Test**: Desafixar, sair e voltar em 5 segundos; repetir ficando fora 20 segundos.

**Acceptance Scenarios**:

1. **Given** a trava ligada, **When** saio do app, **Then** um aviso conta 15 segundos para voltar.
2. **Given** o aviso na tela, **When** volto a tempo, **Then** nada se perde, e a trava volta.
3. **Given** que passaram os 15 segundos, **When** olho o celular, **Then** o foco parou, e o aviso oferece Desfazer.
4. **Given** que a árvore se perdeu, **When** toco em Desfazer, no aviso ou no app, **Then** o foco volta de onde parou, com a trava.
5. **Given** que faltavam menos de 15 segundos, **When** saio, **Then** a árvore é minha.
6. **Given** uma ligação ou a tela apagada, **When** o app some da frente, **Then** nada se perde.

---

### User Story 3 - Chegar ao fim já basta (Priority: P1)

O foco que chegou ao fim conta como concluído, mesmo sem tocar em nada, com ou sem trava, em qualquer aparelho.

**Independent Test**: Deixar um foco de 1 minuto acabar, junto com a pausa, sem tocar.

**Acceptance Scenarios**:

1. **Given** um foco que chegou ao fim, **When** a pausa passa sem ninguém tocar, **Then** ele conta como concluído, e o hábito ligado a ele é marcado no dia em que o foco acabou.
2. **Given** a pausa depois do foco, **When** começo outro foco, **Then** o anterior conta como concluído.
3. **Given** a trava ligada, **When** o foco acaba, **Then** o celular se solta sozinho, e a tela mostra a árvore ganha e o tempo de pausa.

### Edge Cases

- **O Android não deixa impedir a saída de vez**: sempre há um gesto para desafixar, e ele pode pedir confirmação ao fixar. Se a pessoa recusar, vale só a contagem dos 15 segundos.
- **Pausa esquecida por mais de 12 horas** antes do fim do foco: continua contando como não concluída.
- **Sem internet**: a saída fica guardada no celular com a hora certa e é enviada depois.
- **Avisos do app bloqueados no Android**: a contagem não aparece. A tela diz isso ao ligar a trava.
- **Celular reiniciado**: o foco segue, sem perder a árvore.
- **Mais 5 minutos** no fim: a trava volta para esses 5 minutos.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: "Travar o celular" DEVE existir só no app Android, vir desligado e ficar lembrado naquele aparelho.
- **FR-002**: Com a trava, o sistema DEVE fixar o app enquanto o foco corre, e soltar ao pausar, acabar ou encerrar, mesmo que isso aconteça em outro aparelho.
- **FR-003**: Ao sair, o aviso DEVE dizer quanto tempo há para voltar. Só depois dos 15 segundos o foco é encerrado.
- **FR-004**: Tela apagada, ligação e foco pausado NÃO DEVEM contar como saída.
- **FR-005**: Perder DEVE afetar só aquele foco e ter Desfazer por cerca de 10 minutos.
- **FR-006**: Todo foco que chegou ao fim DEVE contar como concluído, com o hábito marcado no dia do fim.
- **FR-007**: Com a trava, a tela DEVE ficar acesa no foco e na pausa, com brilho baixo depois de 1 minuto sem toque. Ao acabar, pausar ou fechar, tudo volta ao normal.
- **FR-008**: Os textos NÃO DEVEM cobrar nem culpar.

### Fora do escopo

- Bloquear outros aplicativos, ligações ou avisos.
- Travar no computador ou no site.
- Mudar focos antigos.

## Success Criteria *(mandatory)*

- **SC-001**: Ligar a trava leva um toque a mais ao começar, e nenhum nas próximas vezes.
- **SC-002**: Quem volta em até 15 segundos nunca perde a árvore.
- **SC-003**: Todo foco que chegou ao fim aparece como concluído.
- **SC-004**: A árvore perdida volta com um toque.

## Assumptions

- "Perder" grava o foco como interrompido, com o motivo "Saí do app". É o mesmo desfecho de desistir.
- Quem fecha a tela na pausa quer usar o celular: a trava daquele foco termina ali.
