// Importar a fatura do cartão ou o extrato da conta (Excel, PDF, CSV, OFX ou foto). Um passo por vez: escolher o arquivo e de onde ele é,
// ver o que vai acontecer e só então confirmar. Nada vira gasto aqui: tudo vai para "Pra conferir".

import { useRef, useState } from 'react'
import { fmtRelative, todayISO } from '../../../design/core/format'
import { Button, Field, Page, SectionHeader, Select } from '../../../design'
import { SavedBoletos } from '../components/SavedBoletos'
import { useNami } from '../context'
import { entradasApi, type ImportResult } from '../entradasApi'
import { friendly } from '../lib/errors'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** "12 novas, 30 já estavam" e, só quando houver, as que pedem uma resposta. */
export const summary = (r: ImportResult) => [
  plural(r.novas, 'nova', 'novas'),
  r.ja_estavam > 0 && plural(r.ja_estavam, 'já estava', 'já estavam'),
  r.talvez > 0 && plural(r.talvez, 'talvez seja repetida', 'talvez sejam repetidas'),
].filter(Boolean).join(', ')

const OUT: Record<keyof ImportResult['fora_motivos'], [string, string]> = {
  fatura: ['pagamento de fatura sem cartão na Nami', 'pagamentos de fatura sem cartão na Nami'],
  no_saldo: ['pagamento que já estava no seu saldo', 'pagamentos que já estavam no seu saldo'], propria: ['transferência sua', 'transferências suas'], saldo: ['linha de saldo', 'linhas de saldo'],
  futura: ['parcela das próximas faturas', 'parcelas das próximas faturas'],
  registrada: ['transferência que já está na Nami', 'transferências que já estão na Nami'], ilegivel: ['linha que não entendi', 'linhas que não entendi'],
}
/** "2 pagamentos da fatura, 1 linha de saldo": por que cada linha não entrou. */
export const leftOut = (r: Pick<ImportResult, 'fora_motivos'>) =>
  (Object.keys(OUT) as (keyof typeof OUT)[]).filter((k) => r.fora_motivos[k]).map((k) => plural(r.fora_motivos[k]!, ...OUT[k])).join(', ')

/** O que acontece com os pagamentos da fatura; null quando o arquivo não traz nenhum novo. */
export const payments = ({ pagamentos: p }: Pick<ImportResult, 'pagamentos'>, money: (v: number) => string) => {
  if (p.quantos === 0) return null
  const from = p.conta ? `, saindo de ${p.conta}` : ''
  // Fatura de antes da Nami: o dinheiro saiu da conta, mas a dívida que ele pagou nunca esteve aqui.
  const old = p.abateu < p.total ? ` ${p.abateu > 0 ? `Só ${money(p.abateu)} abatem a dívida do cartão` : 'A dívida do cartão não muda'}: o resto pagou uma fatura de antes da Nami.` : ''
  return `${plural(p.quantos, 'pagamento da fatura', 'pagamentos da fatura')}: ${money(p.total)}${from}. Não conta como gasto.${p.abateu > 0 ? old : old.replace('o resto pagou', 'ele pagou')}`
}

/** Compra internacional que já veio pelo e-mail: fica uma só, com o valor que o banco cobrou. Null quando não há nenhuma. */
export const corrected = ({ corrigidas: c }: Pick<ImportResult, 'corrigidas'>, money: (v: number) => string) => c.length === 0 ? null
  : `${plural(c.length, 'compra que veio do e-mail fica', 'compras que vieram do e-mail ficam')} com o valor da fatura: ${c.map((x) => `${x.nome ?? 'sem nome'}, de ${money(x.antes)} para ${money(x.depois)}`).join('; ')}.`

/** Tipos que o seletor mostra. A extensão e o tipo vão juntos porque o celular costuma olhar só o tipo. */
const ACCEPT = '.xlsx,.pdf,.csv,.ofx,.txt,.jpg,.jpeg,.png,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/pdf,text/csv,image/jpeg,image/png'

