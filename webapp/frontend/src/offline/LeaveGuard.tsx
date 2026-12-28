// Sair com algo que só existe neste aparelho (spec 102, FR-017): enviar, voltar ou descartar. Descartar não tem volta.

import { Button } from '../design'

export type LeaveChoice = 'send' | 'back' | 'discard'

export function LeaveGuard({ left, busy, onChoose }: { left: number; busy: boolean; onChoose: (choice: LeaveChoice) => void }) {
  const offline = navigator.onLine === false
  return (
    <div className="ds-empty" role="alertdialog" aria-label="Antes de sair">
      <h3>{left === 1 ? '1 registro ainda não foi enviado' : `${left} registros ainda não foram enviados`}</h3>
      <p>{offline ? 'Sem internet agora. ' : ''}{left === 1 ? 'Ele só existe' : 'Eles só existem'} neste aparelho. Se você descartar, não dá para recuperar.</p>
      <div className="ofl-leave">
        <Button variant="primary" block disabled={busy} onClick={() => onChoose('send')}>{busy ? 'Enviando…' : 'Enviar e sair'}</Button>
        <Button block disabled={busy} onClick={() => onChoose('back')}>Voltar</Button>
        <Button variant="ghost" block disabled={busy} onClick={() => onChoose('discard')}>Descartar e sair</Button>
      </div>
    </div>
  )
}
