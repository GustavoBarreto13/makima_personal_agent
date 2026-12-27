// Páginas pequenas do programa do Windows (spec 093, histórias 8 e 9): `/janela/registrar`, `/enviar`, `/foco`, `/nota` e `/conversa`.
//
// São as mesmas peças do site, sem menu lateral. No navegador também abrem, mas ninguém é levado para cá.
// Qualquer link para outra tela abre na janela principal, para a janelinha continuar sendo o que é.

import { Suspense, lazy, useCallback, useEffect, useState, type ReactNode } from 'react'
import { Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import '../design'
import { ConfirmHost, IconButton, LoadingState, OverlayRootContext, ToastHost, toast } from '../design'
import type { AgentId } from '../design/core/agents'
import { useTheme } from '../design/headless/useTheme'
import { dragWidget, openInMain, togglePin, windowName } from '../native/desktop'
import { Conversa } from './Conversa'
import { Enviar } from './Enviar'
import { Foco } from './Foco'
import { useHasGlass, useTransparency } from './glass'
import { Registrar } from './Registrar'
import { Widget } from './Widget'
import './janela.css'

// O editor de notas é pesado: só vem quando a nota é aberta.
const Nota = lazy(() => import('./Nota').then((m) => ({ default: m.Nota })))

/** Abre um endereço na janela principal; no navegador, na própria aba. */
export function useOpenOut(): (href: string) => void {
  const navigate = useNavigate()
  return useCallback((href) => {
    if (windowName()) openInMain(href).catch(() => toast('Não consegui abrir a Makima. Tente pelo ícone da bandeja.', { tone: 'error' }))
    else navigate(href)
  }, [navigate])
}

/** Moldura do Design System sem menu: avisos, diálogos e a cor do agente dono. `tools` = botões extras no topo. */
export function Frame({ agent, title, out, tools, children }: { agent: AgentId; title?: string; out?: string; tools?: ReactNode; children: ReactNode }) {
  useTheme() // acompanha a troca de tema feita em outra janela
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const [pinned, setPinned] = useState(true) // a mini janela nasce por cima das outras
  const open = useOpenOut()
  const isWidget = windowName().startsWith('widget-') // sem moldura do Windows: arrasta pelo título
  // O programa novo cria a janela do widget transparente: aí o cartão deixa ver o papel de parede. No antigo, o fundo é cheio.
  const glass = useHasGlass() && isWidget
  const transparency = useTransparency()
  useEffect(() => {
    if (!glass) return
    const page = document.documentElement
    page.setAttribute('data-glass', '')
    page.style.setProperty('--jn-solid', `${100 - transparency}%`)
    return () => { page.removeAttribute('data-glass'); page.style.removeProperty('--jn-solid') }
  }, [glass, transparency])
  useEffect(() => { document.title = title ? `${title} · Makima` : 'Makima' }, [title])
  const pin = () => void togglePin().then(setPinned, () => toast('Não consegui mudar a janela.', { tone: 'error' }))
  return (
    <div className="ds-frame" data-agent={agent}>
      <div ref={setRoot} className="ds-app jn-app" data-widget={isWidget || undefined}>
        <OverlayRootContext.Provider value={root}>
          {title && (
            <header className="jn-head" data-drag={isWidget || undefined}
              onMouseDown={isWidget ? (e) => { if (e.button === 0 && !(e.target as HTMLElement).closest('button, [role=menu]')) void dragWidget().catch(() => {}) } : undefined}>
              <h1>{title}</h1>
              {tools}
              {windowName().startsWith('mini-') && <IconButton icon="pin" size={16} label={pinned ? 'Deixar de ficar por cima' : 'Ficar por cima'} aria-pressed={pinned} onClick={pin} />}
              {out && <IconButton icon="outlink" size={16} label="Abrir na Makima" onClick={() => open(out)} />}
            </header>
          )}
          <main className="ds-content jn-main">{children}</main>
          <ToastHost />
          <ConfirmHost />
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

function NotaPage() {
  const { id } = useParams()
  return <Frame agent="kurisu" title="Nota" out={id ? `/kurisu/nota/${id}` : '/kurisu'}><Suspense fallback={<LoadingState />}><Nota key={id ?? ''} id={id} /></Suspense></Frame>
}

function ConversaPage() {
  const { id } = useParams()
  return <Frame agent="makima" title="Conversa" out={`/#conversar${id ? `/${id}` : ''}`}><Conversa id={id} /></Frame>
}

export function Janela() {
  return (
    <Routes>
      <Route path="registrar" element={<Frame agent="makima"><Registrar /></Frame>} />
      <Route path="foco" element={<Frame agent="kaguya" title="Foco" out="/kaguya/foco"><Foco /></Frame>} />
      <Route path="enviar" element={<Frame agent="makima" title="Enviar para a Makima"><Enviar /></Frame>} />
      <Route path="nota/:id?" element={<NotaPage />} />
      <Route path="conversa/:id?" element={<ConversaPage />} />
      <Route path="widget/:kind/:id" element={<Widget />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
