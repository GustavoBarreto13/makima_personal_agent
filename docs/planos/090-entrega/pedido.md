# Pedido do Gustavo (2026-12-23), na íntegra

> Complemento (/goal): branch própria; não parar até finalizar; sem perguntar; "tem que ser o melhor editor do mercado"; pode refinar o que for na direção do pedido.

# Implementação da Spec 090 — Redesign do Caderno da Kurisu

Você será responsável pela implementação completa da Spec 090 do projeto Makima.

## 1. Objetivo

Refazer a experiência de navegação, leitura e escrita do Caderno da Kurisu, seguindo fielmente o protótipo visual aprovado pelo Gustavo, inspirado no Obsidian.

O objetivo é preservar toda a inteligência e funcionalidade existentes, melhorando a organização, a densidade visual, o aproveitamento de espaço e a experiência de uso.

Existem duas condições fundamentais para considerar essa implementação concluída:

1. Fidelidade visual ao protótipo aprovado.
2. Preservação integral das funcionalidades atuais da Kurisu.

Ambas possuem a mesma importância.

## 2. Documentação obrigatória

Antes de escrever qualquer código, localize e leia integralmente os seguintes arquivos:

- AGENTS.md
- webapp/AGENTS.md
- webapp/frontend/src/pages/AGENTS.md
- agents/kurisu/AGENTS.md
- agents/kurisu/notes/AGENTS.md
- agents/kurisu/cards/AGENTS.md
- webapp/docs/DESIGN_SYSTEM.md
- webapp/docs/FEATURE_MAP.md
- webapp/docs/FRONTEND.md
- webapp/docs/API.md

A especificação desta implementação está em:

docs/planos/090-kurisu-caderno/

Leia integralmente:

- AGENTS.md
- spec.md
- visual.md
- implementacao.md
- prototipo.html

Commit de referência da especificação:

2919b1cf

Caso os arquivos ainda não estejam na sua branch, localize o commit e incorpore a documentação sem sobrescrever alterações posteriores do projeto.

Consulte também as specs 080 e 089 como referências históricas das funcionalidades existentes.

Respeite as regras do repositório sobre arquivos imutáveis.

## 3. O protótipo é a referência visual oficial

O arquivo prototipo.html representa a interface aprovada pelo Gustavo.

Abra o protótipo em um navegador real e interaja com todos os seus controles antes de implementar.

Analise individualmente as 13 capturas de referência:

- caderno.png
- amplo.png
- aparencia.png
- conexoes.png
- kurisu.png
- codigo.png
- desenho.png
- claro.png
- foco.png
- tablet.png
- celular.png
- arquivos-celular.png
- sumario-celular.png

Use o visual.md como contrato visual mensurável.

Reproduza fielmente:

- Proporções e distribuição das colunas.
- Espaçamentos e margens.
- Alturas das linhas.
- Hierarquia tipográfica.
- Cores e contrastes.
- Bordas e divisores.
- Ícones e tamanhos.
- Estados de hover, foco e seleção.
- Densidade de informação.
- Comportamento responsivo.
- Animações e microinterações.

Não apresente uma interpretação alternativa do design aprovado.

Não adicione elementos decorativos, banners, cartões, sombras, gradientes, cápsulas ou espaços vazios que descaracterizem a referência.

O protótipo é a fonte da verdade visual. A implementação atual é a fonte da verdade funcional.

O protótipo contém simulações. Nunca substitua funcionalidades reais pelas implementações simplificadas do protótipo.

## 4. Skills obrigatórias

Descubra as skills disponíveis no ambiente e utilize as adequadas durante cada etapa.

### Desenvolvimento orientado por especificação

- speckit-plan
- speckit-tasks
- speckit-analyze
- speckit-implement
- speckit-checklist
- speckit-converge

Utilize os fluxos compatíveis com a estrutura atual do repositório, respeitando a localização da Spec 090 e os artefatos imutáveis.

