# Desfazer do Caderno — contrato para o frontend (spec 090, §3.5)

O servidor guarda cada ação de organização com a volta dela, por 30 dias. A tela só precisa do `undo_id`: o Desfazer
funciona depois de erro, conflito ou recarga, e uma ação nova nunca apaga a anterior.

## Como usar

```ts
const r = await kurisuApi.move(id, { folder: 'Livros' })
if (r.undo_id) toast('Nota movida', { undo: () => desfazer([r.undo_id]) })

async function desfazer(ids: number[]) {
  const u = await kurisuApi.undo(ids)
  if (u.status === 'conflict') return toast(u.message)      // nada mudou; o Desfazer continua disponível
  toast(u.message, { action: refazer(u.redo_ids) })          // refazer = kurisuApi.undo(u.redo_ids)
  recarregarArvore(); atualizarAbas(u.notes)
}
```

1. **Toda ação da tabela devolve `undo_id`.** `null` = nada mudou (fixar o que já estava fixo): não ofereça Desfazer.
2. **Gesto com mais de uma chamada** (criar pasta + espaço, "Linkar todas" em várias notas, arrastar = mover + ordenar): junte os `undo_id` e
   mande todos num `undo([...])`. É tudo ou nada, e a ordem não importa. Até 50 por pedido.
3. **Depois de recarregar:** `kurisuApi.undoList()` traz as ações abertas, da mais nova para a mais antiga, com a frase pronta em `label`.
   `redo: true` = a linha refaz algo desfeito. É a fonte do "acesso posterior" (menu do Caderno ou paleta). Não guarde isso em `localStorage`.
4. **Antes de desfazer ação que escreve texto** (IA, linkar, versão, ligar a item), grave o rascunho pendente da nota. Depois, para cada item de
   `notes` aberto em aba, busque a nota de novo se o `content_hash` mudou e troque o `base_hash`: sem isso a próxima gravação vira cópia de conflito.
5. **`trashed: true`** em `notes`: a nota foi para a lixeira (desfez uma criação ou refez uma exclusão); feche a aba.
6. **`adjusted`:** o lugar de antes foi ocupado e a nota voltou como `Nome (2)`. Diga isso no toast.

## Rotas

| Rota | Entrada | Saída |
|---|---|---|
| `GET /api/kurisu/undo?limit=20` | `limit` 1–100 | `{status, items: [{id, kind, label, redo, created_at}]}` |
| `POST /api/kurisu/undo` | `{ids: number[]}` (1–50) | **200** `{status: "ok", message, duplicate, redo_ids, notes: [{id, path, folder, title, pinned, content_hash, trashed}], adjusted: [{id, path}], skipped}` |
| | | **200** `{status: "conflict", message, blocked_by: [{id, label}]}`: nada mudou |
| | | **400** ação vencida ou inexistente · **422** corpo inválido · **401** sem login |

- `conflict` vem com 200, como no resto do Caderno.
- **Todo conflito tem saída.** Com `blocked_by` preenchido, uma ação mais nova está no caminho: ofereça desfazer aquela primeiro
  (`undo(blocked_by.map(b => b.id))`), ou as duas juntas (`undo([id, ...blocked_by.map(b => b.id)])`). Vazio: a própria `message` diz onde resolver (versões, menu da nota ou da pasta, Kaguya).
- **Ordem livre:** ações em campos diferentes (mover e renomear a mesma nota) se desfazem em qualquer ordem. No mesmo campo, a mais nova volta primeiro.
- **Demora:** é imediato no dia a dia. Numa pasta com milhares de notas leva alguns segundos (2.500 notas: medido entre 9 e 12 s, com a máquina ocupada): mostre
  "Desfazendo…" e trave o botão.
- **Repetir é seguro:** resposta perdida ou clique duplo devolve `duplicate: true` com os mesmos `redo_ids`.

## Auditoria: cada operação e a volta dela

