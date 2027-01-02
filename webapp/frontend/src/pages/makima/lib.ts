// Regras puras da home: widgets de números, ações rápidas por agente, saudação e hooks de carga.

import { useCallback, useEffect, useState } from 'react'
import { ACTIVE_AGENTS, type AgentId } from '../../design/core/agents'
import { addDaysISO, parseISODate } from '../../design/core/format'
import type { IconName } from '../../design'
import type { Kind } from '../../quick/types'

export interface WidgetDef {
  id: string
  label: string
  agent: AgentId
  icon: IconName
}

/** Catálogo de widgets de "Seus números" (a ordem aqui é a ordem padrão). */
export const WIDGETS: WidgetDef[] = [
  { id: 'nami_livre', label: 'Livre esta semana', agent: 'nami', icon: 'money' },
  { id: 'kaguya_hoje', label: 'Tarefas de hoje', agent: 'kaguya', icon: 'task' },
  { id: 'habitos', label: 'Hábitos de hoje', agent: 'kaguya', icon: 'habit' },
  { id: 'futaba_jogando', label: 'Jogos em andamento', agent: 'futaba', icon: 'game' },
  { id: 'violet_dias', label: 'Dias escritos', agent: 'violet', icon: 'journal' },
]

export interface HomePrefs {
  favorites?: string[]
  discreet?: boolean
  dismissed?: { day: string; ids: string[] }
  /** Ids dos widgets na ordem escolhida. */
  order: string[]
  /** Ids dos widgets ocultos. */
  hidden: string[]
  /** Como a biblioteca de Apps aparece. Padrão: grade com retratos. */
  appsView?: 'grid' | 'list'
  /** Página inicial ao abrir o app: uma tela do Hub ou o id de um agente. Padrão: Hoje. */
  start?: string
  /** Blocos do Hoje antes dos modos. Só é lido uma vez, para virar o modo Meu dia (ver modes.ts). */
  blocks?: BlockPrefs
  /** O antigo "Dia leve". Só é lido uma vez, para virar o modo Baixa energia. */
  lightDay?: string
  /** Modo escolhido neste aparelho (spec 101). */
  mode?: string
  /** Último dia (AAAA-MM-DD) em que o modo vale. Só a Baixa energia usa. */
  modeUntil?: string
  /** Modo que volta quando a Baixa energia acaba. */
  modeBefore?: string
  /** Fim do silêncio que a Baixa energia ligou, para desligar só ele ao sair. */
  modeQuiet?: string
  /** O que a pessoa mudou em cada modo. O que falta vem do padrão. */
  modes?: Record<string, ModePrefs>
}

/** O que dá para guardar num modo. */
export interface ModePrefs {
  /** Nome, só nos modos criados pela pessoa. */
  name?: string
  blocks?: BlockPrefs
  sizes?: Partial<Record<BlockId, BlockSize>>
  /** Até seis ids de quick/catalog.ts. */
  shortcuts?: string[]
  /** Projeto ou caderno do modo. */
  ref?: { kind: 'project' | 'notebook'; id: string; name: string }
  /** A pessoa aceitou menos avisos neste modo. */
  quiet?: boolean
  /** Widgets do celular (número de cada um) que a pessoa pôs para acompanhar este modo. */
  widgets?: number[]
}

// ── telas do Hub ─────────────────────────────────────────────────────────────

export type HubView = 'today' | 'chat' | 'agents'
/** #hash de cada tela. São endereços antigos, usados por avisos e links: não mudam nem quando o nome na tela muda. */
export const HUB_HASH: Record<HubView, string> = { today: 'hoje', chat: 'conversar', agents: 'agentes' }

/** Tela do Hub de um #hash. `#conversar/aviso-41` também é o Chat (conversa sobre um aviso, spec 082). */
export function viewFromHash(hash: string): HubView {
  const h = hash.replace('#', '')
  return h === HUB_HASH.agents ? 'agents' : h === HUB_HASH.chat || h.startsWith(`${HUB_HASH.chat}/`) ? 'chat' : 'today'
}

