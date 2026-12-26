// Registrar rápido do programa do Windows: abre por cima de qualquer programa e some com Esc.

import { useEffect, useRef, useState } from 'react'
import { IconButton, useHotkeys } from '../design'
import { hasOpenOverlay } from '../native/backButton'
import { closeQuick } from '../native/desktop'
import { CaptureForm } from '../quick/CaptureForm'
import { Recents } from '../quick/Recents'
import { useOpenOut } from './Janela'

/** Depois de salvar, a janela fica este tempo à vista, para dar para ler o resultado e desfazer. */
const LINGER_MS = 5000

export function Registrar() {
  const box = useRef<HTMLDivElement>(null)
  const timer = useRef<number | undefined>(undefined)
  const [recents, setRecents] = useState(false)
  const openOut = useOpenOut()

  const stay = () => window.clearTimeout(timer.current)
  const hide = () => { stay(); void closeQuick().catch(() => {}) }
  const leave = (href: string) => { openOut(href); hide() }
  // Mexer na janela mostra que a pessoa ainda precisa dela: a saída automática é cancelada.
  const linger = () => { stay(); timer.current = window.setTimeout(hide, LINGER_MS) }
  useEffect(() => stay, [])

  // A janela é a mesma a cada uso: ao reaparecer, o cursor volta para o campo, com o que havia nele.
  useEffect(() => {
    const again = () => { window.clearTimeout(timer.current); setRecents(false); requestAnimationFrame(() => box.current?.querySelector('textarea')?.focus()) }
    again()
    window.addEventListener('makima:quick-open', again)
    return () => window.removeEventListener('makima:quick-open', again)
  }, [])
  // Com um diálogo aberto, o Esc é dele.
  useHotkeys([{ keys: 'escape', global: true, handler: () => { if (recents) setRecents(false); else if (!hasOpenOverlay()) hide() } }])

  return (
    <div ref={box} className="jn-quick" onKeyDown={stay} onPointerMove={stay}>
      {recents
        ? <div className="qk-view">
            <header className="qk-head"><IconButton icon="back" label="Voltar" onClick={() => setRecents(false)} /><h3>Recentes</h3></header>
            <Recents onLeave={leave} />
          </div>
        : <CaptureForm name="quick" onLeave={leave} onSaved={linger} before={<IconButton icon="history" label="Recentes" onClick={() => setRecents(true)} />}>
            {() => <p className="qk-hint">Escreva um gasto, tarefa ou nota. Também vale /diario, /foco 15, /buscar e /abrir.</p>}
          </CaptureForm>}
    </div>
  )
}
