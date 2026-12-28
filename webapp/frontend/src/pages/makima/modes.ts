// Modos de uso (spec 101): combinações de blocos e atalhos do Hoje, guardadas neste aparelho. Regras puras, sem React nem rede.
// Trocar de modo só muda o que aparece: nenhuma tarefa, prazo, foco ou rascunho é tocado.

import type { IconName } from '../../design'
import { DEFAULT_PINS, MAX_PINS } from '../../quick/catalog'
import { BLOCKS, DEFAULT_BLOCKS, blockList, type BlockId, type BlockPrefs, type BlockSize, type HomePrefs, type ModePrefs } from './lib'

export interface Mode extends Required<Pick<ModePrefs, 'blocks' | 'shortcuts'>>, Omit<ModePrefs, 'blocks' | 'shortcuts'> {
  id: string
  name: string
  icon: IconName
  /** Para que serve, em uma linha. */
  hint: string
  /** Criado pela pessoa: dá para renomear e apagar. */
  own?: boolean
}

/** O modo de sempre, que guarda a organização que a pessoa já tinha. */
export const DAY = 'dia'
/** Baixa energia: uma coisa por vez, só até o fim do dia. */
export const CALM = 'calma'
export const MAX_OWN = 3

/** Monta os blocos de um modo: os citados aparecem nessa ordem, o resto fica escondido. */
const only = (...ids: BlockId[]): BlockPrefs => {
  const rest = BLOCKS.map((b) => b.id).filter((id) => !ids.includes(id))
  return { order: [...ids, ...rest], hidden: rest, collapsed: [] }
}

/** Modos prontos. Nenhum atalho deles leva ao diário nem à saúde. */
const READY: Mode[] = [
  { id: DAY, name: 'Meu dia', icon: 'sun', hint: 'Do jeito que você organizou.', blocks: DEFAULT_BLOCKS, shortcuts: DEFAULT_PINS },
  { id: 'trabalho', name: 'Trabalho', icon: 'work', hint: 'Um projeto e o que vem agora.', blocks: only('agora', 'projeto', 'compromissos', 'prioridades'), shortcuts: ['task', 'note', 'focus', 'person'] },
  { id: 'estudos', name: 'Estudos', icon: 'notebook', hint: 'Revisar, ler e anotar dúvidas.', blocks: only('estudo', 'compromissos', 'agora'), shortcuts: ['note', 'focus', 'reading', 'task'] },
  { id: 'lazer', name: 'Lazer', icon: 'game', hint: 'O que ver, ler ou jogar no tempo que você tem.', blocks: only('lazer', 'continuar', 'compromissos'), shortcuts: ['watch', 'game', 'reading', 'note'] },
  { id: 'viagem', name: 'Viagem', icon: 'trip', hint: 'Próxima parada, endereço e gastos.', blocks: only('viagem', 'compromissos', 'atencao'), shortcuts: ['expense', 'note', 'task', 'trip'] },
  { id: CALM, name: 'Baixa energia', icon: 'moon', hint: 'Uma coisa pequena por vez, só hoje.', blocks: only('agora'), shortcuts: ['note', 'task'] },
]

/** Todos os modos na ordem da lista, já com o que a pessoa mudou em cada um. */
export function allModes(prefs: HomePrefs): Mode[] {
  const own = Object.entries(prefs.modes ?? {}).filter(([id]) => id.startsWith('m-'))
    .map(([id, saved]): Mode => ({ id, name: 'Meu modo', icon: 'star', hint: 'Montado por você.', blocks: DEFAULT_BLOCKS, shortcuts: DEFAULT_PINS, own: true, ...saved }))
  return [...READY.map((m) => ({ ...m, ...prefs.modes?.[m.id] })), ...own]
}

/** Id do modo que vale hoje. A Baixa energia acaba sozinha na virada do dia, e um modo apagado vira Meu dia. */
export function modeId(prefs: HomePrefs, today: string): string {
  const id = prefs.mode === CALM && (prefs.modeUntil ?? '') < today ? prefs.modeBefore : prefs.mode
  return allModes(prefs).some((m) => m.id === id) ? id! : DAY
}

