// Adicionar livro: buscar no Google Books, escolher a edição e o status inicial. Sem resultado (ou com a busca
// fora do ar), adiciona só pelo título digitado. O erro de livro repetido aparece no próprio formulário.

import { useState } from 'react'
import { Button, Chip, Field, Icon, Img, Input, Modal } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { useFrieren } from '../context'
import { frierenApi } from '../frierenApi'
import { STATUS } from '../lib/status'
import { undoAction } from '../lib/submit'
import { defaultUnitFor, FORMATS, formatLabel, UNITS, unitName, validateRange, type BookFormat, type ProgressUnit, type RangeText } from '../lib/units'
import { UnitRangeFields } from './UnitRangeFields'
import type { BookStatus, GoogleBook } from '../types'

// Os mesmos status iniciais do shell antigo, mais "Na estante" (tenho o livro, ainda não comecei).
const INITIAL: BookStatus[] = ['quero_ler', 'lendo', 'estante', 'wishlist', 'lido']

// Modal de adicionar livro; `initialTitle` pré-preenche a busca (vem da linha rápida). Ao salvar, recarrega a biblioteca e fecha.
export function AddBookForm({ initialTitle = '', onClose }: { initialTitle?: string; onClose: () => void }) {
  const frieren = useFrieren()
  const [query, setQuery] = useState(initialTitle)
  const [results, setResults] = useState<GoogleBook[]>([])
  const [searching, setSearching] = useState(false)
  // `searched` = já buscou ao menos uma vez (para só mostrar "nada encontrado" depois de uma busca de verdade).
  const [searched, setSearched] = useState(false)
  // Edição escolhida na lista do Google; null = adicionar só pelo título digitado.
  const [selected, setSelected] = useState<GoogleBook | null>(null)
  const [status, setStatus] = useState<BookStatus>('quero_ler')
  // Formato (físico, e-book, audiobook, mangá/HQ) e a unidade em que o progresso será contado.
  const [format, setFormat] = useState<BookFormat>('fisico')
  const [unit, setUnit] = useState<ProgressUnit>('pages')
  // Total de capítulos/volumes digitado à mão: o Google só conhece páginas impressas.
  // Faixa do livro: capítulo/volume inicial e último (o Vol. 2 de um mangá pode ir do 24 ao 36).
  const [range, setRange] = useState<RangeText>({ first: '1', last: '' })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  // Busca no Google Books; falha de rede não bloqueia: o usuário ainda pode adicionar pelo título.
  const search = async () => {
    const q = query.trim()
    if (!q || searching) return
    setSearching(true); setError(''); setSelected(null)
    try {
      setResults(await frierenApi.searchGoogle(q))
    } catch {
      setResults([])
      setError('A busca não respondeu agora. Você pode adicionar pelo título mesmo assim.')
    } finally {
      setSearching(false); setSearched(true)
    }
  }

  // Valida e grava o livro. Só manda os metadados do Google se uma edição foi escolhida.
  const add = async () => {
    const title = (selected?.title ?? query).trim()
    if (!title) { setError('Digite o título do livro.'); return }
    if (unit !== 'pages' && Object.keys(validateRange(range)).length) { setError('Confira o capítulo inicial e o último.'); return }
    setSaving(true); setError('')
    try {
      // Os metadados da edição escolhida vão junto: o servidor não precisa rebuscar (e não troca de edição).
      const { id } = await frierenApi.add({
        title,
        status,
        format,
        progress_unit: unit,
        // Fora de páginas, o total vem do campo manual (o pageCount do Google não serve para capítulos/volumes).
        ...(unit !== 'pages' && range.last.trim() ? { total_pages: Math.round(Number(range.last)) } : {}),
        ...(unit !== 'pages' && Math.round(Number(range.first)) > 1 ? { first_unit: Math.round(Number(range.first)) } : {}),
        ...(selected ? {
          google_books_id: selected.google_books_id || undefined,
          author: selected.author || undefined,
          ...(unit === 'pages' ? { total_pages: selected.total_pages ?? undefined } : {}),
          isbn: selected.isbn || undefined,
          cover_url: selected.cover_url || undefined,
          description: selected.description || undefined,
          genre: selected.genre || undefined,
          language: selected.language || undefined,
          published_year: selected.published_year ?? undefined,
        } : {}),
      })
      frieren.reload()
      // Livro repetido cai no erro abaixo, então aqui ele é sempre novo: desfazer é tirá-lo.
      toast(`${title} entrou na biblioteca`, { tone: 'success', undo: undoAction(() => frierenApi.delete(id), frieren.reload) })
      onClose()
    } catch (e) {
      // A mensagem do servidor já diz o motivo (ex.: "já está no catálogo").
      // `replace` tira tags HTML que algum erro do servidor possa trazer, para o texto aparecer limpo.
      setError(e instanceof Error ? e.message.replace(/<[^>]+>/g, '') : 'Não foi possível adicionar. Tente de novo.')
      setSaving(false)
    }
  }

  // `dirty` avisa o Modal para confirmar antes de fechar se já houve digitação ou escolha.
  return (
    <Modal
      title="Adicionar livro"
      size="lg"
      dirty={query.trim() !== initialTitle.trim() || !!selected}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancelar</Button>
          <Button variant="primary" icon="add" disabled={saving || !(selected?.title ?? query).trim()} onClick={() => void add()}>
            {selected ? 'Adicionar' : 'Adicionar pelo título'}
          </Button>
        </>
      }
    >
      <div className="ds-stack">
        <Field label="Título, autor ou ISBN" hint="Enter busca no Google Books.">
          {(a) => (
            <div className="ds-inline fr-searchrow">
              <Input
                {...a}
                value={query}
                autoFocus
                placeholder="Ex.: O Hobbit"
                autoComplete="off"
                onChange={(e) => { setQuery(e.target.value); setSelected(null) }}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void search() } }}
              />
              <Button icon="search" disabled={searching || !query.trim()} onClick={() => void search()}>{searching ? 'Buscando…' : 'Buscar'}</Button>
            </div>
          )}
        </Field>

        {results.length > 0 && (
          <div className="ds-list" aria-label="Resultados do Google Books">
            {results.map((r) => {
              const on = selected?.google_books_id === r.google_books_id
              return (
                <button key={r.google_books_id || r.title} type="button" className="ds-lrow fr-hit" aria-pressed={on} onClick={() => setSelected(on ? null : r)}>
                  <Img src={r.cover_url} ratio="poster" size="mini" className="fr-mini" fallback={<Icon name="book" size={16} />} />
                  <span className="ds-t">
                    <b>{r.title}</b>
                    <span>{[r.author, r.published_year, r.total_pages ? `${r.total_pages} págs.` : null].filter(Boolean).join(' · ')}</span>
                  </span>
                  {on && <Icon name="check" size={16} label="Escolhido" />}
                </button>
              )
            })}
          </div>
        )}
        {searched && !searching && results.length === 0 && !error && (
          <p className="ds-hint">Nada encontrado no Google Books. Você pode adicionar pelo título mesmo assim.</p>
        )}

        <Field label="Status inicial">
          {() => (
            <div className="ds-inline fr-wrap" role="radiogroup" aria-label="Status inicial">
              {INITIAL.map((s) => (
                <Chip key={s} on={status === s} icon={STATUS[s].icon} role="radio" aria-checked={status === s} onClick={() => setStatus(s)}>{STATUS[s].label}</Chip>
              ))}
            </div>
          )}
        </Field>

        <Field label="Formato" hint="Audiobook e mangá costumam ser acompanhados por capítulos ou volumes.">
          {() => (
            <div className="ds-inline fr-wrap" role="radiogroup" aria-label="Formato">
              {FORMATS.map((x) => (
                <Chip key={x} on={format === x} role="radio" aria-checked={format === x}
                  onClick={() => { setFormat(x); setUnit(defaultUnitFor(x)); setRange({ first: '1', last: '' }) }}>{formatLabel(x)}</Chip>
              ))}
            </div>
          )}
        </Field>

        <Field label="Contar em">
          {() => (
            <div className="ds-inline fr-wrap" role="radiogroup" aria-label="Unidade do progresso">
              {UNITS.map((u) => (
                <Chip key={u} on={unit === u} role="radio" aria-checked={unit === u} onClick={() => { setUnit(u); setRange({ first: '1', last: '' }) }}>
                  {unitName(u).charAt(0).toUpperCase() + unitName(u).slice(1)}
                </Chip>
              ))}
            </div>
          )}
        </Field>

        {unit !== 'pages' && (
          <UnitRangeFields unit={unit} value={range} onChange={setRange} errors={validateRange(range)} optionalLast />
        )}

        {error && <p className="ds-errmsg" role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
