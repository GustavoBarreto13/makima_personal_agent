# Spec 090 — Guia visual · Caderno da Kurisu

[Especificação](spec.md) · [Abrir a referência interativa](prototipo.html) · [Testes](implementacao.md)

## 1. Folha de comparação

As imagens foram capturadas do HTML exportado em Chromium, zoom 100%, escala 1, sem dados da conta. A primeira coluna dá a largura **útil** da interface em pixels CSS. Na página HTML exportada há 16 px externos por lado. Ao comparar com a aplicação inteira, meça a região do Caderno e desconte o restante do AppShell. A moldura arredondada do visualizador e as alturas fixas de 866 e 744 px servem só à apresentação. O produto ocupa a altura disponível, com áreas seguras e teclado virtual.

| Área útil | Estado de referência | Como reproduzir no HTML a partir da tela inicial |
|---|---|---|
| 992 × 866 | [Desktop escuro](caderno.png) | Janela de 1024 px, sem interação |
| 1408 × 866 | [Tela larga](amplo.png) | Janela de 1440 px, sem interação |
| 992 × 866 | [Aparência](aparencia.png) | Aa no rodapé |
| 992 × 866 | [Conexões](conexoes.png) | Segundo ícone do painel direito |
| 992 × 866 | [Kurisu](kurisu.png) | Terceiro ícone → Resumir esta nota |
| 992 × 866 | [Código](codigo.png) | Fechar painel direito → Código |
| 992 × 866 | [Desenho](desenho.png) | Fechar painel direito → Excalidraw |
| 992 × 866 | [Tema claro](claro.png) | Fechar painel, recolher propriedades, trocar tema |
| 992 × 866 | [Modo foco](foco.png) | A partir do estado claro, acionar expandir na barra da nota |
| 736 × 866 | [Tablet](tablet.png) | Janela de 768 px, sem interação |
| 358 × 744 | [Celular](celular.png) | Janela de 390 px, sem interação |
| 358 × 744 | [Árvore no celular](arquivos-celular.png) | Primeiro ícone da barra da nota |
| 358 × 744 | [Sumário no celular](sumario-celular.png) | Com a árvore fechada, abrir o painel direito |

**Estado de teste.** Usar as 23 notas fictícias declaradas no protótipo, sem tocar na conta real. Na árvore, expandir apenas 70 Documentação, Makima e 01 - Visão Geral. Fixar Canais de Acesso e Atalhos do Caderno. Abrir as abas Primeiros Passos, Código e Excalidraw nessa ordem. Ativar a primeira no topo, com propriedades abertas, Sumário ativo e sem seleção de texto. A nota de teste abaixo reproduz o trecho visível da referência. Para as demais seções, usar o conteúdo do HTML. A contagem real segue a regra do produto.

```markdown
---
tipo: documentacao
produto: Makima
secao: Visão Geral
ordem: 4
atualizado: 2026-12-19
---
# Primeiros Passos

Você não precisa configurar os 14 especialistas de uma vez para aproveitar a Makima. A melhor forma de começar é pelo **núcleo diário** (tarefas, finanças e diário) e ir ativando as outras áreas conforme a necessidade.

---

## Os primeiros 5 minutos

### Passo 1 — Escolha sua porta de entrada
- **Se estiver no celular:** abra o chat configurado (Telegram ou WhatsApp) ou o app Android.
- **Se estiver no computador:** abra a Makima no navegador e use `Ctrl+K` para ir a qualquer tela ou ação.

### Passo 2 — Registre uma coisa real
> [!EXAMPLE] No chat com a Makima
> **Alex:** *“Cria uma conta chamada Banco Principal, tipo corrente, com saldo de 2.500.”*
>
> **Alex:** *“Cria um cartão de crédito chamado Azul, fecha dia 5 e vence dia 12.”*

A partir daí, qualquer gasto pode ser registrado no chat.

### Passo 3 — Capture 3 coisas reais do seu dia
Uma tarefa, uma compra ou uma ideia já são um bom começo.
```

## 2. Geometria e comportamento responsivo