/** Endereço da página inicial escolhida; `null` = ficar no Hoje (o padrão, ou uma escolha que não existe mais). */
export function startPath(start?: string): string | null {
  if (start === 'chat' || start === 'agents') return `/#${HUB_HASH[start]}`
  return ACTIVE_AGENTS.find((a) => a.id === start)?.route ?? null
}

/** Grupos da biblioteca de Apps. Agente fora da lista aparece em "Outros", para nenhum sumir quando nascer um novo. */
export const APP_GROUPS: { label: string; ids: AgentId[] }[] = [
  { label: 'Dia a dia', ids: ['kaguya', 'nami', 'maomao', 'yato'] },
  { label: 'Pensar e lembrar', ids: ['violet', 'kurisu', 'komi'] },
  { label: 'Ler, ver e jogar', ids: ['frieren', 'akane', 'marin', 'mai', 'futaba'] },
]

export const DEFAULT_PREFS: HomePrefs = { order: WIDGETS.map((w) => w.id), hidden: [] }

/** Lista completa na ordem escolhida: ids que não existem mais saem, ids novos entram no fim (nunca somem por prefs antigas). */
const inOrder = (order: string[], all: string[]): string[] => [...order.filter((id) => all.includes(id)), ...all.filter((id) => !order.includes(id))]

/** Troca um item de lugar com o de cima (-1) ou o de baixo (+1). Na ponta, a lista volta igual. */
function shift(order: string[], all: string[], id: string, dir: -1 | 1): string[] {
  const list = inOrder(order, all)
  const i = list.indexOf(id)
  const j = i + dir
  if (i < 0 || j < 0 || j >= list.length) return list
  ;[list[i], list[j]] = [list[j], list[i]]
  return list
}

const WIDGET_IDS = WIDGETS.map((w) => w.id)

/** Números que aparecem, na ordem escolhida e sem os ocultos. */
export function visibleWidgets(prefs: HomePrefs): WidgetDef[] {
  return inOrder(prefs.order, WIDGET_IDS).filter((id) => !prefs.hidden.includes(id)).map((id) => WIDGETS.find((w) => w.id === id)!)
}

/** Move um número para cima (-1) ou para baixo (+1) na ordem completa. */
export const moveWidget = (prefs: HomePrefs, id: string, dir: -1 | 1): string[] => shift(prefs.order, WIDGET_IDS, id, dir)

// ── blocos do Hoje ───────────────────────────────────────────────────────────

export type BlockId = 'agora' | 'prioridades' | 'compromissos' | 'atencao' | 'continuar' | 'fixados' | 'numeros' | 'projeto' | 'estudo' | 'lazer' | 'viagem'
/** Compacto mostra o começo; completo mostra tudo de uma vez. */
export type BlockSize = 'compact' | 'full'
/** Aberto, recolhido (só o nome, um toque abre) ou oculto (só volta pelo "Organizar o Hoje"). */
export type BlockMode = 'open' | 'collapsed' | 'hidden'
export interface BlockPrefs { order: string[]; hidden: string[]; collapsed: string[] }

/** Blocos da linha do dia, na ordem padrão. A captura não está aqui: ela fica sempre no topo e não pode ser oculta. */
export const BLOCKS: { id: BlockId; label: string }[] = [
  { id: 'agora', label: 'Agora' },
  { id: 'prioridades', label: 'Depois' },
  { id: 'compromissos', label: 'Compromissos' },
  { id: 'atencao', label: 'Precisa de você' },
  { id: 'continuar', label: 'Quando quiser' },
  { id: 'fixados', label: 'Fixados' },
  { id: 'numeros', label: 'Seus números' },
  { id: 'projeto', label: 'Projeto' },
  { id: 'estudo', label: 'Estudar' },
  { id: 'lazer', label: 'Para relaxar' },
  { id: 'viagem', label: 'Viagem' },
]
/** Blocos que nasceram com os modos. Quem organizou o Hoje antes deles não os vê até querer. */
const EXTRA: string[] = ['projeto', 'estudo', 'lazer', 'viagem']
const BLOCK_IDS: string[] = BLOCKS.map((b) => b.id)

