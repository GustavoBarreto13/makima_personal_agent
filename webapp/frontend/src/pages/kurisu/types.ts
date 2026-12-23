// Tipos do Caderno da Kurisu — espelham as respostas de /api/kurisu (webapp/backend/routers/kurisu.py).

// Resumo de uma nota para listagens, busca e árvore.
export interface NoteSummary {
  id: string
  path: string
  /** Pasta onde a nota mora (`Faculdade/Cálculo`); `''` = raiz. */
  folder: string
  title: string
  preview: string
  tags: string[]
  pinned: boolean
  words: number
  created_at: string | null
  updated_at: string
  /** Marca do espelho Git: `pending` = ainda não foi para o repositório (só vale com a sincronização ligada); `null` = fora do escopo. */
  sync?: 'synced' | 'pending' | null
}

// Entrada do sumário (headings H1-H3) com posição no texto.
export interface OutlineEntry { level: 1 | 2 | 3; text: string; from: number }

// Pessoa da Komi citada na nota.
export interface NotePerson { id: string; name: string }
// Referência a entidade de outro agente citada na nota.
export interface NoteRef { agent: string; entity_type: string; entity_id: string; label: string }

// Nota completa com corpo markdown, hash de controle e metadados.
export interface Note extends NoteSummary {
  body_md: string
  /** SHA-256 do texto: é o `base_hash` da próxima gravação. */
  content_hash: string
  frontmatter: Record<string, unknown>
  outline: OutlineEntry[]
  /** O nome do arquivo acompanha o `# Título` (nota criada pela web). */
  follow_title: boolean
  /** Pessoas (Komi) citadas com `@` e itens de outros agentes citados com `/`, lidos do texto. */
  people: NotePerson[]
  refs: NoteRef[]
}

// Nota na lixeira com data de exclusão.
export interface TrashedNote extends NoteSummary { deleted_at: string }

// ── IA da Kurisu (fatia 6) ──
// Nota citada como fonte em uma resposta da IA.
export interface AskSource { n: number; note_id: string; title: string; path: string }
// Resposta de pergunta feita à IA sobre o caderno.
export interface AskResult { status: 'ok'; found: boolean; answer: string; sources: AskSource[] }
// Ações de IA disponíveis para operar sobre uma nota.
export type AiAction = 'summary' | 'links' | 'tags' | 'tasks'
// Campos comuns a todas as propostas geradas pela IA.
interface ProposalBase { status: 'ok'; note_id: string; base_hash: string; empty: boolean }
// Proposta estruturada retornada pela IA conforme a ação solicitada.
export type AiProposal =
  | (ProposalBase & { action: 'summary'; summary: string })
  | (ProposalBase & { action: 'links'; links: Array<{ note_id: string; title: string; path: string; reason: string }> })
  | (ProposalBase & { action: 'tags'; tags: string[] })
  | (ProposalBase & { action: 'tasks'; tasks: Array<{ title: string; due: string | null }> })
// Resultado ao aceitar uma proposta da IA (nota atualizada, tarefas criadas ou conflito).
export type AiAcceptResult =
  | ({ status: 'ok'; note: Note } & Undoable)
  | ({ status: 'ok'; created: string[]; failed: string[] } & Undoable)
  | { status: 'conflict'; message: string }

/** Espaço Trabalho/Pessoal de uma pasta; a nota herda o da pasta, a raiz é Pessoal. */
export type NoteSpace = 'personal' | 'work'
/** O que a barra do topo escolhe: `all` não filtra. */
export type SpaceChoice = 'all' | NoteSpace

/**
 * `count` = com as subpastas; `direct` (só pastas) = as que estão direto nela, o que a lista mostra ao abrir.
 * `space` (só pastas) = o espaço que o usuário escolheu (`null` = herda); `effective_space` = o que vale, com a herança.
 */
export interface TreeNode {
  name: string; path: string; count: number; direct?: number; children: TreeNode[]
  space?: NoteSpace | null; effective_space?: NoteSpace
}

// Árvore completa de pastas, tags e contadores da barra lateral.
export interface Tree {
  folders: TreeNode[]
  tags: TreeNode[]
  counts: { all: number; root: number; untagged: number; trash: number }
}

/** Toda ação de organização devolve isto. `null` = nada mudou, não há o que desfazer. Ausente = servidor antigo. */
export interface Undoable { undo_id?: number | null }

/** Uma ação que ainda dá para desfazer (`GET /undo`). `redo: true` = a linha REFAZ algo que foi desfeito. */
export interface UndoItem { id: number; kind: string; label: string; redo: boolean; created_at: string }

