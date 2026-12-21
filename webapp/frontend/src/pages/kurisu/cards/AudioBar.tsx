import { useEffect, useRef } from 'react'
import { Button, Icon, Select, Swap } from '../../../design'
import type { useAudioQueue } from './useAudioQueue'
import { watchTheme } from './watchTheme'

export function AudioBar({ queue }: { queue: ReturnType<typeof useAudioQueue> }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { playing, names, analyser } = queue
  useEffect(() => {
    const el = canvas.current
    if (!el || !window.CanvasRenderingContext2D) return
    const ctx = el.getContext('2d')
    if (!ctx) return
    let frame = 0
    const samples = new Uint8Array(64)
    // Ler estilos a cada quadro obriga o navegador a recalculá-los; basta reler quando o tema muda.
    let color = getComputedStyle(el).color
    const still = !!el.closest('[data-ds-motion="off"]') || matchMedia('(prefers-reduced-motion: reduce)').matches
    function draw() {
      if (!ctx || !el) return
      ctx.clearRect(0, 0, el.width, el.height)
      ctx.fillStyle = color
      const live = playing && analyser.current && !still
      if (live) analyser.current?.getByteFrequencyData(samples)
      for (let i = 0; i < 48; i++) {
        const h = live ? 4 + samples[i] / 5 : 5 + 34 * Math.abs(Math.sin(i * .53) * Math.sin(i * .19))
        ctx.fillRect(i * 7, (56 - h) / 2, 4, h)
      }
      if (live) frame = requestAnimationFrame(draw)
    }
    draw()
    const unwatch = watchTheme(el, () => {
      color = getComputedStyle(el).color
      cancelAnimationFrame(frame)
      draw()
    })
    return () => {
      unwatch()
      cancelAnimationFrame(frame)
    }
  }, [playing, analyser, names])
  if (!names.length) return null
  return <div className="kc-audio">
    <canvas width={336} height={56} ref={canvas} aria-hidden="true" />
    <div className="kc-row">
      <Button aria-label={playing ? 'Parar áudio' : 'Ouvir todos os áudios'} onClick={() => playing ? queue.stop() : queue.play()}>
        <Swap k={Number(playing)}><Icon name={playing ? 'pause' : 'volume'} /></Swap>
        {playing ? 'Parar' : 'Ouvir'} · {queue.index + 1}/{names.length}
      </Button>
      {names.length > 1 && <Select aria-label="Escolher áudio" value={queue.index} onChange={e => queue.play(+e.target.value)}>
        {names.map((name, i) => <option value={i} key={name}>Áudio {i + 1}</option>)}
      </Select>}
      <Select aria-label="Velocidade" value={queue.speed} onChange={e => queue.changeSpeed(+e.target.value)}>
        {[.75, 1, 1.25, 1.5].map(n => <option key={n} value={n}>{n}×</option>)}
      </Select>
    </div>
    {queue.error && <small role="status">{queue.error}</small>}
  </div>
}
