// Todas as ações de registro da Makima. O painel mostra até 6 como atalhos (a pessoa escolhe quais); o resto fica em
// "Todas as ações". Tarefa, gasto, receita e nota são salvos no próprio painel; as outras abrem o registro do agente.

import type { AgentId } from '../design/core/agents'
import type { IconName } from '../design/ui/icons'
import type { Choice, Kind } from './types'

export interface QuickAction {
  id: string
  label: string
  icon: IconName
  /** Outros nomes pelos quais a pessoa procura a ação em Apps ("despesa" acha Gasto). */
  keywords?: string
  /** Salva aqui mesmo. */
  kind?: Kind
  /** Abre o registro que já existe no agente. */
  href?: string
  /** Pergunta antes de abrir (ex.: Assistir pode ser filme, série ou anime). */
  choices?: Choice[]
  /** Agente que já oferece esta ação em primeiro lugar: dentro dele o atalho seria repetido. */
  owner?: AgentId
}

export const ACTIONS: QuickAction[] = [
  { id: 'task', label: 'Tarefa', icon: 'task', keywords: 'afazer lembrete compromisso', kind: 'task', owner: 'kaguya' },
  { id: 'expense', label: 'Gasto', icon: 'expense', keywords: 'despesa compra pagamento dinheiro', kind: 'expense', owner: 'nami' },
  { id: 'note', label: 'Nota', icon: 'notebook', keywords: 'anotar ideia caderno', kind: 'note', owner: 'kurisu' },
  { id: 'focus', label: 'Foco', icon: 'focus', keywords: 'pomodoro concentrar', href: '/kaguya/foco/iniciar' },
  {
    id: 'watch', label: 'Assistir', icon: 'episode', keywords: 'filme série anime episódio cinema', choices: [
      { kind: 'open', label: 'Filme', href: '/akane?registrar=1' }, { kind: 'open', label: 'Série', href: '/mai?registrar=1' },
      { kind: 'open', label: 'Anime', href: '/marin?registrar=1' },
    ],
  },
  { id: 'journal', label: 'Diário', icon: 'pen', keywords: 'escrever dia sentimento', href: '/violet?registrar=1', owner: 'violet' },
  { id: 'income', label: 'Receita', icon: 'income', keywords: 'entrada salário ganho dinheiro', kind: 'income' },
  { id: 'reading', label: 'Leitura', icon: 'book', keywords: 'livro página ler', href: '/frieren?registrar=1', owner: 'frieren' },
  { id: 'meal', label: 'Refeição', icon: 'dining', keywords: 'comida comer almoço jantar', href: '/maomao?registrar=1', owner: 'maomao' },
  { id: 'game', label: 'Jogo', icon: 'game', keywords: 'jogar sessão', href: '/futaba/sessao', owner: 'futaba' },
  { id: 'person', label: 'Pessoa', icon: 'person', keywords: 'contato amigo aniversário', href: '/komi?registrar=1', owner: 'komi' },
  { id: 'trip', label: 'Viagem', icon: 'trip', keywords: 'viajar roteiro', href: '/yato?registrar=1', owner: 'yato' },
]

/** Ações prontas para abrir direto: "Assistir", que pergunta o que foi, vira Filme, Série e Anime. */
export const directActions = (): QuickAction[] => ACTIONS.flatMap((a) => (a.choices
  ? a.choices.map((c) => ({ id: a.id + c.label, label: c.label, icon: a.icon, keywords: `${a.label} ${a.keywords ?? ''}`, href: c.href }))
  : [a]))

/** Quantos atalhos cabem no painel. */
export const MAX_PINS = 6
/** Atalhos do primeiro uso. */
export const DEFAULT_PINS = ['task', 'expense', 'note', 'focus', 'watch', 'journal']