/** Como o Hoje nasce: tudo na ordem padrão, com os números recolhidos para a tela começar curta. */
export const DEFAULT_BLOCKS: BlockPrefs = { order: BLOCK_IDS, hidden: EXTRA, collapsed: ['numeros'] }

/** Blocos na ordem escolhida, cada um com o seu estado. */
export function blockList(blocks: BlockPrefs = DEFAULT_BLOCKS): { id: BlockId; label: string; mode: BlockMode }[] {
  return inOrder(blocks.order, BLOCK_IDS).map((id) => ({
    ...BLOCKS.find((b) => b.id === id)!,
    mode: EXTRA.includes(id) && !blocks.order.includes(id) ? 'hidden' : blocks.hidden.includes(id) ? 'hidden' : blocks.collapsed.includes(id) ? 'collapsed' : 'open',
  }))
}

/** Põe na lista os blocos que nasceram depois dela, mantendo-os escondidos. */
const settle = (blocks: BlockPrefs): BlockPrefs => ({
  ...blocks, order: inOrder(blocks.order, BLOCK_IDS), hidden: [...blocks.hidden, ...EXTRA.filter((id) => !blocks.order.includes(id) && !blocks.hidden.includes(id))],
})

/** Sobe (-1) ou desce (+1) um bloco. */
export const moveBlock = (blocks: BlockPrefs = DEFAULT_BLOCKS, id: BlockId, dir: -1 | 1): BlockPrefs => {
  const kept = settle(blocks)
  return { ...kept, order: shift(kept.order, BLOCK_IDS, id, dir) }
}

/** Abre, recolhe ou oculta um bloco. */
export function setBlockMode(current: BlockPrefs = DEFAULT_BLOCKS, id: BlockId, mode: BlockMode): BlockPrefs {
  const blocks = settle(current)
  const without = (list: string[]) => list.filter((x) => x !== id)
  return {
    ...blocks,
    hidden: mode === 'hidden' ? [...without(blocks.hidden), id] : without(blocks.hidden),
    collapsed: mode === 'collapsed' ? [...without(blocks.collapsed), id] : without(blocks.collapsed),
  }
}

/** Nome que a pessoa reconhece para cada fonte que falhou, e o bloco onde o aviso aparece. */
const SOURCES: Record<string, [BlockId, string]> = {
  prioridades: ['prioridades', 'prioridades'],
  'revisão': ['atencao', 'tarefas para rever'], contas: ['atencao', 'contas'], 'aniversários': ['atencao', 'aniversários'],
  frieren: ['continuar', 'livros'], marin: ['continuar', 'animes'], mai: ['continuar', 'séries'], futaba: ['continuar', 'jogos'],
  kurisu: ['continuar', 'notas'], foco: ['continuar', 'foco'],
  agenda: ['compromissos', 'agenda'], kaguya: ['compromissos', 'tarefas'], 'hábitos': ['compromissos', 'hábitos'],
  yato: ['compromissos', 'viagens'], lucy: ['compromissos', 'e-mails'], violet: ['compromissos', 'diário'],
}

/** O que não carregou, separado por bloco: a falha de um não mexe nos outros. Fonte desconhecida vai para Compromissos. */
export function failuresByBlock(errors: string[] = []): Partial<Record<BlockId, string[]>> {
  const out: Partial<Record<BlockId, string[]>> = {}
  for (const name of errors) {
    const [block, label] = SOURCES[name] ?? ['compromissos', 'parte da agenda']
    if (!out[block]?.includes(label)) (out[block] ??= []).push(label)
  }
  return out
}

/** "Amanhã" ou "Segunda, 28/12", pelas partes locais da data. */
export function dayName(day: string, today: string): string {
  if (day === addDaysISO(today, 1)) return 'Amanhã'
  const week = new Intl.DateTimeFormat('pt-BR', { weekday: 'long' }).format(parseISODate(day)).replace('-feira', '')
  return `${week.charAt(0).toUpperCase()}${week.slice(1)}, ${day.slice(8, 10)}/${day.slice(5, 7)}`
}