| Operação | Chamada | `kind` | Antes desta entrega | O que o Desfazer faz |
|---|---|---|---|---|
| Criar nota, código, desenho, modelo, nota do dia | `create`, `saveTemplate`, `daily` | `note_create` | sem volta | Vai para a lixeira. Se já recebeu texto: conflito, a nota fica |
| Renomear nota | `rename`, `move({title})` | `note_rename` | sem volta | Nome, links das outras notas e `follow_title` voltam |
| Renome automático pelo título | `syncName` | `note_autoname` | sem volta | Volta o nome e desliga o "seguir o título" (senão renomearia de novo) |
| Mover nota | `move({folder})` | `note_move` | sem volta | Volta a pasta; um nome trocado depois é mantido |
| Fixar / soltar | `pin` | `note_pin` | chamada inversa na mão | Volta o estado anterior |
| Excluir nota | `remove` | `note_trash` | `restore` | Sai da lixeira, com links religados |
| Restaurar da lixeira | `restore` | `note_restore` | sem volta | Volta para a lixeira |
| Criar pasta | `createFolder` | `folder_create` | sem volta | Some se estiver vazia; com algo dentro: conflito, fica |
| Renomear, mover ou juntar pasta | `renameFolder` | `folder_rename` | **perdia ordem; ao juntar, misturava as notas** | Voltam só as notas que se moveram, mais ordem, espaço e pastas vazias. Nota criada depois no destino fica |
| Excluir pasta | `deleteFolder` | `folder_trash` | **não dizia quais notas; perdia ordem, espaço e vazias** | Voltam só as notas que essa ação mandou à lixeira, mais a hierarquia |
| Ordenar pastas ou tags | `setTreeOrder` | `tree_order` | **não havia como voltar à ordem alfabética** | Posições anteriores, inclusive "sem posição" |
| Espaço da pasta | `setFolderSpace` | `folder_space` | chamada inversa na mão | Volta o espaço explícito ou o herdado |
| Linkar / Linkar todas | `linkMention` | `mention_link` | sem volta | O texto volta; o que foi escrito depois fica |
| Aceitar resumo, links ou tags | `aiAccept` | `ai_summary`, `ai_links`, `ai_tags` | sem volta | Tira só o que a sugestão pôs |
| Aceitar tarefas | `aiAccept('tasks')` | `ai_tasks` | sem volta | Tarefas vão para a lixeira da Kaguya. A que foi editada, concluída ou ganhou subtarefa fica (`skipped`) |
| Restaurar versão | `restoreVersion` | `version_restore` | outra versão, na mão | Volta o texto de antes |
| Editar, criar ou remover propriedade no painel | `saveText(..., properties: true)` | `note_properties` | só o aviso, até recarregar | O campo volta; o que foi digitado no corpo fica, mesmo se veio na mesma gravação |
| Ligar nota a um item | `linkEntity` | `entity_link` | sem volta | Desliga e volta o texto. **Limite:** o que a nota já tinha levado para o agente continua lá |

**Fora do registro, de propósito**

- **Digitar (inclusive no modo YAML):** histórico do editor + versões. `PATCH` só com texto devolve `undo_id: null`.
- **Excluir de vez (`purge`):** não tem volta. Mantenha a confirmação de hoje; ela também apaga o que o Desfazer guardava da nota.
- **Mescla do espelho Git** ("usar Caderno/Obsidian"): a outra versão continua na mesma tela, escolher de novo é a volta.
- **"Abrir no Caderno" na página de um item** (`openItemNote`): só cria a nota que espelha o texto que o item já tem. Para tirá-la, excluir a nota (com Desfazer).
- **Seções de um item** (`write_section`) **e anexos:** são texto; voltam pelo histórico do editor e pelas versões.
- **Flashcards:** já têm o deles (`/bridges/undo`).
- **Preferências de aparência e painéis:** vivem no navegador; guarde o valor anterior e ofereça Desfazer no toast. A última mudança de aparência também aparece em "Desfazer ações recentes".
- **Git, Hermes e scripts:** não registram, para um ciclo de sincronização não encher a lista do usuário.

## Decisões

- **Registro no servidor, não no navegador:** vale entre aparelhos e a volta é gravada na mesma transação da ação.
- **Sem coluna de conta:** o Caderno tem um dono só (`ALLOWED_EMAIL`), como todas as tabelas `kurisu_*`.
- **Volta fiel:** nota que teve links reescritos e não mudou desde então volta letra por letra; se mudou, só os links são refeitos.
- **Lugar ocupado não trava:** volta com ` (2)`, a mesma regra da lixeira.
- **Nada é destruído pelo Desfazer:** o texto que sai vira versão, e nota só vai para a lixeira.