**Composição.** À esquerda, um explorador único. No centro, abas, barra da nota, documento e rodapé. À direita, ferramentas recolhíveis. Linhas divisórias de 1 px. A área central não tem folha elevada, sombra, raio externo, fundo em gradiente nem coluna fixa de cartões. O fundo contínuo chega até os divisores. Laterais e texto rolam de modo independente. A faixa de abas e o rodapé permanecem acessíveis.

| Largura útil | Explorador | Área central | Painel de apoio |
|---|---|---|---|
| 1408 | 320 | 806 | 280 |
| 992 | 258 | 514 | 218 |
| 736 | 248 | 486 | Oculto, sobreposto quando aberto |
| 358 | Oculto | 356 | Oculto |

Valores medidos no protótipo, incluindo 2 px de moldura total. Usar a largura do espaço do Caderno como base de cálculo. Idealmente empregar consultas de contêiner, para evitar que o menu global do aplicativo falseie os pontos de quebra.

- **A partir de 920 px** — explorador em `clamp(248px, 26%, 320px)`. Painel direito em `clamp(206px, 22%, 280px)`. Ambos abertos na primeira visita. O separador esquerdo tem área de arraste de 8 px. Largura manual de 240 a 480 px limitada a 32% do espaço com o painel aberto ou 40% com ele fechado. Conservar o valor escolhido ao limitar temporariamente. Setas no separador ajustam em 8 px, duplo clique restaura o automático.
- **681–919 px** — manter explorador, direito oculto até comando. Direito sobreposto com largura de até 290 px ou 90%, o menor valor. Não comprimir o texto ao abri-lo.
- **Até 680 px** — ambos ocultos ao entrar. Explorador de até 335 px ou 92%. Ferramentas de até 290 px ou 90%. Fundo escurecido, foco contido, uma gaveta aberta de cada vez. Fechar por toque externo, Esc ou seleção de destino. Restaurar foco ao acionador quando cancelado. Em 320 px, mover ações secundárias para Mais antes de esconder o acesso aos painéis ou à saída do foco.
- **Mudança de largura** — preservar a nota, o estado escolhido para desktop e os valores de leitura. Em touch, alvos de ao menos 44 px, ainda que o ícone permaneça pequeno. Manter o comportamento atual de rolar sem abrir o teclado e tocar para escrever.

### Explorador e abas

| Elemento | Especificação |
|---|---|
| Cabeçalho esquerdo | 48 px, marca Kurisu de 14 px semibold e ícone ciano. Fundo quase uniforme com leve tonalidade de destaque. |
| Modos | Arquivos, Busca e Tags com ícone e rótulo de 12 px. Ativo com fundo suave e peso 600. |
| Árvore | 7 px de margem lateral, linha de 28 px em desktop, fonte de interface 13 px, ícones de 15 px e intervalo de 5–6 px. Recuo acumulado de aproximadamente 13 px por nível. Guia vertical de 1 px da cor da raiz suavizada. |
| Seleção | Retângulo de raio próximo a 5 px, preenchimento discreto, texto e ícone cianos. Reservar a área da seta de expansão nos arquivos. Sem contador ao lado de cada pasta. |
| Favoritos | Cabeçalho de 12 px semibold, estrela pêssego, uma linha por arquivo, divisor antes da árvore. |
| Abas | Faixa de 44 px, aba de 38 px e largura flexível de 124–205 px, 12 px de texto. Ativa com fundo do documento, filete superior ciano de 2 px e cantos superiores de 7 px. Em celular usar base 122 px, 112 px até 390 px. Rolagem lateral sem quebra em duas linhas. |
| Barra central | 38 px no desktop, 44 px no celular. Alternar explorador, voltar, avançar, caminho navegável, estrela, Desfazer, tema, ferramentas e foco. Incluir Mais para funções preexistentes. Reticências só no caminho, nome inteiro disponível em foco e toque. |
| Rodapé | 34 px no desktop. Aa à esquerda, formato e estado de gravação, contagem à direita. Manter acesso à meta. Em largura pequena ocultar primeiro o formato redundante. |
| Painel direito | Cabeçalho de 44 px, controles de 32 × 31 px no desktop, título de 14 px semibold, itens de 12,5–13 px. Sumário com pontos de 5 px por nível, recuo adicional de 10 px e destaque da linha atual. |

