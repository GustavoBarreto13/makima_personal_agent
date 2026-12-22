// Ajudas da "carta para mim no futuro": contas de data, o aviso de que uma carta mudou e o "Desfazer"
// que não se perde quando a internet falha.

import { toast } from '../../../design'
import { ApiError } from '../../../lib/api'

/** Nome do evento do navegador que avisa: "alguma carta mudou, busque de novo". */
export const LETTERS_CHANGED = 'violet:letters-changed'

// Um evento do navegador alcança a tela que estiver aberta agora, mesmo que o botão "Desfazer"
// tenha sido criado por uma tela que já foi fechada.
export const notifyLettersChanged = () => { window.dispatchEvent(new Event(LETTERS_CHANGED)) }

/**
 * Soma meses a uma data "AAAA-MM-DD".
 * Se o mês de chegada for mais curto, fica no último dia dele (31/08 + 1 mês = 30/09).
 */
export function addMonthsISO(iso: string, months: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  // Dia 0 do mês seguinte = último dia do mês de chegada.
  const last = new Date(y, m - 1 + months + 1, 0)
  // Partes locais da data: toISOString() viraria o dia por causa do fuso.
  const month = String(last.getMonth() + 1).padStart(2, '0')
  const day = String(Math.min(d, last.getDate())).padStart(2, '0')
  return `${last.getFullYear()}-${month}-${day}`
}

/** "2026-09-30" → "30/09/2026" (com o ano, porque a entrega pode ser só no ano que vem). */
export const fmtDayFull = (iso: string) => iso.slice(0, 10).split('-').reverse().join('/')

/**
 * Mostra um toast com "Desfazer" e cuida da falha: se foi a rede, oferece o Desfazer de novo;
 * se o servidor recusou (ex.: passaram os 10 minutos), só explica o motivo.
 */
export function offerUndo(message: string, undo: () => Promise<unknown>, done: string, failed = 'Não consegui desfazer.'): void {
  const run = async () => {
    try {
      await undo()
      notifyLettersChanged()
      toast(done, { tone: 'success' })
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) toast(e.message, { tone: 'error' })
      else offerUndo(failed, undo, done, failed)
    }
  }
  toast(message, { undo: () => { void run() } })
}
