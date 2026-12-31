// Começo em 3 passos: quanto entra, contas fixas, cartão. Um passo por tela, com "Pular por agora" e "Voltar".
// Nada é gravado até o fim; no fim vai tudo de uma vez, com Desfazer. O que foi digitado fica guardado na aba:
// não se perde ao voltar, ao recarregar a página nem se o envio falhar.

import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Button, Chip, Field, IconButton, Input, MoneyInput, Page } from '../../../design'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { readSession, writeSession } from '../lib/session'
import { digits, EMPTY_CARD, EMPTY_DRAFT, stepErrors, toBody, withSuggestions, type BillDraft, type CardDraft, type SetupDraft } from '../lib/setup'
import { namiApi } from '../namiApi'
import { BusinessDayHint, DayRule } from './BusinessDay'

const KEY = 'nami:comeco'
const STEPS = [
  { title: 'Quanto entra por mês?', hint: 'Pode ser aproximado.' },
  { title: 'Quais contas são fixas?', hint: 'Toque nas suas e ponha um valor aproximado. Dá para corrigir quando a conta chegar.' },
  { title: 'Qual cartão você usa?', hint: 'O final ajuda a reconhecer as compras.' },
]
const LAST = STEPS.length - 1

/** `onDone` diz se algo foi gravado (`false` = pulou tudo).
 *  `onClose` só existe quando a pessoa abriu o assistente por conta própria (dá para sair sem gravar). */
