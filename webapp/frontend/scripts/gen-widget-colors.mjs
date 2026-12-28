// Gera a paleta dos widgets do Android (Kotlin) a partir dos MESMOS tokens do Design System.
// O Glance não lê CSS: cada token `--ds-*` vira um par de cores dia/noite no `ColorProviders`.
// Fonte: src/design/tokens.css (claro/escuro) + accents.css (matiz/croma de cada agente).
// Saída: android/app/src/main/java/br/com/gustavo/makima/widgets/WidgetPalette.kt (GERADO — não edite).
// Uso: `npm run tokens:android` (depois de `npm run tokens`).

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const tokens = readFileSync(resolve(root, 'src/design/tokens.css'), 'utf8')
const accents = readFileSync(resolve(root, 'src/design/accents.css'), 'utf8')
const OUT = resolve(root, 'android/app/src/main/java/br/com/gustavo/makima/widgets/WidgetPalette.kt')

// ── OKLCH → sRGB (Björn Ottosson) ──────────────────────────────────────────────────────────────────────
function oklchToRgb(l, c, h) {
  const a = c * Math.cos((h * Math.PI) / 180)
  const b = c * Math.sin((h * Math.PI) / 180)
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3
  const lin = [
    4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  ]
  return lin.map((v) => {
    const x = Math.min(1, Math.max(0, v))
    const g = x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055
    return Math.round(g * 255)
  })
}

const hex = ([r, g, b]) => `0xFF${[r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('').toUpperCase()}`
const mix = (fg, bg, a) => fg.map((v, i) => Math.round(v * a + bg[i] * (1 - a)))

function parse(value) {
  const v = value.trim()
  if (v.startsWith('#')) {
    const h = v.length === 4 ? [...v.slice(1)].map((c) => c + c).join('') : v.slice(1)
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16))
  }
  const m = v.match(/^oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)/)
  if (!m) throw new Error(`Valor de cor não suportado: ${value}`)
  return oklchToRgb(Number(m[1]), Number(m[2]), Number(m[3]))
}

// Bloco de tokens: `:root { … }` (claro) e o bloco escuro (`@media`/`[data-ds-theme="dark"]` — o primeiro que aparecer).
function block(css, startRe) {
  const m = css.match(startRe)
  if (!m) throw new Error(`Bloco não encontrado: ${startRe}`)
  const open = css.indexOf('{', m.index)
  let depth = 0
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++
    if (css[i] === '}' && --depth === 0) return css.slice(open + 1, i)
  }
  throw new Error('Bloco sem fim')
}
const vars = (body) => Object.fromEntries([...body.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((x) => [x[1], x[2].trim()]))

const light = vars(block(tokens, /:root\s*\{/))
const darkSrc = tokens.match(/\[data-ds-theme=["']dark["']\]\s*\{/) ?? tokens.match(/prefers-color-scheme:\s*dark\)\s*\{\s*:root[^{]*\{/)
const dark = { ...light, ...vars(block(tokens, new RegExp(darkSrc[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))) }

const agents = Object.fromEntries(
  [...accents.matchAll(/\[data-agent="(\w+)"\]\s*\{\s*--ds-accent-h:\s*([\d.]+);\s*--ds-accent-c:\s*([\d.]+);/g)].map((m) => [m[1], { h: Number(m[2]), c: Number(m[3]) }]),
)

function palette(theme, agent) {
  const t = theme
  const card = parse(t['ds-card'])
  const lAcc = Number(t['ds-accent-l']) + Number(t['ds-accent-ladj'] ?? 0)
  const accent = oklchToRgb(lAcc, agent.c, agent.h)
  const tintA = Number(t['ds-accent-tint-a'])
  return {
    card: hex(card),
    card2: hex(parse(t['ds-card-2'])),
    ink1: hex(parse(t['ds-ink-1'])),
    ink2: hex(parse(t['ds-ink-2'])),
    ink3: hex(parse(t['ds-ink-3'])),
    line: hex(parse(t['ds-line'])),
    danger: hex(parse(t['ds-danger'])),
    warn: hex(parse(t['ds-warn'])),
    success: hex(parse(t['ds-success'])),
    onAccent: hex(parse(t['ds-on-accent'])),
    accent: hex(accent),
    // Glance não compõe transparência sobre o cartão: o "tint" já sai misturado, opaco.
    tint: hex(mix(accent, card, tintA)),
    // Cor "forte" do texto sobre o tint (o mesmo ajuste de contraste do mockup: 72% accent + 28% tinta).
    accentText: hex(mix(accent, parse(t['ds-ink-1']), 0.72)),
  }
}

const FIELDS = ['card', 'card2', 'ink1', 'ink2', 'ink3', 'line', 'danger', 'warn', 'success', 'onAccent', 'accent', 'tint', 'accentText']
const camel = (s) => s.charAt(0).toUpperCase() + s.slice(1)

let kt = `// GERADO por webapp/frontend/scripts/gen-widget-colors.mjs a partir dos tokens do Design System. NÃO EDITE.
// Para mudar uma cor: edite src/design/tokens.json, rode \`npm run tokens\` e \`npm run tokens:android\`.
package br.com.gustavo.makima.widgets

import androidx.compose.ui.graphics.Color

/** Um conjunto de cores de widget para UM agente em UM tema (os mesmos tokens \`--ds-*\` do app). */
data class WidgetColors(
${FIELDS.map((f) => `    val ${f}: Color,`).join('\n')}
)

object WidgetPalette {
    /** Acento do agente: id como em \`agents.json\` (kaguya, makima, frieren…). Desconhecido cai no da Kaguya. */
    fun of(agent: String, dark: Boolean): WidgetColors = (if (dark) DARK else LIGHT)[agent] ?: (if (dark) DARK else LIGHT).getValue("kaguya")

`
for (const [name, theme] of [['LIGHT', light], ['DARK', dark]]) {
  kt += `    private val ${name}: Map<String, WidgetColors> = mapOf(\n`
  for (const [id, a] of Object.entries(agents)) {
    const p = palette(theme, a)
    kt += `        "${id}" to WidgetColors(${FIELDS.map((f) => `Color(${p[f]})`).join(', ')}),\n`
  }
  kt += '    )\n\n'
}
kt = kt.trimEnd() + '\n}\n'

mkdirSync(dirname(OUT), { recursive: true })
writeFileSync(OUT, kt)
console.log(`✔ ${Object.keys(agents).length} agentes × 2 temas → ${OUT.replace(root, '.')}`)
