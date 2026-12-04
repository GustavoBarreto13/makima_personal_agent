// Autocomplete do Caderno: `[[` notas · `@` pessoas (Komi) · `#` tags · `/` comandos e referências de agentes.
// Filtramos nós mesmos (sem acento, prefixo antes de trecho) e desligamos o filtro do CodeMirror.

import { autocompletion, type Completion, type CompletionContext, type CompletionResult, type CompletionSource } from '@codemirror/autocomplete'
import type { Extension } from '@codemirror/state'
import type { EditorView } from '@codemirror/view'
import { fmtDateLong, todayISO } from '../../core/format'

/** Pessoa sugerida pelo `@` (vem da Komi). */
export interface MentionPerson { id: string; name: string }
/** Item de agente sugerido pelo `/` (`[Rótulo](agente:tipo:id)`). */
export interface MentionRef { agent: string; type: string; id: string; label: string }

/** Dados do autocomplete. Funções, para o estado (de vida longa) sempre ler a lista mais nova. */
export interface CompletionData {
  notes: () => Array<{ id: string; title: string; path: string }>
  tags: () => Array<{ path: string; count: number }>
  people: () => MentionPerson[]
  refs: () => MentionRef[]
}

const norm = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()

/** Prefixo vale mais que trecho; sem acento. Devolve null se não casa. */
function rank(query: string, text: string): number | null {
  const q = norm(query)
  const t = norm(text)
  if (!q) return 0
  if (t.startsWith(q)) return 0
  const i = t.indexOf(q)
  return i < 0 ? null : 1 + i / 100
}

function pick<T>(items: T[], query: string, text: (item: T) => string, limit = 8): T[] {
  return items
    .map((item) => ({ item, r: rank(query, text(item)) }))
    .filter((x): x is { item: T; r: number } => x.r !== null)
    .sort((a, b) => a.r - b.r)
    .slice(0, limit)
    .map((x) => x.item)
}

const replaceWith = (insert: string, cursorBack = 0) => (view: EditorView, _c: Completion, from: number, to: number) => {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length - cursorBack }, userEvent: 'input.complete' })
}

interface Command { key: string; label: string; hint: string; insert: () => string; back?: number }

const TABLE = '| Coluna 1 | Coluna 2 | Coluna 3 |\n|---|---|---|\n|  |  |  |'

const COMMANDS: Command[] = [
  { key: 'titulo1', label: 'Título 1', hint: 'Seção principal', insert: () => '# ' },
  { key: 'titulo2', label: 'Título 2', hint: 'Subseção', insert: () => '## ' },
  { key: 'titulo3', label: 'Título 3', hint: 'Tópico', insert: () => '### ' },
  { key: 'tarefas', label: 'Lista de tarefas', hint: 'Itens com checkbox', insert: () => '- [ ] ' },
  { key: 'lista', label: 'Lista', hint: 'Marcadores', insert: () => '- ' },
  { key: 'numerada', label: 'Lista numerada', hint: '1. 2. 3.', insert: () => '1. ' },
  { key: 'tabela', label: 'Tabela', hint: '3 colunas', insert: () => TABLE },
  { key: 'callout', label: 'Callout', hint: 'Caixa de destaque', insert: () => '> [!NOTE] Título\n> ' },
  { key: 'citacao', label: 'Citação', hint: 'Bloco citado', insert: () => '> ' },
  { key: 'codigo', label: 'Bloco de código', hint: 'Texto em mono', insert: () => '```\n\n```', back: 4 },
  { key: 'separador', label: 'Separador', hint: 'Linha horizontal', insert: () => '---\n' },
  { key: 'destaque', label: 'Marca-texto', hint: '==trecho==', insert: () => '====', back: 2 },
  { key: 'hoje', label: 'Data de hoje', hint: 'Insere a data', insert: () => fmtDateLong(todayISO()) },
]

