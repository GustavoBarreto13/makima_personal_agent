# Pesquisa e decisões

Nada ficou em aberto. Cada decisão traz o motivo e o que foi descartado.

## D1. Conferência por regras, no aparelho

- **Decisão**: motor puro em TypeScript (`lib/goalCheck.ts`).
- **Motivo**: responde enquanto ele escreve, funciona sem internet, não manda texto para fora e sempre dá o mesmo resultado. O leitor da linha rápida de tarefas já segue esse modelo.
- **Descartado**: IA a cada tecla (ele pediu IA só a pedido); motor em Python (a tela dependeria da rede, e o Hermes fica fora desta versão).

## D2. Na dúvida, "claro"

- **Motivo**: pergunta errada cansa e vira cobrança. Melhor deixar passar do que insistir.

## D3. Prazo sugerido não conta como escolhido

- **Motivo**: a spec mantém a sugestão de 90 dias, mas "melhorar a saúde" precisa mostrar que falta o prazo. Sem isso, a sugestão esconderia a falta.
- **Como fica**: salvar sem confirmar grava a data que está na tela, à vista dele. Ao editar uma meta salva, a data já conta como escolhida.
- **Descartado**: prazo vazio no banco (muda todas as telas que calculam dias).

## D4. Valores por rota própria

- **Motivo**: `get_goal` também serve o Hermes e a cópia offline. Se levasse o texto do valor, ele sairia junto. A área fica na meta só como chave (`carreira`), e o texto é sempre o atual.

## D5 e D6. Uma porta para a IA, com resposta fechada

- **Motivo**: a regra de saúde fica num lugar só, no servidor, e não depende de a tela esconder o botão. Sem campo para "meta melhor", a IA não tem onde escrever a meta por ele.
- **Como**: usa `gemini_json` da Violet, com import tardio. O servidor confere cada citação com o texto original.
- **Descartado**: passar pelo Hermes (mais lento e com histórico de conversa).

## D7. Um registro por dia

- **Motivo**: toque duplo e reenvio do celular não contam duas vezes, e o Desfazer é simples.
- **Limite aceito**: duas vezes no mesmo dia contam como uma.

## D8. Semana calculada

- **Regra**: a semana está cuidada se houve registro do mínimo, se ela é difícil e houve qualquer registro, ou se o ritmo foi alcançado. Sem ritmo, qualquer registro basta.
- **Motivo**: mudar o ritmo ou marcar a semana depois corrige tudo sozinho. Segue o padrão dos motores da Kaguya.

## D9. Lixeira para metas

- **Motivo**: hoje excluir apaga os marcos e solta os itens. Com `deleted_at`, nada é tocado, e restaurar devolve tudo.

## D10. Foto do estado ao encerrar o experimento

- **Motivo**: encerrar fecha a pausa, manda a tarefa aberta para a lixeira e desliga a repetição. Nada disso é guardado, então não há como voltar.
- **Como**: `close_snapshot` guarda situação, pausa e tarefa. Reabrir só tira da lixeira a tarefa que o próprio encerramento mandou para lá.

## D11. Dia do encerramento

- **Motivo**: a conta de dias usa o menor entre hoje e o fim previsto. Se ele encerra antes, o total cresce até o fim previsto, e os números deixam de bater (SC-007).

## D12. O que cada saída faz na meta

- **Continuar**: segue ativa. Se o prazo passou, ele escolhe a nova data.
- **Mudar**: abre a mesma meta para editar.
- **Deixar ir**: encerra, com a frase "fechar por aqui, com o que ela já deu". Serve também para a meta cumprida.

## D13. Saúde fora das leituras de fora

- **O que existe hoje**: `values_context_for_counsel` leva frase e notas de toda área com importância 7 ou mais, além de compromissos e check-ins, inclusive de saúde, ao Gemini (Conselho e Revisão) e ao Hermes (resumo da manhã e `resumo_dos_valores`).
- **Decisão**: a área de saúde sai desse bloco e de `compromissos_de_valores`. Metas e experimentos de saúde saem do resumo da manhã e do Conselho. No chat do Hermes aparecem como "Item de saúde (só no app)".
- **Sem resposta sobre saúde**: o item também fica fora do que é automático. No chat, aparece, porque foi ele quem pediu.
- **Fora deste plano**: o texto livre do diário continua indo ao Conselho, como hoje.

## D14. Página em vez de janela

- **Motivo**: o texto e a conferência precisam ficar lado a lado, e a janela média desperdiça o monitor. O rascunho automático continua, com o aviso do Design System.

## Padrões na análise do experimento

- **Comparações**: dias de semana com fim de semana, e primeira metade com segunda metade. No experimento semanal, só as metades.
- **Mínimo**: 6 registros, com 2 ou mais em cada lado.
- **Diferença clara**: 1 ponto ou mais na sensação média, ou 40 pontos percentuais em "fiz". Aparece só a maior, com as datas.
