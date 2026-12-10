// Tipos do Caderno da Kurisu — espelham as respostas de /api/kurisu (webapp/backend/routers/kurisu.py).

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

export interface OutlineEntry { level: 1 | 2 | 3; text: string; from: number }

export interface NotePerson { id: string; name: string }
export interface NoteRef { agent: string; entity_type: string; entity_id: string; label: string }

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

export interface TrashedNote extends NoteSummary { deleted_at: string }

// ── IA da Kurisu (fatia 6) ──
export interface AskSource { n: number; note_id: string; title: string; path: string }
export interface AskResult { status: 'ok'; found: boolean; answer: string; sources: AskSource[] }
export type AiAction = 'summary' | 'links' | 'tags' | 'tasks'
interface ProposalBase { status: 'ok'; note_id: string; base_hash: string; empty: boolean }
export type AiProposal =
  | (ProposalBase & { action: 'summary'; summary: string })
  | (ProposalBase & { action: 'links'; links: Array<{ note_id: string; title: string; path: string; reason: string }> })
  | (ProposalBase & { action: 'tags'; tags: string[] })
  | (ProposalBase & { action: 'tasks'; tasks: Array<{ title: string; due: string | null }> })
export type AiAcceptResult =
  | { status: 'ok'; note: Note }
  | { status: 'ok'; created: string[]; failed: string[] }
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

export interface Tree {
  folders: TreeNode[]
  tags: TreeNode[]
  counts: { all: number; root: number; untagged: number; trash: number }
}

export interface HomePayload {
  recent: NoteSummary[]
  pinned: NoteSummary[]
  counts: { notes: number; trash: number }
}

/** Grafo de notas (`GET /graph`): nós com o número de ligações e arestas únicas. */
export interface GraphPayload {
  status: 'ok'
  scope: 'global' | 'local'
  nodes: { id: string; title: string; folder: string; degree: number; center: boolean }[]
  edges: { source: string; target: string }[]
  /** O recorte passou do limite de nós: só os mais ligados vieram. */
  truncated: boolean
}

export interface SearchHit { note: NoteSummary; snippet: string }
export interface QuickHit { id: string; title: string; path: string }

export interface VersionRow { id: string; source: string; created_at: string; words: number; title: string }
export interface VersionFull { id: string; source: string; created_at: string; body_md: string }

/** Resposta de salvar o texto: gravou, ou a nota mudou em outro lugar e o texto foi para uma cópia. */
export type SaveResult =
  | { status: 'ok'; note: Note; /** Palavras escritas hoje, já contando esta gravação (só gravações da pessoa). */ today_words?: number }
  | { status: 'conflict'; copy: NoteSummary; note: Note; message?: string }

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

export interface BacklinkGroup {
  note: NoteBrief
  links: Array<{ kind: 'wikilink' | 'embed'; heading: string | null; context: string }>
}

export interface UnlinkedMention { start: number; end: number; text: string; context: string }
export interface UnlinkedGroup { note: NoteBrief & { content_hash: string }; mentions: UnlinkedMention[] }

/** Sugestão do `[[`: `insert` é o que vai entre os colchetes (o caminho completo quando o nome é repetido). */
export interface NoteSuggestion extends NoteBrief { name: string; insert: string; ambiguous: boolean }

export interface TemplateItem extends NoteBrief { name: string; preview: string }

export interface RenameResult { rewritten_links: number; rewritten_notes: number }
export interface SyncNameResult extends RenameResult { renamed: boolean; note: Note }

export interface PersonSuggestion { id: string; name: string; relationship: string | null; avatar_url: string | null; alias: string | null }
export interface RefProvider { key: string; aliases: string[]; label: string; hint: string }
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
export interface PendingItem { note_id: string | null; path: string; title: string; state: SyncState; reason?: string | null }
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
export interface SyncConnectResult { enabled: boolean; message: string; remote_notes?: number; local_notes?: number }

export interface ItemText { status: 'ok'; note_id: string | null; text: string; hash: string }

export type ItemSection = 'resenha' | 'sessao' | 'anotacoes'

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
