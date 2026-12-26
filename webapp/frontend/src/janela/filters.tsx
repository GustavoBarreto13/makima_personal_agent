// Filtros dos widgets: o que cada um aceita, onde ficam guardados e a folha de escolha.
//
// Cada widget guarda os seus neste computador, pelo número dele. Perder isso não perde dado nenhum: ele volta ao padrão.

import { useEffect, useState } from 'react'
import { Button, Chip, Field, Modal, Select, toast } from '../design'
import { qs } from '../pages/kaguya/api'
import { PRIORITY_LABEL, PRIORITY_ORDER } from '../pages/kaguya/lib/taskView'
import { makimaApi } from '../pages/makima/makimaApi'
import type { FilterOption, HubEvent } from '../pages/makima/types'

export type FilterKind = 'dia' | 'agenda' | 'habitos'

export interface Filters {
  when?: 'amanha' | 'semana' | 'sem-data' | 'todas'
  /** Agenda: quantos dias mostrar (padrão: sete). */
  days?: '1' | '3'
  type?: 'tarefas' | 'compromissos'
  list?: FilterOption
  tag?: FilterOption
  saved?: FilterOption
  priority?: number[]
  space?: 'work' | 'personal'
  /** Hábitos: mostrar também os já feitos, ou só os separados no Meu Dia. */
  show?: 'todos' | 'meu-dia'
}

/** Escolhas fixas, com o texto de cada uma. A primeira de cada campo é o padrão e não é guardada. */
const FIXED = {
  when: [['', 'Hoje'], ['amanha', 'Amanhã'], ['semana', 'Próximos 7 dias'], ['sem-data', 'Sem data'], ['todas', 'Qualquer data']],
  days: [['', 'Próximos 7 dias'], ['3', '3 dias'], ['1', 'Só hoje']],
  type: [['', 'Tudo'], ['tarefas', 'Tarefas'], ['compromissos', 'Compromissos']],
  space: [['', 'Trabalho e pessoal'], ['work', 'Trabalho'], ['personal', 'Pessoal']],
  show: [['', 'Os que faltam hoje'], ['todos', 'Todos, com os feitos'], ['meu-dia', 'Só os do Meu Dia']],
} as const
type FixedKey = keyof typeof FIXED
const FIXED_LABEL: Record<FixedKey, string> = { when: 'Quando', days: 'Período', type: 'Tipo', space: 'Espaço', show: 'Mostrar' }
const PICK_LABEL = { list: 'Lista', tag: 'Etiqueta', saved: 'Filtro salvo da Kaguya' } as const
type PickKey = keyof typeof PICK_LABEL

/** Campos de cada widget, na ordem da folha. */
const FIELDS: Record<FilterKind, { fixed: FixedKey[]; picks: PickKey[]; priority: boolean }> = {
  dia: { fixed: ['when', 'space'], picks: ['list', 'tag', 'saved'], priority: true },
  agenda: { fixed: ['days', 'type', 'space'], picks: ['list', 'tag'], priority: true },
  habitos: { fixed: ['show'], picks: [], priority: false },
}

const place = (id: string) => `makima-widget-filtros-${id}`

/** Filtros deste widget e como trocá-los. Sem armazenamento (janela privada), valem até fechar. */
export function useFilters(id: string): [Filters, (next: Filters) => void] {
  const [filters, setFilters] = useState<Filters>(() => {
    try { return JSON.parse(localStorage.getItem(place(id)) ?? '{}') as Filters } catch { return {} }
  })
  return [filters, (next) => {
    setFilters(next)
    try { localStorage.setItem(place(id), JSON.stringify(next)) } catch { /* continua valendo nesta janela */ }
  }]
}

/** O que está filtrado, em poucas palavras. Nome que parece saúde só aparece com os itens privados à mostra. */
export function describe(filters: Filters, reveal: boolean): string {
  const fixed = (Object.keys(FIXED) as FixedKey[]).map((key) => filters[key] && FIXED[key].find(([v]) => v === filters[key])?.[1])
  const picks = (Object.keys(PICK_LABEL) as PickKey[]).map((key) => {
    const pick = filters[key]
    return pick && (pick.private && !reveal ? 'Filtro privado' : key === 'tag' ? `#${pick.name}` : pick.name)
  })
  const priority = filters.priority?.length ? `Prioridade ${filters.priority.map((p) => PRIORITY_LABEL[p].toLowerCase()).join(', ')}` : ''
  return [...picks, priority, ...fixed].filter(Boolean).join(' · ')
}