export const currentMode = (prefs: HomePrefs, today: string): Mode => allModes(prefs).find((m) => m.id === modeId(prefs, today))!

/** Mudança que troca de modo. Aplicar `undoSwitch` da situação anterior devolve exatamente o que era. */
export function switchTo(prefs: HomePrefs, id: string, today: string): Partial<HomePrefs> {
  const now = modeId(prefs, today)
  if (id === CALM) return { mode: CALM, modeUntil: today, modeBefore: now === CALM ? prefs.modeBefore : now }
  return { mode: id, modeUntil: undefined, modeBefore: undefined }
}
export const undoSwitch = (before: HomePrefs): Partial<HomePrefs> => ({ mode: before.mode, modeUntil: before.modeUntil, modeBefore: before.modeBefore })

/** Primeira abertura com os modos: a organização atual vira Meu dia, e um Dia leve ligado hoje vira Baixa energia. `null` = já convertido. */
export function convert(prefs: HomePrefs, today: string): Partial<HomePrefs> | null {
  if (prefs.mode) return null
  return { ...(prefs.lightDay === today ? { mode: CALM, modeUntil: today, modeBefore: DAY } : { mode: DAY }), modes: prefs.blocks ? { ...prefs.modes, [DAY]: { blocks: prefs.blocks } } : prefs.modes ?? {} }
}

/** Muda parte de um modo. Um valor `undefined` devolve aquele ponto ao padrão. */
export function editMode(prefs: HomePrefs, id: string, change: ModePrefs): Partial<HomePrefs> {
  const next = { ...prefs.modes?.[id], ...change }
  for (const key of Object.keys(next) as (keyof ModePrefs)[]) if (next[key] === undefined) delete next[key]
  return { modes: { ...prefs.modes, [id]: next } }
}

/** Devolve um modo pronto ao padrão, ou apaga um criado pela pessoa. */
export function dropMode(prefs: HomePrefs, id: string): Partial<HomePrefs> {
  const { [id]: _, ...rest } = prefs.modes ?? {}
  return { modes: rest }
}

/** Cria um modo a partir do que está na tela. `null` = os três já existem. */
export function createMode(prefs: HomePrefs, name: string, from: Mode, stamp: number): { id: string; change: Partial<HomePrefs> } | null {
  if (allModes(prefs).filter((m) => m.own).length >= MAX_OWN) return null
  const id = `m-${stamp.toString(36)}`
  // O tipo Baixa energia tem uma tela própria; um modo novo a partir dela começa pelos blocos de sempre.
  const blocks = from.id === CALM ? DEFAULT_BLOCKS : from.blocks
  return { id, change: editMode(prefs, id, { name, blocks, sizes: from.sizes, shortcuts: from.shortcuts, ref: from.ref }) }
}

/** Tamanho de um bloco no modo. O "Agora" e os números nascem completos; as listas, compactas. */
export const blockSize = (mode: Pick<Mode, 'sizes'>, id: BlockId): BlockSize => mode.sizes?.[id] ?? (id === 'agora' || id === 'numeros' ? 'full' : 'compact')

/** Nomes dos blocos que aparecem, para a prévia. */
export const blockNames = (mode: Mode): string[] =>
  mode.id === CALM ? ['Uma coisa pequena', 'Registrar'] : blockList(mode.blocks).filter((b) => b.mode !== 'hidden').map((b) => b.label)

/**
 * Atalhos do Registrar. Meu dia usa os que a pessoa já tinha escolhido no painel (`pins`).
 */
export const modeShortcuts = (mode: Pick<Mode, 'id' | 'shortcuts'>, pins: string[]): string[] => (mode.id === DAY ? pins : mode.shortcuts).slice(0, MAX_PINS)

/** O que é do diário só aparece em Meu dia, onde a pessoa já o via (FR-014). */
export const showsJournal = (mode: Pick<Mode, 'id'>): boolean => mode.id === DAY
