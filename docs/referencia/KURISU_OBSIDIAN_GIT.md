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
| `NOTES_GIT_BRANCH` | opcional — padrão `main` |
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
| Os dois mudaram o **mesmo trecho** | a versão do repositório vira a cópia `Nota (conflito AAAA-MM-DD HHmm)` e a da nota segue para o repositório — nada se perde; a tela mostra o aviso |
| Nota nova no Caderno / arquivo novo no repositório | o outro lado recebe (pasta e nome iguais) |
| Nota na lixeira | o arquivo é apagado do repositório (o histórico do Git guarda) |
| Arquivo apagado no repositório | a nota vai para a lixeira **se não foi editada desde o último sync**; se foi, o arquivo é recriado |
| Renomear/mover | vale nos dois lados (no repositório, reconhecido pelo conteúdo idêntico) |
| Nota excluída de vez (lixeira → excluir) logo após ser espelhada | pode ser reimportada do repositório; apague o arquivo também |

- Só `.md` e as imagens/PDFs de `anexos/` entram. Anexos até 5 MB vão para o repositório; os maiores ficam só no GCS.
  Uma imagem colada no Obsidian em `anexos/` vira anexo do Caderno.
- Quebras de linha do Windows (`\r\n`) são normalizadas para `\n` ao importar.
- Notas de itens dos agentes (`Livros/…`, `Filmes/…`) são espelhadas como as demais; editar o texto no Obsidian atualiza também
  o campo do agente, como no Caderno (regras da fatia 3).

## Erros e alertas

- A tela mostra o estado (**Sincronizado há X min**), o último erro e os conflitos. Falha do ciclo agendado gera alerta no
  Telegram (limitado a um a cada 30 minutos). Nada é perdido quando falha: o próximo ciclo tenta de novo.
- *"O GitHub recusou o token"*: expirou ou perdeu a permissão *Contents: Read and write*; gere outro e atualize `NOTES_GIT_TOKEN`.
- *"O repositório mudou durante a sincronização"*: alguém deu `push` no meio do ciclo; o próximo ciclo resolve sozinho.
- *"O repositório é grande demais"*: a lista de arquivos do GitHub veio cortada (mais de ~100 mil arquivos); use `NOTES_GIT_ROOT`.
- **Desligar:** *Sincronização… → Desligar* para tudo (nada é apagado de nenhum lado).

## Onde está no código

`agents/kurisu/notes/git_sync.py` (cliente da API Git Data do GitHub e o ciclo) · `agents/kurisu/notes/merge3.py` (merge em
3 vias por linha, motor puro) · job `notes_git_sync` em `scheduler/registry.py` · rotas `GET /api/kurisu/sync`,
`POST /api/kurisu/sync/connect`, `POST /api/kurisu/sync/run` · tabela `kurisu_git_state` e colunas `git_*` em `kurisu_notes`
(`docs/referencia/POSTGRES.md`).
