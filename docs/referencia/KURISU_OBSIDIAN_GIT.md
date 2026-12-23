# Caderno da Kurisu ↔ Obsidian (espelho Git)

As notas do Caderno (`/kurisu`) viram arquivos `.md` num repositório do GitHub, e o que você edita nesses arquivos volta
para o Caderno — nos dois sentidos, a cada 5 minutos ou ao clicar em **Sincronizar agora**. O Postgres continua sendo a
fonte; o repositório é o espelho que o Obsidian abre (spec 080, fatia 5).

## 1. Criar o repositório do vault

1. No GitHub, crie um repositório **privado** (ex.: `meu-vault`) **com um primeiro commit** — marque *Add a README*. A API do
   GitHub não consegue criar o primeiro commit de um repositório vazio, e a conexão avisa disso.
2. Se o vault já existe (uma pasta do Obsidian), faça `git init`, `git add .`, `git commit` e `git push` para esse repositório.
   Pode usar a pasta inteira do vault, ou uma subpasta dele (ver `NOTES_GIT_ROOT` abaixo).

## 2. Criar o token (só para este repositório)

1. GitHub → *Settings* → *Developer settings* → *Personal access tokens* → **Fine-grained tokens** → *Generate new token*.
2. **Repository access:** *Only select repositories* → o repositório do vault.
3. **Permissions → Repository permissions → Contents: Read and write.** Nada mais.
4. Defina a validade (por exemplo 1 ano) e anote a data para renovar. Copie o token (`github_pat_…`): ele só aparece uma vez.

## 3. Configurar o servidor

No Dokploy, no **Environment** (o `makima-web` e o `makima-scheduler` leem o mesmo `.env`), acrescente:

| Variável | Valor |
|---|---|
| `NOTES_GIT_REPO` | `dono/nome` do repositório (ex.: `gustavo/meu-vault`) |
| `NOTES_GIT_TOKEN` | o token do passo 2 |
| `NOTES_GIT_BRANCH` | opcional — padrão `main` (o vault "Knowledge Base" usa `master`) |
| `NOTES_GIT_INCLUDE` | opcional — pastas do vault que entram no espelho, separadas por vírgula; vazio = o vault inteiro. `.` = arquivos soltos na raiz; `anexos` liga imagens/PDFs |
| `NOTES_GIT_READONLY` | opcional — dentro do escopo, pastas que só **descem** (edição feita no Caderno nunca sobe; ex.: `raw`) |
| `NOTES_AI_MERGE` | opcional — `off`/`0`/`false`/`no` desliga a mescla por IA (volta às cópias de conflito); padrão ligado. Precisa de `GEMINI_API_KEY`  no `makima-scheduler`, onde o ciclo agendado roda |
| `NOTES_GIT_ROOT` | opcional — subpasta do vault dentro do repositório (ex.: `Caderno`); vazio = a raiz |
| `NOTES_GIT_ATTACH_MAX_BYTES` | opcional — anexos maiores que isso ficam só no GCS (padrão 5 MB) |

Faça **Redeploy** do `makima-web` e do `makima-scheduler`.

## 4. Conectar

No Caderno: **Preferências → Obsidian (Git) → Sincronização…** (ou `Ctrl+K` → *Sincronizar com o Obsidian…*) → **Conectar**.
O diálogo confere o acesso e diz quantas notas o repositório já tem. **Nada é enviado nem importado antes de conectar.**
Depois, **Sincronizar agora**: a primeira vez junta o vault existente com as notas daqui (importa tudo, sem apagar nada).

## 5. Abrir no Obsidian (computador)

1. Clone o repositório numa pasta: `git clone https://github.com/dono/meu-vault.git` (com a subpasta `NOTES_GIT_ROOT`, abra
   essa subpasta como vault).
2. No Obsidian: *Abrir pasta como cofre* → a pasta clonada (ou a subpasta).
3. Instale o plugin **Obsidian Git** (*Configurações → Plugins da comunidade*) e ajuste:
   - *Vault backup interval* e *Auto pull interval*: **5 minutos**;
   - *Pull on startup*: ligado;
   - *Commit message* à vontade. O espelho nunca usa `force`, então um `push` seu e um ciclo do servidor se alternam sem briga.
