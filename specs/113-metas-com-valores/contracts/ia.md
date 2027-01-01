# IA: o que vai e o que volta

Uma porta só: `agents/kaguya/goal_ai.py`, com o modelo da Violet. Antes de qualquer envio, o servidor decide:

```text
é de saúde?                          → "health": nada sai
sem área, sem outra resposta?        → "needs_health_answer": nada sai
resto                                → envia só o que está na tabela
```

| Botão | Vai | Volta |
|---|---|---|
| **Comparar com IA** | texto da meta e texto da área escolhida | até 2 pontos onde combina, com um trecho da meta e um do valor; até 2 perguntas |
| **Pedir ideias** | texto da meta | até 3 ideias: "Eu vou… por N dias" (3 a 30 dias) |
| **Pedir leitura da IA** | título, hipótese e registros daquele experimento | até 3 observações com as datas; 1 pergunta |

## Regras conferidas no servidor

- Trecho citado que não existe no texto original: o ponto some.
- Data que não existe nos registros: a observação some.
- Frase de pergunta que não termina em "?": some.
- Sobrou nada: a tela diz que não encontrou uma ligação clara e pergunta qual é. Nunca diz que a meta é errada.
- Não há campo para reescrever a meta, dar nota ou escolher a saída.
- A leitura do experimento é gravada. A comparação e as ideias, não.

## Sem IA

- **Comparar, em saúde**: o texto do valor ao lado e a pergunta "Onde esta meta encosta no que você escreveu?".
- **Ideias, em saúde ou com a IA fora do ar**: 3 exemplos prontos e genéricos ("Eu vou caminhar 10 minutos por 7 dias"). Nada específico de tratamento, remédio ou comida.
- **Leitura**: a análise com os registros continua na tela.

Antes de enviar, a tela diz o que vai: "Envia o texto da meta e o da área para a IA".