### Documento e propriedades

- Coluna centralizada com largura máxima de `medida × 1ch + 48px`. Margens internas horizontais de `clamp(18px, 2.35% da área do Caderno, 32px)`, 16 px no celular. Espaço superior de 21 px e reserva inferior de 80 px para digitar. O texto começa logo abaixo das ferramentas.
- No quadro de 992 px, a nota começa em x ≈ 282 px. O topo da caixa do nome fica em y ≈ 104 px, o divisor das propriedades em y ≈ 366 px e o bloco H1 em y ≈ 391 px. Em 1408 px o texto começa em x ≈ 353 px. Em 358 px começa em x ≈ 17 px.
- Nome do arquivo em Newsreader 28 px, peso 700, entrelinha 1,2, margem inferior de 15 px. Acima do corpo, Propriedades tem seta à esquerda e botão de fonte à direita. Campos transparentes em repouso. Hover/foco sutil, foco de teclado inequívoco.
- Linhas de 29 px, texto de interface de 13 px. Grade de 18 px para o ícone, `minmax(70px,22%)` para chave, espaço restante para valor e 26 px para remover, intervalos de 4 px. No celular reservar cerca de 30% para a chave, 16 px para o ícone e 22 px visuais para remover. Expandir altura para valores longos e listas. Garantir edição integral de chaves compridas.
- Após Adicionar propriedade, usar 12 px antes do divisor e 24 px até o conteúdo. Ao recolher, sobra somente a linha do cabeçalho e seu divisor. A nota sem propriedades começa logo após o nome, sem área vazia.

## 3. Cor e tipografia

Cores **medidas no protótipo**. São alvos de comparação. Na implementação, mapear para o Design System e criar tokens semânticos restritos ao Caderno se faltarem equivalentes. Nada de valores soltos nas páginas, nem mudanças globais na identidade dos demais agentes.

| Papel | Claro | Escuro |
|---|---|---|
| Papel contínuo | `#fffefa` | `#161719` |
| Laterais e fundo de abas | `#f3f5f5` | `#101214` |
| Texto principal | `#232629` | `#f0efed` |
| Texto secundário | `#5b6369` | `#abb1b6` |
| Divisor | `#dedfe0` | `#303337` |
| Destaque ciano e cursor | `#006984` | `#62d4ef` |
| Fundo selecionado | `#d7eef4` | `#16333e` |
| Fundo ao passar o ponteiro | `#e8eaec` | `#24272b` |
| Coral · H1 | `#ae394b` | `#ff9094` |
| Pêssego · H2 | `#9c4d17` | `#ffb27d` |
| Turquesa · H3 | `#00736d` | `#62d8cc` |
| Lavanda · código em linha | `#6747a2` | `#c7b2fa` |

**Pastas.** No cenário de referência, 00 Inbox coral, 10 Diário lavanda, 20 Notas pêssego, 30 Temas turquesa, 40 Biblioteca ciano, 50 Mídia coral, 70 Documentação ciano, 90 Sistema lavanda e Modelos pêssego. Aplicar ao ícone e à guia do ramo, com preenchimento do ícone a 14% e guia a 24% sobre divisor. Subpastas herdam o tom da raiz. Para as demais raízes, escolher deterministamente pela chave normalizada da raiz entre os cinco tons, sem mudar a cor ao filtrar ou reordenar. Preservar fundo neutro. Nenhuma classificação depende da cor.

**Texto.** As capturas têm parágrafos e listas em letra lisa de 17 px e títulos em Newsreader. A exportação aplica a fonte de interface aos parágrafos mesmo quando o seletor inicial indica Letra de livro. Para reproduzir o que se vê, iniciar perfis novos em **Letra lisa** e indicar a opção real. Letra de livro deve efetivamente aplicar Newsreader ao corpo. Preservar fontes escolhidas antes da atualização. Usar a fonte de interface e a monoespaçada do DS.

