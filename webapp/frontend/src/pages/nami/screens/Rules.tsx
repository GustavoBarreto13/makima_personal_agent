// Minhas regras (spec 092, US 12): o que a pessoa pediu uma vez e vale no app e na conversa.
// Em cima, as regras que mudam a conta; depois, o que ela não quer cortar e como prefere conversar.
// O histórico fica recolhido: serve para achar e desfazer uma mudança antiga.

import { useState } from 'react'
import { Button, CancelButton, Collapse, ErrorState, Field, IconButton, Input, LoadingState, Modal, MoneyInput, Page, SectionHeader, SegmentedControl, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { TipList } from '../components/TipList'
import { Word } from '../components/Word'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { useLoad } from '../lib/useLoad'
import { rulesApi, type Instruction, type Rule, type RuleBody, type RuleSaved } from '../rulesApi'

/** As opções das regras de escolha, da mais calma para a mais rápida. */
const CHOICES = {
  ritmo: [{ value: 'leve', label: 'Leve' }, { value: 'equilibrado', label: 'Equilibrado' }, { value: 'rapido', label: 'Rápido' }],
  ordem: [{ value: 'mais_cara', label: 'Mais cara primeiro' }, { value: 'menor_primeiro', label: 'Menor primeiro' }],
}

/** O que cada regra quer dizer, em uma frase. */
const HINTS: Record<Rule['id'], string> = {
  folga: 'Quanto fica livre todo mês, fora das dívidas.',
  gasto_dia_a_dia: 'Mercado, transporte e o resto que varia.',
  ritmo: 'Quanto da sobra vai para as dívidas.',
  ordem: 'Qual dívida recebe o extra antes.',
}

const KINDS = [{ value: 'gasto_protegido', label: 'Não cortar' }, { value: 'conversa', label: 'Na conversa' }] as const

/** O que o formulário está editando: uma regra da conta, uma instrução que existe, ou uma nova. */
type Editing = { rule: Rule } | { item: Instruction } | 'new'

export function Rules() {
  const nami = useNami()
  const { state, retry } = useLoad(() => rulesApi.list(), [nami.rev])
  const [form, setForm] = useState<Editing | null>(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  /** Depois de gravar: atualiza as telas e oferece o Desfazer. Sem mudança de verdade, não mexe no Desfazer anterior. */
  const saved = (message: string, r: RuleSaved) => {
    nami.reload()
    if (r.changed && r.undo_token) nami.offerUndo(message, { type: 'rule', token: r.undo_token })
    else toast('Já estava assim.')
  }
  /** Ações de um toque só (tirar, desfazer do histórico): `busy` evita o toque duplo. */
  const run = async (action: () => Promise<void>) => {
    if (busy) return
    setBusy(true)
    try { await action() } catch (e) { toast(friendly(e, 'Não consegui agora. Tente de novo.'), { tone: 'error' }) } finally { setBusy(false) }
  }
  const remove = (id: string, message: string) => run(async () => saved(message, await rulesApi.remove(id)))
  const undoOld = (token: string) => run(async () => {
    await rulesApi.undo(token)
    nami.undoSettled(token)
    nami.reload()
    toast('Mudança desfeita', { tone: 'success' })
  })

  if (state.status === 'loading') return <Page><LoadingState variant="row" count={4} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  const { regras, protegidos, conversa, historico } = state.data
  /** O histórico chega como texto pronto: com "ocultar valores" ligado, o dinheiro dentro dele também some. */
  const masked = (t: string) => (nami.hide ? t.replace(/R\$ [\d.,]+/g, nami.money(0)) : t)

  const instruction = (i: Instruction) => (
    <div key={i.id} className="ds-lrow nm-act">
      <span className="ds-t">
        <b className="nm-wrap">{i.texto}</b>
        {i.tipo === 'gasto_protegido' && <span className="nm-wrap">{i.valor === null ? 'Não vou sugerir cortar' : `${nami.money(i.valor)} por mês guardados na conta`}</span>}
      </span>
      <IconButton icon="edit" label={`Editar: ${i.texto}`} onClick={() => setForm({ item: i })} />
      <IconButton icon="delete" label={`Tirar: ${i.texto}`} disabled={busy} onClick={() => void remove(i.id, 'Instrução tirada')} />
    </div>
  )

  return (
    <Page>
      <section aria-labelledby="nm-regras">
        <SectionHeader title="O que muda a conta" id="nm-regras" />
        <div className="ds-list">
          {regras.map((r) => (
            <div key={r.id} className="ds-lrow nm-act">
              <span className="ds-t">
                <b className="nm-wrap">{r.id === 'folga' ? <Word id="folga">{r.nome}</Word> : r.nome}</b>
                {/* Valor em dinheiro passa por `money` para respeitar o "esconder valores". */}
                <span className="nm-wrap">{typeof r.valor === 'number' ? `${nami.money(r.valor)} por mês` : r.texto}{r.padrao && ' · escolha da Nami'}</span>
                <span className="nm-wrap nm-rule-hint">{HINTS[r.id]}</span>
              </span>
              <IconButton icon="edit" label={`Mudar ${r.nome}`} onClick={() => setForm({ rule: r })} />
            </div>
          ))}
        </div>
      </section>
      <section aria-labelledby="nm-instrucoes">
        <SectionHeader title="Do meu jeito" id="nm-instrucoes" action={<Button variant="primary" icon="add" onClick={() => setForm('new')}>Nova instrução</Button>} />
        {protegidos.length + conversa.length === 0
          ? <p className="nm-rules-empty">Diga o que não cortar ou como prefere conversar. Ex.: “Me mostre só uma ação por vez”.</p>
          : <div className="ds-list">{[...protegidos, ...conversa].map(instruction)}</div>}
      </section>
      <TipList busy={busy} run={run} saved={saved} />
      {historico.length > 0 && (
        <div className="nm-rules-history">
          <Button block iconRight={open ? 'up' : 'down'} aria-expanded={open} aria-controls="nm-historico" onClick={() => setOpen(!open)}>{open ? 'Esconder mudanças' : 'Últimas mudanças'}</Button>
          <Collapse open={open} id="nm-historico">
            <div className="ds-list">
              {historico.map((h) => (
                <div key={h.undo_token} className="ds-lrow nm-act">
                  <span className="ds-t">
                    <b className="nm-wrap">{h.nome}</b>
                    <span className="nm-wrap">{masked(h.antes === null ? `Nova: ${h.depois}` : h.depois === null ? `Tirada: ${h.antes}` : `${h.antes} → ${h.depois}`)}</span>
                  </span>
                  <Button size="sm" icon="undo" disabled={busy} aria-label={`Desfazer: ${h.nome}, ${h.depois ?? 'tirada'}`} onClick={() => void undoOld(h.undo_token)}>Desfazer</Button>
                </div>
              ))}
            </div>
          </Collapse>
        </div>
      )}
      {form && <RuleForm editing={form} onClose={() => setForm(null)} onSaved={saved} />}
    </Page>
  )
}

/** Um formulário só, com um campo por vez: dinheiro, escolha ou texto, conforme o que se edita. */
function RuleForm({ editing, onClose, onSaved }: { editing: Editing; onClose: () => void; onSaved: (message: string, r: RuleSaved) => void }) {
  const rule = editing !== 'new' && 'rule' in editing ? editing.rule : null
  const item = editing !== 'new' && 'item' in editing ? editing.item : null
  const choices = rule && (rule.id === 'ritmo' || rule.id === 'ordem') ? CHOICES[rule.id] : null
  const [kind, setKind] = useState<Instruction['tipo']>(item?.tipo ?? 'gasto_protegido')
  // "Personalizado" não é uma das opções: nada vem marcado, e a pessoa escolhe antes de salvar.
  const custom = !!choices && !choices.some((c) => c.value === rule?.valor)
  const [text, setText] = useState(item?.texto ?? (choices && !custom ? String(rule?.valor) : ''))
  const [value, setValue] = useState<number | null>(item ? item.valor : typeof rule?.valor === 'number' ? rule.valor : null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('regra', { kind, text, value }, (v) => { setKind(v.kind); setText(v.text); setValue(v.value) }, { item: item?.id ?? rule?.id, title: (v) => v.text.trim() || 'uma regra' })
  /** Grava e fecha; com erro, o formulário fica aberto e o que foi escrito não se perde. */
  const send = async (message: string, action: () => Promise<RuleSaved>) => {
    setSaving(true)
    try {
      onSaved(message, await action())
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError(friendly(e, 'Não consegui salvar. Tente de novo.'))
      setSaving(false)
    }
  }
  const save = async () => {
    if (saving) return
    if (rule && !choices && value === null) { setError('Diga um valor. Pode ser zero.'); return }
    if (choices && !text) { setError('Escolha uma opção para trocar.'); return }
    if (!rule && !text.trim()) { setError('Escreva o que você quer.'); return }
    const body: RuleBody = rule
      ? { tipo: rule.id, ...(choices ? { texto: text } : { valor: value }) }
      : { tipo: kind, texto: text.trim(), id: item?.id ?? '', ...(kind === 'gasto_protegido' ? { valor: value } : {}) }
    await send(rule ? `${rule.nome}: regra salva` : 'Instrução salva', () => rulesApi.save(body))
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])

  return (
    <Modal size="sm" title={rule?.nome ?? (item ? 'Editar instrução' : 'Nova instrução')} onClose={onClose} draft={kept} footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button></>}>
      {rule && choices && (
        <Field label={HINTS[rule.id]} hint={custom ? 'Hoje vale o valor que você escolheu em Minhas dívidas. Escolha uma opção para trocar.' : undefined} error={error}>
          {() => <SegmentedControl label={rule.nome} value={text} options={choices} onChange={(v) => { setText(v); setError(null) }} />}
        </Field>
      )}
      {rule && !choices && (
        <Field label="Por mês" hint={HINTS[rule.id]} error={error}>
          {(a) => <MoneyInput {...a} value={value} onChange={(v) => { setValue(v); setError(null) }} />}
        </Field>
      )}
      {rule && !rule.padrao && <Button variant="ghost" disabled={saving} onClick={() => void send(`${rule.nome}: escolha da Nami`, () => rulesApi.remove(rule.id))}>Deixar a Nami escolher</Button>}
      {!rule && (
        <>
          {!item && <SegmentedControl label="Tipo de instrução" value={kind} options={[...KINDS]} onChange={(v) => { setKind(v); setError(null) }} />}
          {kind === 'conversa'
            ? (
              <Field label="Como você prefere?" hint="Vale quando você conversa com a Makima." error={error}>
                {(a) => <Textarea {...a} rows={3} maxLength={200} value={text} onChange={(e) => { setText(e.target.value); setError(null) }} />}
              </Field>
            ) : (
              <>
                <Field label="O que não cortar?" error={error}>
                  {(a) => <Input {...a} maxLength={200} placeholder="Academia" value={text} onChange={(e) => { setText(e.target.value); setError(null) }} />}
                </Field>
                <Field label="Quanto por mês (se quiser)" hint="Com o valor, a conta das dívidas já deixa esse dinheiro separado.">
                  {(a) => <MoneyInput {...a} value={value} onChange={setValue} />}
                </Field>
              </>
            )}
        </>
      )}
    </Modal>
  )
}
