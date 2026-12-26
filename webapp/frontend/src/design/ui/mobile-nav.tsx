// Barra de baixo do celular (spec 097): a mesma em todos os agentes.
//
// Desenho "Polegar", escolhido pelo usuário em 26/12/2026: uma pílula solta com os lugares e, separado no canto direito,
// o botão redondo de registrar. O design/ não conhece as rotas do app: os itens chegam prontos de fora
// (`ShellExtrasProvider`), e aqui eles só são desenhados.

import { Icon } from './Icon'
import type { IconName } from './icons'

export interface MobileNavItem {
  id: string
  label: string
  icon: IconName
  onSelect: () => void
  /** É o lugar em que a pessoa está. */
  current?: boolean
  /** Abre algo por cima da tela (busca, Registrar): diz se está aberto agora. Omitido nos itens que só levam a um lugar. */
  open?: boolean
  /** O botão redondo do canto. Só um por barra. */
  main?: boolean
}

/** Barra fixa do celular. Acima de 640 px o CSS a esconde. `hidden`: recolhida na tela cheia, fora do Tab e do leitor de tela. */
export function MobileNav({ items, hidden = false }: { items: MobileNavItem[]; hidden?: boolean }) {
  if (!items.length) return null
  return (
    <nav className="ds-bottomnav" aria-label="Navegação principal" inert={hidden}>
      {items.map((i) => (
        <button key={i.id} type="button" className={i.main ? 'ds-bn-main' : undefined} aria-current={i.current ? 'page' : undefined}
          aria-expanded={i.open} aria-haspopup={i.open === undefined ? undefined : 'dialog'} onClick={i.onSelect}>
          <Icon name={i.icon} size={i.main ? 24 : 22} /><span>{i.label}</span>
        </button>
      ))}
    </nav>
  )
}