/** Um atalho do cartão do agente em Apps: abre um endereço (`href`) ou o painel Registrar já no tipo certo (`kind`). */
export type Shortcut = { label: string; long: string; icon: IconName } & ({ href: string; kind?: never } | { kind: Kind; href?: never })

/**
 * Atalhos de cada agente em Apps. Os dois primeiros viram botões no cartão (mais que isso cansa a vista); o menu de
 * opções mostra todos.
 *
 * `label` é curto (cabe no celular) e `long` diz a ação inteira, para o leitor de tela, a dica e o menu de opções.
 * O primeiro é o mais usado: na lista do celular só ele cabe ao lado do nome.
 */
export const SHORTCUTS: Partial<Record<AgentId, Shortcut[]>> = {
  kaguya: [{ label: 'Tarefa', long: 'Nova tarefa', icon: 'task', href: '/kaguya/nova' }, { label: 'Hábitos', long: 'Abrir hábitos', icon: 'habit', href: '/kaguya/habitos' }],
  nami: [{ label: 'Gasto', long: 'Novo gasto', icon: 'expense', href: '/nami/novo-gasto' }, { label: 'Compras', long: 'Abrir lista de compras', icon: 'store', href: '/nami/lista-compras' }],
  maomao: [{ label: 'Refeição', long: 'Registrar refeição', icon: 'dining', href: '/maomao?registrar=1' }, { label: 'Receitas', long: 'Abrir receitas', icon: 'food', href: '/maomao/receitas' }],
  yato: [{ label: 'Viagem', long: 'Nova viagem', icon: 'trip', href: '/yato?registrar=1' }, { label: 'Mobilidade', long: 'Abrir mobilidade', icon: 'car', href: '/yato/mobilidade' }],
  // Pedido do Gustavo: estes dois precisam abrir rápido. Escrever vem depois porque tocar no cartão já abre essa tela.
  violet: [{ label: 'Emocional', long: 'Abrir registro emocional', icon: 'pulse', href: '/violet/emocoes' }, { label: 'Não ditos', long: 'Abrir não ditos', icon: 'quote', href: '/violet/naodito' },
    { label: 'Escrever', long: 'Escrever no diário', icon: 'pen', href: '/violet?registrar=1' }],
  kurisu: [{ label: 'Flashcards', long: 'Abrir flashcards', icon: 'cards', href: '/kurisu/cards' }, { label: 'Nota', long: 'Nova nota', icon: 'notebook', kind: 'note' }],
  komi: [{ label: 'Pessoa', long: 'Nova pessoa', icon: 'person', href: '/komi?registrar=1' }, { label: 'Datas', long: 'Abrir datas', icon: 'days', href: '/komi/datas' }],
  // Pedido do Gustavo: em "Ler, ver e jogar" é sempre a mesma dupla, guardar um item novo e logar o que leu, viu ou jogou.
  frieren: [{ label: 'Adicionar', long: 'Adicionar livro', icon: 'add', href: '/frieren/adicionar' }, { label: 'Logar', long: 'Logar leitura', icon: 'register', href: '/frieren?registrar=1' }],
  akane: [{ label: 'Adicionar', long: 'Adicionar filme', icon: 'add', href: '/akane/adicionar' }, { label: 'Logar', long: 'Logar filme', icon: 'register', href: '/akane?registrar=1' }],
  marin: [{ label: 'Adicionar', long: 'Adicionar anime', icon: 'add', href: '/marin/adicionar' }, { label: 'Logar', long: 'Logar episódio de anime', icon: 'register', href: '/marin?registrar=1' }],
  mai: [{ label: 'Adicionar', long: 'Adicionar série', icon: 'add', href: '/mai/adicionar' }, { label: 'Logar', long: 'Logar episódio de série', icon: 'register', href: '/mai?registrar=1' }],
  futaba: [{ label: 'Adicionar', long: 'Adicionar jogo', icon: 'add', href: '/futaba/adicionar' }, { label: 'Logar', long: 'Logar sessão de jogo', icon: 'register', href: '/futaba/sessao' }],
}