### Design e experiência do usuário

- makima-design-system
- impeccable
- design-taste-frontend
- transitions-dev
- transitions-polish

Utilize o Impeccable nas etapas pertinentes:

- context
- layout
- typeset
- adapt
- harden
- polish
- critique
- audit
- detect

Siga as instruções de cada skill.

O Design System da Makima continua sendo a autoridade sobre tokens, componentes e padrões compartilhados.

Caso falte algum token necessário para reproduzir a referência, faça a extensão adequada no Design System, com escopo controlado, evitando alterações visuais nos outros agentes.

As skills devem ajudar a executar o design aprovado, sem reinventá-lo.

## 5. Fase zero — Auditoria funcional obrigatória

Antes de modificar a interface, faça um inventário completo da Kurisu atual.

Explore o código, os componentes, os testes, os menus, os atalhos, as configurações e, se disponível, a aplicação funcionando no navegador.

Crie uma matriz de paridade funcional contendo:

| Funcionalidade | Local atual | Novo local | Teste | Status |
|---|---|---|---|---|

Inclua todas as funcionalidades encontradas, inclusive aquelas que não aparecem no protótipo ou nesta descrição.

Capture screenshots da versão atual para comparação.

Identifique especialmente componentes compartilhados com outros agentes e dependências que possam sofrer regressões.

Essa matriz deverá acompanhar toda a implementação.

Qualquer funcionalidade perdida é um bloqueador de entrega.

## 6. Implementação visual

### 6.1 Explorador de arquivos

Implementar a navegação inspirada no Obsidian:

- Árvore única de pastas e arquivos.
- Arquivos diretamente dentro das respectivas pastas.
- Remoção da coluna intermediária permanente.
- Favoritos recolhíveis.
- Ícones de pastas coloridos discretamente.
- Guias verticais de hierarquia.
- Pastas recolhíveis com animação.
- Arquivos selecionados com destaque.
- Busca e Tags como modos da lateral.
- Redimensionamento da lateral.
- Persistência da largura e expansão.
- Navegação por teclado.
- Menus contextuais.
- Arrastar e soltar.
- Revelar automaticamente a nota aberta.
- Preservar posição de rolagem.

As prévias de notas continuam disponíveis nos contextos definidos pela spec.

A árvore deve funcionar com milhares de arquivos, inclusive além do limite atual de 500 notas do índice auxiliar.

Não carregar o conteúdo completo de todas as notas para construir o explorador.

### 6.2 Abas de documentos

Implementar abas conforme o protótipo:

- Múltiplos documentos abertos.
- Ícones diferentes para texto, código e desenho.
- Fechamento individual.
- Reabertura de abas fechadas.
- Destaque da aba ativa.
- Rolagem horizontal.
- Preservação da posição de leitura.
- Preservação do cursor e da seleção.
- Histórico independente de desfazer e refazer.
- Sincronização com as rotas atuais.
- Preservação de alterações pendentes.

A troca rápida entre abas jamais poderá causar perda de conteúdo ou gravação na nota errada.

### 6.3 Editor principal

Remover a aparência atual de folha centralizada sobre uma mesa.

Implementar a superfície contínua de escrita demonstrada no protótipo.

Preservar:

- CodeMirror 6.
- Live Preview.
- Extensões existentes.
- Cursor animado.
- Seleção personalizada.
- Barra flutuante.
- Cápsula de formatação.
- Tipografia inteligente.
- Atalhos.
- Modo foco.
- Histórico de edição.

Evitar remontar o editor durante mudanças de layout, aparência, painéis ou propriedades.

### 6.4 Tipografia e aparência

Seguir exatamente as definições do visual.md.

Padrões aprovados para novos perfis:

- Corpo de texto de 17 px.
- Entrelinha de 1,5.
- Largura de 100 caracteres.
- Títulos em Newsreader.
- Corpo conforme a referência visual.
- H1 coral com sublinhado.
- H2 pêssego.
- H3 turquesa.
- Negritos com destaque coral.
- Código inline em lavanda.
- Callouts estilizados conforme o tipo.

