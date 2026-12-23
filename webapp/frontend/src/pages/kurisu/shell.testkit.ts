// Ajuste comum dos testes que montam o Caderno inteiro (importar basta).
// O prazo padrão de cada espera é 1 s, menos do que montar o app leva com a suíte toda disputando o processador: a espera
// vencia antes de a tela existir. Uma espera termina assim que a condição vale, então o teste que passa não fica mais lento.
import { cleanup, configure, waitFor } from '@testing-library/react'
import { beforeEach, vi } from 'vitest'

configure({ asyncUtilTimeout: 4000 })
// Cada teste daqui monta o app inteiro. Dividindo o processador com a suíte, o mesmo trabalho leva várias vezes mais relógio.
vi.setConfig({ testTimeout: 15000 })

/**
 * Monta o app uma vez antes do primeiro teste do arquivo. A primeira montagem custa várias vezes as outras (o Node ainda
 * está compilando o app e o editor), e esse preço caía no prazo do primeiro teste. Chamar depois do `beforeEach` que
 * prepara o servidor falso; o que a montagem deixou guardado ou contado é desfeito.
 */
export function warmShell(mount: () => unknown): void {
  let warm = false
  beforeEach(async () => {
    if (warm) return
    warm = true
    const before = { ...localStorage }
    mount()
    await waitFor(() => { if (!document.querySelector('.cm-editor')) throw new Error('O editor ainda não apareceu.') }, { timeout: 25000 })
    cleanup()
    localStorage.clear()
    for (const [key, value] of Object.entries(before)) localStorage.setItem(key, String(value))
    sessionStorage.clear()
    vi.clearAllMocks()
  }, 30000)
}
