// Botão "voltar" do Android.
//
// Sem tratamento, o voltar fecha o app inteiro mesmo com um modal aberto. Aqui seguimos o
// comportamento esperado de um app Android: fecha o que está por cima → volta de tela → minimiza.

import { topLayer } from '../design/headless/overlay'

/** O que fazer quando o usuário aperta "voltar". */
export type BackAction = 'close-overlay' | 'history-back' | 'minimize'

/**
 * Decide a ação do botão voltar.
 *
 * @param s.overlayOpen - Há modal/gaveta/paleta aberta (elemento com `aria-modal="true"`)?
 * @param s.canGoBack - O histórico do navegador tem para onde voltar?
 */
export function decideBack(s: { overlayOpen: boolean; canGoBack: boolean }): BackAction {
  if (s.overlayOpen) return 'close-overlay'
  if (s.canGoBack) return 'history-back'
  return 'minimize'
}

/** Existe alguma camada sobreposta aberta? Todas as do Design System usam `aria-modal="true"`, menos a gaveta. */
export function hasOpenOverlay(doc: Document = document): boolean {
  return topLayer(doc) !== null
}

/**
 * Fecha a camada do topo simulando a tecla Esc a partir dela. Janelas e painéis escutam o Esc no documento, e a paleta
 * de comandos escuta nela mesma: saindo da camada, a tecla chega aos dois. Com o teclado aberto, o próprio Android usa
 * o primeiro Voltar para fechá-lo e nem avisa o app; por isso a ordem é teclado, camada e só depois a tela.
 */
export function closeTopOverlay(doc: Document = document): void {
  ;(topLayer(doc) ?? doc).dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
}
