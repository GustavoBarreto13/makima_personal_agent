# Research: Filtros ao lado da lista

- **R1. Onde estão os filtros hoje.** Decisão: trocar as 26 telas com a folha comum (Violet, Komi, Nami, Akane, Frieren, Marin, Mai, Yato, `/design` e Kaguya) e as 6 com filtro próprio (Futaba, Maomao Receitas e Diário, Avisos, Kurisu Cards e Grafo). Alternativa descartada: só a Kaguya, por pedido do Gustavo.
- **R2. O que não é filtro.** Abas, período, espaço, campos de formulário, seletor de favoritos e telas de Etiquetas ficam como estão.
- **R3. Período da Nami.** Cada período é buscado no servidor. Decisão: `counts: false` nessa faceta, para não mostrar número errado.
- **R4. Pessoas da Violet.** O filtro só dizia "escolha pelo seletor da Komi", sem seletor. Decisão: as opções vêm dos próprios itens, com o nome.
- **R5. Kurisu Cards.** Já tem árvore com contagem e filtros no endereço. Decisão: manter a árvore (baralhos têm níveis) dentro do painel comum.
- **R6. "Atrasadas" com OU.** Hoje a regra gera dois pedaços soltos; num "Qualquer (OU)" o resultado sai errado. Decisão: juntar num pedaço só, porque o filtro salvo usa essa combinação.