4. O plugin cria `.obsidian/` no cofre; o espelho **ignora** `.obsidian/` e qualquer pasta que comece com ponto.

## Como a sincronização decide

Cada ciclo compara, **nota por nota**, três pontos: o texto da nota, o arquivo no repositório e o que os dois tinham no último
sync (o texto-base é buscado no GitHub pelo `git_blob_sha`).

| Situação | O que acontece |
|---|---|
| Só a nota mudou | o arquivo é atualizado no repositório |
| Só o arquivo mudou | a nota é atualizada (origem registrada como `git` nas versões) |
| Os dois mudaram, em trechos diferentes | as edições são **combinadas** por linha, nos dois lados |
| Os dois mudaram o **mesmo trecho** | a **IA junta as duas versões** (ver "Conflitos resolvidos pela IA"); se ela estiver desligada, indisponível ou o resultado não passar nas travas, a versão do repositório vira a cópia `Nota (conflito AAAA-MM-DD HHmm)` e a da nota segue para o repositório — nada se perde; a tela mostra o aviso |
| Nota nova no Caderno / arquivo novo no repositório | o outro lado recebe (pasta e nome iguais) |
| Nota do Caderno e arquivo novo do repositório com o mesmo nome | se a nota **mudou de lugar** para esse nome, ficam os dois: o arquivo vira `Nota (2)` nos dois lados. Se a nota é **nova**, as duas versões são juntadas (ou viram cópia de conflito) |
| Arquivo que não é texto UTF-8 | fica de fora, com aviso, e nunca é coberto |
| Nota na lixeira | o arquivo é apagado do repositório (o histórico do Git guarda) |
| Arquivo apagado no repositório | a nota vai para a lixeira **se não foi editada desde o último sync**; se foi, o arquivo é recriado |
| Renomear/mover | vale nos dois lados (no repositório, reconhecido pelo conteúdo idêntico) |
| Nota excluída de vez (lixeira → excluir) logo após ser espelhada | pode ser reimportada do repositório; apague o arquivo também |

- Só `.md` e as imagens/PDFs de `anexos/` entram. Anexos até 5 MB vão para o repositório; os maiores ficam só no GCS.
  Uma imagem colada no Obsidian em `anexos/` vira anexo do Caderno.
- Quebras de linha do Windows (`\r\n`): a nota importada fica com `\n` no Caderno, mas o arquivo mantém as quebras dele (e o BOM). Ao enviar,
  só as linhas editadas mudam no Git. Diferença só de quebra não conta como mudança para nenhum dos lados.
- Até 500 notas editadas sobem por ciclo; o resto vai nos seguintes. Só mover ou renomear não tem esse limite.
- Notas de itens dos agentes (`Livros/…`, `Filmes/…`) são espelhadas como as demais; editar o texto no Obsidian atualiza também
  o campo do agente, como no Caderno (regras da fatia 3).

## Operar de dentro do Caderno (fatia 5b)

Como no plugin Obsidian Git, o estado fica sempre à vista:

- **Indicador no topo** (`Sincronizado há 3 min`, `2 pendentes`, `Sincronizando…`, `Erro na sincronização`); clique abre o diálogo.
  No celular vira só o ícone. Só aparece se o servidor tem o espelho configurado.
- **Ponto laranja** na lista de notas = nota que ainda não foi para o repositório.
- **Diálogo → Pendentes** (o que está só aqui e vai subir), **Prévia** (consulta o repositório **sem alterar nada** e diz o que o
  próximo ciclo faria nos dois sentidos — aparece sozinha antes de **Conectar**) e **Atividade** (últimos 20 ciclos, com erros).
  Cópias de conflito têm link para a nota.

## Conflitos resolvidos pela IA (fatia 5c)

