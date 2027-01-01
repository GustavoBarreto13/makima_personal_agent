import { useEffect, useState } from 'react'
import { Button, CancelButton, Field, Img, Input, DatePicker, Modal, PersonPicker, RateInput, Select, Textarea, toast, type PersonOption } from '../../design'
import { useFormDraft } from '../../lib/useFormDraft'
import { createPerson, resolveNames, searchPeople, type Resolution } from './people'
import {
  get,
  inOrder,
  post,
  patch,
  today,
  platforms,
  statuses,
  milestones,
  options,
  type Game,
  type Detail,
  type Draft,
  type Request,
  type Search,
} from './games'

export function choices(labels: Record<string, string>) {
  return options(labels).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ))
}
/**
 * Campo de pessoas da Komi. Nomes vindos da captura (`+Ana`) são resolvidos sozinhos quando só
 * uma pessoa bate; com 0 ou várias o usuário escolhe (ou cadastra/ignora). `onBlocking` avisa
 * o formulário enquanto houver nome sem decisão, para não salvar nada pela metade.
 */
export function PeopleField({
  names = [],
  value,
  onChange,
  onBlocking,
}: {
  names?: string[]
  value: PersonOption[]
  onChange: (people: PersonOption[]) => void
  onBlocking?: (pending: number) => void
}) {
  const [pending, setPending] = useState<Resolution[]>([])
  const [failed, setFailed] = useState(false)
  const key = names.join('|')
  useEffect(() => {
    if (!names.length) return
    let live = true
    onBlocking?.(names.length)
    resolveNames(names)
      .then((all) => {
        if (!live) return
        const auto = all.filter((r) => r.match === 'one').map((r) => ({ ...r.people[0] }))
        onChange([...value, ...auto.filter((p) => !value.some((v) => v.id === p.id))])
        setPending(all.filter((r) => r.match !== 'one'))
      })
      .catch(() => {
        if (!live) return
        setFailed(true)
        setPending(names.map((name) => ({ name, match: 'none' as const, people: [] })))
      })
    return () => {
      live = false
    }
    // Resolve só uma vez por conjunto de nomes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  useEffect(() => {
    onBlocking?.(pending.length)
  }, [pending.length, onBlocking])
  const settle = (name: string, person?: PersonOption) => {
    if (person && !value.some((v) => v.id === person.id)) onChange([...value, person])
    setPending((list) => list.filter((r) => r.name !== name))
  }
  return (
    <div className="ft-stack">
      {failed && <small>Não consegui consultar a Komi agora. Escolha as pessoas abaixo ou ignore o nome.</small>}
      {pending.map((r) => (
        <div key={r.name} className="ft-stack" role="group" aria-label={`Quem é ${r.name}?`}>
          <small>
            {r.match === 'none' ? `Não achei “${r.name}” na Komi.` : `Quem é “${r.name}”?`}
          </small>
          <div className="ft-actions">
            {r.people.map((p) => (
              <Button key={p.id} onClick={() => settle(r.name, p)}>
                {p.name}
                {p.hint ? ` · ${p.hint}` : ''}
              </Button>
            ))}
            {r.match === 'none' && !failed && (
              <Button
                onClick={() =>
                  void createPerson(r.name)
                    .then((p) => settle(r.name, p))
                    .catch(() => toast('Não foi possível cadastrar agora.', { tone: 'error' }))
                }
              >
                Cadastrar “{r.name}”
              </Button>
            )}
            <Button variant="ghost" onClick={() => settle(r.name)}>
              Ignorar
            </Button>
          </div>
        </div>
      ))}
      <PersonPicker value={value} onChange={onChange} search={searchPeople} onCreate={createPerson} />
    </div>
  )
}
/** O que está escrito nos campos do formulário (texto por nome do campo; caixa marcada = 'on'). */
type Written = Record<string, string>
const writtenIn = (form: HTMLFormElement): Written => Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, String(v)]))

