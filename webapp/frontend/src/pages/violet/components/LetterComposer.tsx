// Escrever (ou continuar) uma carta. A fonte é escolhida aqui mesmo, e o texto já aparece nela enquanto você
// escreve. Destinatário em texto livre + pessoas da Komi vinculadas (a carta aparece na página da pessoa).
// Rascunho salva e continua editável; lacrar pede confirmação. "Pra mim no futuro" dá uma data à carta:
// lacrada, ela fica escondida até esse dia e o lacre pode ser desfeito por 10 minutos.

import { useRef, useState } from 'react'
import {
  Button, DatePicker, Field, Input, Modal, PersonPicker, SegmentedControl, SettingRow, Toggle, confirm, toast, type PersonOption,
} from '../../../design'
import { fmtDateLong } from '../../../design/core/format'
import { todayLocalISO } from '../dateUtils'
import { fontClass } from '../lib/kinds'
import { addMonthsISO, fmtDayFull, notifyLettersChanged, offerUndo } from '../lib/letters'
import { createPerson, searchPeople } from '../lib/people'
import { violetApi } from '../violetApi'
import type { Font, Letter } from '../types'
import { FontChoice } from './FontPicker'
import { SmartTextarea } from './SmartTextarea'

// Para quem a carta vai quando o controle "Pra mim no futuro" é ligado.
const FUTURE_ME = 'Eu do futuro'

// Atalhos de entrega (em meses) e a opção de escolher o dia no calendário.
const WHEN = [
  { value: '1', label: '1 mês' }, { value: '6', label: '6 meses' }, { value: '12', label: '1 ano' }, { value: 'other', label: 'Outra data' },
]

