// Página do livro (DetailPage do DS). Cabeçalho com capa, situação, gênero e nota; ações: registrar leitura,
// curtir, trocar a situação (os 7 status, com "Desfazer"), estantes, e o menu ⋯ (editar, vitrine, excluir).
// Abas: Visão geral (sinopse, resenha — nota do Caderno editada aqui —, ficha), Diário (as sessões deste livro,
// com editar/excluir) e Marcações (trechos coloridos).

import { useState } from 'react'
import {
  Button, Chip, DetailPage, EmptyState, ErrorState, hueFromName, Icon, IconButton, InfoRow, LoadingState, Menu, Page,
  ProgressBar, SectionHeader, StatusChip, Tag, type MenuItem,
} from '../../../design'
import { fmtDate, fmtMoney } from '../../../design/core/format'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { ItemNoteField } from '../../kurisu/components/ItemNoteField'
import { BookForm } from '../components/BookForm'
import { BookMarks } from '../components/BookMarks'
import { SessionEditor } from '../components/SessionEditor'
import { ShelfPicker } from '../components/ShelfPicker'
import { useFrieren } from '../context'
import { frierenApi } from '../frierenApi'
import { domainOf, normalizeBook, normalizeUrl } from '../lib/normalize'
import { emptyDraft, startPosition } from '../lib/log'
import { deleteSession } from '../lib/sessions'
import { undoAction, undoOf } from '../lib/submit'
import { formatLabel, rangeLabel, unitCount, unitName, unitSingular, withArticle } from '../lib/units'
import { STATUS, STATUS_ORDER } from '../lib/status'
import { useLoad } from '../lib/useLoad'
import type { ApiHistoryLog, Book, BookStatus, Session } from '../types'

// A vitrine de favoritos do Início tem 4 vagas; para entrar outro livro, é preciso tirar um.
const MAX_FAVORITES = 4

/** Sessões do histórico no formato do Diário (para reaproveitar o editor e o excluir com "Desfazer"). */
export function toSessions(logs: ApiHistoryLog[], book: Book): Session[] {
  return [...logs].reverse().map((l) => {
    const page = l.page_end ?? 0
    const cycle = Math.max(1, l.cycle ?? 1)
    const isReread = !!(l.is_reread || cycle > 1)
    const d = l.date.slice(0, 10)
    // Marca "terminou" só no dia da conclusão (do ciclo atual ou da releitura); página inicial ≤ 1 = "começou"; o resto é progresso.
    const finishedDay = isReread ? book.rereadDates.includes(d) : (book.finished === d)
    const kind: Session['kind'] = finishedDay ? 'finished' : (l.page_start ?? 0) <= 1 ? 'started' : 'progress'
    return { id: l.id, date: d, bookId: book.id, title: book.title, author: book.author, pages: l.pages_read ?? 0, page, unit: book.unit, note: l.session_notes ?? '', cycle, isReread, kind }
  })
}

/** Resenha na própria página: o texto mora na nota do livro no Caderno da Kurisu (spec 080) e a Frieren guarda o espelho. */
function Review({ book }: { book: Book }) {
  return <ItemNoteField agent="frieren" type="book" id={book.id} section="resenha" label="Resenha" placeholder="O que esse livro deixou em você?" />
}

