# Contrato: tela dos widgets

Comportamento em [spec.md](../spec.md#detalhe-de-cada-widget). Aqui ficam medidas, desenhos e textos. Os nomes são exemplos inventados.

## Medidas comuns

| Item | Valor |
|---|---|
| Canto do cartão | 22 dp, ou o do sistema no Android 12 ou mais novo |
| Margem interna | 14 dp dos lados, 12 dp em cima e embaixo |
| Alvo de toque | 48 × 48 dp, mesmo com o desenho menor |
| Caixinha | 19 dp, canto 5 dp, traço 1,5 dp |
| Título do widget | 16 sp, peso médio. Agenda: 19 sp, peso normal |
| Título do item | 14 sp, até duas linhas |
| Detalhe | 12 sp, uma linha. Nada abaixo de 12 sp, salvo as faixas do mês, com 11 sp |
| Linha de baixo | 44 dp, sempre reservada |
| Transparência | Só no fundo. Texto, blocos e botões ficam cheios |

Fontes seguem o tamanho escolhido no celular. Com fonte ampliada, saem detalhes antes de cortar título. Cores vêm dos tokens do Design System, pelo `WidgetPalette.kt`, com contraste mínimo de 4,5:1 para texto.

## Captura rápida

```text
4 × 1
┌──────────────────────────────────────┐
│  [✎]      [☑]      [$]      [▤]      │
│ Texto    Tarefa   Gasto     Nota     │
└──────────────────────────────────────┘

Janela de escrever
┌──────────────────────────────────────┐
│ Nova tarefa              Mais opções │
│ ┌──────────────────────────────────┐ │
│ │ Comprar café amanhã 10h          │ │
│ └──────────────────────────────────┘ │
│ (Amanhã 10:00) (Casa)       [Salvar] │
└──────────────────────────────────────┘
```

## Tarefas

```text
4 × 3 ou maior
┌──────────────────────────────────────┐
│ Meu dia                      +  ⛛  ⋯ │
│ ⌄ Hoje                               │
│ □  Enviar o relatório          10:00 │
│    Trabalho · Alta · 15 min          │
│ ──────────────────────────────────── │
│ ☑  Comprar café           (apagada)  │
│    Casa · Média                      │
│ ──────────────────────────────────── │
│ □  Item privado                      │
│ › Se sobrar energia  4               │
│ › Amanhã  2                          │
│ Concluída                   Desfazer │
└──────────────────────────────────────┘

2 × 2
┌──────────────────┐
│ □ Enviar o       │
│   relatório      │
│ Meu dia          │
└──────────────────┘
```

O título e o cabeçalho ficam fixos. Só a lista rola.

## Agenda

```text
Lista                                    2 × 2
┌──────────────────────────────────────┐ ┌──────────────────┐
│ Dezembro                       ▦   + │ │ (26) sábado      │
│ (26) sábado                          │ │ ┌──────────────┐ │
│ ┌──────────────────────────────────┐ │ │ │ Reunião      │ │
│ │ Aniversário da Bia               │ │ │ │ 14:00        │ │
│ ├──────────────────────────────────┤ │ │ └──────────────┘ │
│ │ Reunião da equipe                │ │ └──────────────────┘
│ │ 14:00 – 15:00                    │ │
│ └──────────────────────────────────┘ │
│ ●─────────────────────────── (agora) │
│ ┌──────────────────────────────────┐ │
│ │ ○ Revisar a proposta             │ │
│ │   16:30                          │ │
│ └──────────────────────────────────┘ │
│ 27 domingo                           │
│ ┌──────────────────────────────────┐ │
│ │ Almoço em família                │ │
│ │ 12:30 – 15:00                    │ │
│ └──────────────────────────────────┘ │
└──────────────────────────────────────┘
```

- **O número e o dia da semana ficam na mesma linha, acima dos blocos. Nunca numa coluna ao lado.**
- Linha do dia: 30 dp. Círculo de hoje: 27 dp. Número: 15 sp. Dia da semana: 13 sp, minúsculo e por extenso.
- Bloco: canto 10 dp, pelo menos 48 dp de altura quando tem toque, 5 dp entre blocos. Dia inteiro: desenho de 32 dp com área de toque de 48 dp.
- Cada linha de dia e cada bloco é um item próprio da lista, para rolar sem pulos.
- Mês: sete colunas iguais, início no domingo, faixa com 14 dp de altura.

## Maomao

```text
Grande                                   Pergunta aberta
┌──────────────────────────────────────┐ ┌──────────────────────────────────────┐
│ Refeições                     [▣]  ⋯ │ │ Refeições                     [▣]  ⋯ │
│ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐  │ │ ┌──────┐ ╔══════╗ ┌──────┐ ┌──────┐  │
│ │  ✓   │ │  ◡   │ │  ◌   │ │  ◡   │  │ │ │  ✓   │ ║  ◡   ║ │  ◌   │ │  ◡   │  │
│ │ Café │ │Almoço│ │Lanche│ │Janta │  │ │ │ Café │ ║Almoço║ │Lanche│ │Janta │  │
│ └──────┘ └──────┘ └──────┘ └──────┘  │ │ └──────┘ ╚══════╝ └──────┘ └──────┘  │
│ Água                                 │ │                                      │
│ 1 L hoje           [ ½ ] [+ garrafa] │ │ [ Tudo ] [Boa parte] [Umas garfadas] │
│ [ Pequena dose ]    [  Como estou  ] │ │ [ Pequena dose ]    [  Como estou  ] │
└──────────────────────────────────────┘ └──────────────────────────────────────┘
```

- Refeições: 72 dp de altura. Linha de água ou pergunta: 58 dp, a mesma altura nos três casos (água, pergunta, Desfazer).
- Pequeno: a pergunta vira três botões empilhados de 48 dp.
- Verde da Maomao só no que foi anotado. Nada muda de cor pelo horário.
- Nenhum texto usa "faltou", "esqueceu", "meta" ou "pulou".

## Agora e Continuar

```text
Agora                                    Agora, em foco
┌──────────────────────────────────────┐ ┌──────────────────────────────────────┐
│ Agora                         Trocar │ │  ╭─────╮   Escrever o título         │
│ Abrir o relatório e escrever só o    │ │ │ 12:40 │  [      Pausar       ]     │
│ título                               │ │  ╰─────╯   [     Concluir      ]     │
│ Trabalho                             │ └──────────────────────────────────────┘
│ [          Começar 15 min          ] │
└──────────────────────────────────────┘

Continuar
┌──────────────────────────────────────┐
│ [capa] Um livro                      │
│        Página 120 de 310  [Marcar pág.]
│ [capa] Um anime                      │
│        Episódio 7 de 12  [+1 episódio]
│ [capa] Um jogo                       │
│        Jogado na quinta   [Registrar]│
└──────────────────────────────────────┘
```

Sem capa guardada, aparece o ícone do tipo. A capa nunca atrasa o texto.

## Textos

| Situação | Texto |
|---|---|
| Tarefa concluída | Concluída · Desfazer |
| Hábito | Marcado hoje · Desfazer |
| Refeição | Almoço anotado · Desfazer |
| Água | Água anotada · Desfazer |
| Episódio | Episódio 8 · Desfazer |
| Desfeito | Voltou como estava |
| Um registro sem internet | 1 registro espera internet |
| Vários sem internet | 3 registros esperam internet |
| Dados em dia | Atualizado às 9:41 |
| Dados antigos | De 9:41 · Atualizar |
| Recusado, com motivo do servidor | A frase do servidor |
| Recusado, sem motivo | Não consegui concluir. Tente de novo. |
| Mudou em outro lugar | Isso mudou depois. Abra para ver. |
| Fonte fora do ar | Não consegui ler agora. Tento de novo daqui a pouco. |
| Primeira vez, carregando | O formato do widget, com faixas cinza paradas |
| Primeira vez, sem internet | Os dados aparecem quando a internet voltar. |
| Saiu da conta | Entre na Makima para ver · Abrir |
| Galeria com app antigo | Atualize o app para usar a galeria. |

Tom: frases curtas, sem exclamação, sem parabéns, sem culpa.

## Movimento

- A troca de estado do item dura até 150 ms, quando o Android permitir. Sem suporte, troca direto.
- Fechar a janela de escrever é mais rápido do que abrir: 150 ms e 200 ms.
- "Reduzir animações" ligado: tudo troca direto.
- Nada pulsa, treme, gira sem parar ou comemora.

## Leitor de tela

| Elemento | Leitura |
|---|---|
| Caixinha | "Concluir Enviar o relatório" |
| Item concluído | "Enviar o relatório, concluída. Toque para desfazer" |
| Grupo | "Se sobrar energia, 4 tarefas, recolhido" |
| Bloco da agenda | "Reunião da equipe, hoje, das 14 às 15 horas" |
| Item privado | "Item privado, 11 horas" |
| Refeição | "Almoço, sem anotação. Toque para anotar" |
| Refeição planejada | "Almoço, planejado. Toque para confirmar" |
| "½" | "Anotar meia garrafa" |
| Cronômetro | "Foco, termina às 15 e 20" |

Ordem de leitura: título, conteúdo, ação principal, outras ações.
