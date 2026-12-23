# Desenho do front: Mesa de estudo (spec 091)

**Registro:** ferramenta de uso diário (Impeccable: *Operate*). **Arte:** padrão da Kurisu (`art: default`), já registrada.
**Autoridade visual:** Design System Makima. Em conflito, ele vence.

## A ideia

A Mesa tem **um palco**. Conversa, quiz, guia, lição e podcast acontecem no mesmo lugar central. As fontes ficam de um lado, as ferramentas do outro, e as duas laterais podem sumir. Nada abre em página solta: isso mantém a imersão.

**Cena de uso:** 21h, notebook ou celular, energia baixa e 15 minutos. A tela precisa dizer "continue daqui" antes de oferecer escolhas.

## Rotas (dentro de `/kurisu`)

| Rota | Tela |
|---|---|
| `/kurisu/estudo` | Início do estudo: continuar o último assunto e ver os outros |
| `/kurisu/estudo/novo` | Criar assunto (2 passos) |
| `/kurisu/estudo/<id>` | Mesa, com a conversa no palco |
| `/kurisu/estudo/<id>/quiz/<quizId>` | Mesa, com quiz ou prova no palco |
| `/kurisu/estudo/<id>/material/<materialId>` | Mesa, com guia, mapa, diagrama, comparação, podcast ou slides |
| `/kurisu/estudo/<id>/livro/<livroId>[/<licaoId>]` | Mesa, com livro ou lição |
| `/kurisu/estudo/<id>/ficha` | "O que a Kurisu sabe" |

- Entrada na navegação da Kurisu: **Estudar**, entre Notas e Flashcards. A barra do celular aceita 3 itens: Início, Estudar e Notas. Flashcards fica em "Mais" e dentro da Mesa.
- Na nota aberta: comando "Estudar esta nota". No Hub: atalho "Continuar estudando".
- Voltar do navegador fecha a ferramenta e devolve o palco à conversa.

## Tela 1: Início do estudo

```text
┌──────────────────────────────────────────────────────────────┐
│ Continuar: Estatística                                       │
│ Paramos em média e mediana. Falta entender variância.        │
│ [ Continuar · 15 min ]   [ Pouca energia ]                   │
├──────────────────────────────────────────────────────────────┤
│ Outros assuntos              Inglês    Neurociência    + Novo│
└──────────────────────────────────────────────────────────────┘
```

- Um botão principal. No máximo 3 assuntos visíveis; o resto em "Ver todos".
- **Vazio:** "Sobre o que você quer estudar?", com um campo e 3 temas das próprias notas.
- **Pouca energia:** abre só ouvir (se já houver áudio), reler um trecho e 3 perguntas.

## Tela 2: Mesa no PC (a partir de 1100 px)

```text
┌─────────────┬──────────────────────────────────┬─────────────┐
│ FONTES      │ Estatística            ◱ Imersão │ FERRAMENTAS │
│ 12 notas    │ Paramos em média e mediana…      │ Sugeridas   │
│ ☑ Média     ├──────────────────────────────────┤  Quiz       │
│ ☑ Mediana   │                                  │  Explicar   │
│ ☑ Variância │   conversa / quiz / material     │  Guia       │
│             │           (o palco)              │ Todas    ▾  │
│ + Fonte     │                                  │ Prontos     │
│             │                                  │  Guia · hoje│
│             ├──────────────────────────────────┤             │
│             │ Pergunte às suas notas…  🎙  ➤   │             │
└─────────────┴──────────────────────────────────┴─────────────┘
```

(Os símbolos do desenho são só ilustração; na tela, os ícones vêm do Design System.)

- **Fontes:** marcar e desmarcar muda o que a conversa usa naquele momento. Tocar no nome abre a nota no painel, sem sair da Mesa.
- **Palco:** largura de leitura confortável. A faixa de cima traz a frase da ficha e recolhe quando a conversa começa.
- **Ferramentas:** 3 sugeridas pela situação e "Todas", que abre os quatro grupos no mesmo painel.
- **Prontos:** materiais já gerados e pedidos em andamento, com o estado de cada um.
- As laterais recolhem com botão e atalho, e a escolha fica salva.

### Sugestões de ferramenta (regra fixa, sem IA)

| Situação | Sugeridas |
|---|---|
| Quiz pela metade | Continuar quiz, Conversar, Guia |
| Há dúvida aberta | Resolver dúvida, Quiz, Explicar |
| Há algo para rever | Quiz do que rever, Flashcards, Guia |
| Assunto novo | Guia, Conversar, Quiz |

Ferramenta ainda não entregue não aparece: não há botão "em breve".

### Todas as ferramentas

| Grupo | Ferramentas | Fase |
|---|---|---|
| Entender | Conversar | 1 |
| | Guia, Mapa, Diagrama, Comparar, Insights | 3 |
| Praticar | Quiz, Flashcards (tela que já existe) | 1 |
| | Passo de hoje, Prova, Explicar, Inglês | 2 |
| Material | Podcast, Slides | 5 |
| Trazer | Nota, pasta, tag ou tema | 1 |
| | Livro em PDF | 4 |
| | Link, YouTube | 5 |

## Tela 3: Mesa no celular (menos de 640 px)

```text
┌──────────────────────────┐
│ ‹ Estatística        ⋯   │
│ Paramos em média…        │
├──────────────────────────┤
│                          │
│         palco            │
│                          │
├──────────────────────────┤
│ Fontes 12 · Ferramentas  │
│ [ Pergunte…        🎙 ➤ ]│
└──────────────────────────┘
```

