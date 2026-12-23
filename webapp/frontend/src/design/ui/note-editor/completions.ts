// Autocomplete do Caderno: `[[` notas (e `#seção`) · `@` pessoas (Komi) · `#` tags · `/` comandos, modelos e itens de
// outros agentes (dois níveis: `/akane` escolhe o agente, `/akane Matrix` busca nele).
// As fontes de dados podem ser assíncronas (a tela busca no servidor; o `design/` nunca chama a rede). Filtramos nós
// mesmos (sem acento, prefixo antes de trecho) e desligamos o filtro do CodeMirror.

import { languageLabel } from './codeFence'
import {
  autocompletion, startCompletion, type Completion, type CompletionContext, type CompletionResult, type CompletionSource,
} from '@codemirror/autocomplete'
import type { Extension } from '@codemirror/state'
import type { EditorView } from '@codemirror/view'
import { createElement } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { fmtDateLong, todayISO } from '../../core/format'
import { splitSlashQuery } from '../../core/markdown'
import { Icon } from '../Icon'
import type { IconName } from '../icons'

// Valor que pode ser síncrono ou resolvido via Promise.
export type Maybe<T> = T | Promise<T>

/** Pessoa sugerida pelo `@` (vem da Komi). */
// Estrutura de uma pessoa retornada no autocomplete de menções.
export interface MentionPerson { id: string; name: string; hint?: string }
/** Item de agente sugerido pelo `/` (`[Rótulo](agente:tipo:id)`). */
// Referência a um item de outro agente sugerida pelo comando `/`.
export interface MentionRef { agent: string; type: string; id: string; label: string; hint?: string }
/** Nota sugerida pelo `[[`. `insert` é o que vai entre os colchetes (o caminho completo quando o nome é repetido). */
// Resultado de busca de nota para autocomplete de wikilinks.
export interface NoteHit { id: string; title: string; path: string; insert?: string }
/** Agente que dá para citar com `/`. */
// Metadados de um agente disponível para comandos `/`.
export interface AgentInfo { key: string; aliases: string[]; label: string; hint: string }
// Modelo de nota sugerido pelo comando `/modelo`.
export interface TemplateHit { id: string; title: string }

/** Dados do autocomplete. Funções, para o estado (de vida longa) sempre ler a lista mais nova. */
// Contrato de fontes de dados consumidas pelo autocomplete do editor.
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

// Normaliza texto para comparação (minúsculas e sem diacríticos).
const norm = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()

/** Prefixo vale mais que trecho; sem acento. Devolve null se não casa. */
// Calcula a pontuação de relevância entre consulta e texto candidato.
function rank(query: string, text: string): number | null {
  const q = norm(query)
  const t = norm(text)
  if (!q) return 0
  if (t.startsWith(q)) return 0
  const i = t.indexOf(q)
  return i < 0 ? null : 1 + i / 100
}

// Filtra, ordena por relevância (`rank`) e limita uma lista de sugestões.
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
// Aguarda debounce e resolve a fonte de dados respeitando cancelamentos.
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

// Cria callback de aplicação que substitui `from..to` por `insert` e recua o cursor se indicado.
const replaceWith = (insert: string, cursorBack = 0) => (view: EditorView, _c: Completion, from: number, to: number) => {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length - cursorBack }, userEvent: 'input.complete' })
}

/** Insere e já reabre o menu (escolher o agente em `/akane ` abre a busca dele). */
// Substitui o trecho selecionado e reabre imediatamente o menu de autocomplete.
const replaceAndContinue = (insert: string) => (view: EditorView, _c: Completion, from: number, to: number) => {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length }, userEvent: 'input.complete' })
  startCompletion(view)
}

/**
 * Um comando do `/`. O `kind` diz o que acontece com a linha onde a barra foi digitada:
 * - `prefix`: o bloco é um começo de linha (título, lista, citação) — a linha inteira VIRA esse bloco, mantendo o texto
 *   que já estava nela (o marcador antigo, como `- ` ou `## `, é trocado);
 * - `block`: o bloco tem várias linhas (tabela, código, callout, divisor) — linha vazia vira o bloco; linha com texto
 *   ganha o bloco numa linha nova logo abaixo;
 * - `inline`: insere no lugar da barra, no meio do texto (data, marca-texto).
 */