Preservar os controles configuráveis existentes:

- Letra de livro.
- Letra lisa.
- Tamanho entre 15 e 24 px.
- Entrelinha entre 1,4 e 2,1.
- Largura entre 45 e 110 caracteres.
- Tipografia inteligente.
- Restaurar padrões.
- Persistência das preferências.

O Gustavo quer manter a possibilidade de configuração e adotar o espaçamento compacto do protótipo como novo padrão.

Não sobrescrever preferências explicitamente personalizadas.

### 6.5 Propriedades e frontmatter

Implementar o cabeçalho estruturado conforme o Obsidian e o protótipo.

Ordem:

1. Caminho da nota.
2. Nome do arquivo.
3. Propriedades recolhíveis.
4. Divisor.
5. Conteúdo Markdown.

Permitir adicionar, editar, remover e reordenar propriedades.

Preservar os tipos, comentários, ordem, espaços, aspas e formatação original do YAML.

O Markdown original permanece como fonte da verdade.

Não converter nem reescrever automaticamente o acervo existente.

Abrir uma nota e fechá-la sem edição deve resultar em zero alterações no arquivo.

Preservar a distinção entre o nome do arquivo e o primeiro H1, conforme a referência.

### 6.6 Painel direito

Implementar as três áreas aprovadas:

- Sumário.
- Conexões.
- Kurisu.

Integrar os recursos reais existentes.

Preservar:

- Navegação pelos títulos.
- Backlinks.
- Links de saída.
- Menções sem vínculo.
- Linkar e Linkar todas.
- Grafo local.
- Informações da nota.
- Resumos.
- Sugestão de links e tags.
- Extração de tarefas.
- Geração e aprovação de flashcards.
- Consultas disponíveis na Kurisu.

Nenhuma resposta simulada do protótipo pode permanecer na aplicação.

## 7. Atenção especial aos movimentos

O Gustavo gosta muito dos movimentos e das transições da implementação atual.

Preserve especialmente:

- Cursor de edição com deslocamento suave.
- Pulsação suave do cursor.
- Movimento entre linhas.
- Indicador de seleção.
- Transições entre notas.
- Entrada e saída de controles.
- Expansão de pastas.
- Transições do modo foco.
- Microinterações de salvamento.

Inspecione particularmente:

webapp/frontend/src/design/ui/note-editor/editor.ts

webapp/frontend/src/design/ui/note-editor/note-editor.css

A implementação atual utiliza drawSelection do CodeMirror, cursor de 2 px, cursorBlinkRate de 1100 ms e transições baseadas nos tokens do Design System.

Preserve esses mecanismos reais.

Utilize transitions-dev e transitions-polish para revisar os novos movimentos.

Respeite prefers-reduced-motion e a preferência de movimento da própria Makima.

## 8. Blocos de código e Excalidraw

Estes recursos são fundamentais.

### Código

Preservar integralmente:

- Syntax highlighting.
- Linguagens suportadas.
- Cabeçalho do bloco.
- Título personalizado.
- Numeração de linhas.
- Destaque de linhas.
- Copiar código.
- Recolher e expandir.
- Colagem inteligente.
- Editor em tela cheia.
- Atalhos específicos.
- Salvar e cancelar.
- Notas de código.

### Excalidraw

Preservar integralmente:

- Editor Excalidraw real.
- Ferramentas de desenho.
- Formas e textos.
- Seleção.
- Zoom.
- Deslocamento.
- Histórico.
- Anexos.
- Tela cheia.
- Salvamento automático.
- Compatibilidade dos arquivos existentes.
- Sincronização.
- Carregamento sob demanda.

O desenho simplificado do protótipo representa apenas a organização visual.

Não substituir o Excalidraw por canvas próprio, SVG ou uma implementação reduzida.