/** "Boa noite" etc., pela hora LOCAL do navegador (UTC-3 do usuário; nunca UTC puro). */
export function greeting(hour: number): string {
  if (hour < 5) return 'Boa madrugada'
  if (hour < 12) return 'Bom dia'
  if (hour < 18) return 'Boa tarde'
  return 'Boa noite'
}

/** Data longa em pt-BR a partir das partes locais (evita `new Date('YYYY-MM-DD')`, que vira UTC). */
export function longDate(d: Date): string {
  const s = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', weekday: 'long', day: 'numeric', month: 'long' }).format(d)
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** "18 min" / "45 s" restantes do foco (arredonda para cima; some ao zerar). */
export function remaining(sec: number | null): string {
  if (sec == null) return ''
  return sec >= 60 ? `${Math.ceil(sec / 60)} min` : `${sec} s`
}

export function attentionText(n: number): string {
  if (n === 0) return 'Nada pede sua atenção agora'
  return n === 1 ? '1 coisa pede atenção' : `${n} coisas pedem atenção`
}

export type Loaded<T> = { status: 'loading' } | { status: 'error' } | { status: 'ok'; data: T; /** Instante (ms) em que o dado chegou. */ at: number; /** A última atualização falhou: o que está na tela é de `at`. */ stale?: boolean }

/** Carrega dados da tela: carregando, erro (com "tentar de novo") e dados; recarregar não pisca a tela pronta. */
export function useLoad<T>(load: () => Promise<T>): { state: Loaded<T>; retry: () => void; refresh: () => void } {
  const [state, setState] = useState<Loaded<T>>({ status: 'loading' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let live = true
    load()
      .then((data) => { if (live) setState({ status: 'ok', data, at: Date.now() }) })
      // Recarga que falha NÃO derruba o que já está na tela, só o marca como antigo; vira erro se ainda não havia dado.
      .catch(() => { if (live) setState((cur) => (cur.status === 'ok' ? { ...cur, stale: true } : { status: 'error' })) })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tries])
  return {
    state,
    retry: useCallback(() => { setState({ status: 'loading' }); setTries((n) => n + 1) }, []),
    // Recarrega sem piscar a tela já pronta (usado depois de salvar algo).
    refresh: useCallback(() => setTries((n) => n + 1), []),
  }
}

// ── Chat: o que o agente fez, em português ──────────────────────────────────

/** Ferramentas de escrita mais comuns → frase curta no passado. Chave `agente:ferramenta` vence a chave só da ferramenta. */
const TOOL_TEXT: Record<string, string> = {
  create_transaction: 'Lançou uma transação', update_transaction: 'Editou uma transação', delete_transaction: 'Apagou uma transação',
  create_transfer: 'Registrou uma transferência', create_installment: 'Registrou uma compra parcelada',
  create_subscription: 'Cadastrou uma conta recorrente', mark_subscription_paid: 'Marcou uma conta como paga',
  register_card_payment: 'Registrou o pagamento da fatura', set_budget: 'Definiu um orçamento',
  add_shopping_items: 'Adicionou itens à lista de compras', finish_shopping: 'Finalizou a compra',
  register_loan_payment: 'Registrou o pagamento de uma parcela',
  create_task: 'Criou uma tarefa', update_task: 'Atualizou uma tarefa', complete_task: 'Concluiu uma tarefa',
  reopen_task: 'Reabriu uma tarefa', delete_task: 'Apagou uma tarefa', restore_task: 'Restaurou uma tarefa',
  add_to_my_day_by_name: 'Colocou no Meu Dia', remove_from_my_day_by_name: 'Tirou do Meu Dia',
  check_in_habit: 'Marcou um hábito de hoje', create_habit: 'Criou um hábito', archive_habit: 'Arquivou um hábito',
  start_focus_session: 'Iniciou um foco', finish_focus_session: 'Concluiu um foco', cancel_focus_session: 'Cancelou um foco',
  complete_payment_task: 'Concluiu a tarefa e lançou o pagamento', create_expense_reminder: 'Criou um lembrete de pagamento',
  set_time_block: 'Marcou um horário', set_task_recurrence: 'Definiu uma repetição', create_goal: 'Criou uma meta',
  create_person: 'Cadastrou uma pessoa', log_interaction: 'Registrou um contato', add_person_note: 'Anotou sobre uma pessoa',
  set_birthday: 'Definiu um aniversário', add_important_date: 'Adicionou uma data importante',
  escrever_no_diario: 'Escreveu no diário', upsert_bullet: 'Escreveu no diário', create_letter: 'Escreveu uma carta',
  create_emotion_log: 'Registrou uma emoção', create_unsaid: 'Guardou algo não dito', checkin_de_valores: 'Fez o check-in de valores',
  log_reading: 'Registrou uma leitura', add_book: 'Adicionou um livro', finish_book: 'Marcou um livro como lido',
  add_movie: 'Adicionou um filme', add_to_watchlist: 'Colocou na lista de filmes para ver', add_anime: 'Adicionou um anime',
  add_series: 'Adicionou uma série', create_trip: 'Criou uma viagem', log_trip_expense: 'Lançou um gasto da viagem',
  'akane:log_watch': 'Registrou um filme assistido', 'marin:log_watch': 'Registrou um episódio de anime',
  'mai:log_watch': 'Registrou um episódio de série',
}

const VERB_TEXT: [RegExp, string][] = [
  [/^(create|add|register|record|apply|duplicate)/, 'Criou algo'], [/^(update|set|mark|link|relate|merge)/, 'Atualizou algo'],
  [/^(complete|finish)/, 'Concluiu algo'], [/^(delete|remove|apagar)/, 'Removeu algo'], [/^(archive)/, 'Arquivou algo'],
  [/^(restore|reopen)/, 'Restaurou algo'], [/^(log|check|checkin|upsert|escrever|salvar|bulk|process)/, 'Registrou algo'],
  [/^(start|resume)/, 'Iniciou algo'], [/^(pause|cancel)/, 'Pausou ou cancelou algo'],
]

/**
 * Frase em português do que a ferramenta fez (para o cartão do chat). Nome conhecido → frase própria;
 * desconhecido → verbo + "em {domínio}" (nunca o nome técnico em inglês).
 *
 * @example actionText({ agent: 'nami', tool: 'create_transaction', label: '' }, 'Finanças') // 'Lançou uma transação'
 */
export function actionText(a: { agent: string | null; tool: string }, domain = ''): string {
  const exact = (a.agent && TOOL_TEXT[`${a.agent}:${a.tool}`]) || TOOL_TEXT[a.tool]
  if (exact) return exact
  const verb = VERB_TEXT.find(([re]) => re.test(a.tool))?.[1] ?? 'Fez uma alteração'
  return domain && verb.endsWith('algo') ? `${verb} em ${domain}` : verb
}

/** "14:05" na hora local do aparelho (nunca UTC). */
export function formatClock(d: Date | string | number): string {
  const x = d instanceof Date ? d : new Date(d)
  if (Number.isNaN(x.getTime())) return ''
  return new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' }).format(x)
}

/** Teclado virtual como entrada principal (celular/tablet): Enter quebra a linha e o botão envia. */
export function prefersTouchKeyboard(): boolean {
  try {
    return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches
  } catch {
    return false
  }
}

/** Tempo restante de um foco, descontando o que já passou desde que o dado chegou (para a contagem andar sem recarregar). */
export function remainingNow(totalSec: number | null, loadedAtMs: number, nowMs: number): number | null {
  if (totalSec == null) return null
  return Math.max(0, totalSec - Math.floor((nowMs - loadedAtMs) / 1000))
}

/**
 * Conversa dedicada a um aviso, lida do hash da URL (spec 082): `#conversar/aviso-41` → `aviso-41`.
 * Qualquer outro formato (inclusive `aviso-x` ou texto extra) vale como chat do dia (`undefined`).
 */
export function threadFromHash(hash: string): string | undefined {
  return /^#conversar\/(aviso-\d+|s-[a-f0-9]{32})$/.exec(hash)?.[1]
}
