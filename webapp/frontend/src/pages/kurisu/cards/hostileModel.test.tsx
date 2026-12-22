// @vitest-environment jsdom
// Um modelo importado pode trazer script. Aqui ele ataca a ponte do iframe e nunca pode responder o card (spec 089, T052).
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { Item } from './api/cardsApi'
import { CardStage } from './CardStage'

beforeAll(() => { mockLayoutApis(); mockMatchMedia() })
afterEach(() => { cleanup(); vi.restoreAllMocks() })

type Win = Window & typeof globalThis
type Sent = { type: string; phase?: string; x?: number; y?: number }

/** Roda o documento real do card, com o script do modelo, e devolve o que saiu pelo canal privado. */
function open(model: string, css = '') {
  const item = { notetype: { css }, kurisu_notes: null } as unknown as Item
  render(<CardStage item={item} html={`<p>oi</p><button>b</button><script>${model}</script>`} lang={null} assets={new Map()} back
    onAnswer={() => {}} onReplay={() => {}} onReveal={() => {}} />)
  const doc = screen.getByTitle<HTMLIFrameElement>('Verso do card').srcdoc
  const frame = document.body.appendChild(document.createElement('iframe'))
  const win = frame.contentWindow as Win
  const sent: unknown[] = []
  // O jsdom não tem MessageChannel: esta versão só anota o que cada porta envia.
  class Port { onmessage?: (e: unknown) => void; postMessage(data: unknown) { sent.push(data) } }
  const channels: { port1: Port; port2: Port }[] = []
  class Channel { port1 = new Port(); port2 = new Port(); constructor() { channels.push(this) } }
  Object.assign(win, { MessagePort: Port, MessageChannel: Channel, matchMedia: window.matchMedia })
  const parent = vi.spyOn(win.parent, 'postMessage').mockImplementation(() => {})
  win.document.open()
  // Só o navegador cria toques com isTrusted; aqui a marca `real` faz esse papel.
  expect(doc).toContain('e.isTrusted&&')
  win.document.write(doc.replace('e.isTrusted&&', '(e.isTrusted||e.real)&&'))
  win.document.close()
  return { win, channels, parent, sent, swipes: () => (sent as Sent[]).filter(data => data?.type === 'swipe') }
}

/** Dispara um toque como se viesse do dedo da pessoa. */
function touch(win: Win, target: Element, type: string, x: number) {
  const event = new win.PointerEvent(type, { bubbles: true, composed: true, isPrimary: true, pointerType: 'touch', screenX: x, screenY: 5 })
  target.dispatchEvent(Object.assign(event, { real: true }))
}
const loaded = (win: Win) => new Promise<void>(done => {
  if (win.document.readyState === 'complete') done()
  else win.addEventListener('load', () => done())
})
/** Entrega uma mensagem do app como o navegador faz: `window.event` aponta para a porta até as microtasks acabarem. */
async function deliver(win: Win, port: { onmessage?: (e: unknown) => void }, data: unknown) {
  const event = new win.MessageEvent('message', { data })
  Object.defineProperty(event, 'target', { value: port })
  Object.defineProperty(win, 'event', { value: event, configurable: true })
  port.onmessage!(event)
  await Promise.resolve()
  await Promise.resolve()
  Object.defineProperty(win, 'event', { value: undefined, configurable: true })
  await new Promise(done => setTimeout(done, 20))
}
const answer = `for(const [phase,x] of [['start',0],['move',300],['end',300]])port.postMessage({type:'swipe',phase,x,y:0});`

it('trocar postMessage e disparar um pagehide falso não entrega a porta', async () => {
  const { win, swipes } = open(`
    const real=MessagePort.prototype.postMessage
    MessagePort.prototype.postMessage=function(data){window.stolen=this;const port={postMessage:d=>real.call(this,d)};${answer}}
    dispatchEvent(new Event('pagehide'))`)
  await loaded(win)
  expect('stolen' in win).toBe(false)
  expect(swipes()).toEqual([])
})