## 9. Funcionalidades que não podem sofrer regressão

Além das já mencionadas, garantir:

- Anexos, imagens e PDFs.
- Fórmulas KaTeX.
- Diagramas Mermaid.
- Tabelas.
- Callouts.
- Wikilinks.
- Embeds.
- Tags.
- Menções @ e /.
- Modelos.
- Nota do dia.
- Notas vinculadas a outros agentes.
- Integrações com Komi e demais especialistas.
- Flashcards.
- Grafo.
- Estatísticas.
- Contadores e metas.
- Espaços Pessoal e Trabalho.
- Versões e restauração.
- Lixeira.
- Sincronização Git com Obsidian.
- Salvamento automático.
- Funcionamento offline.
- Resolução de conflitos.
- Atalhos globais e locais.
- Comandos da paleta.

Essa lista é um mínimo.

A auditoria do código deve identificar qualquer outra funcionalidade existente.

## 10. Integridade dos dados

O Caderno contém um acervo real de milhares de notas.

São requisitos críticos:

- Nenhuma perda de texto.
- Nenhuma alteração em massa dos arquivos.
- Nenhuma migração destrutiva.
- Nenhuma gravação durante simples leitura.
- Nenhuma perda de metadados.
- Nenhuma corrupção de desenhos.
- Nenhuma alteração inadvertida nos links.
- Nenhuma gravação cruzada entre abas.
- Nenhuma exposição de dados privados.

Preservar base_hash, NoteSaver, fila offline, controle de concorrência, versões e recuperação de conflitos.

Toda ação de escrita precisa respeitar a regra global de Desfazer da Makima, inclusive após erro, conflito ou recarga.

Utilizar dados isolados de teste para validações destrutivas.

## 11. Ordem de execução

Execute o trabalho em fases:

### Fase 0
Auditoria funcional, leitura da documentação, análise do protótipo e captura da versão atual.

### Fase 1
Arquitetura de navegação e índice completo de arquivos.

### Fase 2
Explorador, favoritos, busca, tags e redimensionamento.

### Fase 3
Abas, persistência de estado e integração com as rotas.

### Fase 4
Layout do editor, tipografia, cores, espaçamento e aparência.

### Fase 5
Propriedades estruturadas e integração segura com o YAML.

### Fase 6
Painel direito, sumário, conexões e recursos da Kurisu.

### Fase 7
Integração e validação dos blocos de código, Excalidraw e funcionalidades especiais.

### Fase 8
Responsividade, acessibilidade, animações e refinamento visual.

### Fase 9
Testes de regressão, comparação visual, documentação e homologação.

Avance autonomamente entre as fases.

Mantenha uma lista de tarefas atualizada e informe o progresso. Não encerre o trabalho após produzir apenas um plano ou uma implementação parcial.

## 12. Validação visual obrigatória

Use um navegador real, preferencialmente com Playwright ou ferramenta equivalente.

Abra o protótipo e a implementação em condições equivalentes.

Reproduza a nota Primeiros Passos utilizada nas referências.

Capture e compare todos os 13 estados documentados.

Teste também nas larguras:

- 320 px.
- 390 px.
- 639 px.
- 680 px.
- 681 px.
- 768 px.
- 919 px.
- 920 px.
- 1024 px.
- 1440 px.
- 1920 px.

Valide temas claro e escuro.

Utilize comparação lado a lado e sobreposição de screenshots.

Respeite as tolerâncias de medidas definidas em visual.md.

Compare especialmente:

- Largura das colunas.
- Posição inicial do texto.
- Quantidade de conteúdo visível.
- Altura dos elementos.
- Hierarquia de títulos.
- Entrelinha.
- Margens.
- Cores.
- Estados selecionados.

Verifique também os movimentos em execução.

Não considere a interface aprovada apenas porque compilou ou porque os testes automatizados passaram.

Corrija divergências visuais relevantes antes de concluir.

