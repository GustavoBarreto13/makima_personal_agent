# Spec 090 — Caderno da Kurisu: relatório de entrega

> **Ainda não publicado.** Está só na branch `feat/090-caderno-redesign`. Push e deploy dependem do seu ok.
> Para ir direto ao que fazer: [roteiro de homologação](#8-roteiro-de-homologação).

## 1. Resumo

- Pastas e notas numa árvore só, com Busca e Tags.
- Várias notas em abas, com cursor, rolagem e histórico guardados.
- Superfície contínua de escrita, propriedades editáveis e painel Sumário / Conexões / Kurisu.
- Desfazer na organização, também depois de recarregar (30 dias).
- Duas tabelas novas (`kurisu_undo`, `kurisu_undo_texts`). A migração v14 só recalcula as prévias da lista; o texto das notas não muda.
- Ajustes além do protótipo: [refinamentos.md](refinamentos.md).

## 2. Funcionalidades preservadas

Matriz completa: [paridade.md](paridade.md).

| Situação na matriz | Linhas |
|---|---|
| `Feito` nas fases da 090, com evidência | 72 |
| `OK`, conferidas em 2026-12-23 | 29 |
| Sem marca | 0 |

Não achei funcionalidade perdida. A conferência da matriz usou os testes então existentes (136 arquivos, 1692 testes), 78 checagens no navegador em banco descartável (`fixture/paridade.cjs`) e uma comparação antes × depois dos editores usados pelos outros agentes. Depois disso, as pendências foram fechadas em [pendencias.md](pendencias.md).

Conferido depois:

- Espelho Obsidian de ponta a ponta, contra um repositório Git local com um clone no papel do Obsidian (vault fictício).
- Anexos pelas rotas, com o SDK real e um emulador de GCS.
- Arrastar cartão dos agentes com o mouse.
- Grafo por tag pai: `#curso` agora junta `#curso/calculo`, como a lista.
- `/agente item` e ligação de nota nas tabelas reais de Akane, Frieren, Marin e Mai; a busca, também em Kaguya e Yato.

Ressalva: nos editores dos outros agentes, a única diferença vista é o botão de linguagem do bloco de código, que passou a 44 px no toque.

## 3. Protótipo × implementação

[Caderno](comparativo/caderno.png) · [Amplo](comparativo/amplo.png) · [Aparência](comparativo/aparencia.png) · [Conexões](comparativo/conexoes.png) · [Kurisu](comparativo/kurisu.png) · [Código](comparativo/codigo.png) · [Desenho](comparativo/desenho.png) · [Claro](comparativo/claro.png) · [Foco](comparativo/foco.png) · [Tablet](comparativo/tablet.png) · [Celular](comparativo/celular.png) · [Arquivos no celular](comparativo/arquivos-celular.png) · [Sumário no celular](comparativo/sumario-celular.png)

A tela atual antes da mudança está em [antes/](antes/). A resposta em `kurisu.png` é simulada pelo roteiro de teste.

## 4. Testes

Gate completo no estado final (rodado pelo Maestro):

| O quê | Resultado |
|---|---|
| Backend | 4768 passaram, 1176 pulados |
| Frontend | 2923 de 2923 |
| Build | passou |

Não conferi quais testes estão entre os pulados. O teste dos anexos é um deles quando `KURISU_TEST_GCS` não está definida.

**Revisões finais** (resultados informados pelo Maestro):

- Backend, Lupa (`090-backend-4`): **aprovado**, com 2 ressalvas baixas ([seção 7](#7-limites-e-pendências)).
- Visual e de uso, Prisma (`090-frontend-3`): os itens apontados já foram corrigidos.

**Outras evidências:**

- Desfazer e refazer de pasta com 2.500 notas: de cerca de 10 s para 1 s (links por nome) e de 29 s para 2,7 s (por caminho).
- YAML: 3.000 documentos gerados; as 9 falhas achadas foram corrigidas (`c03fd048`).
- Volume: 10.036 notas em banco descartável; primeira árvore em 1,7 s, busca em 329 ms.
- Larguras de 320 a 1920 px, claro e escuro, sem rolagem lateral.

## 5. Auditorias de design

- `npm run audit:design`: passou em 2026-12-23, no estado final (lint, tokens, contraste AA e manifesto).
- `impeccable detect`: sem falhas na última rodada de pendências. Na primeira revisão havia 4 avisos não bloqueantes (fonte Inter, curva com salto, 2 bordas laterais).
- axe-core em 13 telas, claro e escuro: o que achou foi corrigido e não sobrou violação. O miolo do Excalidraw ficou de fora.
- Passada visual final (Prisma): capturas e comparativos refeitos; no texto acima do desenho, o Sumário agora lista os títulos e a caixa de tarefa aparece como só de leitura.

## 6. Diferenças visuais que continuam

- Favoritos em ordem alfabética.
- "Sobre a nota" aparece no Sumário.
- No desenho, o quadro é o Excalidraw real, com as ferramentas dele.
- No celular (até 430 px), o caminho mostra só a pasta da nota.
- Menu ⋯, cápsula de formatação, barra inferior e botão flutuante no celular continuam.
- Os `#` do título só aparecem com o texto em foco.
- No desenho do plugin, o texto escrito acima dos dados aparece entre as propriedades e o quadro, só para leitura.
- Alvos de toque maiores e letra Inter (a referência usa outra fonte, por isso quebra linhas diferente).

## 7. Limites e pendências

**Ressalvas da última revisão (baixas)**

- O índice de links ainda tem uma ressalva quando há notas com nomes repetidos.
- A migração v14 leva cerca de 6 s com 10 mil notas. Isso passa do limite de espera de 5 s: outro serviço que suba junto falha nessa hora e tenta de novo (a partir de 30 s).

**Testado por último** (detalhes em [pendencias.md](pendencias.md#acervo-real-e-ia-real))

- Cópia do seu acervo: 2.294 notas importadas, todas na árvore, e abrir não muda nenhuma.
- Foi corrigida uma falha grave que só o acervo mostrou: nota com link vazio (`[[]]`) derrubava a tela do Caderno.
- Link só com espaço (`[[ ]]`, `[ ](endereço)`) não derrubava a tela, mas sumia dela. Agora aparece como foi escrito.
- Propriedades: cerca de 71 mil edições desfeitas byte a byte. Foi corrigido o Ctrl+Z da primeira propriedade em nota sem cabeçalho.
- IA real: resumir, links, tags, tarefas, flashcards e consulta responderam certo; aceitar e desfazer o resumo devolveu a nota igual.

**Não testado**

- Qualidade da IA em uso contínuo: cada ação foi chamada uma vez, só com notas fictícias e sem o serviço de embeddings.
- Aparelho físico, incluindo arrastar cartão com o dedo.
- Leitor de tela de verdade (NVDA, TalkBack).
- GitHub e Google de verdade: limites de pedidos, permissões e rede. O espelho e os anexos foram testados com substitutos locais.
- O seu cofre ligado de verdade ao Caderno: foi testada uma cópia dele, sem o GitHub e sem anexos.

**Comportamentos para saber**

- Desfazer uma propriedade de um desenho zera o histórico interno do Excalidraw (o desenho fica igual).
- O texto acima dos dados de um desenho não é editável na tela; um título `#` sozinho não aparece.
- 67 notas do seu acervo têm YAML inválido (62 com `:` solto no valor, 5 com chave repetida). Elas abrem normalmente, mas as propriedades só podem ser editadas na fonte.
- 55 notas do seu acervo têm quebras de linha do Windows (CRLF). Editar uma linha muda só ela, dos dois lados:
  - **No Caderno:** a quebra original é mantida, e o Desfazer devolve o texto byte a byte (editor, propriedades, desenho, código ampliado e fila offline).
  - **No espelho com o Obsidian (corrigido):** o arquivo mantém as quebras dele, inclusive nas notas já importadas, sem migração. Abrir e sincronizar sem editar não gera commit. Falta conferir com o GitHub de verdade. Detalhes em [pendencias.md](pendencias.md#quebras-de-linha-do-windows).
- Espelho com o Obsidian: se dois arquivos disputam o mesmo nome, ficam os dois, e o do cofre ganha `(2)`. Foram corrigidas falhas que podiam cobrir um arquivo do cofre ou mandar uma nota para a lixeira, e a que trocava o texto de uma nota restaurada depois de uma sincronização interrompida. O banco ganha uma coluna (`kurisu_git_state.pending`), criada sozinha, sem mexer nas notas. Detalhes em [pendencias.md](pendencias.md#caminhos-do-espelho-nenhum-arquivo-se-perde).
- YAML quebrado na fonte não volta depois do F5; o navegador pede confirmação antes de sair.
- Desfazer "ligar a um item" não retira o que a nota já tinha levado para o outro agente.
- Links por caminho que já tenham quebrado ao mover pasta, antes desta correção, não se consertam sozinhos: aparecem como links sem nota.
- `*.excalidraw.md`, o nome padrão do plugin, continua fora do espelho de propósito.
- Excluir de vez, na Lixeira, continua sem volta.

## 8. Roteiro de homologação

Um passo por vez. Pode parar e voltar depois.

> **No primeiro boot roda a migração v14.** Ela recalcula só as prévias da lista, sem mudar o texto das notas. Com muitas notas leva alguns segundos (cerca de 6 s com 10 mil). Se o Caderno der erro logo ao subir, espere 30 segundos e recarregue.

1. **Ajuste um arquivo** que ficou com dono `root`, no terminal do servidor:
   `sudo chown gusstavo: tests/test_makima_check.py`
2. **Decida a publicação.** Push e deploy só com a sua autorização.
3. Depois do deploy, abra `/kurisu`, espere a lista aparecer e abra uma nota pela árvore.
4. Abra outra nota, volte para a primeira: o cursor está no mesmo lugar?
5. Edite uma propriedade, recarregue e use **Desfazer ações recentes**.
6. Mova uma nota de pasta e desfaça.
7. Abra **Aa**, mude a entrelinha e volte ao padrão.
8. Peça um resumo à **Kurisu** (testa a IA real) e não aceite se não quiser.
9. Abra um desenho e um bloco de código; cole uma imagem.
10. Sincronize com o Obsidian e confira uma nota no computador.
11. No celular, repita os passos 3, 4 e 9.

Se algo parecer estranho, anote só a tela e o que tocou. Não precisa investigar.

Tarefa na Kaguya: **#1113** (passos #1114, #1115 e #1116).