export function Import() {
  const nami = useNami()
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [source, setSource] = useState('')
  const [preview, setPreview] = useState<ImportResult | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const today = todayISO()

  const options = [
    ...nami.cards.map((c) => ({ value: `card_id:${c.id}`, label: `Fatura ${c.name}` })),
    ...nami.accounts.map((a) => ({ value: `account_id:${a.id}`, label: `Extrato ${a.name}` })),
  ]
  // Com uma opção só, não há o que perguntar.
  const from = source || (options.length === 1 ? options[0].value : '')

  /** Trocar o arquivo ou a origem invalida a prévia: os números eram de outra coisa. */
  const restart = () => { setPreview(null); setDone(null); setNote(null) }

  const send = async (gravar: boolean) => {
    if (!file || !from || busy) return
    setBusy(true)
    setNote(null)
    try {
      const cut = from.indexOf(':')
      const r = await entradasApi.importar(file, { [from.slice(0, cut)]: from.slice(cut + 1) }, gravar)
      if (!gravar) { setPreview(r); return }
      const paid = r.pagamentos.quantos > 0 ? plural(r.pagamentos.quantos, 'pagamento registrado', 'pagamentos registrados') : ''
      const fixed = r.corrigidas.length > 0 ? plural(r.corrigidas.length, 'valor corrigido', 'valores corrigidos') : ''
      const extra = [paid, fixed].filter(Boolean).join(', ')
      setDone(r.novas + r.talvez > 0 ? `Pronto: ${summary(r)}${extra && `, ${extra}`}. Confira quando der.` : extra ? `Pronto: ${extra}.` : 'Tudo isso já estava na Nami.')
      setPreview(null)
      setFile(null)
      if (input.current) input.current.value = ''
      if (r.undo_token) nami.offerUndo(`Importado: ${r.novas + r.talvez > 0 || !extra ? summary(r) : extra}`, { type: 'entrada', token: r.undo_token })
      nami.reload()
    } catch (e) {
      setNote(friendly(e, 'Não consegui ler o arquivo agora. Nada foi gravado: confira a internet e tente de novo.'))
    } finally { setBusy(false) }
  }

  const noNew = preview !== null && preview.novas + preview.talvez === 0
  const paying = preview && payments(preview, nami.money)
  const fixing = preview && corrected(preview, nami.money)
  const nothing = noNew && !paying && !fixing

  return (
    <Page>
      <SectionHeader title="Importar fatura ou extrato" />
      <div className="ds-card nm-pend nm-import">
        <p className="nm-note">No app do banco, baixe a fatura ou o extrato. Serve Excel, PDF, CSV, OFX ou foto. Aqui nada vira gasto sozinho: você confere depois.</p>
        <p className="nm-note">Quando a leitura comum não basta, a IA do Google lê o arquivo. Pode levar um minutinho.</p>
        <input ref={input} type="file" accept={ACCEPT} hidden aria-label="Arquivo do banco" onChange={(e) => { setFile(e.target.files?.[0] ?? null); restart() }} />
        <Button icon="import" disabled={busy} onClick={() => input.current?.click()}>{file ? 'Trocar o arquivo' : 'Escolher o arquivo'}</Button>
        {file && <p className="nm-dup">{file.name}</p>}
        {file && options.length > 1 && (
          <Field label="De onde é?">
            {(a) => (
              <Select {...a} value={source} disabled={busy} onChange={(e) => { setSource(e.target.value); restart() }}>
                <option value="" disabled>Escolha</option>
                {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            )}
          </Field>
        )}
        {options.length === 0 && (
          <>
            <p className="nm-note">Antes, diga de onde é o arquivo.</p>
            <div className="nm-pend-more"><Button onClick={() => nami.goto('cards')}>Cadastrar cartão</Button><Button onClick={() => nami.goto('accounts')}>Cadastrar conta</Button></div>
          </>
        )}
        {file && from && !preview && <Button variant="primary" disabled={busy} onClick={() => void send(false)}>{busy ? 'Lendo…' : 'Ver o que vai entrar'}</Button>}
        {note && <p className="nm-pend-note" role="alert">{note}</p>}
        {done && (
          <div role="status" className="nm-pend-mid">
            <span>{done}</span>
            <Button variant="primary" onClick={() => nami.goto('home')}>Ir para Pra conferir</Button>
          </div>
        )}
      </div>

      {preview && (
        <section className="ds-card nm-pend nm-import" aria-label="O que vai entrar">
          <p className="nm-pend-top" role="status"><b>{noNew ? (paying || fixing ? 'Nenhuma compra nova.' : 'Tudo isso já estava na Nami.') : summary(preview)}</b></p>
          {preview.aviso && !nothing && <p className="nm-dup">{preview.aviso}</p>}
          {preview.amostra.map((l, i) => (
            <p key={i} className="nm-pend-top nm-sample"><span>{l.nome ?? 'Sem nome'} <span className="nm-note">{fmtRelative(l.data, today)}</span></span><span className={l.kind === 'gasto' ? 'nm-amt' : 'nm-amt nm-in'}>{l.kind === 'gasto' ? '' : '+ '}{nami.money(l.valor)}</span></p>
          ))}
          {preview.novas + preview.talvez > preview.amostra.length && <p className="nm-note">e mais {preview.novas + preview.talvez - preview.amostra.length}</p>}
          {paying && <p className="nm-dup">{paying}</p>}
          {fixing && <p className="nm-dup">{fixing}</p>}
          {preview.fora > 0 && <p className="nm-note">{plural(preview.fora, 'linha fica de fora', 'linhas ficam de fora')}: {leftOut(preview)}.</p>}
          <div className="nm-two">
            {!nothing && <Button variant="primary" disabled={busy} onClick={() => void send(true)}>{busy ? 'Importando…' : noNew ? 'Registrar' : 'Pôr em Pra conferir'}</Button>}
            <Button disabled={busy} onClick={() => { setFile(null); if (input.current) input.current.value = ''; restart() }}>{nothing ? 'Escolher outro' : 'Cancelar'}</Button>
          </div>
        </section>
      )}
      <SavedBoletos today={today} />
    </Page>
  )
}
