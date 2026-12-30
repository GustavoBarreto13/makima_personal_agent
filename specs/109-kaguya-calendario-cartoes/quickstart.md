# Como conferir

## Preparo

```bash
./scripts/makima-check affected
```

O teste de mover usa banco e é pulado sem `DATABASE_URL`. Conferir no resultado que ele **rodou**.

Usar tarefas de teste criadas para isso, nunca as reais, em tudo que grava.

## Roteiro

1. **Nada mudou**: fotos de Dia, Semana e Mês antes e depois. Só o seletor pode ser diferente.
2. **Mesmos itens**: comparar Cartões e Mês, dia por dia, com e sem filtro e em cada espaço.
3. **Leitura**: em 1.280 px, contar os títulos cortados de um mês real (no máximo 1 em 10).
4. **Mover com bloco**: tarefa das 14h às 15h30 vai para outro dia e continua das 14h às 15h30. Conferir também na Semana. Desfazer e conferir de novo.
5. **Mover sem arrastar**: repetir por "Mudar dia", só com o teclado.
6. **Recusas**: mover para depois da data fim; mover uma tarefa já mudada em outra aba. O cartão volta, e o Desfazer anterior continua.
7. **Criar e concluir**: "+", escrever, Enter, desfazer. Concluir uma com subtarefa aberta: pede confirmação.
8. **Só leitura**: evento do Google, item de outro agente e ocorrência prevista não arrastam nem têm bolinha.
9. **Sem data e Todas**: dar um dia, desfazer, "Mostrar mais" e lista vazia.
10. **Ajustes**: mudar os cinco, recarregar, voltar ao padrão e desfazer.
11. **Celular**: 360 px, claro e escuro, sem rolagem para o lado; achar um dia, concluir e criar.
12. **Tela**: `impeccable detect --json <arquivos>` e `npm run audit:design`.

## Aprovação

O Gustavo olha o mês dele em 1.000 px e no celular e confirma por escrito que dá para ler (SC-002).

## Resultado da entrega 1 (29/12/2026)

As fotos e as medidas usaram **dados inventados**, na versão compilada. Falta repetir com um mês real.

| Conferência | Resultado |
|---|---|
| Dia, Semana e Mês antes e depois (1.280, 1.000 e 360 px; claro e escuro) | 18 comparações: só a faixa do seletor mudou |
| Mesmos itens de Cartões e Mês, dia por dia, sem filtro | Iguais (39 itens) |
| Títulos cortados em 1.280 px | 2 de 34 (limite: 1 em 10) |
| Títulos cortados em 1.000 px | 4 de 34 |
| Vazio, filtro sem resultado com "Limpar", erro com "Tentar de novo", detalhe pelo teclado | Funcionam |
| Tipos, auditoria de design, `impeccable detect` | Sem erro |
| Testes ligados aos arquivos alterados | 260 passaram, os antigos sem alteração |
| `makima-check guardrails` | Falha só em `immutable-specs`, que barra qualquer arquivo em `specs/`, inclusive esta pasta nova |

Ainda não conferido: comparação com o Mês em cada espaço e com filtro parcial. Em 360 px os cartões ainda não são legíveis: é a entrega 3.

### Ajuste para o monitor 2.5K (29/12/2026)

- Em 2.560 × 1.440 sobrava uma faixa vazia embaixo e uma folga nas bordas. Agora a grade vai de borda a borda e as semanas dividem a altura que sobra.
- Conferido em dezembro, janeiro e fevereiro, em 2.560, 2.048, 1.280 e 1.000 px: nenhuma sobra nos lados nem embaixo; quando os cartões não cabem, a visão rola.
- Em 2.560 px, nenhum título cortado. Dia, Semana e Mês: só a faixa do seletor difere da versão anterior.

## Conferência da entrega 2 (29/12/2026)

Feita num navegador isolado, com dados inventados e um servidor de mentira. A gravação de verdade foi conferida à parte, num PostgreSQL descartável.

| Passo | Resultado |
|---|---|
| Arrastar tarefa com bloco para outro dia | Muda na hora, mantém 10:30, avisa e o Desfazer devolve |
| Bloco na Semana depois de mover | No dia novo, 10:30 às 12:00 |
| Soltar no mesmo dia | Não grava nem avisa |
| "Mudar para outro dia…" só com teclado | Funciona, e o foco segue o cartão |
| Recusa por prazo e erro do servidor | O cartão volta, e o Desfazer da ação anterior continua |
| Criar pelo +, com data no texto e em dia cheio | Cria, diz o dia certo e abre o dia cheio; Desfazer tira |
| Concluir e desfazer | Funciona, sem abrir o detalhe junto |
| Google, outros agentes e previstas | Não arrastam e não têm bolinha |
| Cartões em 2.560 × 1.440 | Sem faixa vazia, letra de 15 px, nenhum título cortado |
| Dia, Semana e Mês em 2.560 × 1.440 | Só a faixa do seletor difere da versão anterior |

Não conferido: dados reais, toque num celular de verdade e o espelho no Google Calendar.

## Conferência das entregas 3 e 4 (29/12/2026)

Mesmas condições da entrega 2: navegador isolado, dados inventados, servidor de mentira e PostgreSQL descartável.

| Passo | Resultado |
|---|---|
| Celular em 360 px, claro e escuro | Sem rolagem para o lado, letra de 14 px ou mais, alvos de toque de 44 px ou mais |
| Celular: achar o dia, concluir, criar, mudar de dia | Funciona, com Desfazer; a lista termina acima da barra de baixo |
| Sem data: Hoje, Amanhã, Escolher dia, Mostrar mais | Funciona; no erro, a tarefa volta para a lista e o Desfazer anterior continua |
| Sem data vazia e com erro na busca | Frase curta; "Tentar de novo" recarrega |
| Todas | Só os dias do mês que têm itens |
| Cinco ajustes, recarregar, voltar ao padrão e desfazer | Funciona; ajuste estragado volta ao inicial |
| Itens do fim de semana escondidos | A tela conta e oferece "Mostrar" |
| 2.560 × 1.440 | O mês ocupa a tela toda, nenhum título cortado; Propriedades abre ao lado, sem cobrir os dias |
| Dia, Semana e Mês (24 comparações, de 360 a 2.560 px) | Só a faixa do seletor mudou |
| Testes de tela | 159 da Kaguya e 46 relacionados passaram; tipos e auditoria de design sem erro |
| Testes do servidor escolhidos pelo `affected` | 1.495 passaram, 7 falharam: 5 falham igual sem estas mudanças; 2 passam quando rodam separados |

Não conferido: dados reais, toque num celular de verdade e o espelho no Google Calendar. Falta a aprovação da leitura (SC-002).
