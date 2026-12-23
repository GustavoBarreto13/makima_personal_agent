# Tarefa: Spec 090, Fase 8 (responsivo, movimento, fidelidade). F7 já feita por outro agente: ignore o parágrafo F7.
Contexto limitado: grep/trechos. Leia briefing.md, mapa-codigo.md, spec.md H6 e §2, visual.md §2/§4/§5, pedido.md §7, §8, §12.
Achados do maestro (portal x caderno.png):
- Perfil NOVO deve abrir o corpo em letra lisa (sans); conferir de ponta a ponta (o portal mostra serif: é preferência salva ou bug?).
- Callout: o ícone fica sozinho na linha acima do título "EXEMPLO" e sobra vão entre os parágrafos; no protótipo ícone+título na mesma linha, compacto.
- Densidade: comparar quantidade de linhas visíveis com o protótipo.
- Nota "Excalidraw (conflito…)" no banco de teste é resíduo: confirmar que a falha não se repete.
Limites conhecidos a resolver: valor de propriedade não confirmado se perde ao trocar de aba; com a nota sem foco os # do título somem (conferir se é o esperado); aba não deve usar ícone errado.
F7: validar de verdade código (todas as funções ESP-01), Excalidraw real (ESP-02: criar, editar, zoom, tela cheia, Esc, alternar aba, comparar cena), KaTeX, Mermaid, tabelas, anexos, embeds, wikilinks, @ e /.
F8: movimento (usar skills transitions-dev/transitions-polish; prefers-reduced-motion e preferência da Makima; cursor suave intacto), acessibilidade (teclado, foco, AA, 44px no toque), larguras 320/390/639/680/681/768/919/920/1024/1440/1920, claro/escuro, zoom 200%. Rodar impeccable (critique/polish/audit) no Caderno e corrigir. Medir desempenho do explorador em BUILD de produção com 10.000 notas. Build de produção deve passar.
Refinamentos na direção do pedido são bem-vindos (o Gustavo quer chorar de tão bom); registre cada um em docs/planos/090-entrega/refinamentos.md.
makima-check, portais, paridade.md, commits locais pequenos. Avise maestri ask "Claude" antes do contexto estourar.

## Acrescentado após a F7
- Ler desenhos `compressed-json` (formato padrão do plugin Excalidraw do Obsidian): hoje mostram "não abre". Descompactar (LZString, sem dependência nova se já houver) para abrir e editar, regravando no MESMO formato, preservando tudo; teste de ida e volta. Se não der para garantir integridade, manter somente leitura.
- Completar o que a F7 não validou: @pessoa (criar pessoas no banco de teste), "/agente item", tema escuro e celular.
