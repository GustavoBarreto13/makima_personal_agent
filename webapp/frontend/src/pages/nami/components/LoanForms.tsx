// Formulários de dívida: empréstimo/financiamento bancário (PRICE/SAC), empréstimo entre pessoas e o simulador.

import { useState } from 'react'
import { fmtPercent } from '../../../design/core/format'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, CancelButton, Field, Input, Modal, MoneyInput, MoreFields, NumberInput, SegmentedControl, Select, Tabs, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useNami } from '../context'
import { namiApi } from '../namiApi'
import type { BankLoan, PersonalLoan } from '../types'

// Tipos de empréstimo bancário (chave do backend → rótulo na tela).
export const LOAN_TYPES: Record<string, string> = { veiculo: 'Veículo', consignado: 'Consignado', pessoal: 'Pessoal', imobiliario: 'Imobiliário', outro: 'Outro' }

// ── empréstimo bancário ──────────────────────────────────────────────────────

// Rascunho do formulário; `taxa` fica em % ao mês para o usuário, o backend guarda fração.
interface LoanDraft { nome: string; tipo: string; sistema: 'PRICE' | 'SAC'; original: number | null; parcela: number | null; prazo: number; pagas: number; taxa: number; conta: string; folha: boolean }
type LoanErrors = Partial<Record<keyof LoanDraft, string>>

