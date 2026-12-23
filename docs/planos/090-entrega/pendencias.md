# Spec 090: fechamento das pendências

## Frontend

Conferido em 2026-12-23. Sem push.

| # | Pendência | Resultado |
|---|---|---|
| 1 | Arquivo do plugin sem `tipo: desenho` | Abre como desenho, pela regra do plugin (`excalidraw-plugin` com valor verdadeiro). Só abrir não grava: texto idêntico antes e depois, no navegador. Lê também o formato antigo (`# Drawing`). |
| 2 | Valor de propriedade recusado e F5 | Volta no campo, com o aviso de que não foi salvo. Vale também para a propriedade nova pela metade. Fica na sessão do navegador, por conta e por nota; sai ao salvar, com Esc ou no logout. |
| 3 | Texto acima dos dados de um desenho | Aparece entre as propriedades e o quadro, só para leitura, com links funcionando. |
| 4 | Arrastar cartão dos agentes | Conferido com o mouse no navegador: troca a ordem, grava o texto inteiro, Esc cancela no meio e Ctrl+Z devolve a nota igual. Não foi preciso mudar código. |
| 5 | Leitor de tela | axe-core em 13 telas × claro e escuro: nenhuma violação no fim. Papéis e nomes conferidos; nenhum controle sem nome. |
| 6 | Testes lentos | Causa tratada (abaixo). |

**O que o axe achou e foi corrigido:** botões de fechar dentro da lista de abas, duas áreas principais na página, título da tela fora
da área principal e nome do botão de busca do Início sem o atalho que ele mostra.

**Testes lentos.** A falha foi reproduzida com o processador dividido (estouro em 5,2 s). A primeira montagem do app em cada arquivo
custa bem mais que as outras e caía no prazo do primeiro teste; dois testes ainda montavam o app mais vezes que o necessário, e cada
espera vencia em 1 s. Agora `KurisuTabs` e `KurisuPanel` aquecem o app fora do prazo e montam menos; as esperas vão até 4 s. "Fechar a
última" passou em 2,9 s com a mesma carga. Os testes que montam o app inteiro também ficaram com prazo de 15 s (era 5 s, ou 20 s em um).

**Verificação final:** `vitest --changed` 1309 testes, `tsc -b`, build, `audit:design`, guardrails e `impeccable detect` sem falhas.

**Limites que ficam**

- Nenhum leitor de tela de verdade (NVDA, TalkBack) foi usado; o axe não substitui essa prova. O miolo do Excalidraw, que é de terceiros, ficou fora do axe.
- O arrastar foi testado com mouse, não com o dedo.
- O texto do desenho não é editável aqui. Um título `#` sozinho não aparece, porque o nome da nota já está no topo.
- YAML quebrado na fonte não entra no rascunho do F5: o navegador pede confirmação antes de sair, como já fazia.
