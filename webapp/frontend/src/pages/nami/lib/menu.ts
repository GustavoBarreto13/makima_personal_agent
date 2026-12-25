// O menu da Nami num lugar só (spec 092, FR-026): poucas telas à vista e o resto em "Mais".
// Para pôr uma tela no menu principal (ex.: "Metas", quando existir): acrescente o id em `ViewId` (context.ts), a linha
// dela em `SCREENS` e o id em `MAIN`. O que não estiver em `MAIN` cai sozinho em "Mais": nenhuma tela fica sem caminho.

import type { NavEntry, NavGroup } from '../../../design'
import type { ViewId } from '../context'

/** Todas as telas, na ordem em que aparecem; `key` é a letra do atalho "g + letra". */
export const SCREENS: Record<ViewId, Omit<NavEntry, 'id'>> = {
  home: { label: 'Início', icon: 'home', key: 'h' },
  transactions: { label: 'Lançamentos', icon: 'list', key: 'l' },
  cards: { label: 'Cartões', icon: 'card', key: 'c' },
  debts: { label: 'Minhas dívidas', icon: 'savings' },
  recurring: { label: 'Recorrentes', icon: 'recurring', key: 'r' },
  summary: { label: 'Resumo', icon: 'stats', key: 's' },
  accounts: { label: 'Contas', icon: 'bank' },
  installments: { label: 'Parcelamentos', icon: 'group' },
  loans: { label: 'Empréstimos', icon: 'loan' },
  budgets: { label: 'Orçamentos', icon: 'goal' },
  shopping: { label: 'Lista de compras', icon: 'cart' },
  import: { label: 'Importar fatura', icon: 'import' },
}

/** As que ficam sempre à vista (também são as abas de baixo no celular, ao lado de "Mais"). */
export const MAIN: ViewId[] = ['home', 'transactions', 'cards']
/** O resto, calculado: é o que garante que toda tela tem caminho. */
export const MORE = (Object.keys(SCREENS) as ViewId[]).filter((id) => !MAIN.includes(id))

const entry = (id: ViewId): NavEntry => ({ id, ...SCREENS[id] })
/** O mesmo menu no formato do Design System: alimenta a paleta (Ctrl+K), os atalhos e as abas do celular. */
export const NAV: NavGroup[] = [{ items: MAIN.map(entry) }, { label: 'Mais', items: MORE.map(entry) }]