- Uma coluna. Fontes e Ferramentas abrem em folha que sobe da base (`Sheet`).
- Dentro da Mesa, a barra inferior do app some: a Mesa já é imersiva no celular. O botão de voltar fica sempre visível.
- A caixa de texto acompanha o teclado (`useKeyboardInset`). Alvos de toque de pelo menos 44 px.
- Entre 640 e 1099 px: Ferramentas ao lado e Fontes em folha.

## Modo imersão

- **Entra:** botão no topo ou `Ctrl+\`, o mesmo atalho do modo zen das notas. **Sai:** o mesmo botão, o atalho ou `Esc` quando nada estiver aberto por cima.
- Esconde navegação do app, topo e laterais. Ficam o palco, a caixa de texto e uma alça discreta para Fontes e Ferramentas.
- Avisos do app que não são do estudo ficam só na Central até sair.
- Não pede tela cheia ao navegador e não toca som sozinho.
- Ao encerrar, mostra uma frase: o que foi visto e por onde começar da próxima vez. O botão é "Fechar por hoje", sem placar.

## Conversa

- Reaproveita as peças do chat da Makima (`pages/makima/screens/Chat.tsx`, `sse.ts`): resposta aos poucos, Parar, tentar de novo, rolagem que não puxa e ditado por voz. As peças comuns saem para componentes compartilhados; as duas telas passam a usá-los, sem cópia.
- **Citação:** número clicável. No PC, abre o trecho no painel de Fontes; no celular, numa folha. Mostra título, trecho destacado e "Abrir nota".
- **Fora das notas:** faixa curta, "Isto não veio das suas notas".
- **Ações da resposta:** Perguntas sobre isto · Salvar nota · Flashcard · Guardar dúvida. No PC aparecem no foco e no passar do mouse; no toque ficam sempre visíveis, em um botão "Mais".
- **Começo:** até 3 perguntas sugeridas, montadas por regra a partir dos títulos das fontes, sem IA.
- **Resposta:** curta primeiro, com no máximo uma pergunta opcional no fim. "Me faz pensar" liga o estilo professor.
- **Ligar com a minha vida (fase 2):** opção no menu "Mais" da caixa de texto, desligada a cada pergunta. Abre uma folha com os trechos ou totais encontrados, todos com "Tirar", e os botões "Usar nesta pergunta" e "Cancelar". Na resposta, essa parte fica num bloco próprio, "Da sua vida", com aviso de que não é salva nas notas.
- **Transcrição:** "Ver mais detalhe" abre a transcrição da aula citada, quando houver.

## Quiz e prova

- Uma pergunta por vez, com barra de progresso e sem cronômetro.
- Teclado: `1` a `4` escolhe, `Enter` confirma e avança.
- Correção: "Certo" ou "Quase. Veja o trecho", com ícone e texto, nunca só cor e nunca vermelho punitivo.
- Fim: até 3 itens "para rever", e um botão principal: "Rever agora" ou "Fechar por hoje". A pontuação fica em "Detalhes", recolhida.

## O que a Kurisu sabe

- Quatro blocos: Onde paramos, Para rever, Dúvidas abertas, Próximo passo.
- Cada item tem "Já sei", "Corrigir" e "Apagar", com Desfazer no aviso.
- Histórico e versões ficam em "Ver histórico", recolhidos.

## Estados

| Estado | O que aparece |
|---|---|
| Carregando | `LoadingState` no formato do conteúdo |
| Gerando | Nome do pedido e "Pode sair daqui, eu continuo" |
| Aguardando limite | "O limite do Claude acabou por agora. Continuo sozinha quando voltar." e Cancelar |
| Erro | O que houve em uma frase e "Tentar de novo" |
| Vazio | Um convite e um botão |
| Sem internet | Ficha em cache e aviso do que precisa de conexão |

## Peças do Design System

- **Já existem:** `AppShell`, `Page`, `Hero`, `Button`, `IconButton`, `Chip`, `SegmentedControl`, `Sheet`, `Modal`, `Menu`, `RichText`, `ProgressBar`, `Field`, `Textarea`, `LoadingState`, `EmptyState`, `ErrorState`, `Collapse`, `Swap`, `toast` com Desfazer, `confirm`.
- **Novas em `design/ui`, por passarem a ter dois usos:** `ChatLog`, `ChatComposer`, `Citation`, `JobStatus`.
- **Só da Mesa (`pages/kurisu/estudo/`):** `DeskLayout`, `SourcesPane`, `ToolTray`, `SheetCard`, `QuizPlayer`, `MaterialView`, `LessonReader`.
- Movimento só pelo catálogo de `motion.css`. Trocar o palco usa `Swap`; laterais usam `Collapse`; tudo respeita "Reduzir animações".

## Antes de construir a tela

1. Montar no Laboratório do `/design` **3 direções** da Mesa, em claro, escuro, 1440 e 390 px:
   - **A. Três colunas:** a do desenho acima (recomendada).
   - **B. Conversa no centro:** ferramentas numa faixa acima da caixa de texto, fontes sob demanda.
   - **C. Caderno aberto:** nota de um lado e conversa do outro.
2. O Gustavo escolhe vendo.
3. Só então o código da tela começa, e as direções descartadas são apagadas.

## Prova de que está bom

- Teclado do começo ao fim, leitor de tela anunciando resposta nova sem repetir cada pedaço, contraste AA.
- Prints em claro e escuro, 1440 e 390 px, com teclado aberto no celular.
- Trocar de ferramenta 10 vezes sem perder texto digitado nem posição.
- `makima-check affected`, `impeccable detect` e `npm run audit:design` sem erro; `conformance.json` atualizado.
