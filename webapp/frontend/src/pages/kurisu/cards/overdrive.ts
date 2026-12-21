import { Capacitor } from '@capacitor/core'
import { gsap } from 'gsap'

function reduced(el: Element) {
  return !!el.closest('[data-ds-motion="off"]') || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

export function tilt(el: HTMLElement, x: number, y: number) {
  if (reduced(el)) return
  const rect = el.getBoundingClientRect()
  const dx = (x - rect.left) / rect.width
  const dy = (y - rect.top) / rect.height
  el.style.setProperty('--kc-light', dx * 100 + '%')
  gsap.to(el, { rotationY: (dx - .5) * 6, rotationX: (.5 - dy) * 5, transformPerspective: 950, overwrite: true, duration: .18 })
}

export function resetTilt(el: HTMLElement) {
  if (reduced(el)) return
  gsap.to(el, { rotationY: 0, rotationX: 0, overwrite: true, duration: .15 })
}

function particles(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width = canvas.clientWidth
  const h = canvas.height = canvas.clientHeight
  ctx.fillStyle = getComputedStyle(canvas).color
  const start = performance.now()
  const draw = (now: number) => {
    const t = (now - start) / 650
    ctx.clearRect(0, 0, w, h)
    if (t >= 1 || !canvas.isConnected || reduced(canvas)) return
    ctx.globalAlpha = 1 - t
    for (let i = 0; i < 36; i++) {
      const a = i * 2.4
      const radius = t * (80 + i * 5)
      ctx.fillRect(w / 2 + radius * Math.cos(a), h / 2 + radius * Math.sin(a) + t * t * 90, 4, 4)
    }
    requestAnimationFrame(draw)
  }
  requestAnimationFrame(draw)
}

function chime(finish: boolean) {
  if (!window.AudioContext) return
  const ctx = new AudioContext()
  const notes = finish ? [0, 2, 4, 7, 9] : [0, 7]
  notes.forEach((step, i) => {
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    const at = ctx.currentTime + .055 * i
    osc.frequency.value = 440 * 2 ** (step / 12)
    gain.gain.setValueAtTime(.035, at)
    gain.gain.exponentialRampToValueAtTime(.0001, at + .18)
    osc.connect(gain).connect(ctx.destination)
    osc.start(at)
    osc.stop(at + .2)
  })
  setTimeout(() => void ctx.close(), 650)
}

export async function reward(el: HTMLElement | null, canvas: HTMLCanvasElement | null, rating: number, finish: boolean, sound: boolean) {
  if (Capacitor.isNativePlatform()) {
    void import('@capacitor/haptics').then(({ Haptics, ImpactStyle }) => Haptics.impact({ style: ImpactStyle.Light })).catch(() => {})
  }
  if (sound && rating > 1) chime(finish)
  if (!el || reduced(el)) return
  if (canvas && (rating === 4 || finish) && window.CanvasRenderingContext2D) particles(canvas)
  const sign = rating === 1 ? -1 : 1
  await gsap.timeline()
    .to(el, { xPercent: -sign * 1.5, scale: .985, duration: .06, ease: 'power1.out', overwrite: true })
    .to(el, { xPercent: sign * (sign < 0 ? 14 : 30), rotation: sign * 5, opacity: 0, duration: .15, ease: 'power2.in' })
}
