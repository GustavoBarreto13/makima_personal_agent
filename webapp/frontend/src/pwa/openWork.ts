// O que a pessoa tem aberto agora? Consultado antes de recarregar para uma versão nova (spec 093, história 3).
//
// Recarregar fecha formulários. O que já virou rascunho volta, mas nem todo campo guarda rascunho, então aqui vale o
// que foi digitado e continua na tela.

/** `writing` = há texto não salvo; `focus` = há uma sessão de foco em andamento. */
export type OpenWork = 'writing' | 'focus' | null

/** Editores longos (Caderno, diário) salvam sozinhos: parados há este tempo, já não há o que perder. */
const AUTOSAVE_MS = 60_000
/** Espera pelas outras janelas. Todas ficam no mesmo computador, então a resposta é quase imediata. */
const OTHERS_MS = 250

/** Campos em que a pessoa digitou → quando foi a última letra. */
const typed = new Map<HTMLElement, number>()
let channel: BroadcastChannel | null = null

/** Há texto digitado e ainda na tela desta janela? */
export function isWriting(now = Date.now()): boolean {
  for (const [el, at] of typed) {
    if (!el.isConnected) { typed.delete(el); continue } // o formulário foi salvo ou fechado
    if (el.isContentEditable) {
      if (now - at < AUTOSAVE_MS) return true
    } else if ((el as HTMLInputElement).value?.trim()) return true
  }
  return false
}

/** Pergunta às outras janelas da Makima, porque uma versão nova recarrega todas juntas. */
function othersWriting(): Promise<boolean> {
  if (!channel) return Promise.resolve(false)
  const ask = channel
  return new Promise((resolve) => {
    const end = (answer: boolean) => { ask.removeEventListener('message', onMessage); clearTimeout(timer); resolve(answer) }
    const onMessage = (e: MessageEvent) => { if (e.data === 'writing') end(true) }
    const timer = setTimeout(() => end(false), OTHERS_MS)
    ask.addEventListener('message', onMessage)
    ask.postMessage('ask')
  })
}

/** Começa a observar a digitação e a responder às outras janelas. Chamado uma vez, na abertura. */
export function watchOpenWork(): void {
  document.addEventListener('input', (e) => {
    const el = e.target
    if (!(el instanceof HTMLElement)) return
    // Busca, listas e botões de ligar não guardam nada que se perca
    if (el.isContentEditable || el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && !['search', 'checkbox', 'radio', 'range'].includes(el.type))) typed.set(el, Date.now())
  }, true)
  if (typeof BroadcastChannel === 'undefined') return
  channel = new BroadcastChannel('makima-open-work')
  channel.addEventListener('message', (e) => { if (e.data === 'ask' && isWriting()) channel?.postMessage('writing') })
}

/** O que seria interrompido por uma recarga agora. `focusActive` pergunta ao servidor se há foco em andamento. */
export async function openWork(focusActive: () => Promise<boolean>): Promise<OpenWork> {
  if (isWriting() || (await othersWriting())) return 'writing'
  // Sem resposta do servidor, segue: a sessão de foco fica guardada lá e continua depois da recarga
  return (await focusActive().catch(() => false)) ? 'focus' : null
}
