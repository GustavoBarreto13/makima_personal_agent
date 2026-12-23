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

## Acervo real e IA real

Conferido em 2026-12-23. Sem push. O acervo foi usado só como **cópia** em pasta privada, com banco e repositório descartáveis em
`127.0.0.1`, tudo apagado no fim; o original não foi tocado. Aqui só há contagens.

### A) Cópia do acervo (2.295 arquivos `.md`)

| Prova | Resultado |
|---|---|
| Importar pelo espelho | 2.294 notas, nenhuma recusada. A que falta é o `*.excalidraw.md`, fora do espelho de propósito. |
| Árvore | 2.294 notas, IDs únicos e iguais aos do banco, caminhos iguais aos do disco |
| Ler pela API (nota, conexões, menções, vínculo, versões) | 11.470 leituras sem erro; texto igual em todas; o ciclo seguinte não enviou nada |
| Abrir na tela | As 2.294 notas abertas no navegador, com a internet bloqueada: nenhuma gravação. Uma derrubava a tela; corrigido abaixo |
| Ler as propriedades | Nenhuma exceção: 2.162 editáveis, 65 sem cabeçalho, 67 com YAML inválido |
| Editar e desfazer no editor | Cerca de 71 mil edições (valor, lista, adicionar, renomear, remover, mover); todas voltam byte a byte **depois da correção abaixo** |
| Editar e desfazer pela API | 2.227 notas, uma edição em cada: todas voltam byte a byte |
| Desenho `compressed-json` (só há 1) | Mesma cena depois de recompactar; pelo espelho, ida e volta byte a byte |

- **Erro grave encontrado e corrigido:** uma nota com `[[]]` (link ainda vazio) derrubava a tela inteira do Caderno ao abrir. O mesmo valia para
  `[[Nota|]]` e `[](endereço)`. Agora o link vazio aparece como texto, e `[[Nota|]]` mostra o nome da nota. Testes com texto fictício em
  `livePreview.test.ts`.
- **Erro encontrado e corrigido:** em nota sem cabeçalho recém-aberta, a primeira propriedade criada não entrava no histórico, e o Ctrl+Z
  não a desfazia (o botão Desfazer funcionava). Eram 65 notas do acervo nessa situação. Teste com nota fictícia em `frontmatterEditor.test.ts`.
- **YAML inválido (67 notas):** 62 têm `:` solto no valor, que o PyYAML também recusa; 5 têm chave repetida. A tela pede para revisar na
  fonte e não altera nada.
