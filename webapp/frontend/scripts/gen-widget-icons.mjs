// Desenhos dos widgets do Android a partir dos MESMOS ícones do app (Lucide, ver src/design/ui/icons.ts).
// O Android não lê SVG: cada ícone vira um "vector drawable" branco, que o widget pinta com a cor do tema.
// Saída: android/app/src/main/res/drawable/wg_ic_*.xml (GERADOS — não edite).
// Uso: `npm run tokens:android`. Ícone novo: acrescente uma linha em ICONS.

import { writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const lucide = resolve(root, 'node_modules/lucide-react/dist/esm/icons')
const out = resolve(root, 'android/app/src/main/res/drawable')

/** nome no Android → nome no Lucide */
const ICONS = {
  add: 'plus', filter: 'funnel', more: 'ellipsis', days: 'calendar-days', list: 'list', left: 'chevron-left', right: 'chevron-right', down: 'chevron-down',
  text: 'pen-line', task: 'list-checks', expense: 'trending-down', income: 'trending-up', note: 'notebook-pen', focus: 'timer', book: 'book-open',
  dining: 'utensils', breakfast: 'coffee', snack: 'apple', dinner: 'sunset', camera: 'camera', lock: 'lock', eye: 'eye', eye_off: 'eye-off', check: 'check',
  episode: 'monitor-play', game: 'gamepad-2', person: 'user', trip: 'plane', movie: 'film', series: 'tv', anime: 'clapperboard', undo: 'undo-2', swap: 'shuffle',
  mic: 'mic', quiet: 'bell-off', account: 'wallet', cards: 'layers', project: 'folder', link: 'square-arrow-out-up-right',
}

const n = (v) => Number(v)
/** No SVG, as duas chaves de um arco podem vir coladas no número seguinte ("0 0022"). O Android não entende: aqui elas são separadas. */
const spaced = (d) => d.replace(/([aA])([^a-zA-Z]*)/g, (_, cmd, args) => {
  const num = /\s*,?\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:e[-+]?\d+)?)/y, flag = /\s*,?\s*([01])/y
  const out = []
  for (let at = 0, i = 0; args.slice(at).trim(); i++) {
    const re = i % 7 === 3 || i % 7 === 4 ? flag : num
    re.lastIndex = at
    const m = re.exec(args)
    if (!m) throw new Error(`Arco inválido: ${args}`)
    out.push(m[1]); at = re.lastIndex
  }
  return cmd + out.join(' ')
})
/** Cada forma do SVG escrita como um caminho, a única forma que o vector drawable conhece. */
function toPath([tag, a]) {
  if (tag === 'path') return spaced(a.d)
  if (tag === 'line') return `M${a.x1},${a.y1} L${a.x2},${a.y2}`
  if (tag === 'circle') return `M${n(a.cx) - n(a.r)},${a.cy} a${a.r},${a.r} 0 1,0 ${2 * n(a.r)},0 a${a.r},${a.r} 0 1,0 ${-2 * n(a.r)},0 Z`
  if (tag === 'polyline' || tag === 'polygon') return `M${a.points.trim().split(/\s+/).join(' L')}${tag === 'polygon' ? ' Z' : ''}`
  if (tag === 'rect') {
    const [x, y, w, h, r] = [n(a.x ?? 0), n(a.y ?? 0), n(a.width), n(a.height), n(a.rx ?? 0)]
    return `M${x + r},${y} H${x + w - r} A${r},${r} 0 0 1 ${x + w},${y + r} V${y + h - r} A${r},${r} 0 0 1 ${x + w - r},${y + h} H${x + r} A${r},${r} 0 0 1 ${x},${y + h - r} V${y + r} A${r},${r} 0 0 1 ${x + r},${y} Z`
  }
  throw new Error(`Forma não suportada: ${tag}`)
}

for (const [name, icon] of Object.entries(ICONS)) {
  const { __iconData } = await import(pathToFileURL(resolve(lucide, `${icon}.mjs`)).href)
  const paths = __iconData.node.map((x) => `    <path android:strokeColor="#FFFFFFFF" android:strokeWidth="2" android:strokeLineCap="round" android:strokeLineJoin="round"\n        android:pathData="${toPath(x)}" />`)
  writeFileSync(resolve(out, `wg_ic_${name}.xml`), `<?xml version="1.0" encoding="utf-8"?>
<!-- GERADO por webapp/frontend/scripts/gen-widget-icons.mjs (Lucide "${icon}"). NÃO EDITE. -->
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="22dp" android:height="22dp" android:viewportWidth="24" android:viewportHeight="24">
${paths.join('\n')}
</vector>
`)
}
console.log(`✔ ${Object.keys(ICONS).length} ícones → ${out.replace(root, '.')}`)
