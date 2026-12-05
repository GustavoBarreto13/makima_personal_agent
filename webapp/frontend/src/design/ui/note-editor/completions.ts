// Autocomplete do Caderno: `[[` notas (e `#seção`) · `@` pessoas (Komi) · `#` tags · `/` comandos, modelos e itens de
// outros agentes (dois níveis: `/akane` escolhe o agente, `/akane Matrix` busca nele).
// As fontes de dados podem ser assíncronas (a tela busca no servidor; o `design/` nunca chama a rede). Filtramos nós
// mesmos (sem acento, prefixo antes de trecho) e desligamos o filtro do CodeMirror.

import {
  autocompletion, startCompletion, type Completion, type CompletionContext, type CompletionResult, type CompletionSource,
} from '@codemirror/autocomplete'
import type { Extension } from '@codemirror/state'
import type { EditorView } from '@codemirror/view'
import { fmtDateLong, todayISO } from '../../core/format'
import { splitSlashQuery } from '../../core/markdown'

export type Maybe<T> = T | Promise<T>

/** Pessoa sugerida pelo `@` (vem da Komi). */
export interface MentionPerson { id: string; name: string; hint?: string }
/** Item de agente sugerido pelo `/` (`[Rótulo](agente:tipo:id)`). */
export interface MentionRef { agent: string; type: string; id: string; label: string; hint?: string }
/** Nota sugerida pelo `[[`. `insert` é o que vai entre os colchetes (o caminho completo quando o nome é repetido). */
export interface NoteHit { id: string; title: string; path: string; insert?: string }
/** Agente que dá para citar com `/`. */
export interface AgentInfo { key: string; aliases: string[]; label: string; hint: string }
export interface TemplateHit { id: string; title: string }

/** Dados do autocomplete. Funções, para o estado (de vida longa) sempre ler a lista mais nova. */
export interface CompletionData {
  /** Notas que casam com `q` (vazio = as mais recentes). */
  notes: (q: string) => Maybe<NoteHit[]>
  /** Títulos de seção da nota `target` (depois do `#` em `[[nota#`). Sem isto o `#` não sugere nada. */
  headings?: (target: string) => Maybe<string[]>
  tags: () => Array<{ path: string; count: number }>
  people: (q: string) => Maybe<MentionPerson[]>
  /** Agentes citáveis (`/akane`). */
  agents: () => Maybe<AgentInfo[]>
  refs: (agent: string, q: string) => Maybe<MentionRef[]>
  /** Modelos de nota (`/modelo`). Sem isto o comando some. */
  templates?: () => Maybe<TemplateHit[]>
  /** Texto do modelo já com as variáveis trocadas, para inserir no cursor. `null` = não foi possível. */
  applyTemplate?: (id: string) => Promise<string | null>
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

/**
 * Espera um instante (para não buscar a cada tecla) e resolve a fonte. Devolve `null` se a digitação seguiu em frente
 * (`ctx.aborted`) ou se a busca falhou: erro de rede nunca derruba o editor, só deixa o menu vazio.
 */
async function settle<T>(ctx: CompletionContext, ms: number, load: () => Maybe<T>): Promise<T | null> {
  if (ms) {
    await new Promise<void>((r) => setTimeout(r, ms))
    if (ctx.aborted) return null
  }
  try {
    const value = await load()
    return ctx.aborted ? null : value
  } catch {
    return null
  }
}

const replaceWith = (insert: string, cursorBack = 0) => (view: EditorView, _c: Completion, from: number, to: number) => {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length - cursorBack }, userEvent: 'input.complete' })
}

/** Insere e já reabre o menu (escolher o agente em `/akane ` abre a busca dele). */
const replaceAndContinue = (insert: string) => (view: EditorView, _c: Completion, from: number, to: number) => {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length }, userEvent: 'input.complete' })
  startCompletion(view)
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

const TYPE_NAME: Record<string, string> = { task: 'tarefa', habit: 'hábito', goal: 'meta', movie: 'filme', book: 'livro', anime: 'anime', series: 'série', trip: 'viagem' }
const MODEL_KEY = 'modelo'

// ── `[[` notas e `#seção` ───────────────────────────────────────────────────────────────────────────────────────

