// Renderização de diagramas (Mermaid) e fórmulas (KaTeX), sempre sob demanda: as duas bibliotecas são pesadas e só
// são baixadas quando a primeira nota com diagrama ou fórmula aparece. Sem DOM do React: serve ao editor e à leitura.

/** Lê uma cor do tema (`--ds-*`, que pode estar em oklch) como `#rrggbb`, pintando 1 pixel num canvas. */
function themeColor(varName: string, fallback: string): string {
  try {
    const raw = getComputedStyle(document.documentElement).getPropertyValue(varName).trim()
    if (!raw) return fallback
    const ctx = document.createElement('canvas').getContext('2d')
    if (!ctx) return fallback
    ctx.canvas.width = ctx.canvas.height = 1
    ctx.fillStyle = raw
    ctx.fillRect(0, 0, 1, 1)
    const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data
    return `#${[r, g, b].map((n) => n.toString(16).padStart(2, '0')).join('')}`
  } catch {
    return fallback
  }
}

let seq = 0

export interface MermaidResult { svg?: string; error?: string }

/** Desenha um diagrama Mermaid com as cores do tema atual. Erro de sintaxe volta como `error` (nunca lança). */
export async function renderMermaid(code: string): Promise<MermaidResult> {
  try {
    const mermaid = (await import('mermaid')).default
    const ink = themeColor('--ds-ink-1', 'black')
    const card = themeColor('--ds-card', 'white')
    const line = themeColor('--ds-line', 'silver')
    const accent = themeColor('--ds-accent', 'slateblue')
    const mist = themeColor('--ds-mist', 'gainsboro')
    // `strict`: o Mermaid limpa o que vier no texto do diagrama (a nota pode ter vindo de fora).
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      theme: 'base',
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue('--ds-font-sans') || 'sans-serif',
      themeVariables: { primaryColor: mist, primaryTextColor: ink, primaryBorderColor: accent, lineColor: line, secondaryColor: card, tertiaryColor: card, background: card, textColor: ink, mainBkg: mist, nodeBorder: accent },
    })
    const { svg } = await mermaid.render(`nb-mermaid-${++seq}`, code)
    return { svg }
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e)
    // O Mermaid deixa um nó de erro solto no <body>; limpa para não acumular lixo na página.
    document.querySelectorAll('[id^="dnb-mermaid-"], [id^="nb-mermaid-"]').forEach((n) => { if (n.parentElement === document.body) n.remove() })
    return { error: msg.split('\n').slice(0, 3).join(' ').slice(0, 220) }
  }
}

/** Fórmula (TeX) em HTML pronto. Fórmula inválida vira o próprio texto em vermelho (`throwOnError: false`). */
export async function renderMath(tex: string, display: boolean): Promise<string> {
  const katex = (await import('katex')).default
  await import('katex/dist/katex.min.css')
  return katex.renderToString(tex, { throwOnError: false, displayMode: display, output: 'htmlAndMathml', strict: 'ignore' })
}
