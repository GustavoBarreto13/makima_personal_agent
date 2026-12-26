// Personagem na tela: clicar conversa, arrastar muda de lugar. Quem obedece é src-tauri/src/character.rs.

const pedir = (comando) => window.__TAURI_INTERNALS__.invoke(comando)
const abrir = document.getElementById('abrir')

/** Onde o botão do mouse desceu. Sair 5 pixels dali é arrastar, e não clicar. */
let inicio = null
/** Depois de arrastar, o navegador ainda pode mandar um clique, que não vale. */
let arrastou = false
abrir.addEventListener('pointerdown', (e) => { if (e.button === 0) inicio = { x: e.screenX, y: e.screenY } })
abrir.addEventListener('pointermove', (e) => {
  if (!inicio || Math.hypot(e.screenX - inicio.x, e.screenY - inicio.y) < 5) return
  inicio = null
  arrastou = true
  pedir('character_drag')
})
abrir.addEventListener('click', () => { if (!arrastou) pedir('character_open'); arrastou = false; inicio = null })
// O arrastar engole o "soltar"; voltar com o mouse zera a marca para o próximo clique valer
abrir.addEventListener('pointerenter', () => { arrastou = false; inicio = null })

document.getElementById('esconder').addEventListener('click', () => pedir('character_hide'))
