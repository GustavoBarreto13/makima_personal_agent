# Como conferir

## Preparar

```bash
python scripts/setup_schemas.py                     # no banco de teste
./scripts/makima-check affected --since origin/master
```

Usar só dados inventados. Nunca mexer na avaliação dos valores nem nos dados reais. Node 22 para a parte da tela.

## Roteiro por entrega

**1. Saúde não sai**
1. Com uma avaliação inventada, saúde com importância 9 e uma frase marcada, montar o texto do Conselho, do resumo da manhã e de `resumo_dos_valores`.
2. A frase não aparece em nenhum. As outras áreas aparecem.

**2. Meta boa e valores**
1. Escrever "melhorar a saúde": faltam pelo menos 3 pontos, cada um com uma pergunta.
2. Salvar assim mesmo: salva, com o texto idêntico. Desfazer: some.
3. Escrever o exemplo da aula com ritmo, prazo e área: "Já está bom."
4. Escolher uma área: a frase aparece ao lado. Tocar em "Comparar com IA": só então há envio.
5. Escolher saúde: o botão da IA não existe, e chamar a rota direto responde `health`.
6. Excluir e desfazer: marcos, registros e experimentos ligados voltam.

**3. Semana ruim**
1. Ritmo 3, com mínimo. "Semana difícil", "Fiz o mínimo": semana cuidada, em 2 toques.
2. Desfazer os dois. Registrar só o mínimo sem marcar a semana: também conta.
3. Virar a semana: volta ao ritmo normal, sem dívida.

**4. Fim do experimento**
1. Experimento de 10 dias terminado, com registros variados: uma linha de convite no Meu Dia, sem "atrasado".
2. Os números batem com os registros. Com 3 registros, diz que há pouco para concluir.
3. "Mudar" sem escrever nada: encerra, e o próximo abre preenchido. Desfazer: volta ativo, com a tarefa.
4. Encerrar antes do prazo e olhar depois: a conta de dias não muda.

**5. Testar antes e revisão leve**
1. "Testar antes" numa meta não salva: no máximo 3 ideias. Escolher abre o formulário, e nada existe até confirmar.
2. Meta com um mês: uma pergunta. Dispensar: volta só no mês seguinte.
3. "Deixar ir" e desfazer.

## Em todas as telas

Claro e escuro, celular (< 640 px) e 2.560 × 1.440. `npm run audit:design` e `impeccable detect` sem problema novo. Nenhuma palavra de cobrança: "atrasada", "falhou", "não atingida", "sequência".
