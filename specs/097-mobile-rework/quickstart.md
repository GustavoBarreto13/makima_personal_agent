# Como validar

## Preparar

```bash
python scripts/setup_schemas.py
```

```bash
uvicorn webapp.backend.main:app --reload --port 8000
```

```bash
cd webapp/frontend && npm run dev
```

Usar um banco descartável, nunca o de produção. Node 22. Navegador em 360 × 780, tema claro e escuro, fonte a 130%.

## Entrega 1: registrar e desfazer

1. Abrir uma nota no meio do texto, tocar em Registrar, salvar "32 almoço Nubank". A nota continua no mesmo ponto e a despesa está na Nami com conta e categoria.
2. "comprar arroz sábado": tarefa na Inbox com a data do próximo sábado.
3. "ler artigo sobre React": pergunta tarefa ou nota.
4. "dor de barriga depois do almoço": oferece a Maomao e não oferece o Chat.
5. Salvar com toque duplo; desligar a rede, salvar e religar duas vezes: um registro de cada.
6. Fechar e reabrir: desfazer e refazer pelos recentes.
7. Editar a tarefa na Kaguya e desfazer no painel: pede revisão.

## Entrega 2: barra, Apps e rascunhos

1. Passar por todos os agentes, Mai e Yato inclusive: barra igual, sem botão "+" e todas as seções alcançáveis.
2. Nota → Nami → Kurisu pela barra: mesma nota, mesmo trecho.
3. Escrever uma tarefa, encerrar o app, reabrir: rascunho oferecido.
4. Voltar do Android com teclado aberto no painel: teclado, painel, tela.
5. Aviso, atalho do ícone e widget já instalados abrem o mesmo destino.
6. Sair da conta: nenhum rascunho, recente ou fixado restante.

## Entrega 3: Hoje

1. Dia com 20 tarefas: três prioridades. Dia vazio: convite leve, sem cobrança.
2. Começar por 15 minutos, dividir, trocar e adiar, cada um com Desfazer.
3. Avançar um episódio em Continuar e desfazer.
4. Derrubar uma fonte: só o bloco dela falha.

## Entrega 4: busca e fixados

1. "Japão" dentro da Nami: viagem, nota e livro separados por agente.
2. "despesa": registrar despesa aparece entre os resultados.
3. Texto que só existe no diário: nenhum resultado.
4. Fixar uma lista, remover, desfazer. Apagar o item original e tocar no fixado.

## Conferência de cada entrega

```bash
./scripts/makima-check affected
```

```bash
cd webapp/frontend && npm run audit:design
```

Mais `impeccable detect --json` nos arquivos alterados e prints de antes e depois em 390 e 1440 px, nos dois temas.