- **Quebras de linha do Windows (55 notas):** ler não muda o arquivo. Nesta prova, editar e sincronizar uma delas trocava a quebra do
  arquivo inteiro; corrigido depois ([Quebras de linha do Windows](#quebras-de-linha-do-windows)).
- **Desenho:** ao salvar, os elementos já apagados saem do arquivo (10 dos 11 deste desenho) e, sem textos, a seção `Text Elements` ganha duas linhas vazias.
  Só abrir não grava.
- **Anexos não testados aqui:** o único arquivo de `anexos/` foi recusado, como esperado, porque este teste não tinha armazenamento.

### B) IA real (Gemini), só com as notas fictícias

Uma chamada de cada, numa API de teste separada, com a chave só na memória do processo:

| Ação | Tempo | Resultado |
|---|---|---|
| Resumir | 7,5 s | Fiel à nota |
| Sugerir links | 6,2 s | 1 nota existente, com motivo |
| Sugerir tags | 3,0 s | 3 tags |
| Extrair tarefas | 4,7 s | 3 tarefas, sem prazo inventado |
| Flashcards | 5,9 s | 3 cartões |
| Consulta | 4,8 s | Resposta certa, citando a nota certa |

Propor não gravou nada. Aceitar o resumo escreveu no fim da nota, e o Desfazer devolveu o texto byte a byte. Reiniciada sem a chave, a API
responde que a IA está indisponível. A API de teste da porta 8097 nunca recebeu a chave.

**Limites:** uma amostra por ação mostra que funciona, não mede qualidade. O serviço de embeddings não estava no ar: a consulta usou só a
busca por texto. Só o resumo foi aceito e desfeito com resposta real.

## Quebras de linha do Windows

Conferido em 2026-12-23, com notas fictícias (YML-04).

**Frontend: corrigido.** O editor já guardava o CRLF; o que falhava estava em volta dele. Os testes repetem cada gesto em LF e em CRLF e
exigem o mesmo texto, só com a outra quebra, e o Desfazer byte a byte (`lineEnding.test.ts`).

| Onde | O que acontecia |
|---|---|
| Link em várias linhas, modelo com CRLF | Erro do editor quando o trecho ia até o fim da nota, ou seleção no lugar errado. O modelo com CRLF falhava também em nota LF |
| "Desfazer" do código colado | Não fazia nada em nota CRLF |
| Primeiro desenho numa nota CRLF | A nota ficava com as duas quebras misturadas |
| Editor de código ampliado | Código com CR contava como editado só de abrir |
| Nota com as duas quebras | Digitar no fim de uma linha deixava um CR no meio dela; salvar um código ou cartão trocava a quebra das linhas não editadas |

Hash, conflito e fila offline já usavam o texto exato; ganharam teste com CRLF. Em nota mista, uma linha nova pode sair em LF; as outras
não mudam.

**Espelho: corrigido (backend).** A nota continua em LF no banco, sem migração. Ao enviar, o texto recebe as quebras e o BOM do arquivo que já
está no repositório, e só as linhas editadas mudam. Vale também para as notas já importadas. O motor é `line_endings.py`.

Conferido em 2026-12-23 com repositório Git descartável e vault fictício, medindo o `git diff` (`test_kurisu_git_crlf_db.py`):

| Situação | Resultado |
|---|---|
| Abrir e sincronizar sem editar | Nenhum commit |
| Editar, criar ou apagar uma linha (CRLF, com BOM ou com as duas quebras) | Só essa linha no diff; desfazer devolve o arquivo byte a byte |
| Só a quebra mudou, no Caderno ou no vault | Não conta como mudança: nem commit, nem versão nova da nota |
| Mover ou renomear | Os mesmos bytes no lugar novo, sem reenviar o conteúdo |
| Mudança nos dois lados | Junta sem conflito falso; no conflito de verdade, o diff do arquivo mostra só o trecho disputado |
| Seção reescrita no servidor (`sections.py`) | Só a seção muda; em nota CRLF as quebras não se misturam mais |

- **Erro antigo encontrado e corrigido:** se a nota era movida no Caderno e o arquivo mudava no vault até ficar com o mesmo texto (por exemplo, só a
  quebra), o arquivo sumia do repositório e, no ciclo seguinte, a nota ia para a lixeira.
- **Custo:** cada nota editada pede uma leitura a mais ao GitHub. São até 500 por ciclo; o que passar disso sobe nos ciclos seguintes. Só mover não gasta leitura.

**Limites que ficam**

- Arquivo que já tinha virado LF no repositório antes da correção continua em LF.
- A cópia de conflito é um arquivo novo e sai em LF.
- A **Prévia** só compara o texto guardado: uma nota em que só a quebra mudou aparece como alterada até o ciclo seguinte.
- O GitHub de verdade não foi usado.

## Caminhos do espelho: nenhum arquivo se perde

Conferido em 2026-12-23, a partir da revisão do commit `4790de06`. Repositório em memória ou Git descartável, vault fictício.

| Situação | O que acontecia | Agora |
|---|---|---|
| Nota movida e editada, adiada pelo limite de 500, com outra nota criada no caminho antigo | O arquivo era coberto (erro novo, do `4790de06`) | A mudança de lugar vai na hora; só o texto espera o próximo ciclo |
| Nota movida para um nome que tem arquivo novo no vault | O arquivo era coberto e a nota importada ia para a lixeira (erro antigo) | Ficam os dois: o do vault vira `Nome (2)`, também no repositório |
| Arquivos que só diferem em maiúsculas | Um deles era importado de novo a cada ciclo | Um deles vira `nome (2)`, uma vez só |
| Nota na lixeira que ainda "possuía" o caminho | Podia apagar o arquivo de outra nota com o mesmo texto | Deixa de ser dona do caminho quando o arquivo some |
| Envio que entrou, mas a resposta não chegou | Duas notas podiam trocar de texto | O envio é anotado no banco antes de entrar; se o ciclo cair, o próximo confere no repositório se ele entrou e termina de gravar |
| Nota restaurada da lixeira logo depois de um envio interrompido, com outra nota já no caminho dela | Recebia o texto da outra; o dela ficava só no histórico (erro antigo, achado na revisão do `d02f24b5`) | Fica com o próprio texto e sobe como `Nome (2)`. Vale também se a outra foi editada ou era nova |
| Arquivo que não é UTF-8 | Podia derrubar o ciclo inteiro | Fica de fora, com aviso, e nunca é coberto |
| Nota movida para uma pasta somente leitura | Subia para lá | Não sobe |

**Regra nova:** cada arquivo tem uma nota só. Se um envio fosse cobrir um arquivo cujo conteúdo não está guardado numa nota, ele espera.

**Como foi testado:** 23 casos escritos à mão e sequências sorteadas de criar, editar, mover, apagar e restaurar dos dois lados, com limites
pequenos, envio recusado e resposta perdida (`test_kurisu_git_paths_db.py`). Cada trecho leva um código único, que precisa continuar existindo.
No fim, o Caderno e o vault precisam ter os mesmos arquivos. Um dos sorteios
confere nota a nota: nenhuma perde o próprio começo nem recebe o texto de outra. Foram 511 sequências na versão final, sem falha. A suíte
repete 48, sempre com a semente 5328, que achou o erro da nota restaurada.

**Limites que ficam**

- Arquivo movido **e** editado no vault entre dois ciclos aparece como nota nova; a antiga vai para a lixeira. O texto não se perde, mas o histórico não acompanha.
- Se o mesmo arquivo é movido no vault e a nota é editada ou movida no Caderno, ficam as duas versões.
