// Boletos que a pessoa já aceitou: até 3, os que vencem primeiro, com o PDF à mão na hora de pagar.
// Só aparece quando existe algum. Se a busca falhar, some: importar um arquivo não depende dela.

import { useState } from 'react'
import { fmtRelative } from '../../../design/core/format'
import { Button, SectionHeader } from '../../../design'
import { useNami } from '../context'
import { entradasApi, type Boleto } from '../entradasApi'
import { friendly } from '../lib/errors'
import { useLoad } from '../lib/useLoad'

export function SavedBoletos({ today }: { today: string }) {
  const nami = useNami()
  const { state } = useLoad(() => entradasApi.savedBoletos(), [nami.rev])
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  if (state.status !== 'ok' || state.data.items.length === 0) return null

  const open = async (b: Boleto) => {
    if (busy) return
    setBusy(b.id)
    setNote(null)
    try { await entradasApi.downloadPdf(b.id) }
    catch (e) { setNote(friendly(e, 'Não consegui abrir o PDF agora. Confira a internet e tente de novo.')) }
    finally { setBusy(null) }
  }

  return (
    <section aria-labelledby="nm-guardados">
      <SectionHeader title="Boletos guardados" id="nm-guardados" />
      <ul className="nm-inbox">
        {state.data.items.map((b) => (
          <li key={b.id} className="ds-card nm-pend">
            <p className="nm-pend-top"><b>{b.cobrador ?? 'Boleto'}</b><span className="nm-amt">{b.valor === null ? '' : nami.money(b.valor)}</span></p>
            <div className="nm-pend-mid">
              <span className="nm-note">{b.vencimento ? `Vence ${fmtRelative(b.vencimento, today)}` : 'Sem vencimento'}</span>
              {b.tem_pdf && <Button size="sm" icon="download" disabled={busy !== null} aria-label={`Baixar o PDF: ${b.cobrador ?? 'Boleto'}`} onClick={() => void open(b)}>{busy === b.id ? 'Baixando…' : 'Baixar o PDF'}</Button>}
            </div>
          </li>
        ))}
      </ul>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </section>
  )
}