export type FormProps = { run: Request; close: () => void; busy: boolean }
export function AddGame({
  run,
  close,
  busy,
  title = '',
  added,
  initial,
}: FormProps & { title?: string; added: (id: string) => void; initial?: Draft }) {
  const [q, setQ] = useState(title)
  const [results, setResults] = useState<Search[]>()
  const [loading, setLoading] = useState(false)
  const [status, setStatus] = useState(initial?.status ?? (initial?.duration_minutes ? 'jogando' : 'backlog'))
  const [platform, setPlatform] = useState(initial?.platform ?? 'pc')
  async function search() {
    setLoading(true)
    try {
      setResults((await get<{ results: Search[] }>('/search?q=' + encodeURIComponent(q.trim()))).results ?? [])
    } catch {
      toast('Busca indisponível. Você pode adicionar pelo título.', { tone: 'error' })
    } finally {
      setLoading(false)
    }
  }
  function add(item?: Search) {
    if (item?.local_id) {
      added(item.local_id)
      return
    }
    let game = {} as Game // preenchido quando o servidor responde
    const tags = initial?.tags
    run(
      () => inOrder(async () => {
        const res = await post<{ game: Game }>('', {
          title: item?.title ?? q.trim(),
          igdb_id: item?.igdb_id,
          status,
          platform_played: platform,
          via_gamepass: platform === 'pc_gamepass',
          enrich_metadata: !!item,
          price_paid: initial?.price,
        })
        game = res.game
        return res
      },
      // Tags da captura rápida vão junto (add_game não as recebe); se o jogo já existia, somam às dele.
      ...(tags?.length ? [() => patch('/' + game.id, { tags: [...new Set([...(game.tags ?? []), ...tags])] })] : [])),
      'Jogo no catálogo',
      () => added(game.id),
    )
  }
  return (
    <Modal
      title="Adicionar jogo"
      onClose={close}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            Cancelar
          </Button>
          <Button disabled={!q.trim() || busy} onClick={() => add()}>
            Adicionar só pelo título
          </Button>
        </>
      }
    >
      <form
        className="ft-stack"
        onSubmit={(e) => {
          e.preventDefault()
          void search()
        }}
      >
        <div className="ft-row">
          <Input
            required
            aria-label="Título"
            placeholder="Nome do jogo"
            value={q}
            disabled={loading}
            onChange={(e) => {
              setQ(e.target.value)
              setResults(undefined)
            }}
          />
          <Button type="submit" variant="primary" icon="search" disabled={!q.trim() || loading}>
            {loading ? 'Buscando…' : 'Buscar'}
          </Button>
        </div>
        <div className="ft-pair">
          <Field label="Status">
            {(ctrl) => (
              <Select {...ctrl} value={status} onChange={(e) => setStatus(e.target.value as Game['status'])}>
                {choices(statuses)}
              </Select>
            )}
          </Field>
          <Field label="Plataforma">
            {(ctrl) => (
              <Select {...ctrl} value={platform} onChange={(e) => setPlatform(e.target.value as Game['platform_played'])}>
                {choices(platforms)}
              </Select>
            )}
          </Field>
        </div>
        {results?.length === 0 && <p className="ft-muted">Nenhum resultado na IGDB. Você pode adicionar só pelo título abaixo.</p>}
        {results?.map((item) => (
          <div key={item.igdb_id} className="ft-row">
            <Img src={item.cover_url} size="mini" className="ft-thumb" />
            <span className="ft-grow">
              <strong>{item.title}</strong>
              {item.release_year ? <small>{item.release_year}</small> : null}
            </span>
            <Button disabled={busy} onClick={() => add(item)}>
              {item.local_id ? 'Abrir' : 'Adicionar'}
            </Button>
          </div>
        ))}
      </form>
    </Modal>
  )
}

