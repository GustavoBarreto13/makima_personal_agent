// Menu lateral da Nami: Início, Lançamentos e Cartões à vista; o resto recolhido em "Mais" (spec 092, FR-026).
// No tablet a barra só tem ícones: "Mais" abre um menu ao lado, com ícone e nome.
// No celular, quem chega aqui já tocou em "Mais" na barra de baixo: a lista vem aberta, sem um segundo toque.

import { useEffect, useRef, useState } from 'react'
import { Collapse, Icon, Menu, useShellSide } from '../../../design'
import type { ViewId } from '../context'
import { MAIN, MORE, SCREENS } from '../lib/menu'

const HELP = 'Como funciona'

/** `onHelp` abre "Como funciona", o último item de "Mais" (FR-043). Não é uma tela: é um painel sobre a tela atual. */
export function NavMenu({ active, onNavigate, onHelp }: { active: ViewId; onNavigate: (id: ViewId) => void; onHelp: () => void }) {
  const { isPhone, isRail } = useShellSide()
  const inside = MORE.includes(active)   // a tela atual mora em "Mais"?
  const [open, setOpen] = useState(inside)
  const [pop, setPop] = useState(false)   // o menu ao lado, no tablet: nunca abre sozinho
  const more = useRef<HTMLButtonElement>(null)
  // Chegou a uma tela de "Mais" por outro caminho (link, atalho, Ctrl+K): abre, para mostrar onde a pessoa está.
  useEffect(() => { if (inside) setOpen(true) }, [inside])

  const item = (id: ViewId) => (
    <button key={id} type="button" className="ds-nav-item" aria-current={id === active ? 'page' : undefined} title={SCREENS[id].label} onClick={() => onNavigate(id)}>
      <Icon name={SCREENS[id].icon} size={18} />
      <span className="ds-lbl">{SCREENS[id].label}</span>
    </button>
  )
  const help = (
    <button type="button" className="ds-nav-item" title={HELP} onClick={onHelp}>
      <Icon name="help" size={18} />
      <span className="ds-lbl">{HELP}</span>
    </button>
  )
  return (
    <>
      {MAIN.map(item)}
      {isPhone ? (
        <>
          <span className="ds-nav-label ds-mono">Mais</span>
          {MORE.map(item)}
          {help}
        </>
      ) : isRail ? (
        <>
          <button ref={more} type="button" className="ds-nav-item" title="Mais" aria-haspopup="menu" aria-expanded={pop} aria-current={inside ? 'page' : undefined} onClick={() => setPop(!pop)}>
            <Icon name="more" size={18} />
            <span className="ds-lbl">Mais</span>
          </button>
          {pop && <Menu beside={more} label="Mais telas" onClose={() => setPop(false)} items={[...MORE.map((id) => ({ id, label: SCREENS[id].label, icon: SCREENS[id].icon, checked: id === active, onSelect: () => onNavigate(id) })), { id: 'guia', label: HELP, icon: 'help', onSelect: onHelp }]} />}
        </>
      ) : (
        <>
          {/* Recolhido com a tela atual lá dentro: "Mais" fica marcado no lugar dela. */}
          <button type="button" className="ds-nav-item" title="Mais" aria-expanded={open} aria-controls="nm-mais" aria-current={inside && !open ? 'page' : undefined} onClick={() => setOpen(!open)}>
            <Icon name="more" size={18} />
            <span className="ds-lbl">Mais</span>
            <span className="ds-cnt"><Icon name={open ? 'up' : 'down'} size={14} /></span>
          </button>
          <Collapse open={open} id="nm-mais"><div className="nm-more">{MORE.map(item)}{help}</div></Collapse>
        </>
      )}
    </>
  )
}
