// Editar livro (o EditBookModal do shell antigo): capa (com prévia), título, autor, gênero, ano, páginas, ISBN,
// idioma, situação (os 7 status), nota com meia estrela, início e término, sinopse, resenha, link e preço da loja.
// Só os campos alterados vão para o servidor; esvaziar um campo opcional apaga o valor (antes não havia como
// tirar uma nota ou uma data). Ctrl+Enter salva.

import { useRef, useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Icon, Img, Input, Modal, MoreFields, NumberInput, RateInput, Select, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { toast } from '../../../design/headless/toast'
import { useFrieren } from '../context'
import { frierenApi, type MetadataPatch, type UndoStep } from '../frierenApi'
import { normalizeUrl } from '../lib/normalize'
import { STATUS, STATUS_ORDER } from '../lib/status'
import { undoAction, undoOf } from '../lib/submit'
import { asFormat, asUnit, defaultUnitFor, FORMATS, formatLabel, totalLabel, UNITS, unitName, validateRange, type BookFormat, type ProgressUnit } from '../lib/units'
import { UnitRangeFields } from './UnitRangeFields'
import type { ApiBookDetail, BookStatus } from '../types'

/** Formulário em texto (o que está nos campos); vira o patch na hora de salvar. */
interface FormState {
  title: string
  author: string
  cover_url: string
  genre: string
  published_year: string
  /** Total na unidade do livro (páginas, capítulos ou volumes). */
  total_pages: string
  format: BookFormat
  progress_unit: ProgressUnit
  /** Capítulo/volume inicial (texto; "1" na maioria dos livros). Só vale fora de páginas. */
  first_unit: string
  isbn: string
  language: string
  status: BookStatus
  rating: number | null
  date_started: string
  date_finished: string
  description: string
  notes: string
  store_url: string
  price: string
}

// Converte os detalhes do livro da API para o estado inicial do formulário.
const fromDetail = (b: ApiBookDetail): FormState => ({
  title: b.title ?? '',
  author: b.author ?? '',
  cover_url: b.cover_url ?? '',
  genre: b.genre ?? '',
  published_year: b.published_year != null ? String(b.published_year) : '',
  total_pages: b.total_pages != null ? String(b.total_pages) : '',
  format: asFormat(b.format),
  progress_unit: asUnit(b.progress_unit),
  first_unit: String(b.first_unit && b.first_unit > 0 ? b.first_unit : 1),
  isbn: b.isbn ?? '',
  language: b.language ?? '',
  status: (STATUS_ORDER as string[]).includes(b.status) ? (b.status as BookStatus) : 'quero_ler',
  rating: b.rating ?? null,
  date_started: b.date_started ? b.date_started.slice(0, 10) : '',
  date_finished: b.date_finished ? b.date_finished.slice(0, 10) : '',
  description: b.description ?? '',
  notes: b.notes ?? '',
  store_url: b.store_url ?? '',
  price: b.price != null ? String(b.price) : '',
})

// Campos de texto livre e como cada um vai para o servidor.
const TEXT = ['author', 'cover_url', 'genre', 'isbn', 'language', 'description', 'notes'] as const
// Campos numéricos inteiros enviados no patch de metadados.
const NUMS = ['published_year', 'total_pages'] as const

/** Monta o patch só com o que mudou. Campo opcional esvaziado entra em `clear`. Pura (testável). */
export function buildPatch(before: FormState, after: FormState): MetadataPatch {
  const patch: MetadataPatch = {}
  const clear: string[] = []
  if (after.title.trim() !== before.title.trim()) patch.title = after.title.trim()
  if (after.format !== before.format) patch.format = after.format
  if (after.progress_unit !== before.progress_unit) patch.progress_unit = after.progress_unit
  // Capítulo/volume inicial: só vai quando muda e o livro não é contado em páginas (lá o servidor zera).
  if (after.progress_unit !== 'pages' && after.first_unit.trim() !== before.first_unit.trim() && after.first_unit.trim()) {
    patch.first_unit = Math.round(Number(after.first_unit))
  }
  for (const k of TEXT) {
    const v = after[k].trim()
    if (v === before[k].trim()) continue
    if (v) patch[k] = v
    else clear.push(k)
  }
  for (const k of NUMS) {
    if (after[k].trim() === before[k].trim()) continue
    if (after[k].trim()) patch[k] = Math.round(Number(after[k]))
    else clear.push(k)
  }
  if (after.store_url.trim() !== before.store_url.trim()) {
    if (after.store_url.trim()) patch.store_url = normalizeUrl(after.store_url)
    else clear.push('store_url')
  }
  if (after.price.trim() !== before.price.trim()) {
    if (after.price.trim()) patch.price = Number(after.price.replace(',', '.'))
    else clear.push('price')
  }
  if (after.rating !== before.rating) {
    if (after.rating) patch.rating = after.rating
    else clear.push('rating')
  }
  for (const k of ['date_started', 'date_finished'] as const) {
    if (after[k] === before[k]) continue
    if (after[k]) patch[k] = after[k]
    else clear.push(k)
  }
  if (clear.length) patch.clear = clear
  return patch
}

/** Erros de validação por campo (vazio = pode salvar). Pura (testável). */
export function validateForm(f: FormState, today: string): Record<string, string> {
  const e: Record<string, string> = {}
  if (!f.title.trim()) e.title = 'O título é obrigatório.'
  if (f.total_pages.trim() && !(Number(f.total_pages) > 0)) e.total_pages = 'Use um número maior que zero.'
  // Fora de páginas, confere também o capítulo/volume inicial e se o último não vem antes dele.
  if (f.progress_unit !== 'pages') {
    const r = validateRange({ first: f.first_unit, last: f.total_pages })
    if (r.first) e.first_unit = r.first
    if (r.last && !e.total_pages) e.total_pages = r.last
  }
  if (f.published_year.trim() && !/^\d{1,4}$/.test(f.published_year.trim())) e.published_year = 'Ano com até 4 dígitos.'
  if (f.price.trim() && !(Number(f.price.replace(',', '.')) >= 0)) e.price = 'Preço inválido.'
  if (f.date_started && f.date_started > today) e.date_started = 'O início não pode ser no futuro.'
  if (f.date_finished && f.date_finished > today) e.date_finished = 'O término não pode ser no futuro.'
  if (f.date_started && f.date_finished && f.date_finished < f.date_started) e.date_finished = 'O término não pode vir antes do início.'
  return e
}

// Modal de edição completa dos metadados e status de um livro.
export function BookForm({ book, onClose }: { book: ApiBookDetail; onClose: () => void }) {
  const frieren = useFrieren()
  const initial = fromDetail(book)
  const [f, setF] = useState<FormState>(initial)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  // Respostas das gravações, na ordem: dizem como desfazer tudo junto. Ficam guardadas entre tentativas: se a situação
  // falhar depois de os dados serem gravados, salvar de novo ainda desfaz desde o começo.
  const answers = useRef<{ undo?: UndoStep }[]>([])
  // Atualiza campos do formulário e limpa os erros de validação.
  const set = (patch: Partial<FormState>) => { setF((cur) => ({ ...cur, ...patch })); setErrors({}) }

  // Indica se houve alterações em relação ao estado inicial.
  // Com sessões registradas a unidade fica travada: os números antigos passariam a significar outra coisa.
  // (current_page vem da última sessão; o servidor também recusa a troca.)
  const hasSessions = (book.current_page ?? 0) > 0

  // Trocar o formato sugere a unidade dele — mas só enquanto ela ainda é a sugestão do formato anterior
  // (quem já escolheu outra à mão não é surpreendido) e se não está travada.
  const changeFormat = (format: BookFormat) => {
    const followsSuggestion = f.progress_unit === defaultUnitFor(f.format)
    set(!hasSessions && followsSuggestion ? { format, progress_unit: defaultUnitFor(format) } : { format })
  }

  // Virar "Lido" sem data de término sugere hoje, à vista no campo "Terminei em". Mudar de ideia tira a sugestão.
  const changeStatus = (status: BookStatus) => {
    if (status === 'lido' && !f.date_finished) set({ status, date_finished: frieren.today })
    else if (f.status === 'lido' && initial.status !== 'lido' && !initial.date_finished) set({ status, date_finished: '' })
    else set({ status })
  }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('livro', f, setF, { item: book.id, title: () => 'mudanças neste livro' })
  // Valida o formulário e envia apenas as alterações para o servidor.
  const submit = async () => {
    const e = validateForm(f, frieren.today)
    setErrors(e)
    if (Object.keys(e).length) return
    setSaving(true)
    try {
      const patch = buildPatch(initial, f)
      // Livro com sessões: a troca de unidade vai confirmada pelo próprio formulário (o aviso fica no campo).
      if (patch.progress_unit && hasSessions) patch.allow_unit_change = true
      if (Object.keys(patch).length) answers.current.push(await frierenApi.updateMetadata(book.id, patch))
      // O status vai à parte: o servidor ajusta as datas junto (início ao ler, data do abandono…).
      if (f.status !== initial.status) {
        answers.current.push(await frierenApi.setStatus(book.id, f.status))
        // Lido com a data apagada de propósito ("li há anos"): o servidor pôs hoje, então tira.
        if (f.status === 'lido' && !f.date_finished) answers.current.push(await frierenApi.updateMetadata(book.id, { clear: ['date_finished'] }))
      }
      frieren.reload()
      toast('Livro atualizado', { tone: 'success', undo: undoAction(undoOf(frierenApi, book.id, answers.current), frieren.reload) })
      kept.done()
      onClose()
    } catch (err) {
      kept.failed(err)
      setErrors({ form: err instanceof Error ? err.message : 'Não foi possível salvar. Tente de novo.' })
      setSaving(false)
    }
  }

  // Campo de texto simples ligado ao formulário (sem repetir o mesmo código 10 vezes).
  const text = (k: keyof FormState, label: string, placeholder?: string, hint?: string) => (
    <Field label={label} error={errors[k]} hint={hint}>
      {(a) => <Input {...a} value={f[k] as string} placeholder={placeholder} onChange={(e) => set({ [k]: e.target.value } as Partial<FormState>)} />}
    </Field>
  )

  return (
    <Modal
      title="Editar livro"
      size="lg"
      draft={kept}
      onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}
    >
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <div className="fr-coveredit">
          <Img src={f.cover_url.trim() || null} ratio="poster" className="fr-coverprev" alt="Prévia da capa" fallback={<Icon name="book" size={28} />} />
          <div className="ds-stack fr-grow">
            {text('cover_url', 'URL da capa', 'https://…', 'Cole o endereço de uma imagem.')}
            {text('title', 'Título')}
            {text('author', 'Autor')}
          </div>
        </div>

        <Field label="Situação">
          {(a) => (
            <Select {...a} value={f.status} onChange={(e) => changeStatus(e.target.value as BookStatus)}>
              {STATUS_ORDER.map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
            </Select>
          )}
        </Field>

        <Field label="Nota" hint="De meia a cinco estrelas.">
          {() => (
            <div className="ds-inline">
              <RateInput value={f.rating ?? 0} onChange={(v) => set({ rating: v || null })} />
              {f.rating !== null && <Button size="sm" variant="ghost" onClick={() => set({ rating: null })}>limpar</Button>}
            </div>
          )}
        </Field>

        <div className="ds-cols2">
          {(['date_started', 'date_finished'] as const).map((k) => (
            <Field key={k} label={k === 'date_started' ? 'Comecei em' : 'Terminei em'} error={errors[k]}>
              {(a) => (
                <div className="ds-inline">
                  <DatePicker {...a} value={f[k]} onChange={(v) => set({ [k]: v } as Partial<FormState>)} />
                  {f[k] && <Button size="sm" variant="ghost" onClick={() => set({ [k]: '' } as Partial<FormState>)}>limpar</Button>}
                </div>
              )}
            </Field>
          ))}
        </div>

        <Field label="Resenha">{(a) => <Textarea {...a} rows={4} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>


        {/* O que quase nunca muda. Um erro lá dentro abre a seção sozinho. */}
        <MoreFields filled={['published_year', 'total_pages', 'first_unit', 'genre', 'language', 'isbn', 'price', 'store_url'].some((k) => errors[k])}>
          <div className="ds-cols2">
            {text('genre', 'Gênero', 'Ex.: Fantasia, Aventura', 'Separe vários com vírgula.')}
            {text('language', 'Idioma', 'Ex.: pt, en')}
            <Field label="Ano de publicação" error={errors.published_year}>{(a) => <NumberInput {...a} value={f.published_year} onChange={(e) => set({ published_year: e.target.value })} />}</Field>
            <Field label="Formato">
              {(a) => (
                <Select {...a} value={f.format} onChange={(e) => changeFormat(e.target.value as BookFormat)}>
                  {FORMATS.map((x) => <option key={x} value={x}>{formatLabel(x)}</option>)}
                </Select>
              )}
            </Field>
            <Field label="Contar em" hint={hasSessions && f.progress_unit !== initial.progress_unit
                ? 'As sessões já registradas mantêm os números, agora lidos nesta unidade. Revise-as depois.'
                : 'A unidade dos registros de leitura.'}>
              {(a) => (
                <Select {...a} value={f.progress_unit} onChange={(e) => set({ progress_unit: e.target.value as ProgressUnit })}>
                  {UNITS.map((u) => <option key={u} value={u}>{unitName(u).charAt(0).toUpperCase() + unitName(u).slice(1)}</option>)}
                </Select>
              )}
            </Field>
            {f.progress_unit === 'pages'
              ? <Field label={totalLabel(f.progress_unit)} error={errors.total_pages}>{(a) => <NumberInput {...a} min={1} value={f.total_pages} onChange={(e) => set({ total_pages: e.target.value })} />}</Field>
              : <UnitRangeFields unit={f.progress_unit} value={{ first: f.first_unit, last: f.total_pages }} errors={{ first: errors.first_unit, last: errors.total_pages }}
                  onChange={(r) => set({ first_unit: r.first, total_pages: r.last })} />}
            {text('isbn', 'ISBN')}
          </div>
          <Field label="Sinopse">{(a) => <Textarea {...a} rows={3} value={f.description} onChange={(e) => set({ description: e.target.value })} />}</Field>
          <div className="ds-cols2">
            {text('store_url', 'Link da loja', 'amazon.com.br/…')}
            <Field label="Preço" error={errors.price}>{(a) => <Input {...a} inputMode="decimal" value={f.price} placeholder="Ex.: 49,90" onChange={(e) => set({ price: e.target.value })} />}</Field>
          </div>
        </MoreFields>

        {errors.form && <p className="ds-errmsg" role="alert">{errors.form}</p>}
      </div>
    </Modal>
  )
}
