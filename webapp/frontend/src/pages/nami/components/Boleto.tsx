// Um boleto que chegou por e-mail, na caixa "Pra conferir". Nada é guardado nem lembrado antes do toque em
// "Criar lembrete"; o que a Nami não conseguiu ler fica em branco para a pessoa completar.

import { useEffect, useState } from 'react'
import { fmtRelative } from '../../../design/core/format'
import { Button, Chip, DatePicker, Field, Input, MoneyInput } from '../../../design'
import { useNami } from '../context'
import { entradasApi, type Boleto as BoletoData, type BoletoPatch } from '../entradasApi'
import { friendly } from '../lib/errors'

const OFFLINE = 'Não consegui enviar agora. Nada se perdeu: confira a internet e tente de novo.'

/** O que o formulário mostra ao abrir. */
const draftOf = (b: BoletoData) => ({ cobrador: b.cobrador ?? '', valor: b.valor, vencimento: b.vencimento ?? '' })

/** `drive`: a pasta do Drive está ligada? Sem ela, não se fala em Drive antes da hora. */
export function Boleto({ boleto, today, drive, onDone }: { boleto: BoletoData; today: string; drive: boolean; onDone: () => void }) {
  const nami = useNami()
  const [b, setB] = useState(boleto)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [form, setForm] = useState(false)
  const [draft, setDraft] = useState(draftOf(boleto))
  // A lista foi buscada de novo (um Desfazer, por exemplo): vale o que o servidor diz. O que está sendo digitado fica.
  useEffect(() => { setB(boleto) }, [boleto])
  const name = b.cobrador ?? 'Boleto'

  /** Uma ação por vez; a falha aparece na própria linha e o que foi digitado continua aqui. */
  const act = async (work: () => Promise<void>) => {
    if (busy) return
    setBusy(true)
    setNote(null)
    try { await work() } catch (e) { setNote(friendly(e, OFFLINE)) } finally { setBusy(false) }
  }

  const edit = async (patch: BoletoPatch, message: string) => {
    const { item, antes } = await entradasApi.editBoleto(b.id, patch)
    setB(item)
    if (Object.keys(antes).length > 0) nami.offerUndo(message, { type: 'boleto-edit', id: b.id, patch: antes })
    nami.reload()
  }

  const openForm = () => { setDraft(draftOf(b)); setForm(true) }

  const save = () => act(async () => {
    const patch: BoletoPatch = {}
    if (draft.cobrador.trim() && draft.cobrador.trim() !== b.cobrador) patch.cobrador = draft.cobrador.trim()
    if (draft.valor && draft.valor !== b.valor) patch.valor = draft.valor
    if (draft.vencimento && draft.vencimento !== b.vencimento) patch.vencimento = draft.vencimento
    if (!b.vencimento && !patch.vencimento) { setNote('Falta dizer quando vence.'); return }
    if (Object.keys(patch).length > 0) await edit(patch, `Corrigido: ${patch.cobrador ?? name}`)
    setForm(false)
  })

  const finish = (message: string, token: string) => {
    onDone()
    nami.offerUndo(message, { type: 'boleto', token })
    nami.reload()
  }
  const accept = () => act(async () => { const r = await entradasApi.acceptBoleto(b.id); finish(r.message, r.undo_id) })
  const ignore = () => act(async () => { const r = await entradasApi.ignoreBoleto(b.id); finish(`Ignorado: ${name}`, r.undo_id) })

  return (
    <li className="ds-card nm-pend" aria-busy={busy || undefined}>
      <p className="nm-pend-top"><b>{name}</b><span className="nm-amt">{b.valor === null ? 'sem valor' : nami.money(b.valor)}</span></p>
      <div className="nm-pend-mid">
        <span className="nm-note">Boleto do e-mail · {b.vencimento ? `vence ${fmtRelative(b.vencimento, today)}` : 'não achei o vencimento'}</span>
        {!form && b.vencimento && <Chip className="ds-dim" aria-label={`Corrigir ${name}`} aria-pressed={undefined} disabled={busy} onClick={openForm}>corrigir</Chip>}
      </div>
      {form ? (
        <form className="nm-pend-panel" noValidate onSubmit={(e) => { e.preventDefault(); void save() }}>
          <Field label="Quem cobra">{(a) => <Input {...a} value={draft.cobrador} maxLength={80} autoComplete="off" onChange={(e) => setDraft({ ...draft, cobrador: e.target.value })} />}</Field>
          <Field label="Valor">{(a) => <MoneyInput {...a} value={draft.valor} onChange={(valor) => setDraft({ ...draft, valor })} />}</Field>
          <Field label="Vence em">{(a) => <DatePicker {...a} value={draft.vencimento} onChange={(v) => setDraft({ ...draft, vencimento: v ?? '' })} />}</Field>
          <div className="nm-two">
            <Button type="submit" variant="primary" disabled={busy} aria-label={`Salvar: ${name}`}>{busy ? 'Salvando…' : 'Salvar'}</Button>
            <Button disabled={busy} onClick={() => { setNote(null); setForm(false) }}>Voltar</Button>
          </div>
        </form>
      ) : (
        <>
          {b.conta_fixa && <p className="nm-dup">É a sua conta {b.conta_fixa.name}. Só o valor deste mês muda, sem outro lembrete.</p>}
          {b.tem_pdf && (b.saude === 'duvida' || (b.saude === 'nao' && drive)) && (
            <div className="nm-pend-mid">
              <span className="nm-note">{b.saude === 'nao' ? 'O PDF pode ir para a sua pasta do Drive.' : b.aviso}</span>
              <Chip className="ds-dim" aria-pressed={undefined} disabled={busy} onClick={() => void act(() => edit({ saude: b.saude === 'nao' ? 'sim' : 'nao' }, b.saude === 'nao' ? `É de saúde: ${name}` : `Não é de saúde: ${name}`))}>
                {b.saude === 'nao' ? 'é de saúde' : 'não é de saúde'}
              </Chip>
            </div>
          )}
          {b.saude === 'sim' && b.aviso && <p className="nm-note">{b.aviso}</p>}
          <div className="nm-two">
            {/* Sem vencimento não há como lembrar: primeiro completa. */}
            {!b.vencimento ? <Button variant="primary" disabled={busy} aria-label={`Completar: ${name}`} onClick={openForm}>Completar</Button> : <Button variant="primary" disabled={busy} aria-label={`${b.conta_fixa ? 'Usar este valor' : 'Criar lembrete'}: ${name}`} onClick={() => void accept()}>
              {busy ? 'Enviando…' : b.conta_fixa ? 'Usar este valor' : 'Criar lembrete'}
            </Button>}
            <Button disabled={busy} aria-label={`Ignorar: ${name}`} onClick={() => void ignore()}>Ignorar</Button>
          </div>
        </>
      )}
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </li>
  )
}