export function Session({
  draft,
  games,
  run,
  close,
  busy,
  add,
}: FormProps & { draft: Draft; games: Game[]; add: () => void }) {
  const [day, setDay] = useState(draft.played_date ?? today())
  const [id, setId] = useState(draft.game_id ?? '')
  const game = games.find((g) => g.id === id)
  const [rating, rate] = useState(draft.rating ?? 0)
  const [platform, setPlatform] = useState(draft.platform ?? game?.platform_played ?? 'pc')
  const [status, setStatus] = useState(draft.status ?? '')
  const [people, setPeople] = useState<PersonOption[]>(draft.known ?? [])
  const [blocking, setBlocking] = useState(0)
  const [dayError, setDayError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  // Os campos de texto ficam no próprio formulário; aqui vai uma cópia deles, para o rascunho.
  const [written, setWritten] = useState<Written>({ min: String(draft.duration_minutes ?? ''), mark: draft.milestone ?? '', notes: draft.notes ?? '' })
  const [round, setRound] = useState(0) // sobe ao retomar um rascunho: monta o formulário de novo, já preenchido
  const kept = useFormDraft('jogo-sessao', { written, day, id, rating, platform, status, people }, (v) => {
    setWritten(v.written); setDay(v.day); setId(v.id); rate(v.rating); setPlatform(v.platform); setStatus(v.status); setPeople(v.people); setRound((n) => n + 1)
  }, { item: draft.id, title: (v) => games.find((g) => g.id === v.id)?.title ?? 'uma sessão', seeded: false })
  return (
    <Modal
      title={draft.id ? 'Editar sessão' : 'Registrar sessão'}
      onClose={close}
      draft={kept}
      footer={
        <>
          <CancelButton draft={kept} onClose={close} disabled={busy} />
          <Button type="submit" form="ft-session-form" variant="primary" disabled={!id || busy || blocking > 0}>
            Salvar sessão
          </Button>
        </>
      }
    >
      <form
        key={round}
        id="ft-session-form"
        className="ft-stack"
        onChange={(e) => {
          setWritten(writtenIn(e.currentTarget))
          if (formError) setFormError(null)
        }}
        onSubmit={(e) => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          if (day > today()) {
            setDayError('Escolha hoje ou uma data anterior.')
            return
          }
          setDayError(null)
          const body = {
            played_date: day,
            platform,
            duration_minutes: Number(data.get('min')),
            rating: rating || (draft.id ? 0 : null),
            milestone: data.get('mark') || (draft.id ? '' : null),
            notes: data.get('notes'),
            // Em edição, lista vazia remove os vínculos; em sessão nova só envia se houver pessoas.
            ...(draft.id || people.length ? { person_ids: people.map((p) => p.id) } : {}),
          }
          const change = {
            status: status || undefined,
            price_paid: draft.price,
            tags: draft.tags?.length ? [...new Set([...(game?.tags ?? []), ...draft.tags])] : undefined,
          }
          const log = !!(draft.id || body.duration_minutes || body.milestone || body.notes || rating)
          if (!log && !status && !change.tags && draft.price == null) {
            setFormError('Informe minutos jogados, uma nota, anotação ou um marco.')
            return
          }
          setFormError(null)
          run(
            // O jogo primeiro, depois a sessão; o Desfazer do aviso devolve as duas gravações de uma vez.
            kept.saving(() => inOrder(
              ...(change.status || change.tags || draft.price != null ? [() => patch('/' + id, change)] : []),
              ...(draft.id ? [() => patch('/logs/' + draft.id, body)] : log ? [() => post('/logs', { ...body, game_id: id })] : []),
            )),
            log ? 'Sessão salva' : 'Jogo atualizado',
          )
        }}
      >
        {!draft.id && (
          <div className="ft-stack">
            <Field label="Jogo">
              {(ctrl) => (
                <Select
                  {...ctrl}
                  required
                  value={id}
                  onChange={(e) => {
                    setId(e.target.value)
                    setPlatform(games.find((g) => g.id === e.target.value)?.platform_played ?? 'pc')
                  }}
                >
                  <option value="">Escolher jogo</option>
                  {id && !game && <option value={id}>{draft.title || 'Jogo selecionado'}</option>}
                  {games.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.title} · {platforms[g.platform_played]}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <div className="ft-actions">
              <Button variant="ghost" onClick={add} icon="add">
                Adicionar jogo novo
              </Button>
            </div>
          </div>
        )}
        {draft.id && <strong>{draft.game_title}</strong>}
        <div className="ft-pair">
          <Field label="Minutos">
            {(ctrl) => <Input {...ctrl} name="min" type="number" min={0} defaultValue={written.min} placeholder="30" />}
          </Field>
          <Field label="Dia" error={dayError}>
            {() => (
              <DatePicker
                value={day}
                onChange={(v) => {
                  setDay(v)
                  setDayError(null)
                }}
              />
            )}
          </Field>
          <Field label="Plataforma">
            {(ctrl) => (
              <Select
                {...ctrl}
                value={platform}
                onChange={(e) => {
                  setPlatform(e.target.value as Game['platform_played'])
                }}
              >
                {choices(platforms)}
              </Select>
            )}
          </Field>
          <Field label="Marco">
            {(ctrl) => (
              <Select {...ctrl} name="mark" defaultValue={written.mark}>
                <option value="">Sem marco</option>
                {choices(milestones)}
              </Select>
            )}
          </Field>
        </div>
        {draft.status && (
          <Field label="Status">
            {(ctrl) => (
              <Select
                {...ctrl}
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value)
                }}
              >
                {choices(statuses)}
              </Select>
            )}
          </Field>
        )}
        {draft.price != null && <span className="ft-muted">Valor pago · R$ {draft.price.toFixed(2)}</span>}
        {!!draft.tags?.length && <span className="ft-muted">Tags · {draft.tags.join(', ')}</span>}
        <Field label="Nota">
          {() => (
            <RateInput
              value={rating}
              onChange={(v) => {
                rate(v)
                if (formError) setFormError(null)
              }}
            />
          )}
        </Field>
        <Field label="Jogou com">
          {() => (
            <PeopleField
              names={draft.people}
              value={people}
              onChange={(p) => {
                setPeople(p)
              }}
              onBlocking={setBlocking}
            />
          )}
        </Field>
        <Field label="Anotações da sessão">
          {(ctrl) => (
            <Textarea
              {...ctrl}
              name="notes"
              placeholder="Onde você parou?"
              defaultValue={written.notes}
            />
          )}
        </Field>
        {formError && (
          <span className="ds-errmsg" role="alert">
            {formError}
          </span>
        )}
        {blocking > 0 && <small>Resolva os nomes acima (escolher, cadastrar ou ignorar) para salvar.</small>}
      </form>
    </Modal>
  )
}
/**
 * Endereços aceitos no campo Capa: um site (`https://…`) ou a foto enviada do aparelho, que o servidor guarda como
 * `/media/games/…`. O `type="url"` do navegador recusa o segundo, e por isso não serve aqui.
 */
