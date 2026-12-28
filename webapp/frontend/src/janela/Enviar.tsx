// Janela Enviar do programa do Windows (spec 093, história 10): um arquivo, texto ou recorte por vez.
//
// A prévia é montada aqui, no computador. Nada é transmitido antes de a pessoa escolher o destino, e cancelar só esquece
// o que estava na tela. O arquivo original nunca é tocado.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, EmptyState, LoadingState, toast } from '../design'
import { useDesktopFeature } from '../native/DesktopKeys'
import { captureRegion, takeImport } from '../native/desktop'
import { useOpenOut } from './Janela'
import { prepare, type Incoming } from '../incoming/incoming'
import { Review } from '../incoming/Review'

/** Nome curto para a imagem colada, que chega sempre como "image.png". */
const clipName = () => `Recorte ${new Date().toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' }).replace(/[/:]/g, '-').replace(',', '')}.png`

export function Enviar() {
  const [item, setItem] = useState<Incoming | null>(null)
  const [waiting, setWaiting] = useState(0)
  const [loading, setLoading] = useState(true)
  const [over, setOver] = useState(false)
  const [cut, setCut] = useState(false) // o recorte está pronto, esperando o Ctrl+V
  const input = useRef<HTMLInputElement>(null)
  const queue = useRef<{ file: File; pasted: boolean }[]>([]) // soltos na janela, ainda não mostrados
  const busy = useRef(false) // há algo na tela ou sendo aberto
  const openOut = useOpenOut()
  const canCut = useDesktopFeature('imports')

  /** Mostra o próximo da fila. Um arquivo recusado é explicado, e o seguinte entra no lugar dele. */
  const next = useCallback(async () => {
    if (busy.current) return
    busy.current = true
    setLoading(true)
    let shown: Incoming | null = null
    for (let more = true; more && !shown;) {
      try {
        const local = queue.current.shift()
        const native = local ? null : await takeImport()
        if (native) setWaiting(native.left)
        const file = local?.file ?? native?.file
        more = !!file
        if (file) shown = await prepare(file, local?.pasted)
      } catch (e) { toast((e as Error).message, { tone: 'error' }) }
    }
    busy.current = !!shown
    setItem(shown)
    setLoading(false)
  }, [])

  const add = useCallback((files: File[], pasted = false) => {
    if (!files.length) return
    queue.current.push(...files.slice(0, 10).map((file) => ({ file, pasted })))
    setCut(false)
    if (busy.current) toast('Guardei para depois deste.')
    void next()
  }, [next])

  useEffect(() => {
    void next()
    const more = () => { if (busy.current) toast('Chegou mais um arquivo. Ele aparece depois deste.'); else void next() }
    const paste = (e: ClipboardEvent) => {
      // Colar dentro de um campo é escrever, não enviar
      if ((e.target as HTMLElement | null)?.closest?.('input, textarea')) return
      const files = [...(e.clipboardData?.files ?? [])].map((f) => (f.name === 'image.png' ? new File([f], clipName(), { type: f.type }) : f))
      const text = e.clipboardData?.getData('text/plain') ?? ''
      if (files.length) add(files, true)
      else if (text.trim()) add([new File([text], 'Texto colado.txt', { type: 'text/plain' })], true)
    }
    window.addEventListener('makima:import', more)
    window.addEventListener('paste', paste)
    return () => { window.removeEventListener('makima:import', more); window.removeEventListener('paste', paste) }
  }, [next, add])

  /** Tira o que está na tela e chama o próximo. */
  const done = () => { busy.current = false; setItem(null); void next() }
  const cancel = () => {
    const back = item!
    done()
    toast('Cancelado. Nada foi enviado.', { undo: () => { queue.current.unshift({ file: back.file, pasted: back.pasted }); void next() } })
  }
  const cutScreen = async () => {
    try { setCut(await captureRegion()) } catch { toast('Não consegui abrir o recorte. Use Windows + Shift + S e cole aqui com Ctrl + V.', { tone: 'error' }) }
  }

  const left = waiting + queue.current.length
  return (
    <div className="jn-send" data-over={over || undefined}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        const text = e.dataTransfer.getData('text/plain')
        if (e.dataTransfer.files.length) add([...e.dataTransfer.files])
        else if (text.trim()) add([new File([text], 'Texto.txt', { type: 'text/plain' })], true)
      }}>
      {loading ? <LoadingState />
        : item ? <Review key={`${item.file.name}${item.file.size}`} item={item} go={openOut} onDone={done} onCancel={cancel} />
        : <EmptyState icon="import" title={cut ? 'Recorte pronto' : 'Solte um arquivo aqui'}
            hint={cut ? 'Cole com Ctrl + V para ver a prévia.' : 'Ou cole com Ctrl + V. Você vê tudo antes de enviar.'}
            action={<div className="jn-row">
              <Button variant="primary" icon="import" onClick={() => input.current?.click()}>Escolher arquivo</Button>
              {canCut && <Button icon="camera" onClick={() => void cutScreen()}>Recortar a tela</Button>}
            </div>} />}
      {item && left > 0 && <p className="qk-hint" role="status">{left === 1 ? 'Mais 1 espera depois deste.' : `Mais ${left} esperam depois deste.`}</p>}
      <input ref={input} type="file" hidden multiple aria-label="Arquivo" accept=".pdf,.png,.jpg,.jpeg,.gif,.webp,.avif,.txt,.md,.csv,.ofx"
        onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = '' }} />
    </div>
  )
}
