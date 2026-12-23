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

## Backend

Conferido em 2026-12-23. Sem push. Tudo em banco, repositório e armazenamento descartáveis, só em `127.0.0.1`; o vault é fictício.

| # | Pendência | Resultado |
|---|---|---|
| 1 | Espelho Obsidian de ponta a ponta | Funciona, sem mudar código. Rotas do webapp → cliente HTTP real → repositório Git *bare*, com um clone no papel do Obsidian. |
| 2 | Anexos | Funcionam, sem mudar código. Testados com um emulador de GCS, não com MinIO (motivo abaixo). |
| 3 | `/agente item` | Busca, menção, "Citado em", ligação e Desfazer conferidos nas tabelas reais de Akane, Frieren, Marin e Mai; a busca, também em Kaguya e Yato. |
| 4 | Grafo por tag pai | Corrigido: `#curso` junta `#curso/calculo`, com as mesmas notas da lista (e sem `#cursorio`). |
| 5 | Desfazer pasta com milhares de notas | De ~10 s para ~1 s em 2.500 notas. Apareceu e foi corrigido um erro nos links (abaixo). |
| extra | Desenho do plugin no explorador | `kind: "drawing"` também com `excalidraw-plugin` no frontmatter (exceto vazio, `false` e `0`); desenho vence código. |

**1. Espelho.** Coberto: prévia que não grava nada, primeiro ciclo, mudança dos dois lados na mesma nota, conflito (ficam as duas
versões), vault que muda no meio do ciclo, desligar e religar, token recusado sem vazar. Abrir todas as notas não gera commit, mesmo com
arquivos em CRLF, com BOM e sem quebra no fim. O desenho `compressed-json` volta idêntico byte a byte, inclusive depois de mudar de pasta.

**2. Por que não MinIO.** O código usa o SDK do Google Cloud Storage, que fala a API JSON do GCS; o MinIO só fala S3. O SDK aceita
`STORAGE_EMULATOR_HOST`, então o teste usa o `fake-gcs-server`. Coberto: envio e leitura dos mesmos bytes, 401 sem sessão, mesmo conteúdo
reaproveitado, arquivo recusado sem rastro, falha do armazenamento sem linha órfã e nova tentativa.

**5. Pasta grande.** Mesmo banco e máquina, 2.500 notas em que cada uma cita outra:

| Links escritos | Ação | Antes | Depois |
|---|---|---|---|
| Só o nome | mover | 8,9 s · 17.516 consultas | 1,0 s · 25 |
| Só o nome | desfazer | 10,0 s · 20.016 | 0,9 s · 26 |
| Só o nome | refazer | 10,4 s · 20.016 | 1,1 s · 26 |
| Pelo caminho | mover | 29,9 s · 40.016 | 2,6 s · 142 |
| Pelo caminho | desfazer | 29,1 s · 45.016 (medido em outra rodada, com o banco gravando em disco) | 2,7 s · 145 |

Continua uma transação só: ou volta tudo, ou nada. Um teste trava o número de consultas (igual com 5 e com 40 notas).

- **Erro encontrado e corrigido:** ao mover uma pasta, a nota que citava **várias** notas dela pelo caminho (`[[Pasta/A]]`, `[[Pasta/B]]`)
  só tinha o primeiro link atualizado; os outros ficavam apontando para o lugar antigo. Links que já quebraram assim em produção não se
  consertam sozinhos: aparecem como links sem nota.
- **Comparação antigo × novo:** 165 passos aleatórios de mover, excluir e desfazer deram o mesmo resultado em 159. Dos 6 diferentes, 4
  foram abertos, e em todos o código antigo deixava o link quebrado ou apontando para outra nota.
- `rewritten_notes` agora conta cada nota uma vez; antes, contava de novo a cada nota citada que se movia.

**Limites que ficam**

- O GitHub e o Google de verdade não foram usados: limite de pedidos, permissões do token e rede real ficam para o teste em homologação.
- `*.excalidraw.md`, o nome padrão do plugin, continua fora do espelho de propósito: o arquivo nunca é tocado, mas também não aparece aqui.
- Nota que cita pessoas da Komi ainda custa algumas consultas por nota ao mover a pasta.
- O teste dos anexos só roda com `KURISU_TEST_GCS` definida (o comando está no topo do arquivo); no CI ele é pulado.
