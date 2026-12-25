// Barra central da nota (spec 090, visual.md §2): lateral, voltar, avançar, caminho, estrela, Desfazer, tema, painel,
// foco e Mais. Existe também enquanto a nota carrega ou falha, para nunca faltar a saída. No celular, o que o navegador
// ou outro caminho já oferece (voltar, avançar, tema) vai para o Mais; em 360 px, também a estrela e o Desfazer.

import { useState } from 'react'
import { Icon, IconButton, Menu, useShellSide, type MenuItem } from '../../../design'
import { useTheme } from '../../../design/headless/useTheme'
import { useQuick } from '../../../quick/QuickProvider'
import { useKurisu } from '../context'
import { withAncestors } from '../lib/explorer'
import { useHistoryNav } from '../lib/useHistoryNav'
import { PANEL_TOGGLE } from './panel/SidePanel'

interface Props {
  /** Pasta da nota; `null` enquanto não se sabe. */
  folder: string | null
  pinned?: boolean
  onPin?: () => void
  /** Painel direito; ausente no modo foco. */
  panel?: { open: boolean; toggle: () => void }
  focus: boolean
  onFocus: () => void
  onBack?: () => void
  items?: MenuItem[]
}

export function NoteBar({ folder, pinned, onPin, panel, focus, onFocus, onBack, items = [] }: Props) {
  const k = useKurisu()
  const side = useShellSide()
  const nav = useHistoryNav()
  const quick = useQuick()
  const { resolved, toggle: toggleTheme } = useTheme()
  const [menu, setMenu] = useState(false)
  // No tablet com toque a barra também aperta: os mesmos atalhos entram no Mais.
  const compact = side.isPhone || (window.matchMedia?.('(pointer: coarse)').matches ?? false)
  const star = pinned ? 'Soltar a nota' : 'Fixar a nota'

  // Clicar numa parte do caminho mostra aquela pasta em Arquivos, sem fechar a nota.
  const reveal = (path: string) => {
    if (k.legacyNav) { k.goto({ view: 'notes', filter: path ? { kind: 'folder', path } : { kind: 'root' } }); return }
    k.setPrefs({ expanded: [...new Set([...k.prefs.expanded, ...withAncestors(path)])] })
    k.setDest(path)
    k.setMode('files')
    side.show()
  }

  const parents = folder ? withAncestors(folder) : []

  const more: MenuItem[] = [
    // A nota aberta esconde a barra do topo, onde o Registrar mora nas outras telas: aqui ele entra no menu.
    { id: 'register', label: 'Registrar', icon: 'register', onSelect: () => quick.open() },
    ...(compact ? [
      // No celular a nota aberta não tem o botão flutuante (ele cobria o texto e o rodapé): criar fica aqui e no explorador.
      ...(side.isPhone ? [{ id: 'new', label: 'Nova nota', onSelect: () => void k.newNote() }] : []),
      { id: 'back', label: 'Voltar', disabled: !nav.canBack, onSelect: nav.back },
      { id: 'forward', label: 'Avançar', disabled: !nav.canForward, onSelect: nav.forward },
      ...(onPin ? [{ id: 'pin', label: star, onSelect: onPin }] : []),
      { id: 'undo', label: 'Desfazer ações recentes…', onSelect: k.openUndo },
      { id: 'theme', label: 'Alternar tema claro e escuro', onSelect: toggleTheme },
    ] : []),
    ...items,
  ]

  return (
    <div className="kr-actions">
      {k.legacyNav && onBack && <button type="button" className="kr-back" onClick={onBack}><Icon name="left" size={14} /> Notas</button>}
      {!k.legacyNav && !focus && <IconButton icon={side.open ? 'side-close' : 'side-open'} label={side.open ? 'Ocultar o explorador' : 'Mostrar o explorador'} aria-expanded={side.open} aria-controls="ds-side" onClick={side.open ? side.hide : side.show} />}
      <IconButton className="kr-bar-wide" icon="back" label="Voltar" disabled={!nav.canBack} onClick={nav.back} />
      <IconButton className="kr-bar-wide" icon="forward" label="Avançar" disabled={!nav.canForward} onClick={nav.forward} />
      <nav className="kr-crumbs" data-depth={parents.length > 2 ? 'many' : parents.length} aria-label="Local da nota" title={folder || undefined}>
        {parents.length > 1 && <span className="kr-crumbs-more"><button type="button" title={parents.at(-2)} aria-label={`Pastas acima: ${parents.slice(0, -1).map((p) => p.split('/').at(-1)).join(', ')}`} onClick={() => reveal(parents.at(-2)!)}>…</button></span>}
        {folder !== null && (folder ? withAncestors(folder) : ['']).map((path, i) => (
          <span key={path}>{i > 0 && <i aria-hidden="true">/</i>}<button type="button" title={path || 'Raiz'} onClick={() => reveal(path)}>{path.split('/').at(-1) || 'Raiz'}</button></span>
        ))}
      </nav>
      {onPin && <IconButton className="kr-bar-star" icon="star" label={star} aria-pressed={!!pinned} onClick={onPin} />}
      <IconButton className="kr-bar-star" icon="undo" label="Desfazer ações recentes" onClick={k.openUndo} />
      <IconButton className="kr-bar-star" icon={resolved === 'dark' ? 'moon' : 'sun'} label="Alternar tema claro e escuro" onClick={toggleTheme} />
      {panel && <IconButton id={PANEL_TOGGLE} className="kr-bar-panel" icon="detail-panel" label={panel.open ? 'Ocultar as ferramentas da nota' : 'Mostrar as ferramentas da nota'} aria-expanded={panel.open} aria-controls="kr-panel" onClick={panel.toggle} />}
      {/* No foco este botão é o caminho visível de volta: a lateral, as abas e o topo somem junto. */}
      <IconButton icon={focus ? 'zen-exit' : 'zen'} className="kr-focusbtn" label={focus ? 'Sair do modo zen (Esc)' : 'Modo zen (Ctrl+\\)'} aria-pressed={focus} onClick={onFocus} />
      {more.length > 0 && <span className="kr-menu">
        <IconButton icon="more" label="Mais ações da nota" aria-expanded={menu} onClick={() => setMenu((v) => !v)} />
        {menu && <Menu label="Ações da nota" items={more} onClose={() => setMenu(false)} />}
      </span>}
    </div>
  )
}
