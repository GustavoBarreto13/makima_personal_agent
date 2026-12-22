import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Icon } from '../../../design'
import { japaneseFont, type Item } from './api/cardsApi'
import { fileName } from './core/templates'
import type { Assets } from './media'
import { watchTheme } from './watchTheme'

type Face = { html: string; back: boolean }
type Bridge = { type: 'height'; value: number } | { type: 'answer' | 'ready'; value: string } | { type: 'audio' | 'reveal' }

// Textos longos e o verso usam a letra menor; um termo curto na frente usa a letra grande.
const compact = ({ html, back }: Face) => back || html.replace(/<[^>]*>/g, '').length > 12

// Um script de modelo só pode rodar uma vez por documento: repetir um const ou let de topo dá erro.
const scripted = (face: Face) => /<script/i.test(face.html)

// A ponte roda dentro do iframe, no <head>: assim um HTML importado malformado não consegue engoli-la.
// Ela troca faces sem script no mesmo documento e avisa o app sobre altura, digitação e áudio.
// O conteúdo do card chega por um canal privado (MessageChannel) que morre junto com o documento:
// se um modelo levar o iframe para outra página, ela não recebe a resposta. O id prova qual documento abriu o canal.
const bridge = (id: string) => `
  const channel=new MessageChannel()
  const send=(type,value)=>parent.postMessage({type,value},'*')
  let open=false
  const measure=()=>{if(open&&document.body)send('height',Math.ceil(document.body.getBoundingClientRect().height))}
  const show=()=>{open=true;measure()}
  function render({html,compact,motion}){
    const body=document.body
    body.toggleAttribute('data-compact',compact)
    body.innerHTML=html
    measure()
    if(motion&&!matchMedia('(prefers-reduced-motion: reduce)').matches)
      body.animate([{opacity:0,transform:'translateY('+motion.distance+')'},{opacity:1,transform:'none'}],{duration:motion.duration,easing:motion.easing})
  }
  function font(blob){
    const face=new FontFace('Makima JP','url('+URL.createObjectURL(blob)+')')
    face.load().then(()=>{document.fonts.add(face);show()},show)
  }
  channel.port1.onmessage=e=>{
    if(e.data.type==='render')render(e.data)
    if(e.data.type==='font')font(e.data.blob)
  }
  addEventListener('pagehide',()=>channel.port1.postMessage('gone'))
  addEventListener('DOMContentLoaded',()=>{
    if(typeof ResizeObserver!=='undefined')new ResizeObserver(measure).observe(document.body)
    parent.postMessage({type:'ready',value:'${id}'},'*',[channel.port2])
    // Em japonês, espera a fonte um instante para a letra não trocar à vista; o limite evita card preso.
    if(document.documentElement.lang==='ja')setTimeout(show,150)
    else show()
  })
  addEventListener('load',measure)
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
type Theme = { cover: string; edge: string; card: string; ink: string; accent: string; good: string; font: string; size: string; bodySize: string; dark: boolean }
function readTheme(el: HTMLElement): Theme {
  const css = getComputedStyle(el)
  const token = (name: string) => css.getPropertyValue('--ds-' + name).trim()
  // Vale o tema do trecho mais próximo: a prévia do editor pode estar clara com o app escuro.
  const scope = el.closest<HTMLElement>('[data-ds-theme]')?.dataset.dsTheme
  return { cover: token('line'), edge: token('ink-3'), card: token('card'), ink: css.color, accent: token('star-deep'), good: token('success'), font: token('font-sans'),
    size: token('text-card-term'), bodySize: token('text-2xl'), dark: scope ? scope === 'dark' : css.colorScheme.includes('dark') }
}

/** Troca nomes de arquivos do Anki pelas mídias já baixadas, em url(...) e em <img src>. */
function localUrls(value: string, assets: Assets) {
  return value.replace(/url\(\s*['"]?([^'")]+)['"]?\s*\)/gi, (match, name) =>
    assets.has(name) ? 'url("' + assets.get(name) + '")' : match)
}
function localHtml(html: string, assets: Assets) {
  return localUrls(html, assets).replace(/(<img\b[^>]*?\ssrc\s*=\s*)(?:"([^"]+)"|'([^']+)'|([^\s>]+))/gi,
    (full, prefix, a, b, c) => {
      const name = fileName(a ?? b ?? c)
      // Um arquivo que ainda não baixou fica vazio: pedir o nome cru só geraria um bloqueio do iframe.
      return assets.has(name) ? prefix + '"' + assets.get(name) + '"' : /^(data|blob):/i.test(name) ? full : prefix + '"data:,"'
    })
}

function source(face: Face, css: string, lang: string | null, assets: Assets, theme: Theme, id: string) {
  const language = lang?.match(/^[a-z-]+$/i)?.[0] ?? 'pt-BR'
  const faces = Array.from(assets, ([name, data]) => /^_[\p{L}\d _.-]+\.(woff2?|otf|ttf)$/iu.test(name)
    ? `@font-face{font-family:"${name.slice(1, name.lastIndexOf('.'))}";src:url("${data}")}` : '').join('')
  const night = theme.dark ? 'nightMode night_mode' : ''
  return `<!doctype html><html lang="${language}" class="${night}"><head>
    <meta http-equiv="Content-Security-Policy" content="${policy}"><meta name="referrer" content="no-referrer">
    <style>
      :root {color-scheme:${theme.dark ? "dark" : "light"}}
      ${faces}
      :where(body) {margin:0;display:flow-root;text-align:center;font:1.5rem/1.5 ${theme.font};color:${theme.ink};overflow-wrap:anywhere}
      :where(body:lang(ja)) {font-family:"Makima JP",${theme.font};font-size:${theme.size}}
      :where(body[data-compact]:lang(ja)) {font-size:${theme.bodySize}}

      ${localUrls(css, assets).replace(/<\/style/gi, '')}
      html,body {overflow:hidden;background:transparent!important}
      img,svg,video,table,input {max-width:100%;box-sizing:border-box}
      img {height:auto} pre {white-space:pre-wrap} rt {font-size:.4em}
      .pitch {display:inline-block;color:${theme.accent}}
      .typeGood {color:${theme.good}} .typeBad,.typeMissed,.cloze {color:${theme.accent}}
      .typeBad {text-decoration:line-through} .typeMissed {text-decoration:underline}
      .kc-io {position:relative;display:inline-block;max-width:100%;vertical-align:top}
      .kc-io>img {display:block}
      .kc-io>div {position:absolute;inset:0;container-type:size;overflow:hidden}
      .kc-io>div>* {position:absolute;box-sizing:border-box;transform-origin:0 0}
      .kc-io svg {inset:0;width:100%;height:100%}
      .kc-io polygon {vector-effect:non-scaling-stroke}
      .kc-io [data-shape=ellipse] {border-radius:50%}
      .kc-io [data-shape=text] {white-space:pre;line-height:1.2;padding:0 .2em;color:${theme.ink};background:${theme.card}}
      .kc-io [data-mask=covered] {background:${theme.cover};border:1px solid ${theme.edge}}
      .kc-io [data-mask=asked] {background:${theme.accent};border:2px solid ${theme.card};outline:1px solid ${theme.accent}}
      .kc-io [data-mask=answer] {border:3px solid ${theme.accent};outline:1px solid ${theme.card}}
      .kc-io svg[data-mask] {background:none;border:0;outline:0}
      .kc-io [data-mask=covered] polygon {fill:${theme.cover};stroke:${theme.edge}}
      .kc-io [data-mask=asked] polygon {fill:${theme.accent};stroke:${theme.card};stroke-width:2px}
      .kc-io [data-mask=answer] polygon {fill:none;stroke:${theme.accent};stroke-width:3px}
      .kc-io b {position:absolute;inset:0;display:grid;place-items:center;font:700 1rem/1 ${theme.font};color:${theme.card}}
      input.typeans {color:inherit;background:transparent;font:inherit;border:1px solid currentColor}
    </style><script>(()=>{${bridge(id)}})()</script></head><body class="card ${night}"${compact(face) ? ' data-compact' : ''}>${localHtml(face.html, assets)}</body></html>`
}

interface Props {
  item: Item; html: string; lang: string | null; assets: Assets; back: boolean
  onAnswer: (answer: string) => void; onReplay: () => void; onReveal: () => void
}
export function CardStage({ item, html, lang, assets, back, onAnswer, onReplay, onReveal }: Props) {
  const ref = useRef<HTMLIFrameElement>(null)
  const [height, setHeight] = useState<number>()
  const [doc, setDoc] = useState<string>()
  // Só anima a altura depois de virar: na abertura o card já nasce do tamanho certo.
  const [opened] = useState(back)
  const css = item.notetype.css ?? ''
  const latest = useRef<Face>({ html, back }) // face que a tela quer mostrar
  const shown = useRef<Face>({ html, back }) // face que o iframe já mostra
  const loaded = useRef('') // documento atual do iframe
  const id = useRef('') // identifica o documento atual; muda a cada recarga
  const port = useRef<MessagePort>(undefined) // canal privado com o documento; vazio até a ponte responder
  const left = useRef(false) // o iframe saiu do nosso documento por conta própria?

  const build = useCallback(() => {
    const make = (key: string) => source(latest.current, css, lang, assets, readTheme(ref.current!), key)
    const next = make('') // sem o id, dá para comparar se algo mudou de verdade
    if (next === loaded.current && !left.current) return
    loaded.current = next
    port.current?.close()
    port.current = undefined
    left.current = false
    shown.current = latest.current
    id.current = crypto.randomUUID()
    setDoc(make(id.current))
  }, [css, lang, assets])

  const sync = useCallback(() => {
    const el = ref.current
    const face = latest.current
    if (!el || (face.html === shown.current.html && face.back === shown.current.back)) return
    // Um documento novo dá a cada script um ambiente limpo e encerra os da face anterior.
    // Se o iframe navegou para outra página, recarregar também traz o card de volta.
    if (left.current || scripted(face) || scripted(shown.current)) return build()
    if (!port.current) return
    shown.current = face
    const style = getComputedStyle(el)
    const token = (name: string) => style.getPropertyValue('--ds-' + name).trim()
    const motion = el.closest('[data-ds-motion="off"]') ? null
      : { duration: parseFloat(token('dur-quick')) || 0, easing: token('ease-out') || 'ease-out', distance: token('dist-sm') || '0px' }
    port.current.postMessage({ type: 'render', html: localHtml(face.html, assets), compact: compact(face), motion })
  }, [assets, build])

  // Monta o documento uma vez por card. Só tema, modelo, mídias novas ou faces com script o recarregam.
  useLayoutEffect(() => {
    build()
    return watchTheme(ref.current!, build)
  }, [build])

  // Sem scripts, virar o card envia só o HTML novo para o documento que já está aberto.
  useLayoutEffect(() => {
    latest.current = { html, back }
    sync()
  }, [html, back, sync])

  useEffect(() => {
    function receive(e: MessageEvent<Bridge>) {
      const frame = ref.current?.contentWindow
      if (!frame || e.source !== frame || e.origin !== 'null' || !e.data) return
      const msg = e.data
      if (msg.type === 'ready') {
        const channel = e.ports[0]
        // Só o primeiro aviso do documento atual abre o canal; os demais são ignorados.
        if (!channel || port.current || left.current || msg.value !== id.current) return
        port.current = channel
        channel.onmessage = () => {
          if (port.current !== channel) return
          port.current = undefined
          left.current = true
        }
        sync()
        if (lang === 'ja') void japaneseFont().then(blob => channel.postMessage({ type: 'font', blob })).catch(() => {})
      }
      if (msg.type === 'height' && Number.isFinite(msg.value)) setHeight(Math.min(30000, Math.max(48, msg.value)))
      if (msg.type === 'answer' && !back && typeof msg.value === 'string') onAnswer(msg.value.slice(0, 10000))
      if (msg.type === 'audio') onReplay()
      if (msg.type === 'reveal' && !back) onReveal()
    }
    window.addEventListener('message', receive)
    return () => window.removeEventListener('message', receive)
  }, [back, lang, sync, onAnswer, onReplay, onReveal])

  return <>
    <iframe ref={ref} title={back ? 'Verso do card' : 'Frente do card'} sandbox="allow-scripts"
      referrerPolicy="no-referrer" srcDoc={doc} style={{ height }}
      data-measured={height !== undefined} data-grow={back !== opened} />
    {back && item.kurisu_notes && <details className="kc-notes">
      <summary><Icon name="pen" size={16} /> Kurisu Notes <Icon name="down" size={16} /></summary><p>{item.kurisu_notes}</p>
    </details>}
  </>
}