| Estilo | Razão sobre o corpo de 17 px | Espaçamento |
|---|---|---|
| H1 | 1,56 em ≈ 26,5 px | Primeiro H1 sem margem superior após o bloco. 5 px até sublinhado de 1 px em mistura de 58% coral com divisor. |
| H2 | 1,33 em ≈ 22,6 px | 1 em acima e 0,4 em abaixo |
| H3 | 1,13 em ≈ 19,2 px | 1 em acima e 0,25 em abaixo |
| H4–H6 | Manter a escala menor atual do editor | Distinguir por peso e nível sem acrescentar novos tons |
| Corpo | 17 px × 1,5 = 25,5 px | Parágrafos com 0,55 em de separação, lista com recuo de 21 px, marcadores cianos |
| Código inline | 0,8 em em fonte mono | Fundo lavanda a 11%, preenchimento 1 × 5 px |
| Divisor | 1 px | 1,1 em de respiro acima e abaixo |

H1–H3 em Newsreader 700, entrelinha 1,22 e espaçamento entre letras de −0,02 em. Negrito comum em mistura de 82% coral com texto. Callout de exemplo com borda turquesa a 25%, fundo a 5%, raio de 8 px, ícone e título de 13 px. Conservar a semântica e as cores próprias dos demais tipos. Os intervalos são alvos de distância visual final. Descontar a altura das linhas de Markdown já presentes para evitar espaçamento duplicado. Nunca remover linhas do arquivo.

## 4. Aparência e movimento

![Controle de aparência no Caderno](aparencia.png)

| Controle | Padrão novo | Faixa e passo |
|---|---|---|
| Fonte | Letra lisa, títulos em Newsreader | Letra de livro ou Letra lisa |
| Espaço entre linhas | **1,5** | 1,4–2,1 em passos de 0,05 |
| Tamanho | 17 px | 15–24 px em passos de 0,5 |
| Largura | 100 letras | 45–110 em passos de 1 |

Aa abre um painel de 304 px limitado à largura disponível, no canto superior direito do editor sob a barra. Valor ao lado do rótulo com vírgula decimal. Ordem igual à imagem. Manter Voltar ao padrão, Desfazer e a opção de tipografia inteligente já existente. Na tela pequena usar o painel móvel do DS se o conteúdo não couber. Ajustar uma barra não fecha o controle. Um gesto completo corresponde a uma alteração reversível.

- **Cursor do CodeMirror** de 2 px, cor do agente, deslocamento em x, y e altura com duração micro do DS e saída suave. O protótipo simula 90 ms. Conservar a implementação real com `drawSelection`, pulsação de 1.100 ms e curva de entrada e saída suave. Durante digitação o cursor fica aceso. Manter seleção sem piscar ao perder foco.
- **Movimento** de referência — nota entra em 240 ms com opacidade e deslocamento vertical de 4 px, árvore em 200 ms, lateral esquerda em 230 ms, painel direito em 180 ms com deslocamento de 10 px. Usar os tempos equivalentes do catálogo do DS. Durante redimensionamento, acompanhar o ponteiro sem atraso. Evitar animar de novo todos os ramos ao salvar.
- **Acessibilidade** — respeitar redução de movimento do sistema e da própria Makima. Sem deslizamento obrigatório, cores como único sinal ou perda de foco. Manter contraste AA, foco visível e leitura de estados de expansão, seleção, gravação e erro por tecnologia assistiva.

## 5. Como julgar a semelhança

Fixar largura útil, zoom, escala, tema, posição de rolagem, dados e preferência de leitura. Esperar fontes, ícones e transições terminarem. Capturar a área do Caderno. Comparar no mesmo tamanho lado a lado e por sobreposição. Aceitar até 2 px de variação em barras, divisores e linhas, 4 px nas larguras de painel e 8 px nos marcos verticais do nome, divisor e H1. Comparar o início do texto, recuos e número de linhas visíveis. Isolar diferenças de renderização da fonte ou controles nativos em vez de aceitar deslocamentos cumulativos.

Registrar à parte diferenças intencionais de produção — controles reais de salvamento e Mais, tipografia inteligente, toque acessível, ferramentas completas do Excalidraw, sintaxe do CodeMirror e dados dinâmicos. O título do arquivo e o H1 repetido são intencionais. A coluna intermediária, o YAML cru em leitura e a folha elevada da versão antiga impedem o aceite.
