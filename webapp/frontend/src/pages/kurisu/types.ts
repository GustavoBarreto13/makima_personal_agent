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

export interface TreeNode { name: string; path: string; count: number; children: TreeNode[] }

export interface Tree {
  folders: TreeNode[]
  tags: TreeNode[]
  counts: { all: number; untagged: number; trash: number }
}

export interface HomePayload {
  recent: NoteSummary[]
  pinned: NoteSummary[]
  counts: { notes: number; trash: number }
}

export interface SearchHit { note: NoteSummary; snippet: string }
export interface QuickHit { id: string; title: string; path: string }

export interface VersionRow { id: string; source: string; created_at: string; words: number; title: string }
export interface VersionFull { id: string; source: string; created_at: string; body_md: string }

/** Resposta de salvar o texto: gravou, ou a nota mudou em outro lugar e o texto foi para uma cópia. */
export type SaveResult =
  | { status: 'ok'; note: Note }
  | { status: 'conflict'; copy: NoteSummary; note: Note; message?: string }

export type NoteFilter =
  | { kind: 'all' }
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
  running: boolean; pending: number
  synced_at: string | null; last_error: string | null; last_error_at: string | null
  stats: { imported?: number; updated?: number; pushed?: number; deleted_remote?: number; deleted_local?: number; moved?: number
    conflicts?: string[]; attachments_pushed?: number; attachments_pulled?: number; skipped?: string[]; idle?: boolean }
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
