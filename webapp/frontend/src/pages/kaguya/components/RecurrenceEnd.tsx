// Fim da série recorrente: nunca · numa data (UNTIL) · depois de N vezes (COUNT). Controlado: quem usa guarda o valor
// (painel da tarefa grava na hora; "Nova tarefa" guarda até salvar).

import { useEffect, useState } from 'react'
import { DatePicker, Field, Input, SegmentedControl } from '../../../design'
import { addDaysISO, todayISO } from '../../../design/core/format'
import type { RecurrenceEnd } from '../lib/recurrence'

export function RecurrenceEndField({ end, onChange, anchor }: { end: RecurrenceEnd; onChange: (e: RecurrenceEnd) => void; anchor?: string | null }) {
  const [draft, setDraft] = useState(end.kind === 'count' ? String(end.count) : '')
  useEffect(() => setDraft(end.kind === 'count' ? String(end.count) : ''), [end.kind === 'count' ? end.count : null]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Field label="Termina" hint={end.kind === 'never' ? 'Sem fim: continua enquanto você concluir.' : end.kind === 'until' ? 'Nenhuma ocorrência depois dessa data.' : 'Já conta a ocorrência atual.'}>{(c) => (
      <span className="kn-quick-i">
        <SegmentedControl<RecurrenceEnd['kind']>
          label="Fim da série"
          value={end.kind}
          options={[{ value: 'never', label: 'Nunca' }, { value: 'until', label: 'Em uma data' }, { value: 'count', label: 'Após N vezes' }]}
          onChange={(kind) => onChange(kind === 'never' ? { kind } : kind === 'until' ? { kind, date: addDaysISO(anchor || todayISO(), 30) } : { kind, count: 5 })}
        />
        {end.kind === 'until' && <DatePicker id={c.id} value={end.date} onChange={(iso) => iso && onChange({ kind: 'until', date: iso })} />}
        {end.kind === 'count' && (
          <Input
            id={c.id} type="number" inputMode="numeric" min={1} max={999} value={draft} aria-label="Número de ocorrências" style={{ width: '5.5rem' }}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => { const n = Math.floor(Number(draft)); if (n >= 1 && n !== end.count) onChange({ kind: 'count', count: Math.min(n, 999) }); else setDraft(String(end.count)) }}
          />
        )}
      </span>
    )}</Field>
  )
}