Quando o Caderno e o Obsidian mudam **as mesmas linhas** de uma nota, o Gemini recebe a versão-base e as duas edições e
devolve o texto com as duas mudanças juntas. O resultado só é aceito se passar em travas determinísticas: não vazio, sem
marcadores de conflito novos, frontmatter preservado, tamanho coerente (nem menos da metade da menor versão, nem mais que a
soma) e **toda linha em que os dois lados concordam continua lá**. Reprovou, ou a IA falhou/está desligada, ou a nota passa
de 60 mil caracteres, ou já houve 8 mesclas no ciclo → cai na cópia `Nota (conflito …)` de sempre.

- As **duas versões originais ficam guardadas** (tabela `kurisu_merges`, 60 dias). No diálogo de sincronização, o bloco
  *"A IA juntou N notas"* lista cada uma, com o link da nota e os botões **Versão do Caderno** / **Versão do Obsidian**:
  voltar grava essa versão na nota e o próximo ciclo a leva para o repositório.
- A nota mesclada também entra no histórico de versões da nota (origem `git`), então dá para voltar por lá também.
- Desligar: `NOTES_AI_MERGE=off`.

## Migrar o vault aos poucos

Os caminhos do repositório **não mudam** (a wiki mantida pelo LLM e o RAG dependem deles): migrar é **alargar o escopo**.
Sugestão, conferindo a **Prévia** a cada etapa antes de salvar a lista nova e fazer **Redeploy**:

1. `NOTES_GIT_INCLUDE=.,dev` (raiz + `dev`) →
2. `…,wiki_work` →
3. `…,wiki` (o workflow de RAG continua a funcionar: os arquivos seguem nos mesmos caminhos) →
4. `…,raw` com `NOTES_GIT_READONLY=raw` (fontes imutáveis só descem).

Notas já espelhadas cuja pasta saiu da lista ficam **quietas** (nunca vão para a lixeira nem apagam o arquivo). Arquivos
`*.excalidraw.md` (desenhos criados no plugin Excalidraw, em geral comprimidos) são **ignorados**: editar o JSON comprimido como texto corromperia o desenho.

**Notas de desenho do Caderno** (`tipo: desenho`, criadas por "Novo desenho") são notas `.md` comuns e **sincronizam**. O formato é o do plugin, sem compressão, com o JSON em **uma linha só**, para o merge de 3 vias por linha tratar o desenho como bloco. Se o mesmo desenho mudar nos dois lados, a linha do JSON entra em conflito (vira nota `(conflito …)`): não tente mesclar à mão, escolha uma das versões. Imagens coladas no desenho não são guardadas. Não foi testado se o plugin do Obsidian abre essas notas (o arquivo se chama `Nome.md`, não `Nome.excalidraw.md`).
Antes de ligar: dê commit/push no que estiver pendente no vault; clone fora do Google Drive se puder.

## Erros e alertas

- A tela mostra o estado (**Sincronizado há X min**), o último erro e os conflitos. Falha do ciclo agendado gera alerta no
  Telegram (limitado a um a cada 30 minutos). Nada é perdido quando falha: o próximo ciclo tenta de novo.
- *"O GitHub recusou o token"*: expirou ou perdeu a permissão *Contents: Read and write*; gere outro e atualize `NOTES_GIT_TOKEN`.
- *"O repositório mudou durante a sincronização"*: alguém deu `push` no meio do ciclo; o próximo ciclo resolve sozinho.
- *"O repositório é grande demais"*: a lista de arquivos do GitHub veio cortada (mais de ~100 mil arquivos); use `NOTES_GIT_ROOT`.
- **Desligar:** *Sincronização… → Desligar* para tudo (nada é apagado de nenhum lado).

## Onde está no código

`agents/kurisu/notes/git_sync.py` (cliente da API Git Data do GitHub e o ciclo) · `agents/kurisu/notes/merge3.py` (merge em
3 vias por linha, motor puro) · `agents/kurisu/notes/ai_merge.py` (mescla por IA + travas) · job `notes_git_sync` em `scheduler/registry.py` · rotas `GET /api/kurisu/sync`,
`POST /api/kurisu/sync/connect`, `POST /api/kurisu/sync/run` · tabela `kurisu_git_state` e colunas `git_*` em `kurisu_notes`
(`docs/referencia/POSTGRES.md`).
