import { useEffect, useMemo, useRef, useState } from 'react'
import { Icon } from '../../../design'
import type { Item } from './api/cardsApi'
import type { Assets } from './media'

type Bridge = { type: 'height'; value: number } | { type: 'answer'; value: string } | { type: 'audio' | 'reveal' }
const bridge = `
  const send=(type,value)=>parent.postMessage({type,value},'*')
  const measure=()=>send('height',Math.ceil(document.body.getBoundingClientRect().height))
  if (typeof ResizeObserver!=='undefined') new ResizeObserver(measure).observe(document.body)
  addEventListener('load',measure)
  measure()
  addEventListener('input',e=>{if(e.target.matches('[data-anki-type]'))send('answer',e.target.value)})
  addEventListener('keydown',e=>{
    if(e.isComposing||e.repeat)return
    if(e.key==='Enter' && e.target.matches('[data-anki-type]')){e.preventDefault();send('reveal')}
    if(e.key.toLowerCase()==='r' && !e.target.matches('input,textarea'))send('audio')
  })
  addEventListener('click',e=>{
    const el=e.target.closest('a,[data-audio],.replay-button,.soundLink')
    if(el){e.preventDefault();if(el.matches('[data-audio],.replay-button,.soundLink,[href^="playsound:"]'))send('audio')}
  },true)
`
const policy = "default-src 'none'; style-src 'unsafe-inline' blob:; font-src blob: data:; img-src blob: data:; script-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none';"
type Theme = { ink: string; accent: string; good: string; font: string; size: string; bodySize: string; dark: boolean }
function readTheme(el: HTMLElement): Theme {
  const css = getComputedStyle(el)
  const token = (name: string) => css.getPropertyValue('--ds-' + name).trim()
  return { ink: css.color, accent: token('star-deep'), good: token('success'), font: token('font-sans'),
    size: token('text-card-term'), bodySize: token('text-2xl'), dark: css.colorScheme.includes('dark') || document.documentElement.dataset.dsTheme === 'dark' }
}

function source(html: string, css: string, lang: string | null, assets: Assets, theme: Theme, jp: string, back: boolean) {
  const local = (value: string) => value.replace(/url\(\s*['"]?([^'")]+)['"]?\s*\)/gi, (match, name) =>
    assets.has(name) ? 'url("' + assets.get(name) + '")' : match)
  const body = local(html).replace(/(<img\b[^>]*?\ssrc\s*=\s*)(?:"([^"]+)"|'([^']+)'|([^\s>]+))/gi,
    (full, prefix, a, b, c) => assets.has(a ?? b ?? c) ? prefix + '"' + assets.get(a ?? b ?? c) + '"' : full)
  const language = lang?.match(/^[a-z-]+$/i)?.[0] ?? 'pt-BR'
  const faces = Array.from(assets, ([name, data]) => /^_[\p{L}\d _.-]+\.(woff2?|otf|ttf)$/iu.test(name)
    ? `@font-face{font-family:"${name.slice(1, name.lastIndexOf('.'))}";src:url("${data}")}` : '').join('')
  const night = theme.dark ? 'nightMode night_mode' : ''
  return `<!doctype html><html lang="${language}" class="${night}"><head>
    <meta http-equiv="Content-Security-Policy" content="${policy}"><meta name="referrer" content="no-referrer">
    <style>
      :root {color-scheme:${theme.dark ? "dark" : "light"}}
      ${jp ? '@font-face{font-family:"Makima JP";src:url("' + jp + '")}' : ''}
      ${faces}
      :where(body) {margin:0;display:flow-root;text-align:center;font:1.5rem/1.5 ${theme.font};color:${theme.ink};overflow-wrap:anywhere}
      :where(body:lang(ja)) {font-family:"Makima JP",${theme.font};font-size:${back || html.replace(/<[^>]*>/g, '').length > 12 ? theme.bodySize : theme.size}}

      ${local(css).replace(/<\/style/gi, '')}
      html,body {overflow:hidden;background:transparent!important}
      img,svg,video,table,input {max-width:100%;box-sizing:border-box}
      img {height:auto} pre {white-space:pre-wrap} rt {font-size:.4em}
      .pitch {display:inline-block;color:${theme.accent}}
      .typeGood {color:${theme.good}} .typeBad,.typeMissed,.cloze {color:${theme.accent}}
      .typeBad {text-decoration:line-through} .typeMissed {text-decoration:underline}
      input.typeans {color:inherit;background:transparent;font:inherit;border:1px solid currentColor}
    </style></head><body class="card ${night}">${body}<script>(()=>{${bridge}})()</script></body></html>`
}

interface Props {
  item: Item; html: string; lang: string | null; assets: Assets; back: boolean
  onAnswer: (answer: string) => void; onReplay: () => void; onReveal: () => void
}
export function CardStage({ item, html, lang, assets, back, onAnswer, onReplay, onReveal }: Props) {
  const ref = useRef<HTMLIFrameElement>(null)
  const [height, setHeight] = useState(120)
  const [theme, setTheme] = useState<Theme>()
  const [jp, setJp] = useState('')
  useEffect(() => {
    if (lang === 'ja') void import('../../../design/cards-jp.woff2?inline').then(m => setJp(m.default)).catch(() => {})
  }, [lang])
  useEffect(() => {
    const el = ref.current!
    function refresh() { setTheme(readTheme(el)) }
    refresh()
    const scheme = window.matchMedia?.('(prefers-color-scheme: dark)')
    scheme?.addEventListener?.('change', refresh)
    const observer = new MutationObserver(refresh)
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ds-theme'] })
    const app = el.closest('.ds-app')
    if (app) observer.observe(app, { attributes: true, attributeFilter: ['data-ds-theme'] })
    return () => {
      scheme?.removeEventListener?.('change', refresh)
      observer.disconnect()
    }
  }, [])
  useEffect(() => {
    function receive(e: MessageEvent<Bridge>) {
      if (!ref.current?.contentWindow || e.source !== ref.current.contentWindow || e.origin !== 'null' || !e.data) return
      const msg = e.data
      if (msg.type === 'height' && Number.isFinite(msg.value)) setHeight(Math.min(30000, Math.max(48, msg.value)))
      if (msg.type === 'answer' && !back && typeof msg.value === 'string') onAnswer(msg.value.slice(0, 10000))
      if (msg.type === 'audio') onReplay()
      if (msg.type === 'reveal' && !back) onReveal()
    }
    window.addEventListener('message', receive)
    return () => window.removeEventListener('message', receive)
  }, [back, onAnswer, onReplay, onReveal])
  const doc = useMemo(() => theme && source(html, item.notetype.css ?? '', lang, assets, theme, jp, back),
    [theme, html, item, lang, assets, jp, back])
  return <>
    <iframe ref={ref} title={back ? 'Verso do card' : 'Frente do card'} sandbox="allow-scripts"
      referrerPolicy="no-referrer" srcDoc={doc} style={{ height }} />
    {back && item.kurisu_notes && <details className="kc-notes">
      <summary><Icon name="pen" size={16} /> Kurisu Notes <Icon name="down" size={16} /></summary><p>{item.kurisu_notes}</p>
    </details>}
  </>
}
