// Geometria do disco do foco (spec 111). O disco vale sempre 60 minutos: 15 minutos ocupam um quarto dele.
// O zero fica no alto e os minutos crescem no sentido horário, como num relógio. Conforme o tempo passa, a cor recua até o zero.
// O widget do Android repete estas contas em `NowWidget.kt`.

/** Quantos minutos cabem na volta inteira. */
export const DIAL_MIN = 60
/** Uma cor a cada 10 minutos, começando pelos últimos. */
export const RAINBOW = ['#E24B4A', '#D85A30', '#EF9F27', '#639922', '#378ADD', '#7F77DD'] as const
const STEP = DIAL_MIN / RAINBOW.length

/** Um pedaço colorido, em minutos a partir do zero. */
export interface Slice { from: number; to: number; color: string }

/** O que pintar quando faltam `left` minutos. Com mais de uma hora, o disco fica cheio. `plain` = uma cor só. */
export function slices(left: number, plain?: string): Slice[] {
  const end = Math.min(DIAL_MIN, Math.max(0, left))
  if (end === 0) return []
  if (plain) return [{ from: 0, to: end, color: plain }]
  return RAINBOW.map((color, i) => ({ from: i * STEP, to: Math.min(end, (i + 1) * STEP), color })).filter((s) => s.to > s.from)
}

/** Ponto na borda, no minuto `min`, com o centro em (100, 100). */
export function at(min: number, radius: number): [number, number] {
  const angle = -Math.PI / 2 + (min / DIAL_MIN) * 2 * Math.PI
  return [100 + radius * Math.cos(angle), 100 + radius * Math.sin(angle)]
}

/** Desenho da fatia, no formato `d` do SVG. A volta inteira vira dois meios círculos: um arco só não fecha. */
export function slicePath({ from, to }: Slice, radius: number): string {
  const p = (min: number) => at(min, radius).map((n) => n.toFixed(2)).join(' ')
  const arc = (end: number, big: boolean) => `A${radius} ${radius} 0 ${big ? 1 : 0} 1 ${p(end)}`
  if (to - from >= DIAL_MIN) return `M${p(0)} ${arc(DIAL_MIN / 2, false)} ${arc(DIAL_MIN, false)} Z`
  return `M100 100 L${p(from)} ${arc(to, to - from > DIAL_MIN / 2)} Z`
}

/** Em que minuto da volta (0 a 60) está um ponto, contado do centro do disco para a direita e para baixo. */
export const minuteAt = (dx: number, dy: number): number => ((Math.atan2(dx, -dy) / (2 * Math.PI) + 1) % 1) * DIAL_MIN

/** Quantos minutos o dedo girou de um ponto ao outro: positivo no sentido horário. Passar pelo alto não faz o tempo pular de 60 para 0. */
export const turned = (from: number, to: number): number => ((to - from + DIAL_MIN * 1.5) % DIAL_MIN) - DIAL_MIN / 2
