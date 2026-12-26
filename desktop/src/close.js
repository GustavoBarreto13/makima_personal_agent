// Pergunta mostrada ao fechar a janela principal. Quem aplica a resposta é src-tauri/src/tray.rs.

const responder = (choice) =>
  window.__TAURI_INTERNALS__.invoke('close_choice', { choice, remember: document.getElementById('lembrar').checked })

document.getElementById('tray').addEventListener('click', () => responder('tray'))
document.getElementById('quit').addEventListener('click', () => responder('quit'))
// Esc desiste de fechar: a Makima continua aberta como estava
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') responder('cancel') })