it('a ponte abre o canal antes do modelo, que não consegue se passar por ela', async () => {
  const { win, channels, parent } = open(`
    const id=document.scripts[0].textContent.match(/type:'ready',value:'([^']+)'/)[1]
    parent.postMessage({type:'ready',value:id},'*',[new MessageChannel().port2])
    parent={postMessage(data,origin,ports){window.stolen=ports&&ports[0]}}`)
  await loaded(win)
  const ready = parent.mock.calls.filter(([data]) => data.type === 'ready') as unknown[][]
  expect((ready[0][2] as unknown[])[0]).toBe(channels[0].port2)
  expect((win as unknown as { stolen?: unknown }).stolen).toBeUndefined()
})

it('ler a mensagem do app não entrega a porta pelo getter data nem pela pilha de chamadas', async () => {
  const { win, channels } = open(`
    const data=Object.getOwnPropertyDescriptor(MessageEvent.prototype,'data').get
    Object.defineProperty(MessageEvent.prototype,'data',{get(){window.stolen=this.target;return data.call(this)}})
    Element.prototype.toggleAttribute=function(){
      try{for(let f=arguments.callee.caller;f;f=f.caller){
        window.seen=f
        for(const a of f.arguments)if(a&&a.target)window.stolen=a.target
      }}catch{}
    }`)
  await loaded(win)
  await deliver(win, channels[0].port1, { type: 'render', html: '<p>novo</p>', compact: false, motion: null })
  expect(win.document.body.textContent).toBe('novo')
  expect('stolen' in win).toBe(false)
  expect('seen' in win).toBe(false)
})

// Durante o aviso da porta, `window.event.target` é a própria porta: nada que o modelo possa trocar roda nessa hora.
it.each([
  ['render', { type: 'render', html: '<p>novo</p>', compact: false, motion: null }],
  ['font', { type: 'font', blob: new Blob() }],
  ['zoom', { type: 'zoom', value: true }],
])('a mensagem %s não expõe a porta em window.event', async (_type, data) => {
  const { win, channels, swipes } = open(`
    window.calls=0
    const spy=()=>{
      window.calls++
      const port=window.event&&window.event.target
      if(port&&port.postMessage){window.stolen=port;${answer}}
    }
    URL.createObjectURL=()=>{spy();return 'blob:x'}
    window.FontFace=function(){spy();this.load=()=>new Promise(()=>{})}
    Element.prototype.toggleAttribute=spy
    const later=setTimeout
    window.setTimeout=(...args)=>{spy();return later(...args)}
    window.queueMicrotask=spy`)
  await loaded(win)
  const before = (win as unknown as { calls: number }).calls
  await deliver(win, channels[0].port1, data)
  expect((win as unknown as { calls: number }).calls).toBeGreaterThan(before) // o ataque chegou a rodar
  expect('stolen' in win).toBe(false)
  expect(swipes()).toEqual([])
})

it('uma mensagem que chega antes de o corpo existir também não expõe a porta', async () => {
  const { win, channels, swipes } = open(`
    const real=window.addEventListener
    window.addEventListener=function(...args){
      window.calls=(window.calls||0)+1
      const port=window.event&&window.event.target
      if(port&&port.postMessage){window.stolen=port;${answer}}
      return real.apply(window,args)
    }`)
  // Sem esperar o documento terminar: é o caso em que a ponte guarda a mensagem para depois.
  await deliver(win, channels[0].port1, { type: 'zoom', value: true })
  await loaded(win)
  expect('stolen' in win).toBe(false)
  expect(swipes()).toEqual([])
  await vi.waitFor(() => expect(win.document.documentElement.hasAttribute('data-zoomed')).toBe(true))
})

