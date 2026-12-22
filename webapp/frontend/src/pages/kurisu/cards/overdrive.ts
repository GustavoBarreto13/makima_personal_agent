import { gsap } from 'gsap'
import { cardHaptic, haptic } from '../../../native/haptics'

function reduced(el: Element) {
  return !!el.closest('[data-ds-motion="off"]') || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

type Tilt = { rect?: DOMRect; inner?: { left: number; top: number }; x: (value: number) => unknown; y: (value: number) => unknown; stop: () => void }
// Medir o card força o navegador a recalcular o layout; por isso a medida fica guardada e só é
// descartada quando a página rola ou o card muda de tamanho.
const tilts = new WeakMap<HTMLElement, Tilt>()

/** Prepara as duas animações que serão reaproveitadas a cada movimento do mouse. */
export function startTilt(el: HTMLElement) {
  if (reduced(el)) return
  stopTilt(el)
  gsap.set(el, { transformPerspective: 950 })
  const options = { duration: .18, ease: 'power2.out' }
  const state: Tilt = { x: gsap.quickTo(el, 'rotationX', options), y: gsap.quickTo(el, 'rotationY', options),
    stop: () => { controller.abort(); observer?.disconnect() } }
  const controller = new AbortController()
  const forget = () => {
    state.rect = state.inner = undefined
    // O card pode sair da tela com o mouse em cima, sem aviso de saída: aqui a escuta se encerra sozinha.
    if (!el.isConnected) state.stop()
  }
  window.addEventListener('scroll', forget, { capture: true, passive: true, signal: controller.signal })
  window.addEventListener('resize', forget, { signal: controller.signal })
  const observer = window.ResizeObserver && new ResizeObserver(forget)
  observer?.observe(el)
  tilts.set(el, state)
}

function stopTilt(el: HTMLElement) {
  tilts.get(el)?.stop()
  tilts.delete(el)
}

/** Inclina o card na direção do mouse. Com `frame`, `x` e `y` contam a partir do canto dele, e não da tela. */
export function tilt(el: HTMLElement, x: number, y: number, frame?: HTMLElement) {
  if (!tilts.has(el)) startTilt(el)
  const state = tilts.get(el)
  if (!state) return
  const rect = state.rect ??= el.getBoundingClientRect()
  if (frame) {
    // Somamos a posição do iframe dentro do card, medida sem a inclinação: assim não há pulo na borda do texto.
    const inner = state.inner ??= { left: frame.offsetLeft, top: frame.offsetTop }
    x += rect.left + inner.left
    y += rect.top + inner.top
  }
  // A borda inclinada passa um pouco da medida; limitar de 0 a 1 evita exagero nos cantos.
  const dx = gsap.utils.clamp(0, 1, (x - rect.left) / rect.width)
  const dy = gsap.utils.clamp(0, 1, (y - rect.top) / rect.height)
  el.style.setProperty('--kc-light', Math.round(dx * 100) + '%')
  state.y((dx - .5) * 6)
  state.x((.5 - dy) * 5)
}

export function resetTilt(el: HTMLElement) {
  const state = tilts.get(el)
  state?.x(0)
  state?.y(0)
  stopTilt(el)
}

/** Leva o card junto com o dedo. Com movimento reduzido ele fica parado, e só o texto do card muda. */
export function dragCard(el: HTMLElement | null, x: number) {
  if (!el || reduced(el)) return
  // A entrada em CSS também mexe em transform; desligá-la deixa um só dono da animação.
  el.style.animation = 'none'
  gsap.to(el, { x, rotation: x * .03, duration: 0, overwrite: true })
}

/** Traz o card de volta ao centro quando a revisão não pôde ser salva ou, com `spring`, quando o arrasto não valeu. */
export function resetCard(el: HTMLElement | null, spring = false) {
  if (!el) return
  gsap.to(el, { x: 0, xPercent: 0, rotation: 0, rotationX: 0, rotationY: 0, opacity: 1, overwrite: true,
    duration: reduced(el) ? 0 : spring ? .45 : .25, ease: spring ? 'elastic.out(1, .7)' : 'power3.out' })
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

/** `quiet`: o áudio do card está tocando, então o aparelho não vibra por cima. */
export async function reward(el: HTMLElement | null, canvas: HTMLCanvasElement | null, rating: number, finish: boolean, sound: boolean, quiet = false) {
  if (!quiet) void (finish ? cardHaptic('block') : rating === 4 ? cardHaptic('easy') : rating === 3 ? cardHaptic('good') : haptic('light'))
  if (sound && rating > 1) chime(finish)
  if (!el || reduced(el)) return
  if (canvas && (rating === 4 || finish) && window.CanvasRenderingContext2D) particles(canvas)
  const sign = rating === 1 ? -1 : 1
  // A entrada em CSS também mexe em transform e opacity; desligá-la deixa um só dono da animação.
  el.style.animation = 'none'
  stopTilt(el)
  // back.in recua um pouco antes de sair: dá o impulso sem precisar de uma segunda etapa.
  await gsap.to(el, { xPercent: sign * (sign < 0 ? 14 : 30), rotation: sign * 5, opacity: 0,
    duration: .16, ease: 'back.in(1.4)', overwrite: true })
}