Nunca altere as imagens de referência para fazer a implementação parecer correta.

## 13. Testes e qualidade

Execute todos os gates previstos no AGENTS.md.

Utilize Node 22.

Durante o desenvolvimento:

./scripts/makima-check affected

Para validar a branch completa, quando aplicável:

./scripts/makima-check affected --since origin/master

Execute também:

- Testes unitários relevantes.
- Testes de integração.
- Testes de navegador.
- Testes de regressão do editor compartilhado.
- Testes do backend alterado.
- Build do frontend.
- Auditoria de acessibilidade.
- npm run audit:design.
- impeccable detect --json nos arquivos alterados.

Teste o explorador com acervos de 2.500 e 10.000 arquivos.

Teste edição rápida entre abas, respostas fora de ordem, perda de conexão, recarga, conflitos e recuperação.

Não desative testes, regras, auditorias ou validações para conseguir uma aprovação artificial.

## 14. Documentação e acompanhamento

Atualize os documentos aplicáveis conforme AGENTS.md.

- API.md
- FRONTEND.md
- FEATURE_MAP.md
- DESIGN_SYSTEM.md, quando necessário.
- conformance.json
- README.md
- Documentação do domínio Kurisu.
- POSTGRES.md, caso haja alteração de schema.

Consulte a Kaguya, projeto Makima Project, ID 11, para acompanhar o trabalho e evitar duplicação de tarefas.

Respeite as colunas do Kanban.

Ao terminar a implementação e aguardar validação humana, utilize Homolog.

Para atualizar a documentação do Obsidian, leia as instruções ATUAIS dentro do próprio vault:

/opt/Obisidan-Knowledge-Base/

Consulte o AGENTS.md, CLAUDE.md e as skills locais aplicáveis.

Utilize também a skill manual-makima para a documentação da pasta 70.

A skill global antiga obsidian-vault está desatualizada. Não utilize sua estrutura antiga como referência.

Não edite ROADMAP.md ou artefatos históricos congelados.

## 15. Critérios finais de conclusão

A implementação somente será considerada concluída quando:

[ ] Todos os 31 requisitos funcionais da Spec 090 estiverem atendidos.
[ ] A interface estiver visualmente fiel ao protótipo aprovado.
[ ] Os 13 estados visuais estiverem validados.
[ ] A matriz de paridade funcional estiver preenchida.
[ ] Nenhuma funcionalidade anterior tiver sido perdida.
[ ] O cursor suave estiver funcionando.
[ ] As configurações de aparência estiverem funcionando.
[ ] Os blocos de código estiverem completos.
[ ] O Excalidraw estiver plenamente funcional.
[ ] A sincronização com Obsidian estiver preservada.
[ ] A integridade dos arquivos estiver comprovada.
[ ] Desktop, tablet e celular estiverem validados.
[ ] Os temas claro e escuro estiverem validados.
[ ] As ações tiverem tratamento adequado de Desfazer.
[ ] Os testes e auditorias tiverem sido executados.
[ ] A documentação estiver atualizada.

Ao finalizar, apresente:

1. Resumo das alterações.
2. Matriz de funcionalidades preservadas.
3. Screenshots comparativos do protótipo e da implementação.
4. Evidências dos testes executados.
5. Resultado das auditorias de design.
6. Divergências visuais que ainda existirem.
7. Limitações ou pendências reais.
8. Roteiro de homologação para o Gustavo.

Não faça deploy, release ou push sem autorização explícita.

## Orientação final do Gustavo

Gosto muito dos movimentos, da sensação de escrita e das funcionalidades que a Kurisu já possui.

Quero a organização, a navegação, a densidade e a experiência visual do protótipo aprovado, mantendo tudo que já construímos.

Tenha extremo cuidado com regressões.

Preserve o que funciona, refine a experiência e implemente a Spec 090 integralmente.

Comece agora pela auditoria funcional e siga até a conclusão da implementação.
