// Tela de bloqueio. Quem confere a identidade é o programa (src-tauri/src/lock.rs); quando dá certo, ele
// fecha esta janela e mostra a Makima do jeito que estava.

const pedir = window.__TAURI_INTERNALS__.invoke
const el = (id) => document.getElementById(id)

const ERROS = {
  tentativas: 'O Windows não reconheceu. Espere um pouco e tente de novo.',
  ocupado: 'O leitor está ocupado. Tente de novo em instantes.',
  cancelado: 'A identificação não foi concluída. Tente de novo.',
  expirou: 'O tempo acabou. Tente de novo.',
  negado: 'Esta conta não tem acesso à Makima.',
  'sem-conexao': 'Sem conexão com a Makima. Confira a internet e tente de novo.',
}

let hello = true
const convite = () =>
  hello ? 'Use o PIN, a digital ou o rosto do Windows.' : 'Confirme sua conta do Google no navegador.'

async function desbloquear() {
  el('desbloquear').disabled = true
  el('cancelar').hidden = hello // o Windows Hello tem o próprio botão de cancelar
  el('texto').textContent = hello ? 'Confirme no Windows.' : 'Continue no navegador que se abriu.'
  try {
    await pedir('unlock')
    return // esta janela vai fechar
  } catch (erro) {
    // Desistir não é erro: a tela só volta ao começo
    el('texto').textContent =
      erro?.code === 'desistiu' ? convite() : ERROS[erro?.code] ?? 'Não foi possível confirmar. Tente de novo.'
  }
  el('cancelar').hidden = true
  el('desbloquear').disabled = false
  el('desbloquear').focus()
}

el('desbloquear').addEventListener('click', desbloquear)
el('cancelar').addEventListener('click', () => pedir('cancel_unlock'))
pedir('lock_info')
  .then((info) => { hello = info.hello })
  .catch(() => {}) // sem resposta, vale o texto do Windows Hello
  .finally(() => { el('texto').textContent = convite() })
