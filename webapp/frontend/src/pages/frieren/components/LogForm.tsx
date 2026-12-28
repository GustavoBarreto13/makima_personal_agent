// Formulário de registrar leitura (o "Mais detalhes" da linha rápida; substitui o LogModal do shell antigo).
// Escolher o livro (busca + carrossel de capas), onde parou — página, capítulo ou volume, conforme o livro
// (+10/+25/+50 em páginas, +1/+3/+5 em capítulos…; terminei; com a % ao vivo),
// o dia, uma linha sobre hoje e, se terminou, a nota de meia a cinco estrelas. Ctrl+Enter salva.

import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Input, Modal, NumberInput, RateInput, Toggle } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { SessionTextField } from '../../kurisu/components/SessionTextField'
import { useFrieren } from '../context'
import { searchBooks, validateDraft, type LogDraft } from '../lib/log'
import { STATUS } from '../lib/status'
import { basePosition, progressFraction, rangeLabel, stoppedLabel, unitName, type ProgressUnit } from '../lib/units'
import { BookCover } from './BookCover'

// Atalhos de "+N" de cada unidade: 10 páginas é um bom passo, mas 10 volumes não.
const STEPS: Record<ProgressUnit, number[]> = { pages: [10, 25, 50], chapters: [1, 3, 5], volumes: [1, 2, 3] }