// Definição de um comando disponível no menu `/`.
export interface Command {
  key: string; label: string; hint: string; icon: IconName; kind: 'prefix' | 'block' | 'inline'
  insert: () => string
  /** Quantos caracteres antes do fim do que foi inserido o cursor fica (ex.: dentro do bloco de código). */
  back?: number
}

// Modelo padrão de tabela 2x2 inserido pelo comando `/tabela`.
const TABLE = '| Coluna 1 | Coluna 2 |\n|---|---|\n|  |  |\n|  |  |'

/** Blocos (o grupo de cima do `/`, na ordem do menu). Os nomes com e sem acento casam pelo que se digita (`/tab`). */
// Lista de comandos de bloco disponíveis no menu `/`.
const BLOCKS: Command[] = [
  { key: 'titulo1', label: 'Título 1', hint: 'Seção principal', icon: 'heading', kind: 'prefix', insert: () => '# ' },
  { key: 'titulo2', label: 'Título 2', hint: 'Subseção', icon: 'heading', kind: 'prefix', insert: () => '## ' },
  { key: 'titulo3', label: 'Título 3', hint: 'Tópico', icon: 'heading', kind: 'prefix', insert: () => '### ' },
  { key: 'lista', label: 'Lista', hint: 'Marcadores', icon: 'list', kind: 'prefix', insert: () => '- ' },
  { key: 'numerada', label: 'Lista numerada', hint: '1. 2. 3.', icon: 'list-ordered', kind: 'prefix', insert: () => '1. ' },
  { key: 'tarefas', label: 'Tarefa', hint: 'Item com caixinha', icon: 'checklist', kind: 'prefix', insert: () => '- [ ] ' },
  { key: 'citacao', label: 'Citação', hint: 'Bloco citado', icon: 'quote', kind: 'prefix', insert: () => '> ' },
  { key: 'callout', label: 'Destaque', hint: 'Caixa de aviso (callout)', icon: 'idea', kind: 'block', insert: () => '> [!NOTE] Título\n> ' },
  { key: 'tabela', label: 'Tabela', hint: '2 × 2', icon: 'table', kind: 'block', insert: () => TABLE, back: TABLE.length - '| Coluna 1'.length },
  { key: 'separador', label: 'Divisor', hint: 'Linha horizontal', icon: 'minus', kind: 'block', insert: () => '---\n' },
  { key: 'codigo', label: 'Bloco de código', hint: 'Com cor, números e cabeçalho', icon: 'code', kind: 'block', insert: () => '```\n\n```', back: 4 },
  { key: 'diagrama', label: 'Diagrama', hint: 'Fluxo, sequência, ER (Mermaid)', icon: 'graph', kind: 'block', insert: () => '```mermaid\nflowchart LR\n  A[Início] --> B[Fim]\n```', back: 0 },
  { key: 'formula', label: 'Fórmula', hint: 'Matemática (LaTeX)', icon: 'code', kind: 'block', insert: () => '$$\n\n$$', back: 3 },
  // Atalhos por linguagem: o bloco já nasce com a linguagem marcada (cor de sintaxe e rótulo certos).
  ...(['sql', 'python', 'typescript', 'bash', 'json', 'yaml'] as const).map((lang): Command => ({
    key: lang === 'typescript' ? 'ts' : lang,
    label: `Código ${languageLabel(lang)}`,
    hint: 'Bloco de código',
    icon: 'code',
    kind: 'block',
    insert: () => `\`\`\`${lang}\n\n\`\`\``,
    back: 4,
  })),
]

/** Coisas que entram no meio do texto (grupo "Inserir"). */
// Lista de comandos inline disponíveis no menu `/`.
const INLINE: Command[] = [
  { key: 'destaque', label: 'Marca-texto', hint: '==trecho==', icon: 'highlight', kind: 'inline', insert: () => '====', back: 2 },
  { key: 'hoje', label: 'Data de hoje', hint: 'Insere a data', icon: 'calendar', kind: 'inline', insert: () => fmtDateLong(todayISO()) },
]