/** Filtros do Meu dia no formato do endereço da API. */
export const toQuery = (f: Filters) => qs({ when: f.when, list_id: f.list?.id, tag: f.tag?.id, saved: f.saved?.id, priority: f.priority?.join(','), space: f.space })

/** Este item da agenda passa nos filtros? Lista, prioridade, etiqueta e espaço só existem em tarefas e compromissos da Kaguya. */
export function passes(item: HubEvent, f: Filters): boolean {
  const isTask = !!item.list && !item.appointment
  return (!f.type || (f.type === 'tarefas') === isTask)
    && (!f.list || String(item.list?.id) === f.list.id)
    && (!f.tag || !!item.tags?.includes(f.tag.id))
    && (!f.space || item.space === f.space)
    && (!f.priority?.length || (item.priority !== undefined && f.priority.includes(item.priority)))
}

/** Linha com o que está filtrado e um botão para limpar, com Desfazer. */
export function FilterBar({ filters, reveal, onOpen, onChange }: { filters: Filters; reveal: boolean; onOpen: () => void; onChange: (f: Filters) => void }) {
  const text = describe(filters, reveal)
  if (!text) return null
  const clear = () => { onChange({}); toast('Filtros limpos', { undo: () => onChange(filters) }) }
  return (
    <div className="jn-filters">
      <button type="button" onClick={onOpen}>{text}</button>
      <button type="button" onClick={clear}>Limpar</button>
    </div>
  )
}

/** Folha de escolha. Cada mudança vale na hora, então fechar já basta. */
export function FilterSheet({ kind, filters, onChange, onClose }: { kind: FilterKind; filters: Filters; onChange: (f: Filters) => void; onClose: () => void }) {
  const { fixed, picks, priority } = FIELDS[kind]
  const [options, setOptions] = useState<Record<'lists' | 'tags' | 'saved', FilterOption[]>>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (picks.length) makimaApi.widgetFilters().then(setOptions, () => setFailed(true))
  }, [picks.length])
  // `undefined` tira o campo: assim "sem filtro" é sempre um objeto vazio.
  const set = (key: keyof Filters, value: unknown) => {
    const { [key]: _old, ...rest } = filters
    onChange(value === undefined ? rest : { ...rest, [key]: value })
  }
  const chosen = filters.priority ?? []
  const flip = (p: number) => {
    const next = chosen.includes(p) ? chosen.filter((x) => x !== p) : [...chosen, p]
    set('priority', next.length ? next : undefined)
  }
  return (
    <Modal title="Filtros" size="sm" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Pronto</Button>}>
      <div className="mk-sheet">
        {picks.map((key) => {
          const all = options?.[({ list: 'lists', tag: 'tags', saved: 'saved' } as const)[key]] ?? []
          const now = filters[key]
          // Sem nada para escolher, o campo só ocuparia espaço.
          if (options && !all.length && !now) return null
          // O escolhido continua na lista mesmo se foi arquivado ou se as opções não carregaram.
          const shown = now && !all.some((o) => o.id === now.id) ? [now, ...all] : all
          return (
            <Field key={key} label={PICK_LABEL[key]}>
              {(c) => <Select {...c} value={now?.id ?? ''} onChange={(e) => set(key, shown.find((o) => o.id === e.target.value))}>
                <option value="">{key === 'saved' ? 'Nenhum' : 'Todas'}</option>
                {shown.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </Select>}
            </Field>
          )
        })}
        {failed && <p role="status">Não consegui ler as listas e etiquetas agora.</p>}
        {priority && (
          <div className="jn-prio" role="group" aria-label="Prioridade">
            <span>Prioridade</span>
            {PRIORITY_ORDER.map((p) => <Chip key={p} on={chosen.includes(p)} onClick={() => flip(p)}>{p ? PRIORITY_LABEL[p] : 'Sem'}</Chip>)}
          </div>
        )}
        {fixed.map((key) => (
          <Field key={key} label={FIXED_LABEL[key]}>
            {(c) => <Select {...c} value={filters[key] ?? ''} onChange={(e) => set(key, e.target.value || undefined)}>
              {FIXED[key].map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </Select>}
          </Field>
        ))}
      </div>
    </Modal>
  )
}
