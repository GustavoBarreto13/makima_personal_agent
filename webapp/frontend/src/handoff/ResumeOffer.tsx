// "No PC você parou aqui" (spec 103, história 1). Só oferece: a tela nunca se move sem um toque, e a oferta some ao rolar.

import { useEffect, useRef, useState, type RefObject } from 'react'
import { Button, Icon, IconButton, toast } from '../design'
import { resumeApi, samePlace, type Position, type ResumeKind, type ResumePoint } from './resume'
import './handoff.css'

const SAVE_MS = 30_000
/** Rolar mais do que isto é seguir lendo daqui. */
const MOVED_PX = 80

interface Props {
  kind: ResumeKind
  /** Id do item. A tela troca de item sem desmontar isto. */
  refId: string
  /** Área que rola. */
  box: RefObject<HTMLElement | null>
  /** Onde a pessoa está agora; `null` se a tela ainda não sabe. */
  read: () => Position | null
  /** Vai até o ponto. `false` = ele não existe mais nesta tela. */
  goTo: (p: Position) => boolean
}

export function ResumeOffer({ kind, refId, box, read, goTo }: Props) {
  const [offer, setOffer] = useState<ResumePoint | null>(null)
  // As funções mudam a cada desenho da tela; os efeitos leem sempre a última.
  const fns = useRef({ read, goTo })
  fns.current = { read, goTo }

  useEffect(() => {
    const el = box.current
    if (!el) return
    let live = true
    let start = el.scrollTop
    let touched = false // a pessoa mexeu aqui
    let moved = false // e a tela rolou depois disso: só então este aparelho tem um ponto próprio
    let last: Position | null = null // lido enquanto rola: ao sair, a tela já pode ter trocado de item
    let sent = ''
    setOffer(null)

    const save = () => {
      if (!moved || !last || JSON.stringify(last) === sent) return
      sent = JSON.stringify(last)
      resumeApi.put(kind, refId, last).catch(() => { sent = '' }) // sem internet: tenta de novo no próximo intervalo
    }
    const touch = () => { if (!touched) { touched = true; start = el.scrollTop } }
    let frame = 0
    const onScroll = () => {
      // Rolagem sem toque é a própria tela se arrumando.
      if (!touched) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        if (!live) return
        last = fns.current.read()
        if (moved || Math.abs(el.scrollTop - start) < MOVED_PX) return
        moved = true
        setOffer(null)
      })
    }
    const onHide = () => { if (document.visibilityState === 'hidden') save() }

    resumeApi.get(kind, refId).then((point) => {
      if (live && point && !moved && !samePlace(point.position, fns.current.read())) setOffer(point)
    }, () => { /* sem internet não há o que oferecer */ })

    const timer = setInterval(save, SAVE_MS)
    const events = ['wheel', 'touchmove', 'pointerdown', 'keydown'] as const
    events.forEach((e) => el.addEventListener(e, touch, { passive: true }))
    el.addEventListener('scroll', onScroll, { passive: true })
    document.addEventListener('visibilitychange', onHide)
    return () => {
      live = false
      save()
      cancelAnimationFrame(frame)
      clearInterval(timer)
      events.forEach((e) => el.removeEventListener(e, touch))
      el.removeEventListener('scroll', onScroll)
      document.removeEventListener('visibilitychange', onHide)
    }
  }, [kind, refId, box])

  if (!offer) return null
  const { snippet } = offer.position
  const go = () => {
    const el = box.current
    const before = el?.scrollTop ?? 0
    setOffer(null)
    if (!goTo(offer.position)) { toast('Este trecho não está mais aqui.'); return }
    toast('Continuando de onde você parou', { undo: () => { if (el) el.scrollTop = before } })
  }
  return (
    <div className="ho-offer" role="status">
      <Icon name="pin" size={16} />
      <p>{snippet ? `Você parou em “${snippet}”` : 'Você parou em outra mensagem'} ({offer.device_name}).</p>
      <Button size="sm" onClick={go}>Ir para lá</Button>
      <IconButton icon="close" size={16} label="Ficar aqui" onClick={() => setOffer(null)} />
    </div>
  )
}