// Grupos do menu do `/`, na ordem (o CodeMirror desenha um cabeçalho quando o grupo muda).
const SEC_BLOCKS = { name: 'Blocos', rank: 0 }
const SEC_INSERT = { name: 'Inserir', rank: 1 }
const SEC_AGENTS = { name: 'Itens dos agentes', rank: 2 }

// Marcador de começo de linha que um bloco `prefix` troca: título, tarefa, lista, numerada ou citação.
const LINE_PREFIX = /^\s*(?:#{1,6}\s+|[-*+]\s+\[[ xX]\]\s+|[-*+]\s+|\d+[.)]\s+|>\s?)/

/**
 * Aplica um comando do `/` (exportado para teste). `from..to` é o trecho `/palavra` digitado, que some. Ver `Command`
 * para o que cada tipo faz com a linha. Tudo num único `dispatch` (um Ctrl+Z desfaz).
 */
// Aplica um comando do menu `/` no editor dentro de uma única transação.
export function applyCommand(view: EditorView, cmd: Command, from: number, to: number): void {
  const insert = cmd.insert()
  if (cmd.kind === 'inline') {
    view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length - (cmd.back ?? 0) }, userEvent: 'input.complete' })
    return
  }
  const line = view.state.doc.lineAt(from)
  // O texto da linha sem o `/palavra` (e sem o espaço que separava a barra do texto).
  const rest = (line.text.slice(0, from - line.from).replace(/\s+$/, '') + ' ' + line.text.slice(to - line.from).replace(/^\s+/, '')).trim()
  if (cmd.kind === 'prefix' || !rest) {
    const body = cmd.kind === 'prefix' ? rest.replace(LINE_PREFIX, '') : ''
    const text = insert + body
    // Sem texto: o cursor fica onde se escreve (respeitando `back`); com texto: no fim da linha transformada.
    const anchor = line.from + (body ? text.length : insert.length - (cmd.back ?? 0))
    view.dispatch({ changes: { from: line.from, to: line.to, insert: text }, selection: { anchor }, userEvent: 'input.complete' })
    return
  }
  // Bloco de várias linhas numa linha com texto: a linha fica (sem a barra) e o bloco entra na linha de baixo.
  const text = `${rest}\n${insert}`
  view.dispatch({
    changes: { from: line.from, to: line.to, insert: text },
    selection: { anchor: line.from + text.length - (cmd.back ?? 0) },
    userEvent: 'input.complete',
  })
}

// Ícones do menu: o desenho vem do registro único de ícones (o mesmo `<Icon>` do app), feito uma vez por nome e
// copiado para cada opção — o menu do CodeMirror é DOM puro, fora do React.
const iconCache = new Map<IconName, string>()
// Renderiza o SVG de um ícone do DS em string HTML e guarda no cache.
function iconMarkup(name: IconName): string {
  const hit = iconCache.get(name)
  if (hit !== undefined) return hit
  const box = document.createElement('div')
  const root = createRoot(box)
  try { flushSync(() => root.render(createElement(Icon, { name, size: 16 }))) } catch { /* sem DOM completo: sem ícone */ }
  const markup = box.innerHTML
  root.unmount()
  iconCache.set(name, markup)
  return markup
}

/** Opção do menu → ícone (só nas que têm `icon`, os comandos do `/`). */
// Cria o elemento DOM do ícone para opções do menu de autocomplete.
function renderIcon(c: Completion): Node | null {
  const name = (c as Completion & { icon?: IconName }).icon
  if (!name) return null
  const span = document.createElement('span')
  span.className = 'nb-complete-ic'
  span.setAttribute('aria-hidden', 'true')
  span.innerHTML = iconMarkup(name)
  return span
}

