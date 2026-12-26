// Telas "conectando" e "sem conexão". Quem confere o servidor é o programa (src-tauri/src/startup.rs);
// quando dá certo, ele troca esta página pelo site.

const pedir = window.__TAURI_INTERNALS__.invoke
const el = (id) => document.getElementById(id)

// Um texto para cada motivo: o que aconteceu e o que fazer
const TEXTOS = {
  'sem-conexao': ['Sem conexão', 'Não consegui chegar até a Makima. Confira a internet e tente de novo.'],
  demorou: ['A resposta demorou', 'A conexão está lenta ou a Makima está ocupada. Tente de novo em instantes.'],
  servidor: ['A Makima não respondeu bem', 'O servidor pode estar reiniciando. Tente de novo em alguns minutos.'],
}

let tentando = false

function mostrar(falha) {
  el('conectando').hidden = falha
  el('falha').hidden = !falha
}

async function conectar() {
  if (tentando) return // clique duplo não vira dois pedidos
  tentando = true
  mostrar(false)
  try {
    await pedir('connect')
  } catch (erro) {
    const codigo = TEXTOS[erro?.code] ? erro.code : 'servidor'
    const [titulo, explicacao] = TEXTOS[codigo]
    el('titulo').textContent = titulo
    el('explicacao').textContent = explicacao
    const info = await pedir('desktop_info').catch(() => null)
    el('detalhe').textContent = [
      `Código: ${codigo}${erro?.status ? ` ${erro.status}` : ''}`,
      `Programa: ${info?.version ?? 'versão desconhecida'}`,
      `Horário: ${new Date().toLocaleTimeString('pt-BR')}`,
    ].join(' · ')
    mostrar(true)
    el('titulo').focus() // o leitor de tela lê o motivo; Tab leva ao botão
  }
  tentando = false
}

el('tentar').addEventListener('click', conectar)
// Quando a internet volta, tenta sozinho
window.addEventListener('online', () => {
  if (!el('falha').hidden) conectar()
})
conectar()