/** Detalhe do livro (`DetailPage`): situação, curtir, favoritar, releitura, resenha, sessões e marcações. */
export function BookDetail({ id }: { id: string }) {
  const frieren = useFrieren()
  const { state, retry } = useLoad(async () => {
    const [detail, logs, favorites] = await Promise.all([
      frierenApi.detail(id),
      frierenApi.history(id).catch(() => [] as ApiHistoryLog[]),
      frierenApi.favorites().catch(() => null),
    ])
    return { detail, logs, favorites }
  }, [id, frieren.rev])
  const [tab, setTab] = useState('geral')
  const [menu, setMenu] = useState<'more' | 'status' | null>(null)
  const [dialog, setDialog] = useState<'edit' | 'shelves' | null>(null)
  const [editing, setEditing] = useState<Session | null>(null)

  const back = () => frieren.goto('catalog')
  if (state.status === 'loading') return <Page><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') {
    return (
      <Page>
        <ErrorState title="Não foi possível abrir o livro" hint="Ele pode ter sido excluído, ou a conexão falhou." onRetry={retry} />
        <div><Button icon="left" onClick={back}>Voltar para a Biblioteca</Button></div>
      </Page>
    )
  }

  const { detail, logs, favorites } = state.data
  // O catálogo do shell traz a última leitura; o detalhe traz a sinopse. Junta os dois.
  const listed = frieren.books.find((b) => b.id === id)
  const book: Book = { ...normalizeBook({ ...detail, last_read: listed?.lastRead ?? null }), page: listed?.page ?? detail.current_page ?? 0, progress: listed?.progress ?? null }
  const sessions = toSessions(logs, book)
  const favIds = favorites?.map((f) => f.id) ?? []
  const isFav = favIds.includes(book.id)
  const meta = STATUS[book.status]

  // Trocar a situação é reversível: o aviso oferece Desfazer, que devolve também as datas.
  const changeStatus = async (next: BookStatus) => {
    if (next === book.status) return
    // "Lido" pede o dia e a nota: abre o formulário já marcado como terminado. A página fica onde estava, para não
    // registrar hoje páginas que talvez tenham sido lidas há tempos.
    if (next === 'lido') {
      frieren.openLog({ draft: { ...emptyDraft(frieren.today, book.id, startPosition(book)), finished: true } })
      return
    }
    try {
      const done = await frierenApi.setStatus(book.id, next)
      frieren.reload()
      toast(`${book.title}: ${STATUS[next].label}`, { tone: 'success', undo: undoAction(undoOf(frierenApi, book.id, [done]), frieren.reload) })
    } catch { toast('Não foi possível mudar a situação.', { tone: 'error' }) }
  }

  const toggleLike = async () => {
    const next = !book.liked
    try {
      await frierenApi.like(book.id, next)
      frieren.reload()
      toast(next ? 'Curtido' : 'Curtida removida', { undo: () => { void frierenApi.like(book.id, !next).then(frieren.reload) } })
    } catch { toast('Não foi possível curtir agora.', { tone: 'error' }) }
  }

  // Favoritar mexe na lista inteira da vitrine (limite de `MAX_FAVORITES`); o Desfazer regrava a lista anterior.
  const toggleFavorite = async () => {
    if (!favorites) return
    if (!isFav && favIds.length >= MAX_FAVORITES) { toast(`A vitrine já tem ${MAX_FAVORITES} livros. Tire um no Início para abrir espaço.`); return }
    const next = isFav ? favIds.filter((x) => x !== book.id) : [...favIds, book.id]
    try {
      await frierenApi.setFavorites(next)
      frieren.reload()
      toast(isFav ? 'Saiu da vitrine' : 'Entrou na vitrine de favoritos', { tone: 'success', undo: () => { void frierenApi.setFavorites(favIds).then(frieren.reload) } })
    } catch { toast('Não foi possível mudar a vitrine.', { tone: 'error' }) }
  }

  // Excluir é um soft delete (some das telas, mas dá para restaurar), por isso o Desfazer funciona.
  const remove = async () => {
    const ok = await confirm({
      title: `Excluir “${book.title}”?`,
      body: 'O livro sai da biblioteca, das estantes e das estatísticas. Você pode desfazer logo em seguida.',
      confirmLabel: 'Excluir',
      danger: true,
    })
    if (!ok) return
    try {
      await frierenApi.delete(book.id)
      frieren.reload()
      back()
      toast('Livro excluído', { undo: () => { frierenApi.restore(book.id).then(frieren.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
    } catch { toast('Não foi possível excluir o livro.', { tone: 'error' }) }
  }

  // Releitura abre um novo ciclo de leitura, sem apagar as sessões do ciclo anterior.
  const beginReread = async () => {
    try {
      await frierenApi.startReread(book.id)
      frieren.reload()
      toast(`Releitura de ${book.title} iniciada`, { tone: 'success' })
    } catch { toast('Não foi possível iniciar a releitura.', { tone: 'error' }) }
  }

  // Cancelar a releitura volta o livro a "lido"; as sessões registradas no ciclo continuam no diário.
  const stopReread = async () => {
    const ok = await confirm({
      title: `Cancelar releitura de “${book.title}”?`,
      body: 'O livro volta ao estado lido. As sessões já registradas continuam salvas no diário.',
      confirmLabel: 'Cancelar releitura',
    })
    if (!ok) return
    try {
      await frierenApi.cancelReread(book.id)
      frieren.reload()
      toast('Releitura cancelada')
    } catch { toast('Não foi possível cancelar a releitura.', { tone: 'error' }) }
  }

  const moreItems: MenuItem[] = [
    ...(book.isRereading ? [{ id: 'cancel-reread', label: 'Cancelar releitura', onSelect: () => { void stopReread() } }] : []),
    { id: 'edit', label: 'Editar dados', onSelect: () => setDialog('edit') },
    { id: 'fav', label: isFav ? 'Tirar da vitrine de favoritos' : 'Pôr na vitrine de favoritos', disabled: !favorites, onSelect: () => { void toggleFavorite() } },
    { id: 'delete', label: 'Excluir livro', onSelect: () => { void remove() } },
  ]
  const statusItems: MenuItem[] = STATUS_ORDER.map((s) => ({ id: s, label: STATUS[s].label, checked: s === book.status, onSelect: () => { void changeStatus(s) } }))

  const bookShelves = frieren.shelves.filter((s) => book.shelves.includes(s.id))
  // Ficha do livro: só as linhas que têm valor.
  const facts = [
    // Formato (sempre que não for o padrão) e o total na unidade do livro: páginas, capítulos ou volumes.
    book.format !== 'fisico' ? { title: 'Formato', value: formatLabel(book.format) } : null,
    // Mangá de numeração contínua: mostra a faixa do volume (ex.: "cap. 24–36").
    rangeLabel(book.first, book.pages, book.unit) ? { title: 'Faixa', value: rangeLabel(book.first, book.pages, book.unit) as string } : null,
    book.pages ? { title: unitName(book.unit).charAt(0).toUpperCase() + unitName(book.unit).slice(1), value: book.page ? `${book.page} de ${book.pages}` : String(book.pages) } : null,
    book.rereadCount > 0 ? { title: 'Relido', value: book.rereadCount === 1 ? '1 vez' : `${book.rereadCount} vezes` } : null,
    // Livro sincronizado com a lista de mangás do MyAnimeList (o link para a série fica abaixo da ficha).
    book.malId ? { title: 'MyAnimeList', value: `mangá ${book.malId}` } : null,
    book.started ? { title: 'Comecei em', value: fmtDate(book.started) } : null,
    book.finished ? { title: 'Terminei em', value: fmtDate(book.finished) } : null,
    book.abandoned ? { title: 'Abandonei em', value: fmtDate(book.abandoned) } : null,
    book.addedAt ? { title: 'Na biblioteca desde', value: fmtDate(book.addedAt) } : null,
    book.genres.length ? { title: book.genres.length > 1 ? 'Gêneros' : 'Gênero', value: book.genres.join(', ') } : null,
    book.language ? { title: 'Idioma', value: book.language } : null,
    book.year ? { title: 'Publicado em', value: String(book.year) } : null,
    book.isbn ? { title: 'ISBN', value: book.isbn } : null,
    book.price != null ? { title: 'Preço', value: fmtMoney(book.price) } : null,
  ].filter((x): x is { title: string; value: string } => !!x)

  return (
    <Page>
      <DetailPage
        backLabel="Biblioteca"
        onBack={back}
        title={book.title}
        subtitle={[book.author, book.year].filter(Boolean).join(' · ') || undefined}
        chips={
          <>
            {book.isRereading
              ? <Tag pr><Icon name="rewatch" size={12} /> Relendo · {book.currentCycle}ª vez</Tag>
              : (meta.tone ? <StatusChip status={meta.tone} label={meta.label} /> : <Tag>{meta.label}</Tag>)}
            {book.genres.slice(0, 3).map((g) => <Tag key={g}>{g}</Tag>)}
          </>
        }
        rating={book.status === 'lido' ? book.rating : undefined}
        image={book.coverUrl}
        icon="book"
        hue={hueFromName(book.title)}
        tab={tab}
        onTab={setTab}
        actions={
          <>
            <Button variant="primary" icon="add" onClick={() => frieren.openLog({ bookId: book.id })}>Registrar leitura</Button>
            {book.status === 'lido' && !book.isRereading && (
              <Button icon="rewatch" onClick={() => void beginReread()}>Reler</Button>
            )}
            <Chip on={book.liked} icon="heart" aria-pressed={book.liked} onClick={() => void toggleLike()}>Curti</Chip>
            <span className="fr-menu">
              <Button icon={meta.icon} iconRight="down" aria-haspopup="menu" aria-expanded={menu === 'status'} onClick={() => setMenu(menu === 'status' ? null : 'status')}>{meta.label}</Button>
              {menu === 'status' && <Menu label="Mudar a situação" items={statusItems} onClose={() => setMenu(null)} />}
            </span>
            <Button icon="shelf" onClick={() => setDialog('shelves')}>Estantes</Button>
            <span className="fr-menu">
              <IconButton icon="more" label="Mais ações do livro" onClick={() => setMenu(menu === 'more' ? null : 'more')} />
              {menu === 'more' && <Menu label="Ações do livro" items={moreItems} onClose={() => setMenu(null)} />}
            </span>
          </>
        }
        tabs={[
          {
            id: 'geral', label: 'Visão geral',
            content: (
              <>
                {(book.status === 'lendo' || book.isRereading) && book.progress !== null && (
                  <section className="ds-card fr-pad">
                    <ProgressBar value={book.progress * 100} label={`${book.isRereading ? `Releitura (${book.currentCycle}ª vez) · ` : ''}${Math.round(book.progress * 100)}% lido · ${unitSingular(book.unit)} ${book.page} de ${book.pages}`} />
                  </section>
                )}
                <section className="ds-card fr-pad"><p className="fr-synopsis">{detail.description || 'Sem sinopse. Use “Editar dados” para escrever uma.'}</p></section>
                <div className="fr-split">
                  <section aria-labelledby="fr-resenha">
                    <SectionHeader title="Resenha" id="fr-resenha" />
                    <Review book={book} />
                  </section>
                  <section aria-labelledby="fr-ficha">
                    <SectionHeader title="Ficha" id="fr-ficha" />
                    <div className="ds-list">{facts.map((f) => <InfoRow key={f.title} title={f.title} value={f.value} />)}</div>
                    {book.storeUrl && (
                      <a className="fr-store fr-store-block" href={normalizeUrl(book.storeUrl)} target="_blank" rel="noopener noreferrer">
                        <Icon name="store" size={14} /> Comprar em {domainOf(book.storeUrl)} <Icon name="forward" size={13} />
                      </a>
                    )}
                    {book.malId && (
                      <a className="fr-store fr-store-block" href={`https://myanimelist.net/manga/${book.malId}`} target="_blank" rel="noopener noreferrer">
                        <Icon name="forward" size={14} /> Ver no MyAnimeList <Icon name="forward" size={13} />
                      </a>
                    )}
                    <div className="ds-inline fr-wrap fr-shelfchips">
                      {bookShelves.map((s) => (
                        <Chip key={s.id} icon="shelf" onClick={() => frieren.goto({ view: 'shelves', shelfId: s.id })}>{s.name}</Chip>
                      ))}
                      <Chip icon="add" onClick={() => setDialog('shelves')}>{bookShelves.length ? 'Estantes' : 'Pôr numa estante'}</Chip>
                    </div>
                  </section>
                </div>
              </>
            ),
          },
          {
            id: 'diario', label: `Diário${sessions.length ? ` (${sessions.length})` : ''}`,
            content: sessions.length === 0
              ? <EmptyState icon="days" title="Nenhuma sessão ainda" hint="Registre até onde você leu para acompanhar o ritmo deste livro." action={<Button variant="primary" icon="add" onClick={() => frieren.openLog({ bookId: book.id })}>Registrar leitura</Button>} />
              : (
                <div className="ds-list">
                  {sessions.map((s) => (
                    <div key={s.id} className="ds-lrow fr-srow">
                      <span className="ds-lead"><Icon name={s.kind === 'finished' ? 'finished' : s.kind === 'started' ? 'book' : 'page'} size={18} /></span>
                      <span className="ds-t">
                        <b>{fmtDate(s.date)}{s.isReread ? ` · ${s.cycle > 1 ? `${s.cycle}ª vez` : 'Releitura'}` : ''}</b>
                        <span>{s.kind === 'finished' ? 'Terminou' : `+${unitCount(s.unit, s.pages)}`} · até {withArticle(s.unit)} {s.page}</span>
                        {s.note && <span className="fr-srev">{s.note}</span>}
                      </span>
                      <span className="fr-sact">
                        <IconButton icon="edit" label={`Editar sessão de ${fmtDate(s.date)}`} size={16} onClick={() => setEditing(s)} />
                        <IconButton icon="delete" label={`Excluir sessão de ${fmtDate(s.date)}`} size={16} onClick={() => void deleteSession(s, frieren.reload)} />
                      </span>
                    </div>
                  ))}
                </div>
              ),
          },
          { id: 'marcas', label: 'Marcações', content: <BookMarks bookId={book.id} /> },
        ]}
      />
      {dialog === 'edit' && <BookForm book={detail} onClose={() => setDialog(null)} />}
      {dialog === 'shelves' && <ShelfPicker book={book} onClose={() => setDialog(null)} />}
      {editing && <SessionEditor key={editing.id} session={editing} onClose={() => setEditing(null)} />}
    </Page>
  )
}
