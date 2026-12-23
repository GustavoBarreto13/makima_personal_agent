// Ícones inline (traços Lucide, o mesmo conjunto do DS) para widgets do CodeMirror: o editor monta DOM puro e não
// consegue renderizar o componente React `<Icon>` dentro de um widget.

const SVG_NS = 'http://www.w3.org/2000/svg'

const PATHS = {
  copy: ['M20 9h-9a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-9a2 2 0 0 0-2-2z', 'M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1'],
  check: ['M20 6 9 17l-5-5'],
  down: ['m6 9 6 6 6-6'],
  right: ['m9 18 6-6-6-6'],
  expand: ['M15 3h6v6', 'm21 3-7 7', 'm3 21 7-7', 'M9 21H3v-6'],
  experiment: ['M14 2v6a2 2 0 0 0 .245.96l5.51 10.08A2 2 0 0 1 18 22H6a2 2 0 0 1-1.755-2.96l5.51-10.08A2 2 0 0 0 10 8V2', 'M6.453 15h11.094', 'M8.5 2h7'],
  code: ['m16 18 6-6-6-6', 'm8 6-6 6 6 6'],
} as const

export type DomIconName = keyof typeof PATHS

/** Cria um `<svg>` pronto para ir dentro de um botão de widget (cor herdada com `currentColor`). */
export function domIcon(name: DomIconName, size = 14): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('width', String(size))
  svg.setAttribute('height', String(size))
  svg.setAttribute('fill', 'none')
  svg.setAttribute('stroke', 'currentColor')
  svg.setAttribute('stroke-width', '2')
  svg.setAttribute('stroke-linecap', 'round')
  svg.setAttribute('stroke-linejoin', 'round')
  // Decorativo: o botão que contém o ícone já tem `aria-label`.
  svg.setAttribute('aria-hidden', 'true')
  for (const d of PATHS[name]) {
    const p = document.createElementNS(SVG_NS, 'path')
    p.setAttribute('d', d)
    svg.append(p)
  }
  return svg
}
