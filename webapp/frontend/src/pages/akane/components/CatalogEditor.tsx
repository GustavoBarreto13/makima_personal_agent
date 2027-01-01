// Editar à mão os dados de catálogo de um filme (título, ano, direção, gêneros, duração, sinopse).
// Nota, curtida, sessões e etiquetas são pessoais e não passam por aqui.

import { useState } from 'react'
import { Button, CancelButton, Field, Input, Modal, NumberInput, TagInput, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { toast } from '../../../design/headless/toast'
import { akaneApi } from '../akaneApi'
import { useAkane } from '../context'
import { undoWith } from '../lib/undo'
import type { Movie } from '../types'

// Converte o texto do campo em número; campo vazio vira null (= "não informado"), não 0.
const num = (s: string): number | null => (s.trim() === '' ? null : Number(s))

export function CatalogEditor({ movie, onClose }: { movie: Movie; onClose: () => void }) {
  const akane = useAkane()
  const [title, setTitle] = useState(movie.title)
  // Ano e duração ficam como texto enquanto se digita (campo numérico aceita vazio); só viram número ao salvar.
  const [year, setYear] = useState(movie.year ? String(movie.year) : '')
  const [runtime, setRuntime] = useState(movie.runtime ? String(movie.runtime) : '')
  const [director, setDirector] = useState(movie.director)
  const [genres, setGenres] = useState(movie.genres)
  const [overview, setOverview] = useState(movie.overview ?? '')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)

  // Aceita até 5 anos à frente: filmes anunciados ainda sem estreia.
  const maxYear = Number(akane.today.slice(0, 4)) + 5
  // Alguma coisa mudou? (listas são comparadas pelo conteúdo, não pela referência).

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('filme', { title, year, runtime, director, genres, overview }, (v) => { setTitle(v.title); setYear(v.year); setRuntime(v.runtime); setDirector(v.director); setGenres(v.genres); setOverview(v.overview) }, { item: movie.id, title: () => 'mudanças neste filme' })
  // Valida tudo antes de enviar e junta os erros por campo; 1888 é o primeiro filme da história, 1500 min é o teto de duração aceito.
  const save = async () => {
    const e: Record<string, string> = {}
    const y = num(year)
    const r = num(runtime)
    if (!title.trim()) e.title = 'O título não pode ficar vazio.'
    if (y !== null && (!Number.isInteger(y) || y < 1888 || y > maxYear)) e.year = `Informe um ano entre 1888 e ${maxYear}.`
    if (r !== null && (!Number.isInteger(r) || r <= 0 || r > 1500)) e.runtime = 'Informe a duração em minutos (ex.: 120).'
    setErrors(e)
    if (Object.keys(e).length) return
    setSaving(true)
    try {
      const { previous } = await akaneApi.updateCatalog(movie.id, {
        title: title.trim(), ...(y !== null ? { year: y } : {}), ...(r !== null ? { runtime: r } : {}), director, genres, overview,
      })
      akane.reload()
      toast('Dados do filme atualizados', { tone: 'success', undo: previous && undoWith(() => akaneApi.undoChange(movie.id, previous), akane.reload) })
      kept.done()
      onClose()
    } catch (err) {
      kept.failed(err)
      setErrors({ form: err instanceof Error ? err.message : 'Não foi possível salvar.' })
      setSaving(false)
    }
  }

  return (
    <Modal
      title="Editar dados do filme"
      draft={kept}
      onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" disabled={saving} onClick={() => void save()}>Salvar</Button></>}
    >
      <div className="ds-stack">
        <Field label="Título" error={errors.title}>{(a) => <Input {...a} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <div className="ds-cols2">
          <Field label="Ano" error={errors.year}>{(a) => <NumberInput {...a} value={year} onChange={(e) => setYear(e.target.value)} />}</Field>
          <Field label="Duração (min)" error={errors.runtime}>{(a) => <NumberInput {...a} value={runtime} onChange={(e) => setRuntime(e.target.value)} />}</Field>
        </div>
        <Field label="Direção" hint="Enter para adicionar mais de uma pessoa.">{(a) => <TagInput id={a.id} value={director} onChange={setDirector} />}</Field>
        <Field label="Gêneros">{(a) => <TagInput id={a.id} value={genres} onChange={setGenres} />}</Field>
        <Field label="Sinopse">{(a) => <Textarea {...a} rows={5} value={overview} onChange={(e) => setOverview(e.target.value)} />}</Field>
        {errors.form && <p className="ds-errmsg" role="alert">{errors.form}</p>}
      </div>
    </Modal>
  )
}