const AGENT_NAME: Record<string, string> = { kaguya: 'Kaguya', akane: 'Akane', frieren: 'Frieren', marin: 'Marin', mai: 'Mai', yato: 'Yato' }
const agentName = (id: string) => AGENT_NAME[id] ?? id
const TYPE_NAME: Record<string, string> = { task: 'tarefa', movie: 'filme', book: 'livro', anime: 'anime', series: 'série', trip: 'viagem' }

function wikiSource(data: CompletionData): CompletionSource {
  return (ctx: CompletionContext): CompletionResult | null => {
    const m = ctx.matchBefore(/\[\[[^\]\n]*$/)
    if (!m) return null
    const query = m.text.slice(2)
    const options = pick(data.notes(), query, (n) => n.title).map<Completion>((n) => ({
      label: `[[${n.title}`, displayLabel: n.title, detail: n.path.split('/').slice(0, -1).join(' / ') || 'Nota', type: 'note',
      apply: replaceWith(`[[${n.title}]]`),
    }))
    const exact = data.notes().some((n) => norm(n.title) === norm(query))
    if (query.trim() && !exact) {
      options.push({ label: `[[${query}`, displayLabel: `Criar “${query.trim()}”`, detail: 'Nova nota', type: 'keyword', apply: replaceWith(`[[${query.trim()}]]`) })
    }
    return options.length ? { from: m.from, options, filter: false } : null
  }
}

function personSource(data: CompletionData): CompletionSource {
  return (ctx) => {
    const m = ctx.matchBefore(/@[\p{L}\p{N}_-]*$/u)
    if (!m) return null
    const before = m.from > 0 ? ctx.state.sliceDoc(m.from - 1, m.from) : ' '
    if (!/[\s(]/.test(before)) return null
    const options = pick(data.people(), m.text.slice(1), (p) => p.name).map<Completion>((p) => ({
      label: `@${p.name}`, detail: 'Pessoa · Komi', type: 'variable', apply: replaceWith(`@[${p.name}](komi:${p.id}) `),
    }))
    return options.length ? { from: m.from, options, filter: false } : null
  }
}

function tagSource(data: CompletionData): CompletionSource {
  return (ctx) => {
    const m = ctx.matchBefore(/(?:^|\s)#[\p{L}\p{N}_/-]+$/u)
    if (!m) return null
    const at = m.text.lastIndexOf('#')
    const query = m.text.slice(at + 1)
    const options = pick(data.tags(), query, (t) => t.path).map<Completion>((t) => ({
      label: `#${t.path}`, detail: `${t.count} ${t.count === 1 ? 'nota' : 'notas'}`, type: 'keyword', apply: replaceWith(`#${t.path} `),
    }))
    return options.length ? { from: m.from + at, options, filter: false } : null
  }
}

function slashSource(data: CompletionData): CompletionSource {
  return (ctx) => {
    const m = ctx.matchBefore(/(?:^|\s)\/[\p{L}\p{N}-]*$/u)
    if (!m) return null
    const at = m.text.lastIndexOf('/')
    const query = m.text.slice(at + 1)
    const commands = pick(COMMANDS, query, (c) => `${c.key} ${c.label}`, 6).map<Completion>((c) => ({
      label: `/${c.key}`, displayLabel: c.label, detail: c.hint, type: 'function', apply: replaceWith(c.insert(), c.back ?? 0),
    }))
    const refs = pick(data.refs(), query, (r) => `${r.label} ${agentName(r.agent)} ${TYPE_NAME[r.type] ?? ''}`, 4).map<Completion>((r) => ({
      label: `/${r.agent}:${r.label}`, displayLabel: r.label, detail: `${agentName(r.agent)} · ${TYPE_NAME[r.type] ?? r.type}`, type: 'class',
      apply: replaceWith(`[${r.label}](${r.agent}:${r.type}:${r.id}) `),
    }))
    const options = [...commands, ...refs]
    return options.length ? { from: m.from + at, options, filter: false } : null
  }
}

export function notebookCompletions(data: CompletionData): Extension {
  return autocompletion({
    override: [wikiSource(data), personSource(data), tagSource(data), slashSource(data)],
    icons: false,
    maxRenderedOptions: 8,
    tooltipClass: () => 'nb-complete',
  })
}