/** `POST /undo`. No conflito nada mudou: mostre `message` (ela já diz a saída) e mantenha o Desfazer disponível. */
export type UndoResult =
  | {
      status: 'ok'; message: string
      /** O pedido já tinha sido atendido (resposta perdida, clique duplo). */
      duplicate: boolean
      /** Mande de volta para `kurisuApi.undo` para refazer. */
      redo_ids: number[]
      /** Notas tocadas, como estão agora; busque o texto se o `content_hash` for diferente do que está aberto. */
      notes: (Pick<NoteSummary, 'id' | 'path' | 'folder' | 'title' | 'pinned'> & { content_hash: string; trashed: boolean })[]
      /** Notas que voltaram com outro nome porque o lugar foi ocupado. */
      adjusted: { id: string; path: string }[]
      /** Itens que ficaram como estão (excluídos de vez ou mexidos depois); `message` já conta isso. */
      skipped: number
    }
  | { status: 'conflict'; message: string; blocked_by: { id: number; label: string }[] }

/** Um arquivo no explorador: só o que a árvore desenha (sem texto nem prévia). `folder: ''` = raiz. */
export type ExplorerFile = Pick<NoteSummary, 'id' | 'folder' | 'path' | 'title' | 'pinned'> & {
  /** Qual editor abre o arquivo, decidido no servidor pela mesma regra da tela. Falta no servidor antigo. */
  kind?: 'text' | 'code' | 'drawing'
}

/** `GET /tree?include_files=true`. `files` falta quando o servidor ainda é o antigo: aí a tela mantém a navegação
 *  anterior em vez de mostrar um explorador vazio a quem tem notas. */
export type ExplorerTree = Tree & { files?: ExplorerFile[] }

// Payload da tela inicial do Caderno (recentes, fixadas e totais).
export interface HomePayload {
  recent: NoteSummary[]
  pinned: NoteSummary[]
  counts: { notes: number; trash: number }
}

/** Grafo de notas (`GET /graph`): nós com o número de ligações e arestas únicas. */
export type GraphMode = 'all' | 'notes' | 'tags'
export interface GraphPayload {
  status: 'ok'
  scope: 'global' | 'local'
  nodes: import('./lib/graphLayout').GraphNode[]
  edges: import('./lib/graphLayout').GraphEdge[]
  /** O recorte passou do limite de nós: só os mais ligados vieram. */
  truncated: boolean
}

// Resultado de busca textual com trecho destacado.
export interface SearchHit { note: NoteSummary; snippet: string }
// Resultado leve para troca rápida de notas (quick switcher).
export interface QuickHit { id: string; title: string; path: string }

// Metadados de uma versão salva no histórico da nota.
export interface VersionRow { id: string; source: string; created_at: string; words: number; title: string }
// Versão completa do histórico incluindo o texto markdown.
export interface VersionFull { id: string; source: string; created_at: string; body_md: string }

/** Resposta de salvar o texto: gravou, ou a nota mudou em outro lugar e o texto foi para uma cópia. */
export type SaveResult =
  | ({ status: 'ok'; note: Note; /** Palavras escritas hoje, já contando esta gravação (só gravações da pessoa). */ today_words?: number } & Undoable)
  | { status: 'conflict'; copy: NoteSummary; note: Note; message?: string }

// Filtro ativo para listagem de notas na barra lateral.
export type NoteFilter =
  | { kind: 'all' }
  | { kind: 'root' }
  | { kind: 'untagged' }
  | { kind: 'pinned' }
  | { kind: 'folder'; path: string }
  | { kind: 'tag'; path: string }

// ── links, conexões, modelos e nota do dia (fatia 2) ─────────────────────────────────────────────────────────────

/** Nota citada por outra: o que o painel Conexões mostra. */
export interface NoteBrief { id: string; title: string; path: string; folder: string; updated_at: string }

// Grupo de backlinks vindos de uma mesma nota de origem.
export interface BacklinkGroup {
  note: NoteBrief
  links: Array<{ kind: 'wikilink' | 'embed'; heading: string | null; context: string }>
}

// Menção não linkada encontrada no texto de outra nota.
export interface UnlinkedMention { start: number; end: number; text: string; context: string }
// Grupo de menções não linkadas agrupadas por nota de origem.
export interface UnlinkedGroup { note: NoteBrief & { content_hash: string }; mentions: UnlinkedMention[] }

/** Sugestão do `[[`: `insert` é o que vai entre os colchetes (o caminho completo quando o nome é repetido). */
export interface NoteSuggestion extends NoteBrief { name: string; insert: string; ambiguous: boolean }

// Modelo de nota disponível para criação a partir de template.
export interface TemplateItem extends NoteBrief { name: string; preview: string }

// Contagem de links e notas reescritos após renomear ou mover uma nota.
export interface RenameResult { rewritten_links: number; rewritten_notes: number }
// Resultado de sincronizar o nome do arquivo com o título da nota.
export interface SyncNameResult extends RenameResult { renamed: boolean; note: Note }