export function SetupWizard({ onDone, onClose }: { onDone: (saved: boolean) => void; onClose?: () => void }) {
  const nami = useNami()
  const [d, setD] = useState<SetupDraft>(() => ({ ...EMPTY_DRAFT, ...readSession<Partial<SetupDraft>>(KEY, {}) }))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [suggest, setSuggest] = useState<'loading' | 'ok' | 'error'>('loading')
  const [tries, setTries] = useState(0)
  const [failure, setFailure] = useState('')
  const [saving, setSaving] = useState(false)
  const sending = useRef(false)   // trava na hora: toque duplo não cria tudo em dobro
  const heading = useRef<HTMLHeadingElement>(null)
  const form = useRef<HTMLFormElement>(null)

  useEffect(() => writeSession(KEY, d), [d])
  useEffect(() => {
    let live = true
    setSuggest('loading')
    namiApi.getSetup().then((info) => { if (live) { setD((c) => withSuggestions(c, info)); setSuggest('ok') } }).catch(() => { if (live) setSuggest('error') })
    return () => { live = false }
  }, [tries])

  // Ao trocar de passo, o foco vai para a pergunta nova (leitor de tela lê, teclado continua dali).
  const shown = useRef(d.step) // passo já na tela: o título só recebe o foco quando o passo muda, nunca ao aparecer
  useEffect(() => { if (shown.current !== d.step) { shown.current = d.step; heading.current?.focus() } }, [d.step])
  // Com erro, o foco vai para o primeiro campo que falta.
  useEffect(() => { if (Object.keys(errors).length > 0) form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus() }, [errors])

  const set = (patch: Partial<SetupDraft>) => { setD((c) => ({ ...c, ...patch })); setErrors({}); setFailure('') }
  const setBill = (key: string, patch: Partial<BillDraft>) => set({ bills: d.bills.map((b) => (b.key === key ? { ...b, ...patch } : b)) })
  const setCard = (i: number, patch: Partial<CardDraft>) => set({ cards: d.cards.map((c, n) => (n === i ? { ...c, ...patch } : c)) })
  const addBill = () => set({ bills: [...d.bills, { key: `outra-${Date.now()}`, name: '', categoria: 'Moradia', on: true, custom: true, valor: null, dia: '', aproximado: true }] })

  /** Grava tudo de uma vez. Se tudo foi pulado, só diz ao servidor para não mostrar o assistente de novo. */
  const finish = async (final: SetupDraft) => {
    if (sending.current) return
    sending.current = true
    setSaving(true)
    setFailure('')
    try {
      const body = toBody(final)
      const { undo_token } = body ? await namiApi.saveSetup(body) : await namiApi.skipSetup()
      // Se desfizer, recomeça do passo 1 com tudo preenchido. Grava aqui mesmo, sem esperar o efeito lá de cima:
      // o assistente pode sair da tela logo a seguir, e um efeito de componente que saiu não roda.
      const again = { ...final, step: 0 }
      setD(again)
      writeSession(KEY, again)
      nami.offerUndo(body ? 'Tudo pronto' : 'Começo pulado', { type: 'setup', token: undo_token })
      nami.reload()
      onDone(body !== null)
    } catch (e) {
      setFailure(friendly(e, 'Não consegui salvar agora. Tudo que você digitou continua aqui: confira a internet e tente de novo.'))
    } finally {
      sending.current = false
      setSaving(false)
    }
  }

  const advance = (skip: boolean) => {
    if (sending.current) return
    if (!skip) {
      const found = stepErrors(d, d.step)
      if (Object.keys(found).length > 0) { setErrors(found); return }
    }
    const next = { ...d, skipped: d.skipped.map((s, i) => (i === d.step ? skip : s)) }
    setErrors({})
    if (d.step < LAST) setD({ ...next, step: d.step + 1 })
    else { setD(next); void finish(next) }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); advance(false) }
  const day = (label: string, value: string, error: string | undefined, onChange: (v: string) => void) => (
    <Field label={label} error={error}>{(a) => <Input {...a} inputMode="numeric" value={value} placeholder="Ex.: 10" autoComplete="off" onChange={(e) => onChange(digits(e.target.value, 2))} />}</Field>
  )

  return (
    <Page>
      <form ref={form} className="nm-setup" onSubmit={submit} noValidate aria-labelledby="nm-setup-t">
        <p className="nm-note">Passo {d.step + 1} de {STEPS.length}</p>
        <h2 id="nm-setup-t" ref={heading} tabIndex={-1}>{STEPS[d.step].title}</h2>
        <p className="nm-setup-hint">{STEPS[d.step].hint}</p>

        {d.step === 0 && (
          <>
            <Field label="Valor" error={errors.renda}>{(a) => <MoneyInput {...a} value={d.renda} onChange={(renda) => set({ renda })} />}</Field>
            <DayRule util={d.rendaNoUtil} onChange={(rendaNoUtil) => set({ rendaNoUtil })} />
            {d.rendaNoUtil
              ? <Field label="Qual dia útil" hint={<BusinessDayHint n={Number(d.rendaUtil)} />} error={errors.rendaUtil}>{(a) => <Input {...a} inputMode="numeric" value={d.rendaUtil} placeholder="Ex.: 5" autoComplete="off" onChange={(e) => set({ rendaUtil: digits(e.target.value, 2) })} />}</Field>
              : day('Dia em que cai', d.rendaDia, errors.rendaDia, (rendaDia) => set({ rendaDia }))}
            <Field label="Quanto tem na conta hoje (opcional)" hint="Se não souber, deixe vazio. A Nami conta a partir de hoje.">{(a) => <MoneyInput {...a} value={d.saldo} onChange={(saldo) => set({ saldo })} />}</Field>
          </>
        )}

        {d.step === 1 && (
          <>
            {suggest === 'error' && <div className="nm-stale" role="status"><span>A lista pronta não carregou. Dá para criar as suas em “Outra conta”.</span><Button size="sm" onClick={() => setTries((n) => n + 1)}>Tentar de novo</Button></div>}
            {suggest === 'loading' && d.bills.length === 0 && <p className="nm-note" role="status">Carregando a lista…</p>}
            <div className="ds-chips" role="group" aria-label="Contas fixas">
              {d.bills.filter((b) => !b.custom).map((b) => <Chip key={b.key} on={b.on} onClick={() => setBill(b.key, { on: !b.on })}>{b.name}</Chip>)}
              <Chip icon="add" aria-pressed={undefined} onClick={addBill}>Outra conta</Chip>
            </div>
            {errors.bills && <p className="nm-pend-note" role="alert">{errors.bills}</p>}
            {d.bills.filter((b) => b.on).map((b) => (
              <fieldset key={b.key} className="ds-card nm-pend nm-fieldset">
                <legend className="ds-sr-only">{b.name || 'Outra conta'}</legend>
                <div className="nm-pend-top">
                  {b.custom
                    ? <Field label="Nome" error={errors[`${b.key}.name`]}>{(a) => <Input {...a} value={b.name} placeholder="Ex.: Condomínio" autoComplete="off" onChange={(e) => setBill(b.key, { name: e.target.value })} />}</Field>
                    : <b>{b.name}</b>}
                  <IconButton icon="close" label={`Tirar ${b.name || 'esta conta'}`} onClick={() => setBill(b.key, { on: false })} />
                </div>
                <div className="nm-two">
                  <Field label="Valor" error={errors[`${b.key}.valor`]}>{(a) => <MoneyInput {...a} value={b.valor} onChange={(valor) => setBill(b.key, { valor })} />}</Field>
                  {day('Vence no dia', b.dia, errors[`${b.key}.dia`], (dia) => setBill(b.key, { dia }))}
                </div>
                <Chip on={b.aproximado} icon={b.aproximado ? 'check' : undefined} onClick={() => setBill(b.key, { aproximado: !b.aproximado })}>Valor aproximado</Chip>
              </fieldset>
            ))}
          </>
        )}

        {d.step === 2 && (
          <>
            {d.cards.map((c, i) => (
              <fieldset key={i} className="nm-fieldset">
                <legend className="ds-sr-only">Cartão {i + 1}</legend>
                <Field label="Nome" error={errors[`${i}.name`]}>{(a) => <Input {...a} value={c.name} placeholder="Ex.: Nubank" autoComplete="off" onChange={(e) => setCard(i, { name: e.target.value })} />}</Field>
                <div className="nm-two">
                  <Field label="Final do cartão" error={errors[`${i}.last4`]}>{(a) => <Input {...a} inputMode="numeric" value={c.last4} placeholder="Ex.: 1234" autoComplete="off" onChange={(e) => setCard(i, { last4: digits(e.target.value, 4) })} />}</Field>
                  {day('Dia do vencimento', c.due, errors[`${i}.due`], (due) => setCard(i, { due }))}
                </div>
                {d.cards.length > 1 && <Button variant="ghost" size="sm" onClick={() => set({ cards: d.cards.filter((_, n) => n !== i) })}>Tirar este cartão</Button>}
              </fieldset>
            ))}
            <Button variant="ghost" size="sm" icon="add" onClick={() => set({ cards: [...d.cards, EMPTY_CARD] })}>Outro cartão</Button>
          </>
        )}

        {failure && <p className="nm-pend-note" role="alert">{failure}</p>}
        <div className="nm-setup-actions">
          <Button type="submit" variant="primary" block disabled={saving}>{saving ? 'Salvando…' : d.step === LAST ? 'Ver quanto está livre' : 'Continuar'}</Button>
          <Button block disabled={saving} onClick={() => advance(true)}>Pular por agora</Button>
          {d.step > 0
            ? <Button variant="ghost" block disabled={saving} onClick={() => { setErrors({}); setD((c) => ({ ...c, step: c.step - 1 })) }}>Voltar</Button>
            : onClose && <Button variant="ghost" block onClick={onClose}>Agora não</Button>}
        </div>
      </form>
    </Page>
  )
}