function wikiSource(data: CompletionData): CompletionSource {
  return async (ctx: CompletionContext): Promise<CompletionResult | null> => {
    const m = ctx.matchBefore(/\[\[[^\]\n]*$/)
    if (!m) return null
    const typed = m.text.slice(2)
    if (typed.includes('|')) return null // depois do `|` é o apelido: texto livre

    const hash = typed.indexOf('#')
    if (hash >= 0) {
      const target = typed.slice(0, hash).trim()
      if (!target || !data.headings) return null
      const list = await settle(ctx, 80, () => data.headings!(target))
      if (!list) return null
      const options = pick(list, typed.slice(hash + 1), (h) => h).map<Completion>((h) => ({
        label: `[[${target}#${h}`, displayLabel: h, detail: `Seção de ${target}`, type: 'text',
        apply: replaceWith(`[[${target}#${h}]]`),
      }))
      return options.length ? { from: m.from, options, filter: false } : null
    }

    const hits = await settle(ctx, typed ? 120 : 0, () => data.notes(typed))
    if (!hits) return null
    const options = hits.slice(0, 8).map<Completion>((n) => ({
      label: `[[${n.title}`, displayLabel: n.title, detail: n.path.split('/').slice(0, -1).join(' / ') || 'Nota', type: 'note',
      apply: replaceWith(`[[${n.insert ?? n.title}]]`),
    }))
    const wanted = typed.trim()
    if (wanted && !hits.some((n) => norm(n.title) === norm(wanted) || norm(n.insert ?? '') === norm(wanted))) {
      options.push({ label: `[[${typed}`, displayLabel: `Criar “${wanted}”`, detail: 'Nova nota', type: 'keyword', apply: replaceWith(`[[${wanted}]]`) })
    }
    return options.length ? { from: m.from, options, filter: false } : null
  }
}

// ── `@` pessoas ─────────────────────────────────────────────────────────────────────────────────────────────────

function personSource(data: CompletionData): CompletionSource {
  return async (ctx) => {
    const m = ctx.matchBefore(/@[\p{L}\p{N}_-]*$/u)
    if (!m) return null
    const before = m.from > 0 ? ctx.state.sliceDoc(m.from - 1, m.from) : ' '
    if (!/[\s(]/.test(before)) return null
    const query = m.text.slice(1)
    const people = await settle(ctx, query ? 120 : 0, () => data.people(query))
    if (!people) return null
    const options = pick(people, query, (p) => p.name, 6).map<Completion>((p) => ({
      label: `@${p.name}`, detail: p.hint ?? 'Pessoa · Komi', type: 'variable', apply: replaceWith(`@[${p.name}](komi:${p.id}) `),
    }))
    return options.length ? { from: m.from, options, filter: false } : null
  }
}

// ── `#` tags ────────────────────────────────────────────────────────────────────────────────────────────────────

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

// ── `/` comandos, modelos e itens de outros agentes ─────────────────────────────────────────────────────────────

const SLASH_RE = /(?:^|\s)\/([A-Za-zÀ-ÿ0-9-]{0,12})(?:[ \t]([^\n@[\]/]{0,60}))?$/

function slashSource(data: CompletionData): CompletionSource {
  return async (ctx) => {
    const line = ctx.state.doc.lineAt(ctx.pos)
    const before = line.text.slice(0, ctx.pos - line.from)
    const m = SLASH_RE.exec(before)
    if (!m) return null
    const slash = line.from + before.length - m[0].length + (m[0].startsWith('/') ? 0 : 1)
    const query = m[2] === undefined ? m[1] : `${m[1]} ${m[2]}`
    const { agent: word, term, choosing } = splitSlashQuery(query)

    // Nível 1: só a barra (ou a primeira palavra) — comandos, o modelo e a lista de agentes.
    if (choosing) {
      const options: Completion[] = pick(COMMANDS, word, (c) => `${c.key} ${c.label}`, 6).map((c) => ({
        label: `/${c.key}`, displayLabel: c.label, detail: c.hint, type: 'function', apply: replaceWith(c.insert(), c.back ?? 0),
      }))
      if (data.templates && rank(word, `${MODEL_KEY} modelo template`) !== null) {
        options.push({ label: `/${MODEL_KEY}`, displayLabel: 'Modelo…', detail: 'Inserir um modelo de nota', type: 'function', apply: replaceAndContinue(`/${MODEL_KEY} `) })
      }
      const agents = await settle(ctx, 0, () => data.agents())
      for (const a of pick(agents ?? [], word, (x) => `${x.key} ${x.label} ${x.aliases.join(' ')}`, 4)) {
        options.push({
          label: `/${a.key}`, displayLabel: `/${a.key}`, detail: `${a.label} · ${a.hint}`, type: 'class', apply: replaceAndContinue(`/${a.key} `),
        })
      }
      return options.length ? { from: slash, options, filter: false } : null
    }

    // Nível 2: `/modelo ...` lista os modelos.
    if (norm(word) === MODEL_KEY && data.templates) {
      const list = await settle(ctx, 0, () => data.templates!())
      const hits = pick(list ?? [], term, (t) => t.title, 8)
      const options = hits.map<Completion>((t) => ({
        label: `/${MODEL_KEY} ${t.title}`, displayLabel: t.title, detail: 'Modelo', type: 'text',
        apply: async (view, _c, from, to) => {
          const text = await data.applyTemplate?.(t.id)
          if (text == null) return
          const end = Math.min(to, view.state.doc.length)
          view.dispatch({ changes: { from, to: end, insert: text }, selection: { anchor: from + text.length }, userEvent: 'input.complete' })
        },
      }))
      return options.length ? { from: slash, options, filter: false } : null
    }

    // Nível 2: `/akane Matrix` busca no agente.
    const agents = await settle(ctx, 0, () => data.agents())
    const typed = norm(word)
    const found = (agents ?? []).find((a) => a.key === typed || a.aliases.some((x) => norm(x) === typed))
    if (!found || !term.trim()) return null
    const refs = await settle(ctx, 180, () => data.refs(found.key, term.trim()))
    if (!refs) return null
    const options = refs.slice(0, 8).map<Completion>((r) => ({
      label: `/${r.agent} ${r.label}`, displayLabel: r.label, detail: r.hint ?? `${found.label} · ${TYPE_NAME[r.type] ?? r.type}`, type: 'class',
      apply: replaceWith(`[${r.label}](${r.agent}:${r.type}:${r.id}) `),
    }))
    return options.length ? { from: slash, options, filter: false } : null
  }
}

/** As fontes do autocomplete, na ordem em que o CodeMirror as consulta (exportadas para teste). */
export const completionSources = (data: CompletionData): CompletionSource[] => [wikiSource(data), personSource(data), tagSource(data), slashSource(data)]

export function notebookCompletions(data: CompletionData): Extension {
  return autocompletion({
    override: completionSources(data),
    icons: false,
    maxRenderedOptions: 8,
    tooltipClass: () => 'nb-complete',
  })
}