/** Editor de carta (nova ou existente): destinatário, título, corpo, fonte e pessoas vinculadas da Komi. */
export function LetterComposer({ date, letter, defaultFont, onClose, onSaved }: {
  date: string
  letter?: Letter | null
  defaultFont: Font
  onClose: () => void
  onSaved: (letter: Letter | null) => void
}) {
  const [recipient, setRecipient] = useState(letter?.recipient ?? '')
  const [title, setTitle] = useState(letter?.title ?? '')
  const [body, setBody] = useState(letter?.body ?? '')
  const [font, setFont] = useState<Font>(letter?.font ?? defaultFont)
  const [people, setPeople] = useState<PersonOption[]>(letter?.people.map((p) => ({ id: p.id, name: p.name, avatar: p.avatar_url })) ?? [])
  // Um rascunho que já tinha data volta com o controle ligado e a data em "Outra data".
  const [future, setFuture] = useState(!!letter?.deliver_on)
  const [when, setWhen] = useState(letter?.deliver_on ? 'other' : '1')
  const [otherDay, setOtherDay] = useState(letter?.deliver_on ?? '')
  // Id da carta já gravada: se o lacre falhar depois de criar, o próximo salvar atualiza em vez de duplicar.
  const savedId = useRef(letter?.id)
  // Marca se o "Para" foi preenchido pelo controle (só esse texto pode ser retirado ao desligar).
  const autofilled = useRef(false)
  // "Hoje" nas partes locais do aparelho (America/Sao_Paulo), nunca em UTC.
  const today = todayLocalISO()
  // A data que será enviada: null quando o controle está desligado.
  const deliverOn = !future ? null : when === 'other' ? otherDay : addMonthsISO(today, Number(when))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // "Sujo" = algo difere do original; usado para pedir confirmação antes de descartar.
  const dirty = recipient !== (letter?.recipient ?? '') || body !== (letter?.body ?? '') || title !== (letter?.title ?? '') || font !== (letter?.font ?? defaultFont) || deliverOn !== (letter?.deliver_on ?? null)

  // Ligar preenche o "Para" (sem apagar o que já foi escrito); desligar tira só o que o próprio controle pôs.
  function toggleFuture(on: boolean) {
    setFuture(on)
    if (on && !recipient.trim()) { autofilled.current = true; setRecipient(FUTURE_ME) }
    if (!on && autofilled.current && recipient === FUTURE_ME) { autofilled.current = false; setRecipient('') }
  }

  // Salva (cria ou atualiza); com `seal` lacra em seguida. Devolve a carta salva ou null se faltou algo/ocorreu erro.
  // Para criar, garante antes que a página do dia exista (a carta pertence a uma página do diário).
  async function save(seal = false): Promise<Letter | null> {
    // Sem destinatário digitado, usa o nome da primeira pessoa da Komi escolhida.
    const to = recipient.trim() || people[0]?.name || ''
    if (!to) { setError('Para quem é a carta?'); return null }
    if (!body.trim()) { setError('A carta está vazia.'); return null }
    if (future && !(deliverOn && deliverOn > today)) { setError('Escolha uma data depois de hoje.'); return null }
    setSaving(true); setError(null)
    // Guarda o que já foi gravado, para as listas saberem dele mesmo se o passo seguinte falhar.
    let saved: Letter | null = null
    try {
      const fields = { recipient: to, title: title.trim() || null, body, font, person_ids: people.map((p) => p.id), deliver_on: deliverOn }
      if (savedId.current) saved = (await violetApi.updateLetter(savedId.current, fields)).letter
      else {
        const page = await violetApi.ensurePage(date)
        saved = (await violetApi.createLetter({ page_id: page.page.id as number, ...fields })).letter
      }
      savedId.current = saved.id
      if (seal) saved = (await violetApi.sealLetter(saved.id)).letter
      saved = { ...saved, date }
      onSaved(saved)
      const { id } = saved
      // Só carta com data tem como desfazer o lacre; a comum continua sem volta (a confirmação avisa).
      if (seal && deliverOn) offerUndo('Carta lacrada.', () => violetApi.unsealLetter(id), 'Lacre desfeito. A carta voltou a rascunho.')
      else toast(seal ? 'Carta lacrada.' : 'Rascunho salvo.', { tone: 'success' })
      if (seal) notifyLettersChanged()
      return saved
    } catch (e) {
      if (saved) onSaved({ ...saved, date })
      setError(e instanceof Error ? e.message : 'Não consegui salvar a carta.')
      return null
    } finally {
      setSaving(false)
    }
  }

  // Lacrar pede confirmação antes; só fecha o modal se a gravação deu certo.
  async function seal() {
    const ok = await confirm({
      title: 'Lacrar a carta?',
      body: deliverOn
        ? `O texto fica escondido até ${fmtDayFull(deliverOn)}. Dá para desfazer nos próximos 10 minutos.`
        : 'Uma carta lacrada não pode mais ser editada — vira um registro fechado deste dia.',
      confirmLabel: 'Lacrar', cancelLabel: 'Continuar escrevendo',
    })
    if (ok && await save(true)) onClose()
  }

  return (
    <Modal
      title={letter ? 'Continuar carta' : 'Nova carta'}
      onClose={onClose}
      dirty={dirty}
      size="lg"
      footer={
        <div className="vl-row vl-row-end">
          <span className="vl-muted ds-mono">{fmtDateLong(date)}</span>
          <span className="vl-spacer" />
          <Button variant="ghost" icon="seal" disabled={saving} onClick={() => void seal()}>Lacrar</Button>
          <Button variant="primary" icon="check" disabled={saving} onClick={() => void save().then((s) => { if (s) onClose() })}>{saving ? 'Salvando…' : 'Salvar rascunho'}</Button>
        </div>
      }
    >
      {error && <p className="vl-error" role="alert">{error}</p>}
      <div className="vl-letter-form">
        <Field label="Fonte da carta">
          {() => (<FontChoice value={font} onChange={setFont} label="Fonte da carta" />)}
        </Field>
        <SettingRow title="Pra mim no futuro" help="O texto fica escondido até o dia escolhido e chega como aviso.">
          <Toggle checked={future} onChange={toggleFuture} label="Pra mim no futuro" />
        </SettingRow>
        {future && (
          <div className="vl-letter-when">
            <SegmentedControl label="Quando a carta chega" value={when} onChange={setWhen} options={WHEN} />
            {when === 'other' && (
              <Field label="Dia da entrega">
                {(c) => (<DatePicker {...c} value={otherDay} onChange={setOtherDay} />)}
              </Field>
            )}
            {deliverOn && <span className="vl-muted">Chega em {fmtDayFull(deliverOn)}.</span>}
          </div>
        )}
        <Field label="Para" hint="Uma pessoa, você no futuro, uma cidade, um sentimento…">
          {(c) => (<Input {...c} value={recipient} onChange={(e) => setRecipient(e.target.value)} placeholder="Para quem é?" autoFocus={!letter} />)}
        </Field>
        <Field label="Pessoas da Komi" hint="A carta aparece na página delas.">
          {() => (<PersonPicker value={people} onChange={setPeople} search={searchPeople} onCreate={createPerson} />)}
        </Field>
        <Field label="Título (opcional)">
          {(c) => (<Input {...c} value={title} onChange={(e) => setTitle(e.target.value)} />)}
        </Field>
        <div className={`vl-letter-paper ${fontClass(font)}`}>
          <span className="vl-letter-salute">{recipient.trim() ? `Para ${recipient.trim()},` : 'Para …,'}</span>
          <SmartTextarea
            className="vl-letter-body"
            value={body}
            onChange={setBody}
            placeholder="Escreva com calma. @ cita uma pessoa, / cita algo de outro agente."
            aria-label="Corpo da carta"
          />
        </div>
      </div>
    </Modal>
  )
}