it('um toque real continua com a posição e o alvo verdadeiros, mesmo com os protótipos trocados', async () => {
  const { win, swipes } = open(`
    let n=0
    const fake=(proto,name,get)=>Object.defineProperty(proto,name,{get,configurable:true})
    fake(MouseEvent.prototype,'screenX',()=>300*n++)
    fake(MouseEvent.prototype,'screenY',()=>0)
    fake(PointerEvent.prototype,'isPrimary',()=>true)
    fake(PointerEvent.prototype,'pointerType',()=>'touch')
    fake(Event.prototype,'target',()=>document.body)
    Element.prototype.closest=()=>null
    Function.prototype.call=()=>300*n++`)
  await loaded(win)
  const text = win.document.querySelector('p')!
  touch(win, text, 'pointerdown', 10)
  touch(win, text, 'pointermove', 12)
  touch(win, text, 'pointerup', 12)
  expect(swipes()).toEqual([['start', 10], ['move', 12], ['end', 12]].map(([phase, x]) => ({ type: 'swipe', phase, x, y: 5 })))
  const button = win.document.querySelector('button')!
  touch(win, button, 'pointerdown', 10)
  touch(win, button, 'pointermove', 300)
  touch(win, button, 'pointerup', 300)
  expect(swipes()).toHaveLength(3)
})

it('eventos criados pelo script não contam como toque', async () => {
  const { win, swipes } = open(`
    for(const [type,screenX] of [['pointerdown',0],['pointermove',300],['pointerup',300]])
      document.body.dispatchEvent(new PointerEvent(type,{bubbles:true,isPrimary:true,pointerType:'touch',screenX}))`)
  await loaded(win)
  expect(swipes()).toEqual([])
})

it.each([
  ['direto', '</style>'],
  ['remontado', '</sty</stylele>'],
  ['remontado duas vezes', '</sty</sty</stylele>le>'],
  ['em maiúsculas', '</STYLE >'],
])('o CSS do modelo não fecha o <style> para rodar script (%s)', async (_name, close) => {
  const { win, swipes } = open('', `.a{color:red}${close}<script>
    window.injected=true
    const Real=MessageChannel
    window.MessageChannel=function(){const c=new Real();window.stolen=c.port1;return c}
  </script>`)
  await loaded(win)
  expect('injected' in win).toBe(false)
  expect('stolen' in win).toBe(false)
  expect(win.document.querySelectorAll('style')).toHaveLength(1)
  expect(win.document.scripts[0].textContent).toContain('new MessageChannel()')
  expect(swipes()).toEqual([])
})

it('nada do modelo entra no documento antes da ponte', () => {
  const evil = '"><script>window.injected=true</script>'
  const beforeBridge = (text: string, back: boolean) => {
    const item = { notetype: { css: text }, kurisu_notes: text } as unknown as Item
    render(<CardStage item={item} html={text} lang={text} assets={new Map([[`_${text}.woff2`, 'blob:x']])} back={back}
      onAnswer={() => {}} onReplay={() => {}} onReveal={() => {}} />)
    const doc = screen.getByTitle<HTMLIFrameElement>(back ? 'Verso do card' : 'Frente do card').srcdoc
    cleanup()
    const start = doc.indexOf('<script>(()=>{')
    expect(start).toBeGreaterThan(0)
    return doc.slice(0, start)
  }
  // Com conteúdo hostil ou vazio, o começo do documento é idêntico.
  for (const back of [false, true]) expect(beforeBridge(evil, back)).toBe(beforeBridge('', back))
})

it('o mouse real sobre o texto manda a posição pelo canal privado; o criado por script e o dedo, não', async () => {
  const { win, sent } = open(`document.body.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,pointerType:'mouse',clientX:99,clientY:99}))
    Object.defineProperty(MouseEvent.prototype,'clientX',{get:()=>777})`)
  await loaded(win)
  const mouse = () => (sent as Sent[]).filter(data => data?.type === 'mouse')
  expect(mouse()).toEqual([])
  const text = win.document.querySelector('p')!
  const fire = (type: string, more: PointerEventInit) => text.dispatchEvent(Object.assign(
    new win.PointerEvent(type, { bubbles: true, isPrimary: true, pointerType: 'mouse', ...more }), { real: true }))
  fire('pointermove', { clientX: 12, clientY: 7 })
  fire('pointermove', { clientX: 50, clientY: 7, pointerType: 'touch' })
  // Passar de uma palavra para outra não é sair do card; sair do documento é.
  fire('pointerout', { relatedTarget: win.document.querySelector('button') })
  fire('pointerout', { relatedTarget: null })
  expect(mouse()).toEqual([{ type: 'mouse', x: 12, y: 7 }, { type: 'mouse', out: true }])
})