const COVER_PATTERN = 'https?://.+|/media/games/.+'
export function Edit({ game: g, run, close, busy }: FormProps & { game: Game }) {
  const [release, setRelease] = useState(g.release_date ?? '')
  // Datas em que o jogo foi começado/terminado (a troca de status preenche sozinha; aqui dá para corrigir).
  const [started, setStarted] = useState(g.date_started ?? '')
  const [finished, setFinished] = useState(g.date_finished ?? '')
  const [rating, rate] = useState(g.rating ?? 0)
  // Os campos de texto ficam no próprio formulário; aqui vai uma cópia deles, para o rascunho.
  const [written, setWritten] = useState<Written>(() => ({
    title: g.title, status: g.status, platform_played: g.platform_played, price: String(g.price_paid ?? ''), minutes: String(g.manual_minutes ?? 0),
    ...(g.liked ? { liked: 'on' } : {}), ...(g.completed_100 ? { completed_100: 'on' } : {}), ...(g.via_gamepass ? { via_gamepass: 'on' } : {}),
    tags: (g.tags ?? []).join(', '), review: g.review ?? '', notes: g.notes ?? '', abandon_reason: g.abandon_reason ?? '',
    release_date: g.release_date ?? '', cover_url: g.cover_url ?? '', genres: (g.genres ?? []).join(', '), developers: (g.developers ?? []).join(', '), overview: g.overview ?? '',
  }))
  const [round, setRound] = useState(0) // sobe ao retomar um rascunho: monta o formulário de novo, já preenchido
  // Quem indicou fica fora: a lista chega depois de abrir, e o rascunho não pode confundir "carregando" com "ninguém".
  const kept = useFormDraft('jogo', { written, release, started, finished, rating }, (v) => {
    setWritten(v.written); setRelease(v.release); setStarted(v.started); setFinished(v.finished); rate(v.rating); setRound((n) => n + 1)
  }, { item: g.id, title: () => 'mudanças neste jogo' })
  // Quem indicou o jogo (Komi): carregado da ficha; `null` = ainda carregando (não enviar nada).
  const [original, setOriginal] = useState<PersonOption[] | null>(null)
  const [recommenders, setRecommenders] = useState<PersonOption[]>([])
  useEffect(() => {
    let live = true
    get<Detail>('/' + g.id)
      .then((d) => {
        if (!live) return
        const found = (d.recommenders ?? []).map((p) => ({ id: p.id, name: p.name }))
        setOriginal(found)
        setRecommenders(found)
      })
      .catch(() => live && setOriginal(null))
    return () => {
      live = false
    }
  }, [g.id])
  return (
    <Modal
      title="Editar jogo"
      onClose={close}
      draft={kept}
      footer={
        <>
          <CancelButton draft={kept} onClose={close} disabled={busy} />
          <Button type="submit" form="ft-edit-form" variant="primary" disabled={busy}>
            Salvar alterações
          </Button>
        </>
      }
    >
      <form
        key={round}
        id="ft-edit-form"
        className="ft-stack"
        // Campo com erro dentro de uma parte recolhida: abre a parte, senão o navegador não consegue mostrar o aviso e
        // "Salvar alterações" parece não fazer nada.
        onInvalidCapture={(e) => {
          const section = (e.target as HTMLElement).closest('details')
          if (section) section.open = true
        }}
        onChange={(e) => {
          const now = writtenIn(e.currentTarget)
          for (const box of ['liked', 'completed_100', 'via_gamepass']) if (!(box in now)) now[box] = ''
          setWritten((old) => ({ ...old, ...now }))
        }}
        onSubmit={(e) => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          const read = (key: string) => String(data.get(key) ?? '').trim()
          const changes: Record<string, unknown> = {}
          for (const field of [
            'title',
            'status',
            'platform_played',
            'release_date',
            'overview',
            'review',
            'notes',
            'cover_url',
            'abandon_reason',
          ] as const) {
            if (read(field) !== (g[field] ?? '')) changes[field] = read(field)
          }
          if (changes.abandon_reason !== undefined && read('status') === 'abandonado') changes.status = 'abandonado'
          for (const field of ['tags', 'genres', 'developers'] as const) {
            if (read(field) !== (g[field] ?? []).join(', '))
              changes[field] = read(field)
                .split(',')
                .map((v) => v.trim())
                .filter(Boolean)
          }
          for (const field of ['liked', 'via_gamepass', 'completed_100'] as const)
            if (data.has(field) !== !!g[field]) changes[field] = data.has(field)
          if (rating !== (g.rating ?? 0)) changes.rating = rating || null
          if (started !== (g.date_started ?? '')) changes.date_started = started
          if (finished !== (g.date_finished ?? '')) changes.date_finished = finished
          if (read('price') !== String(g.price_paid ?? ''))
            changes.price_paid = read('price') ? Number(read('price')) : null
          // Só envia as pessoas se a lista original carregou e algo mudou.
          if (original && recommenders.map((p) => p.id).sort().join() !== original.map((p) => p.id).sort().join())
            changes.recommender_person_ids = recommenders.map((p) => p.id)
          if (Number(read('minutes')) !== g.manual_minutes) changes.manual_minutes = Number(read('minutes'))
          run(kept.saving(() => patch('/' + g.id, changes)), 'Jogo atualizado')
        }}
      >
        <Field label="Título">
          {(ctrl) => <Input {...ctrl} name="title" required defaultValue={written.title} />}
        </Field>
        <div className="ft-pair">
          <Field label="Status">
            {(ctrl) => (
              <Select {...ctrl} name="status" defaultValue={written.status}>
                {choices(statuses)}
              </Select>
            )}
          </Field>
          <Field label="Plataforma">
            {(ctrl) => (
              <Select {...ctrl} name="platform_played" defaultValue={written.platform_played}>
                {choices(platforms)}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Nota">
          {() => (
            <RateInput
              value={rating}
              onChange={(v) => {
                rate(v)
              }}
            />
          )}
        </Field>
        <div className="ft-actions">
          {(['liked', 'completed_100', 'via_gamepass'] as const).map((key, i) => (
            <label key={key}>
              <input name={key} type="checkbox" defaultChecked={!!written[key]} />
              {['Curtir', '100%', 'Game Pass'][i]}
            </label>
          ))}
        </div>
        <Field label="Tags">
          {(ctrl) => <Input {...ctrl} name="tags" placeholder="Separe por vírgulas" defaultValue={written.tags} />}
        </Field>
        <Field label="Resenha">
          {(ctrl) => <Textarea {...ctrl} name="review" defaultValue={written.review} />}
        </Field>
        <Field label="Anotações">
          {(ctrl) => <Textarea {...ctrl} name="notes" defaultValue={written.notes} />}
        </Field>
        <details>
          <summary>Mais detalhes</summary>
          <div className="ft-stack">
            <div className="ft-pair">
              <Field label="Preço (R$)">
                {(ctrl) => <Input {...ctrl} name="price" type="number" min="0" step="0.01" defaultValue={written.price} />}
              </Field>
              <Field label="Minutos manuais">
                {(ctrl) => <Input {...ctrl} type="number" required name="minutes" min="0" defaultValue={written.minutes} />}
              </Field>
            </div>
            <div className="ft-pair">
              <Field label="Comecei em">
                {() => (
                  <DatePicker
                    value={started}
                    onChange={(v) => {
                      setStarted(v)
                    }}
                  />
                )}
              </Field>
              <Field label="Terminei em">
                {() => (
                  <DatePicker
                    value={finished}
                    onChange={(v) => {
                      setFinished(v)
                    }}
                  />
                )}
              </Field>
            </div>
            <Field label="Indicado por">
              {() => (
                <PeopleField
                  value={recommenders}
                  onChange={(p) => {
                    setRecommenders(p)
                  }}
                />
              )}
            </Field>
            <Field label="Motivo de abandono (opcional)">
              {(ctrl) => <Input {...ctrl} name="abandon_reason" defaultValue={written.abandon_reason} />}
            </Field>
          </div>
        </details>
        <details>
          <summary>Dados do catálogo</summary>
          <div className="ft-stack">
            <Field label="Lançamento">
              {() => (
                <>
                  <DatePicker
                    value={release}
                    onChange={(v) => {
                      setRelease(v)
                    }}
                  />
                  <input type="hidden" name="release_date" value={release} />
                </>
              )}
            </Field>
            <Field label="Capa">
              {(ctrl) => (
                <Input
                  {...ctrl}
                  name="cover_url"
                  inputMode="url"
                  pattern={COVER_PATTERN}
                  title="Cole um endereço que comece com https://"
                  defaultValue={written.cover_url}
                />
              )}
            </Field>
            <Field label="Gêneros">
              {(ctrl) => <Input {...ctrl} name="genres" defaultValue={written.genres} />}
            </Field>
            <Field label="Estúdios">
              {(ctrl) => <Input {...ctrl} name="developers" defaultValue={written.developers} />}
            </Field>
            <Field label="Sinopse">
              {(ctrl) => <Textarea {...ctrl} name="overview" defaultValue={written.overview} />}
            </Field>
          </div>
        </details>
      </form>
    </Modal>
  )
}