// Modal de formulário completo para registrar uma sessão de leitura.
export function LogForm({ initial, onClose }: { initial: LogDraft; onClose: () => void }) {
  const frieren = useFrieren()
  const [d, setD] = useState<LogDraft>(initial)
  // A busca começa com o que foi digitado na linha rápida quando o livro não foi reconhecido.
  const [query, setQuery] = useState(initial.bookId ? '' : initial.title)
  const [error, setError] = useState<{ field: string; message: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const stripRef = useRef<HTMLDivElement>(null)

  const book = frieren.books.find((b) => b.id === d.bookId) ?? null
  // Atualiza parcialmente o rascunho e limpa erros de validação.
  const set = (patch: Partial<LogDraft>) => { setD((cur) => ({ ...cur, ...patch })); setError(null) }

  // Carrossel: resultados da busca (ou os candidatos), com o livro escolhido sempre visível no começo.
  const list = useMemo(() => {
    const found = searchBooks(query, frieren.books).slice(0, 30)
    return book && !found.some((b) => b.id === book.id) ? [book, ...found] : found
  }, [query, frieren.books, book])

  // A roda do mouse rola o carrossel na horizontal (sem isso, só trackpad/toque rolariam).
  // O listener precisa ser "não passivo" para poder impedir a página de rolar junto.
  useEffect(() => {
    const el = stripRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (e.deltaX !== 0 || el.scrollWidth <= el.clientWidth) return
      e.preventDefault()
      el.scrollLeft += e.deltaY
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  // Trocar de livro pré-preenche a página com a atual dele (em livro já lido fora de releitura, parte do início).
  const choose = (id: string) => {
    const b = frieren.books.find((x) => x.id === id)
    const startBase = b ? basePosition(b.first, b.unit) : 0
    const nextPage = b ? (b.status === 'lido' && !b.isRereading ? startBase : Math.max(b.page, startBase)) : null
    set({ bookId: id, page: nextPage, finished: false, rating: null })
  }

  const willStartReread = !!book && book.status === 'lido' && !book.isRereading
  const total = book?.pages ?? 0
  // Unidade do livro escolhido (sem livro ainda, mostra páginas).
  const unit: ProgressUnit = book?.unit ?? 'pages'
  const base = book ? basePosition(book.first, unit) : 0
  // Incrementa a posição atual de leitura em `n` unidades respeitando os limites do livro.
  const bump = (n: number) => set({ page: Math.min(total || Infinity, Math.max(base, (d.page ?? (willStartReread ? base : book?.page) ?? base) + n)) })
  // Porcentagem sobre o que o livro tem de fato (descontando o capítulo/volume inicial).
  const frac = book && total && d.page !== null ? progressFraction(d.page, total, book.first, unit) : null
  const pct = frac !== null ? Math.round(frac * 100) : null
  const faixa = book ? rangeLabel(book.first, total || null, unit) : null

  // Retorna a mensagem de erro associada ao campo informado, se houver.
  const err = (field: string) => (error?.field === field ? error.message : null)

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('leitura', d, setD, { title: (v) => v.note.trim() || 'uma leitura' })
  // Valida o rascunho e envia o registro de leitura ao servidor.
  const submit = async () => {
    const bad = validateDraft(d, book, frieren.today)
    if (bad) { setError(bad); return }
    setSaving(true)
    try {
      await frieren.saveLog(d)
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError({ field: 'form', message: e instanceof Error ? e.message : 'Não foi possível salvar. Tente de novo.' })
      setSaving(false)
    }
  }

  return (
    <Modal
      title="Registrar leitura"
      size="lg"
      draft={kept}
      onClose={onClose}
      footer={
        <>
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button>
        </>
      }
    >
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <Field label="Qual livro?" error={err('book')} hint={book ? `${book.title}${book.author ? ` · ${book.author}` : ''} · ${book.isRereading ? `Relendo (${book.currentCycle}ª vez)` : STATUS[book.status].label}${willStartReread ? ' · salvar inicia uma releitura' : ''}` : 'Busque pelo título ou autor e toque na capa.'}>
          {(a) => <Input {...a} value={query} placeholder="Buscar por título ou autor…" autoComplete="off" onChange={(e) => setQuery(e.target.value)} />}
        </Field>
        <div className="fr-pick" ref={stripRef} role="listbox" aria-label="Livros">
          {list.map((b) => (
            <div key={b.id} className="fr-pick-i" role="option" aria-selected={b.id === d.bookId}>
              <BookCover title={b.title} src={b.coverUrl} small={false} titleOnCover selected={b.id === d.bookId} label={`Escolher ${b.title}`} onOpen={() => choose(b.id)} />
            </div>
          ))}
          {list.length === 0 && <p className="ds-hint">Nenhum livro encontrado. Adicione-o à biblioteca primeiro.</p>}
        </div>

        <Field label={`Você parou ${stoppedLabel(unit)}…`} error={err('page')} hint={total ? `${faixa ? `${faixa} · ` : ''}de ${total}${pct !== null ? ` · ${pct}%` : ''}` : `O livro não tem total de ${unitName(unit)} cadastrado.`}>
          {(a) => (
            <div className="ds-inline fr-pagerow">
              <NumberInput {...a} min={base} max={total || undefined} value={d.page ?? ''} onChange={(e) => set({ page: e.target.value === '' ? null : Math.round(Number(e.target.value)) })} />
              {STEPS[unit].map((n) => <Button key={n} size="sm" disabled={!book} onClick={() => bump(n)}>+{n}</Button>)}
              <Button size="sm" icon="finished" disabled={!book} onClick={() => set({ page: total || d.page, finished: true })}>terminei</Button>
            </div>
          )}
        </Field>

        <div className="ds-cols2">
          <Field label="Quando você leu?" error={err('date')}>{(a) => <DatePicker {...a} value={d.date} onChange={(date) => set({ date })} />}</Field>
          <Field label="Terminei este livro">
            {() => <Toggle checked={d.finished} label="Terminei este livro" onChange={(finished) => set({ finished, rating: finished ? d.rating : null })} />}
          </Field>
        </div>

        {d.finished && (
          <Field label="Sua nota" error={err('rating')} hint="De meia a cinco estrelas. Opcional.">
            {() => (
              <div className="ds-inline">
                <RateInput value={d.rating ?? 0} onChange={(v) => set({ rating: v || null })} />
                {d.rating !== null && <Button size="sm" variant="ghost" onClick={() => set({ rating: null })}>limpar</Button>}
              </div>
            )}
          </Field>
        )}

        <Field label="Uma linha sobre hoje" hint="Opcional.">
          {() => <SessionTextField label="Uma linha sobre hoje" onSubmit={() => void submit()} value={d.note} placeholder="O que ficou de hoje?" onChange={(note) => set({ note })} />}
        </Field>

        {error?.field === 'form' && <p className="ds-errmsg" role="alert">{error.message}</p>}
      </div>
    </Modal>
  )
}
