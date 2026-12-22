/**
 * Avisa quando o tema (claro/escuro) muda, no sistema ou no botão do app.
 * Serve a quem copia cores para fora do CSS, como o iframe do card e o canvas do áudio.
 * Devolve a função que encerra a observação.
 */
export function watchTheme(el: Element, onChange: () => void) {
  const scheme = window.matchMedia?.('(prefers-color-scheme: dark)')
  scheme?.addEventListener?.('change', onChange)
  // O tema escolhido fica no atributo data-ds-theme, na página inteira ou só na casca do app.
  const observer = new MutationObserver(onChange)
  const options = { attributes: true, attributeFilter: ['data-ds-theme'] }
  observer.observe(document.documentElement, options)
  const app = el.closest('.ds-app')
  if (app) observer.observe(app, options)
  // Um trecho com tema próprio (a prévia do editor) também avisa quando muda.
  const scope = el.closest('[data-ds-theme]')
  if (scope) observer.observe(scope, options)
  return () => {
    scheme?.removeEventListener?.('change', onChange)
    observer.disconnect()
  }
}
