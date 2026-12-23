# Tarefa: integrar Propriedades (F5) + acertos de casca
Contexto limitado: grep/trechos. Leia briefing.md, yaml-integracao.md, mapa-codigo.md, spec.md H4 e ESC-01, visual.md §2 "Documento e propriedades"; PNG caderno.png.
1. Integrar components/Properties.tsx + lib/frontmatter.ts + extensão CodeMirror ao NoteWorkspace (commit c03fd048 já corrigiu a lib; para OCULTAR no editor use frontmatterRange, não withoutFrontmatter). Ordem da nota: caminho, nome do arquivo (Newsreader 28px), propriedades, divisor, corpo, tudo rolando junto. Sumário/busca/contagem corretos; abrir sem editar = zero PATCH/sync-name; uma edição = um Desfazer; o estado é por aba.
2. O topo antigo do app continua acima das abas e o protótipo não tem: remover no Caderno sem perder nenhuma ação (levar ao menu Kurisu/Mais) e sem afetar outros agentes.
3. Gaveta abaixo de 681px (spec: <=680 gaveta), hoje 640.
4. Atualizar FEATURE_MAP.md e FRONTEND.md (abas, barra, rodapé, explorador).
5. Comparar lado a lado com caderno.png/amplo.png/claro.png (geometria de visual.md §2/§5) e corrigir.
makima-check affected (pode usar vitest --changed + tsc + guardrails + audit:design + impeccable), portais, paridade.md, commits locais. NÃO fazer o painel direito (próxima tarefa). Avise maestri ask "Claude" antes do contexto estourar.
