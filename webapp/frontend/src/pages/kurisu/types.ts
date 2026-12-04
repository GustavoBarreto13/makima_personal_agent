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

export interface Note extends NoteSummary {
  body_md: string
  /** SHA-256 do texto: é o `base_hash` da próxima gravação. */
  content_hash: string
  frontmatter: Record<string, unknown>
  outline: OutlineEntry[]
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