/** Formulário de empréstimo bancário (PRICE ou SAC): cria um novo ou edita o nome, as parcelas pagas e de onde sai a parcela de um existente. */
export function LoanForm({ loan, onClose }: { loan: BankLoan | null; onClose: () => void }) {
  const nami = useNami()  // contexto da Nami: contas, formatação de dinheiro e reload dos dados
  // Só contas correntes podem pagar parcela (cartões ficam de fora da lista).
  const accounts = nami.sources.filter((s) => s.kind === 'account')
  const [d, setD] = useState<LoanDraft>(() => ({
    folha: loan?.desconto_folha ?? false,   // true = a parcela já sai do salário antes de ele cair (FR-050)
    nome: loan?.name ?? '', tipo: loan?.tipo ?? 'pessoal', sistema: loan?.sistema_amortizacao ?? 'PRICE', original: loan?.valor_original ?? null,
    parcela: loan?.valor_parcela ?? null, prazo: loan?.num_parcelas_total ?? 12, pagas: loan?.parcelas_pagas ?? 0,
    // Contrato cadastrado na folha não tem conta: ao passar para "Sai da conta", a pessoa escolhe de qual sai.
    taxa: loan ? Math.round(loan.taxa_juros_mensal * 10000) / 100 : 1.5,
    conta: loan ? (accounts.some((a) => a.name === loan.conta) ? loan.conta ?? '' : '') : accounts[0]?.name ?? '',
  }))
  const [errors, setErrors] = useState<LoanErrors>({})
  const [saving, setSaving] = useState(false)
  // Atualiza o rascunho, marca como alterado e limpa os erros antigos.
  const set = (patch: Partial<LoanDraft>) => { setD((c) => ({ ...c, ...patch })); setErrors({}) }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('emprestimo', d, setD, { item: loan?.id, title: (v) => v.nome.trim() || 'um empréstimo' })
  // Ao criar, todos os valores financeiros são exigidos; ao editar, nome, parcelas pagas e de onde sai (folha ou conta); o resto do contrato é imutável.
  const save = async () => {
    const e: LoanErrors = {}
    if (!d.nome.trim()) e.nome = 'Dê um nome (ex.: Carro Onix).'
    if (!loan) {
      if (d.original === null || !(d.original > 0)) e.original = 'Informe o valor financiado.'
      if (d.parcela === null || !(d.parcela > 0)) e.parcela = 'Informe o valor da parcela.'
      if (!(d.prazo >= 1)) e.prazo = 'Informe o número de parcelas.'
      if (d.pagas < 0 || d.pagas > d.prazo) e.pagas = 'Entre 0 e o total de parcelas.'
      if (!d.folha && !d.conta) e.conta = 'Escolha a conta que paga.'
    } else {
      if (d.pagas < 0 || d.pagas > loan.num_parcelas_total) e.pagas = 'Entre 0 e o total de parcelas.'
      if (!d.folha && !d.conta) e.conta = 'Escolha a conta que paga.'
    }
    if (Object.keys(e).length) { setErrors(e); return }
    setSaving(true)
    try {
      const message = loan ? 'Empréstimo atualizado' : `${d.nome.trim()} cadastrado`
      if (loan) {
        // A conta só vai quando muda (ou quando o contrato sai da folha); o servidor recusa sair da folha sem conta.
        const r = await namiApi.updateLoan(loan.id, {
          name: d.nome.trim(), parcelas_pagas: d.pagas, desconto_folha: d.folha, ...(!d.folha && d.conta !== loan.conta ? { conta: d.conta } : {}),
        })
        // O Desfazer do servidor volta só o que esta edição mudou: uma parcela paga depois continua contada.
        nami.offerUndo(message, r.undo_token
          ? { type: 'debt', token: r.undo_token }
          : { type: 'loan-edited', id: loan.id, body: { name: loan.name, parcelas_pagas: loan.parcelas_pagas, desconto_folha: loan.desconto_folha } })
      } else {
        const r = await namiApi.registerLoan({
          desconto_folha: d.folha, nome: d.nome.trim(), tipo: d.tipo, sistema: d.sistema, valor_original: d.original as number, taxa_juros_mensal: d.taxa / 100,
          prazo_meses: d.prazo, parcelas_pagas: d.pagas, valor_parcela: d.parcela as number, conta: d.folha ? '' : d.conta,
        })
        nami.offerUndo(message, { type: 'loan-created', id: r.id })
      }
      
      nami.reload()
      kept.done()
      onClose()
    } catch (err) { kept.failed(err); setErrors({ nome: err instanceof Error ? err.message : 'Não foi possível salvar. Tente de novo.' }) }
    finally { setSaving(false) }
  }

  // Apagar pede confirmação (ação destrutiva); só funciona ao editar um contrato existente.
  const remove = async () => {
    if (!loan) return
    const ok = await confirm({ title: `Apagar ${loan.name}?`, body: 'O contrato sai da lista. Lançamentos de parcelas já pagas continuam nas contas.', confirmLabel: 'Apagar', danger: true })
    if (!ok) return
    try { await namiApi.deleteLoan(loan.id); nami.noUndo(); toast(`${loan.name} apagado`); nami.reload(); kept.done(); onClose() }
    catch (e) { toast(e instanceof Error ? e.message : 'Não foi possível apagar.', { tone: 'error' }) }
  }
  // Ctrl/Cmd+Enter salva sem precisar do mouse; preventDefault evita que o navegador trate a tecla.
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])

  return (
    <Modal
      title={loan ? 'Editar empréstimo' : 'Novo empréstimo'}
      onClose={onClose}
      draft={kept}
      footer={
        <>
          {loan && <Button variant="ghost" icon="delete" onClick={() => void remove()} disabled={saving}>Apagar</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      }
    >
      <Field label="Nome" error={errors.nome}>{(a) => <Input {...a} data-autofocus="" value={d.nome} placeholder="Ex.: Carro Onix" autoComplete="off" onChange={(e) => set({ nome: e.target.value })} />}</Field>
      <div className="ds-field">
        <span className="ds-lbl-f">Como paga</span>
        <SegmentedControl label="Como paga" value={d.folha ? 'salary' : 'account'} onChange={(v) => set({ folha: v === 'salary' })} options={[{ value: 'account', label: 'Sai da conta' }, { value: 'salary', label: 'Já sai do salário' }]} />
        {d.folha && <p className="nm-note">A parcela já vem descontada da renda. A Nami não pede para pagar.</p>}
        {loan?.desconto_folha && !d.folha && <p className="nm-note">As parcelas que já saíram do salário contam como pagas.</p>}
      </div>
      {loan && !d.folha && <Field label="Conta que paga" error={errors.conta}>{(a) => <Select {...a} value={d.conta} onChange={(e) => set({ conta: e.target.value })}>{d.conta === '' && <option value="">Escolha a conta</option>}{accounts.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}</Select>}</Field>}
      {!loan && (
        <>
          <div className="ds-cols2" style={{ gap: 12 }}>
            <Field label="Tipo">{(a) => <Select {...a} value={d.tipo} onChange={(e) => set({ tipo: e.target.value })}>{Object.entries(LOAN_TYPES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>
            {!d.folha && <Field label="Conta que paga" error={errors.conta}>{(a) => <Select {...a} value={d.conta} onChange={(e) => set({ conta: e.target.value })}>{accounts.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}</Select>}</Field>}
          </div>
          <div className="ds-cols2" style={{ gap: 12 }}>
            <Field label="Valor financiado" error={errors.original}>{(a) => <MoneyInput {...a} value={d.original} onChange={(original) => set({ original })} />}</Field>
            <Field label="Valor da parcela" error={errors.parcela}>{(a) => <MoneyInput {...a} value={d.parcela} onChange={(parcela) => set({ parcela })} />}</Field>
          </div>
          <div className="ds-cols2" style={{ gap: 12 }}>
            <Field label="Parcelas no contrato" error={errors.prazo}>{(a) => <NumberInput {...a} min={1} max={480} value={d.prazo} onChange={(e) => set({ prazo: Number(e.target.value) })} />}</Field>
            <Field label="Taxa ao mês (%)" hint="Está no contrato (ex.: 1,5).">{(a) => <NumberInput {...a} min={0} step={0.01} value={d.taxa} onChange={(e) => set({ taxa: Number(e.target.value) })} />}</Field>
          </div>
        </>
      )}
      <Field label="Parcelas já pagas" error={errors.pagas}>{(a) => <NumberInput {...a} min={0} max={loan?.num_parcelas_total ?? d.prazo} value={d.pagas} onChange={(e) => set({ pagas: Number(e.target.value) })} />}</Field>
      {!loan && (
        <div className="ds-field">
          <span className="ds-lbl-f">Sistema de amortização</span>
          <SegmentedControl label="Sistema de amortização" value={d.sistema} onChange={(sistema) => set({ sistema })} options={[{ value: 'PRICE', label: 'PRICE (parcela fixa)' }, { value: 'SAC', label: 'SAC (parcela cai)' }]} />
        </div>
      )}
    </Modal>
  )
}

// ── simulador ────────────────────────────────────────────────────────────────

/** Simuladores do empréstimo: quitação antecipada, amortização extra e parcela acelerada. */
export function SimulatorModal({ loan, onClose }: { loan: BankLoan; onClose: () => void }) {
  const nami = useNami()
  const [tab, setTab] = useState('payoff')  // payoff = quitar agora · amort = pagar a mais uma vez · accel = parcela maior
  const [extra, setExtra] = useState<number | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)  // true enquanto o cálculo está em andamento (trava o botão)

  // Chama o simulador da aba ativa; só amortização e parcela acelerada usam o valor extra.
  const run = async () => {
    setBusy(true)
    try {
      const r = tab === 'payoff' ? await namiApi.simulatePayoff(loan.id)
        : tab === 'amort' ? await namiApi.simulateAmortization(loan.id, extra ?? 0)
          : await namiApi.simulateAccelerated(loan.id, extra ?? 0)
      setResult(r.message)
    } catch (e) { setResult(e instanceof Error ? e.message : 'Não foi possível simular.') }
    finally { setBusy(false) }
  }

  return (
    <Modal size="md" title={`Simular: ${loan.name}`} onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Fechar</Button>}>
      <p className="nm-note">Saldo devedor {nami.money(loan.saldo_devedor)} · {loan.parcelas_restantes} parcelas restantes · taxa {fmtPercent(loan.taxa_juros_mensal, 2)} ao mês</p>
      <Tabs label="Tipo de simulação" value={tab} onChange={(t) => { setTab(t); setResult(null) }} tabs={[{ id: 'payoff', label: 'Quitar agora' }, { id: 'amort', label: 'Pagar a mais, uma vez' }, { id: 'accel', label: 'Parcela maior' }]} />
      {tab !== 'payoff' && (
        <Field label={tab === 'amort' ? 'Quanto pagaria a mais, de uma vez' : 'Quanto a mais por mês'}>{(a) => <MoneyInput {...a} value={extra} onChange={setExtra} />}</Field>
      )}
      <div><Button variant="primary" icon="stats" onClick={() => void run()} disabled={busy || (tab !== 'payoff' && !(extra && extra > 0))}>{busy ? 'Calculando…' : 'Simular'}</Button></div>
      {result && <div className="ds-card nm-result" role="status">{result}</div>}
    </Modal>
  )
}

// ── empréstimo entre pessoas ─────────────────────────────────────────────────

/** Formulário de empréstimo pessoa-a-pessoa (sem juros): emprestei ou peguei, valor, parcelas e dia do vencimento. */
export function PersonalLoanForm({ loan, onClose }: { loan: PersonalLoan | null; onClose: () => void }) {
  const nami = useNami()
  const [direction, setDirection] = useState<'lent' | 'borrowed'>(loan?.direction ?? 'lent')
  const [person, setPerson] = useState(loan?.person_name ?? '')
  const [total, setTotal] = useState<number | null>(loan?.total_amount ?? null)
  const [parcelas, setParcelas] = useState(loan?.installments ?? 1)
  const [pagas, setPagas] = useState(loan?.paid_installments ?? 0)
  const [day, setDay] = useState(loan?.next_due_day ?? 5)
  // Dívida minha sem data fica só na lista; com dia combinado, entra em "A pagar" e no livre (FR-055).
  const [dated, setDated] = useState(loan ? loan.next_due_day != null : false)
  const mine = direction === 'borrowed'
  const hasDay = !mine || dated
  const [note, setNote] = useState(loan?.note ?? '')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('emprestimo-pessoa', { direction, person, total, parcelas, pagas, day, dated, note }, (v) => { setDirection(v.direction); setPerson(v.person); setTotal(v.total); setParcelas(v.parcelas); setPagas(v.pagas); setDay(v.day); setDated(v.dated); setNote(v.note) }, { item: loan?.id, title: (v) => v.person.trim() || 'um empréstimo' })
  // Valida na ordem: pessoa, valor, parcelas pagas; só então grava (cria ou atualiza).
  const save = async () => {
    if (!person.trim()) { setError('Quem é a pessoa?'); return }
    if (total === null || !(total > 0)) { setError('Informe o valor total.'); return }
    if (pagas > parcelas) { setError('Parcelas pagas não podem passar do total.'); return }
    setSaving(true)
    try {
      if (loan) await namiApi.updatePersonalLoan(loan.id, { person_name: person.trim(), total_amount: total, installments: parcelas, paid_installments: pagas, ...(hasDay ? { next_due_day: day } : { clear_schedule: true }), note })
      else await namiApi.createPersonalLoan({ direction, person_name: person.trim(), total_amount: total, installments: parcelas, paid_installments: pagas, ...(hasDay ? { next_due_day: day } : {}), note })
      nami.noUndo()
      toast(loan ? 'Empréstimo atualizado' : 'Empréstimo registrado', { tone: 'success' })
      nami.reload()
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(e instanceof Error ? e.message : 'Não foi possível salvar.') }
    finally { setSaving(false) }
  }

  // Remover também pede confirmação antes de apagar o acordo.
  const remove = async () => {
    if (!loan) return
    const ok = await confirm({ title: `Remover o empréstimo com ${loan.person_name}?`, confirmLabel: 'Remover', danger: true })
    if (!ok) return
    try { await namiApi.deletePersonalLoan(loan.id); nami.noUndo(); toast('Empréstimo removido'); nami.reload(); kept.done(); onClose() }
    catch (e) { toast(e instanceof Error ? e.message : 'Não foi possível remover.', { tone: 'error' }) }
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])

  return (
    <Modal
      size="sm"
      title={loan ? 'Editar empréstimo' : 'Novo empréstimo entre pessoas'}
      onClose={onClose} draft={kept}
      footer={
        <>
          {loan && <Button variant="ghost" icon="delete" onClick={() => void remove()} disabled={saving}>Remover</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      }
    >
      {!loan && (
        <div className="ds-field">
          <span className="ds-lbl-f">O que aconteceu</span>
          <SegmentedControl label="O que aconteceu" value={direction} onChange={setDirection} options={[{ value: 'lent', label: 'Emprestei' }, { value: 'borrowed', label: 'Peguei' }]} />
        </div>
      )}
      <Field label="Pessoa" error={error}>{(a) => <Input {...a} data-autofocus="" value={person} placeholder="Ex.: Ana" autoComplete="off" onChange={(e) => { setPerson(e.target.value); setError(null) }} />}</Field>
      <Field label="Valor total">{(a) => <MoneyInput {...a} value={total} onChange={setTotal} />}</Field>
      <div className="ds-cols2" style={{ gap: 12 }}>
        <Field label="Parcelas">{(a) => <NumberInput {...a} min={1} value={parcelas} onChange={(e) => setParcelas(Number(e.target.value))} />}</Field>
        <Field label="Já pagas">{(a) => <NumberInput {...a} min={0} value={pagas} onChange={(e) => setPagas(Number(e.target.value))} />}</Field>
      </div>
      {mine && <div className="ds-field"><span className="ds-lbl-f">Quando pagar</span><SegmentedControl label="Quando pagar" value={dated ? 'day' : 'none'} onChange={(v) => setDated(v === 'day')} options={[{ value: 'none', label: 'Sem data' }, { value: 'day', label: 'Tem dia certo' }]} /></div>}
      {hasDay && <Field label="Dia do mês da parcela" hint={mine ? 'Entra em A pagar e já sai do livre.' : 'Sem juros: é um acordo informal.'}>{(a) => <NumberInput {...a} min={1} max={28} value={day} onChange={(e) => setDay(Number(e.target.value))} />}</Field>}
      <MoreFields filled={!!note}>
        <Field label="Observação">{(a) => <Textarea {...a} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </MoreFields>
    </Modal>
  )
}
