# Fechar pendências de frontend (sem push; outro agente mexe no backend: só frontend)
Contexto limitado; commite cada item com teste.
1. Arquivo do plugin Excalidraw sem 'tipo: desenho' (mesma detecção que o plugin usa: excalidraw-plugin no frontmatter) abre como desenho, sem gravar ao abrir. Se precisar do backend para o ícone na árvore, peça ao Claude.
2. Valor de propriedade recusado sobrevive ao F5 (rascunho local por nota, limpo no logout).
3. Texto acima dos dados de um desenho: visível/acessível na tela.
4. Verificar no navegador o gesto de arrastar cartão dos agentes.
5. Acessibilidade para leitor de tela: rodar axe-core (sem adicionar ao pacote de produção) nos estados principais claro/escuro e árvore de acessibilidade (roles/nomes da árvore, abas, propriedades, painel); corrigir o que achar.
6. Estabilizar os testes lentos (KurisuTabs 'fechar a última', prazos) na causa, sem desativar.
Registre em docs/planos/090-entrega/pendencias.md (seção frontend; outro agente escreve a seção backend: edite só a sua). vitest --changed, tsc -b, build, audit:design. Avise maestri ask "Claude" antes do contexto estourar.
