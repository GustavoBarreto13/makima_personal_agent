# Spec 090 — Caderno da Kurisu: relatório de entrega

> **Ainda não publicado.** Está só na branch `feat/090-caderno-redesign`. Push e deploy dependem do seu ok.
> Para ir direto ao que fazer: [roteiro de homologação](#8-roteiro-de-homologação).

## 1. Resumo

- Pastas e notas numa árvore só, com Busca e Tags.
- Várias notas em abas, com cursor, rolagem e histórico guardados.
- Superfície contínua de escrita, propriedades editáveis e painel Sumário / Conexões / Kurisu.
- Desfazer na organização, também depois de recarregar (30 dias).
- Duas tabelas novas (`kurisu_undo`, `kurisu_undo_texts`), sem migração de dados.
- Ajustes além do protótipo: [refinamentos.md](refinamentos.md).

## 2. Funcionalidades preservadas

Matriz completa: [paridade.md](paridade.md).

| Situação na matriz | Linhas |
|---|---|
| `Feito` nas fases da 090, com evidência | 72 |
| `OK`, conferidas em 2026-12-23 | 29 |
| Sem marca | 0 |

Não achei funcionalidade perdida. A conferência usou os testes existentes (136 arquivos, 1692 testes de Kurisu, Design System e telas que usam o editor, todos passaram), 78 checagens no navegador em banco descartável (`fixture/paridade.cjs`) e uma comparação antes × depois dos editores usados pelos outros agentes.

Ressalvas:

- Editores dos outros agentes: a única diferença vista é o botão de linguagem do bloco de código, que passou a 44 px no toque.
- Sincronização com o Obsidian: conectar, prévia e desligar não foram verificados contra um repositório real.
- Cartões dos agentes: a lógica de mover está testada; o gesto de arrastar não foi repetido.
- Grafo por tag: `#estudo` não junta `#estudo/calc` (a lista de notas junta). Já era assim; o cálculo do grafo não mudou na 090.

## 3. Protótipo × implementação

[Caderno](comparativo/caderno.png) · [Amplo](comparativo/amplo.png) · [Aparência](comparativo/aparencia.png) · [Conexões](comparativo/conexoes.png) · [Kurisu](comparativo/kurisu.png) · [Código](comparativo/codigo.png) · [Desenho](comparativo/desenho.png) · [Claro](comparativo/claro.png) · [Foco](comparativo/foco.png) · [Tablet](comparativo/tablet.png) · [Celular](comparativo/celular.png) · [Arquivos no celular](comparativo/arquivos-celular.png) · [Sumário no celular](comparativo/sumario-celular.png)

A tela atual antes da mudança está em [antes/](antes/). A resposta em `kurisu.png` é simulada pelo roteiro de teste.

## 4. Testes

Rodados no fechamento (2026-12-23, Node 22):

| O quê | Resultado |
|---|---|
| Tipos (`tsc -b`) | sem erros |
| `npm run build` | passou |
| Vitest de `pages/kurisu` e `design` | 101 arquivos, 1429 testes, todos passaram |
| Gate da branch: backend | 4764 passaram, 1130 pulados |
| Gate da branch: frontend | 2900 de 2901; a única falha está explicada abaixo |
| Gate da branch: guardrails e build | passaram |

O gate completo (`makima-check affected --since origin/master`) foi rodado pelo Maestro. A falha do frontend foi estouro do prazo de 5 s com a máquina carregada, em `KurisuPanel.test.tsx`; o teste ganhou prazo maior e passou 5 de 5. Não conferi quais testes estão entre os pulados do backend.

Das revisões e fases:

- Integridade do frontend: aprovada na terceira rodada (`pareceres/090-integridade-front-3.md`), com 58 testes e API simulada, sem banco real.
- YAML: 3.000 documentos gerados; as 9 falhas achadas foram corrigidas no commit `c03fd048`.
- Volume: 10.036 notas em banco descartável; primeira árvore em 1,7 s, busca em 329 ms.
- Larguras de 320 a 1920 px, claro e escuro, sem rolagem lateral.

## 5. Auditorias de design

- `npm run audit:design`: passou no fechamento (lint, tokens, contraste AA e manifesto).
- `impeccable detect` (na primeira revisão): 4 avisos, nenhum bloqueante (fonte Inter, curva com salto, 2 bordas laterais).
- Revisão visual final: pediu ajustes só porque o build quebrava ([pareceres/090-frontend-2.md](pareceres/090-frontend-2.md)). O build passa agora. Não houve nova rodada visual depois das últimas correções de integridade.

## 6. Diferenças visuais que continuam

- Favoritos em ordem alfabética.
- "Sobre a nota" aparece no Sumário.
- No desenho, o quadro é o Excalidraw real, com as ferramentas dele.
- No celular (até 430 px), o caminho mostra só a pasta da nota.
- Menu ⋯, cápsula de formatação, barra inferior e botão flutuante no celular continuam.
- Os `#` do título só aparecem com o texto em foco.
- Alvos de toque maiores e letra Inter (a referência usa outra fonte, por isso quebra linhas diferente).

## 7. Limites e pendências

**Não testado**

- Resposta real da IA (o ambiente de teste não tem chave).
- Aparelho físico.
- Leitor de tela e contraste conferido à mão.
- Envio de anexos para o depósito real (simulado no navegador).
- `/agente item` com os outros agentes reais (resposta simulada).
- Sincronização com o seu cofre real do Obsidian: não há registro desse teste.

**Comportamentos para saber**

- Desfazer uma propriedade de um desenho zera o histórico interno do Excalidraw (o desenho fica igual).
- Texto escrito acima dos dados de um desenho continua no arquivo, mas não aparece na tela.
- Um valor de propriedade recusado se perde se a página for recarregada.
- Arquivo do plugin sem `tipo: desenho` abre como texto.
- Desfazer "ligar a um item" não retira o que a nota já tinha levado para o outro agente.
- Desfazer uma pasta com 2.500 notas leva cerca de 1 s com links por nome e 3 s por caminho (eram 10 e 29 s; ver `pendencias.md`).
- Excluir de vez, na Lixeira, continua sem volta.

## 8. Roteiro de homologação

Um passo por vez. Pode parar e voltar depois.

1. **Ajuste um arquivo** que ficou com dono `root`, no terminal do servidor:
   `sudo chown gusstavo: tests/test_makima_check.py`
2. **Decida a publicação.** Push e deploy só com a sua autorização.
3. No computador, abra `/kurisu` e uma nota pela árvore.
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