// Converte um comando de barra em opção de autocomplete do CodeMirror.
const commandOption = (c: Command, section: typeof SEC_BLOCKS): Completion & { icon: IconName } => ({
  label: `/${c.key}`, displayLabel: c.label, detail: c.hint, type: 'function', section, icon: c.icon,
  apply: (view, _c, from, to) => applyCommand(view, c, from, to),
})

// Rótulos em português para tipos de entidade retornados pelos agentes.
const TYPE_NAME: Record<string, string> = { task: 'tarefa', habit: 'hábito', goal: 'meta', movie: 'filme', book: 'livro', anime: 'anime', series: 'série', trip: 'viagem' }
// Palavra-chave do comando de inserção de modelos de nota.
const MODEL_KEY = 'modelo'

// ── `[[` notas e `#seção` ───────────────────────────────────────────────────────────────────────────────────────

// Fonte de autocomplete para wikilinks `[[nota]]` e seções `[[nota#seção]]`.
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

// Fonte de autocomplete para menções de pessoas da Komi via `@`.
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

// Fonte de autocomplete para tags existentes via `#`.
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

// Regex que captura o comando `/palavra` e o termo opcional de busca na linha.
const SLASH_RE = /(?:^|\s)\/([A-Za-zÀ-ÿ0-9-]{0,12})(?:[ \t]([^\n@[\]/]{0,60}))?$/

// Fonte de autocomplete em dois níveis para comandos `/`, modelos e referências de agentes.
function slashSource(data: CompletionData): CompletionSource {
  return async (ctx) => {
    const line = ctx.state.doc.lineAt(ctx.pos)
    const before = line.text.slice(0, ctx.pos - line.from)
    const m = SLASH_RE.exec(before)
    if (!m) return null
    const slash = line.from + before.length - m[0].length + (m[0].startsWith('/') ? 0 : 1)
    const query = m[2] === undefined ? m[1] : `${m[1]} ${m[2]}`
    const { agent: word, term, choosing } = splitSlashQuery(query)

    // Nível 1: só a barra (ou a primeira palavra) — blocos, o que se insere no texto, o modelo e os agentes.
    if (choosing) {
      const text = (c: Command) => `${c.key} ${c.label} ${c.hint}`
      const options: Completion[] = [
        ...pick(BLOCKS, word, text, BLOCKS.length).map((c) => commandOption(c, SEC_BLOCKS)),
        ...pick(INLINE, word, text, INLINE.length).map((c) => commandOption(c, SEC_INSERT)),
      ]
      if (data.templates && rank(word, `${MODEL_KEY} modelo template`) !== null) {
        options.push({
          label: `/${MODEL_KEY}`, displayLabel: 'Modelo…', detail: 'Inserir um modelo de nota', type: 'function', section: SEC_INSERT,
          icon: 'page', apply: replaceAndContinue(`/${MODEL_KEY} `),
        } as Completion)
      }
      const agents = await settle(ctx, 0, () => data.agents())
      for (const a of pick(agents ?? [], word, (x) => `${x.key} ${x.label} ${x.aliases.join(' ')}`, 4)) {
        options.push({
          label: `/${a.key}`, displayLabel: `/${a.key}`, detail: `${a.label} · ${a.hint}`, type: 'class', section: SEC_AGENTS, apply: replaceAndContinue(`/${a.key} `),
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
          view.dispatch({ changes: { from, to: end, insert: text }, selection: { anchor: from + view.state.toText(text).length }, userEvent: 'input.complete' })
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
// Retorna todas as fontes de autocomplete do Caderno na ordem de prioridade.
export const completionSources = (data: CompletionData): CompletionSource[] => [wikiSource(data), personSource(data), tagSource(data), slashSource(data)]

// Monta a extensão de autocompletar do CodeMirror com todas as fontes do Caderno.
export function notebookCompletions(data: CompletionData): Extension {
  return autocompletion({
    override: completionSources(data),
    icons: false,
    // Com os grupos do `/` o menu passa de 8 itens; ele rola (altura fixa no CSS).
    maxRenderedOptions: 24,
    addToOptions: [{ render: renderIcon, position: 20 }],
    tooltipClass: () => 'nb-complete',
  })
}