// Pessoa sugerida no autocompletar `@` (vinda da Komi).
export interface PersonSuggestion { id: string; name: string; relationship: string | null; avatar_url: string | null; alias: string | null }
// Provedor de referências disponível no autocompletar `/`.
export interface RefProvider { key: string; aliases: string[]; label: string; hint: string }
// Item retornado na busca de referências de outros agentes.
export interface RefResult {
  agent: string; entity_type: string; entity_id: string; label: string
  sublabel: string | null; cover_url: string | null; deep_link: string | null; token: string
}

// ── fatia 3: notas ligadas a itens dos agentes ──

/** Texto de uma seção da nota do item e o hash dele (o `base_hash` da próxima escrita). Sem nota ainda: `note_id` nulo e texto vazio. */
/** Anexo guardado (imagem ou PDF): `path` é o que vai no texto, em `![[anexos/foto.png]]`. */
export interface Attachment { id: string; path: string; mime: string; size: number; sha256: string; created_at: string }

/** Estado do espelho Git (GET /sync). */
export interface SyncStatus {
  configured: boolean; missing: string[]; enabled: boolean
  repo: string | null; branch: string | null; root: string | null
  /** Pastas do vault que entram no espelho (vazio = tudo) e as que só descem. */
  include: string[]; readonly: string[]
  running: boolean; pending: number; pending_items: PendingItem[]
  synced_at: string | null; last_error: string | null; last_error_at: string | null
  stats: { imported?: number; updated?: number; pushed?: number; deleted_remote?: number; deleted_local?: number; moved?: number
    conflicts?: string[]; conflict_notes?: { id: string; title: string }[]
    ai_merged?: { id: string; merge_id: number; title: string }[]
    attachments_pushed?: number; attachments_pulled?: number; skipped?: string[]; idle?: boolean }
  history: SyncHistoryEntry[]
  /** Mesclas feitas pela IA (as 15 mais novas cuja nota ainda existe) e se o servidor tem a mescla ligada. */
  merges: SyncMerge[]; ai_merge: boolean
}
/** Uma nota que a IA juntou quando Caderno e Obsidian mudaram o mesmo trecho; `restored` = lado a que o dono voltou. */
export interface SyncMerge { id: number; note_id: string; title: string; path: string; restored: 'ours' | 'theirs' | null; at: string }
/** `new | changed | moved | trashed` sobem; `pull | moved_remote | deleted_remote` descem; `import` é arquivo novo no repositório;
 *  `link` junta nota e arquivo de mesmo nome; `both` mudou nos dois lados; `skipped` não entra. */
export type SyncState = 'new' | 'changed' | 'moved' | 'trashed' | 'pull' | 'moved_remote' | 'deleted_remote' | 'import' | 'link' | 'both' | 'skipped'
// Item pendente de sincronização entre o Caderno e o repositório Git.
export interface PendingItem { note_id: string | null; path: string; title: string; state: SyncState; reason?: string | null }
// Entrada do histórico de execuções de sincronização Git.
export interface SyncHistoryEntry {
  at: string; status: 'ok' | 'error'
  summary?: Record<string, number>; message?: string
}
/** O que um ciclo faria agora (GET /sync/preview) — só leitura. */
export interface SyncPreview {
  enabled: boolean; first_sync: boolean; behind: boolean
  counts: Partial<Record<SyncState, number>>; total: number
  items: PendingItem[]; truncated: boolean
  remote_notes: number; local_notes: number
  attachments: { push: number; pull: number }
}
// Resultado da conexão ou desconexão do espelho Git.
export interface SyncConnectResult { enabled: boolean; message: string; remote_notes?: number; local_notes?: number }

// Texto e hash de uma seção vinculada a item de outro agente.
export interface ItemText { status: 'ok'; note_id: string | null; text: string; hash: string }

// Seções suportadas em notas vinculadas a itens de agentes.
export type ItemSection = 'resenha' | 'sessao' | 'anotacoes'

// Resultado de salvar uma seção vinculada (sucesso ou conflito).
export type SectionResult =
  | { status: 'ok'; note_id: string; text: string; hash: string; warnings: string[] }
  | { status: 'conflict'; note_id: string; text: string; hash: string; copy: NoteSummary; message: string }

/** A que item de agente a nota pertence (faixa do item) e como foi a última sincronização. */
export interface EntityInfo {
  agent: 'frieren' | 'akane' | 'marin' | 'mai' | 'komi'
  type: 'book' | 'movie' | 'anime' | 'series' | 'person'
  id: string
  title: string | null
  /** O item ainda existe no agente? */
  exists: boolean
  last_sync: { direction: 'note_to_agent' | 'agent_to_note'; ok: boolean; message: string; at: string } | null
}

/** Nota do Caderno que cita um item de agente (painel "Citado em" na página do item). */
export interface ItemMention {
  id: string
  path: string
  folder: string
  title: string
  preview: string
  context: string
  updated_at: string
}
