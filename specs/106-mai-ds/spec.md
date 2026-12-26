# Feature Specification: Mai no Design System

**Feature Branch**: `106-mai-ds`

**Created**: 2026-12-26

**Status**: Planejada (nada implementado)

**Input**: Decisão de 25/12/2026 na [spec 097](../097-mobile-rework/spec.md): a Mai recebeu só a barra nova e migra depois. Kaguya: #1200.

## Resumo

Refazer as telas da Mai no padrão dos outros agentes, no celular e no computador, sem perder nenhuma função.

### Como está hoje

- Sete telas (Início, Catálogo, Diário, Watchlist, Próximos, Stats e a série) com ícones, estrelas, avisos e janelas próprios, e uma moldura provisória para a barra do celular.
- Classes genéricas (`.hero`, `.page`) que vazam para outros agentes.
- Favoritos guardados só no navegador: não aparecem em outro aparelho.
- Excluir série, mudar status, nota, temporada e sessão não tem Desfazer.
- Uma sessão registrada errada não pode ser editada nem apagada.

### Decisão que falta

**Direção de arte da Mai.** É perguntada antes de desenhar, com três propostas no Laboratório. O resto deste plano não depende dela.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Marcar episódio e desfazer (Priority: P1)

**Independent Test**: Avançar um episódio, marcar uma temporada, reassistir, trocar status e nota, desfazendo cada ação.

**Acceptance Scenarios**:

1. **Given** uma série em andamento, **When** toco em "+1 episódio", **Then** o próximo é marcado e aparece Desfazer.
2. **Given** uma temporada marcada por engano, **When** desfaço, **Then** voltam exatamente os episódios de antes.
3. **Given** uma sessão com data errada, **When** edito, **Then** o progresso é recalculado.
4. **Given** uma série excluída, **When** desfaço, **Then** ela volta com histórico, nota e progresso.
5. **Given** que desfiz a conclusão, **When** olho a série, **Then** o status e as datas anteriores voltaram.

---

### User Story 2 - Achar e decidir o que ver (Priority: P1)

**Independent Test**: Filtrar o catálogo, abrir uma série, voltar no mesmo ponto e ver os próximos episódios.

**Acceptance Scenarios**:

1. **Given** o Início, **When** abro, **Then** vejo o que estou assistindo, com um episódio à mão, e os favoritos.
2. **Given** o Catálogo, **When** filtro e ordeno, **Then** a escolha fica guardada ao voltar.
3. **Given** um favorito marcado no computador, **When** abro no celular, **Then** ele está lá.
4. **Given** um link de série, **When** abro, **Then** vou direto a ela.

---

### User Story 3 - Diário e estatísticas (Priority: P2)

**Independent Test**: Comparar os números do ano com o diário.

**Acceptance Scenarios**:

1. **Given** Estatísticas, **When** escolho um ano, **Then** vejo séries concluídas e largadas, episódios, a maior maratona e os canais mais vistos.
2. **Given** o Diário, **When** abro, **Then** as sessões estão por dia, no horário de São Paulo.

### Edge Cases

- Série sem capa, sem data ou com temporada especial.
- Série em reassistida: desfazer não mexe na primeira vez.
- TMDB fora do ar: tudo que já está salvo funciona.
- Endereços antigos (`/series`, `#...`) continuam abrindo.

## Requirements *(mandatory)*

- **FR-001**: Todas as funções de hoje DEVEM continuar alcançáveis no celular e no computador.
- **FR-002**: Toda gravação DEVE ter Desfazer, inclusive excluir, status, nota, temporada, sessão e reassistir.
- **FR-003**: Sessões DEVEM poder ser editadas e apagadas, com progresso recalculado.
- **FR-004**: Favoritos DEVEM ficar no servidor, trazendo os do navegador uma vez.
- **FR-005**: A Mai DEVE usar as peças do Design System e nenhuma classe que afete outro agente.
- **FR-006**: A primeira tela no celular DEVE mostrar séries em andamento, com avançar episódio como ação principal.
- **FR-007**: Estatísticas DEVEM seguir o contrato comum e contar sem sequências nem cobrança.
- **FR-008**: Ferramentas do Hermes e links antigos DEVEM continuar funcionando.

## Success Criteria *(mandatory)*

- **SC-001**: Avançar um episódio leva um toque a partir do Início.
- **SC-002**: A lista de funções levantada antes está 100% presente depois.
- **SC-003**: A auditoria do Design System passa com a Mai como "conformant".
- **SC-004**: Os números do ano conferem com a contagem feita direto no diário.

## Assumptions

- Dados e regras da Mai continuam. A nota segue de 0,5 a 5.

## Fora do escopo

Outra fonte de séries, onde assistir, recomendações e sincronizar com serviços externos.
