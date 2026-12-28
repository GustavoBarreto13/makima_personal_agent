// O mesmo campo mudou neste aparelho e em outro (spec 102, FR-015): a pessoa escolhe, campo a campo. Nada foi gravado ainda.

import { useState } from 'react'
import { Button, Modal, SegmentedControl, toast } from '../design'
import type { QueuedRequest } from '../design/core/offlineQueue'
import { discardFailedWrite, resolveFailedWrite } from '../lib/offlineWrites'
import { formatDay } from './text'
import { ruleFor } from './rules'
import './offline.css'

type Choice = 'mine' | 'theirs' | 'both'
const NAMES: Record<string, string> = {
  title: 'Título', name: 'Nome', description: 'Detalhes', due_date: 'Dia', due_time: 'Hora', start_date: 'Início', end_date: 'Fim', deadline: 'Prazo', priority: 'Prioridade', valor: 'Valor',
  categoria: 'Categoria', conta: 'Conta', data: 'Dia', notes: 'Anotações', note: 'Anotação', text: 'Texto', body: 'Texto', content: 'Texto', rating: 'Nota', status: 'Situação', liked: 'Favorito',
  recipient: 'Para quem', reason: 'Motivo', portion_eaten: 'Quanto comeu', gut_state: 'Como está o intestino', phone: 'Telefone', email: 'E-mail', city: 'Cidade', address: 'Endereço', review: 'Resenha',
}
/** Campos de texto livre: dá para guardar os dois, um embaixo do outro. */
const LONG = new Set(['description', 'notes', 'note', 'text', 'body', 'content', 'review', 'overview', 'reason'])

function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'Vazio'
  if (typeof value === 'boolean') return value ? 'Sim' : 'Não'
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDay(value)
  if (Array.isArray(value)) return value.map(show).join(', ') || 'Vazio'
  return typeof value === 'object' ? 'Outro valor' : String(value)
}

export default function CompareFields({ item, onClose }: { item: QueuedRequest; onClose: () => void }) {
  const conflict = item.conflict!
  const mine = (item.body ?? {}) as Record<string, unknown>
  const [pick, setPick] = useState<Record<string, Choice>>(() => Object.fromEntries(conflict.fields.map((f) => [f, 'mine'])))

  const theirs = () => {
    const undo = discardFailedWrite(item.id)
    onClose()
    if (undo) toast('Ficou o que está no outro aparelho.', { undo })
  }
  const save = async () => {
    if (conflict.fields.every((f) => pick[f] === 'theirs') && conflict.fields.length === Object.keys(mine).length) return theirs()
    const join = (f: string) => [conflict.theirs[f], mine[f]].filter(Boolean).join('\n\n')
    const chosen = Object.fromEntries(conflict.fields.map((f) => [f, pick[f] === 'both' ? join(f) : pick[f] === 'theirs' ? conflict.theirs[f] : mine[f]]))
    onClose()
    await resolveFailedWrite(item.id, chosen)
    // Voltar atrás é outra edição, com os valores que estavam no servidor.
    toast('Guardado.', { tone: 'success', undo: () => void resolveBack(item, chosen) })
  }
  return (
    <Modal title={ruleFor(item.method, item.path)?.label ?? 'Mudou nos dois aparelhos'} onClose={onClose} footer={<>
      <Button variant="ghost" onClick={theirs}>Ficar com a do outro</Button>
      <Button variant="primary" onClick={() => void save()}>Guardar</Button>
    </>}>
      <p className="ofl-hint">Isto mudou aqui e em outro aparelho. Escolha o que fica; nada foi gravado ainda.</p>
      {conflict.fields.map((f) => {
        const both = LONG.has(f) && !!mine[f] && !!conflict.theirs[f]
        const name = NAMES[f] ?? 'Outro campo'
        return (
          <section key={f} className="ofl-field" aria-label={name}>
            <h3>{name}</h3>
            <dl>
              <dt>Deste aparelho</dt><dd>{show(mine[f])}</dd>
              <dt>Do outro aparelho</dt><dd>{show(conflict.theirs[f])}</dd>
            </dl>
            <SegmentedControl<Choice> label={`O que fica em ${name}`} value={pick[f]} onChange={(v) => setPick((p) => ({ ...p, [f]: v }))}
              options={[{ value: 'mine', label: 'Deste' }, { value: 'theirs', label: 'Do outro' }, ...(both ? [{ value: 'both' as const, label: 'Os dois' }] : [])]} />
          </section>
        )
      })}
    </Modal>
  )
}

/** Desfaz a escolha: volta ao que o outro aparelho tinha. */
async function resolveBack(item: QueuedRequest, chosen: Record<string, unknown>): Promise<void> {
  const { writeOrQueue } = await import('../lib/offlineWrites')
  const before = { ...item.base, ...item.conflict!.theirs }
  const body = Object.fromEntries(Object.keys({ ...(item.body as object), ...chosen }).filter((k) => k in before).map((k) => [k, before[k]]))
  await writeOrQueue(item.method, item.path, body)
}
