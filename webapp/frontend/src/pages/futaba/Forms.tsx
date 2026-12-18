import { useEffect, useState } from 'react'
import { Button, Input, DatePicker, Modal, PersonPicker, RateInput, Select, Textarea, toast, type PersonOption } from '../../design'
import { createPerson, resolveNames, searchPeople, type Resolution } from './people'
import {
  get,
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
    let id = ''
    run(
      async () => {
        const res = await post<{ game: Game }>('', {
          title: item?.title ?? q.trim(),
          igdb_id: item?.igdb_id,
          status,
          platform_played: platform,
          via_gamepass: platform === 'pc_gamepass',
          enrich_metadata: !!item,
          price_paid: initial?.price,
        })
        id = res.game.id
        // Tags da captura rápida vão junto (add_game não as recebe); se o jogo já existia, somam às dele.
        if (initial?.tags?.length) await patch('/' + id, { tags: [...new Set([...(res.game.tags ?? []), ...initial.tags])] })
      },
      'Jogo no catálogo',
      () => added(id),
    )
  }
  return (
    <Modal title="Adicionar jogo" onClose={close}>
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
          <Button type="submit" icon="search" disabled={!q.trim() || loading}>
            {loading ? 'Buscando…' : 'Buscar'}
          </Button>
        </div>
        <div className="ft-pair">
          <label>
            Status
            <Select value={status} onChange={(e) => setStatus(e.target.value as Game['status'])}>
              {choices(statuses)}
            </Select>
          </label>
          <label>
            Plataforma
            <Select value={platform} onChange={(e) => setPlatform(e.target.value as Game['platform_played'])}>
              {choices(platforms)}
            </Select>
          </label>
        </div>
        {results?.length === 0 && <p>Nenhum resultado na IGDB.</p>}
        {results?.map((item) => (
          <div key={item.igdb_id} className="ft-row">
            {item.cover_url && <img className="ft-thumb" src={item.cover_url} alt="" />}
            <strong>
              {item.title} {item.release_year}
            </strong>
            <Button disabled={busy} onClick={() => add(item)}>
              {item.local_id ? 'Abrir' : 'Adicionar'}
            </Button>
          </div>
        ))}
        <Button disabled={!q.trim() || busy} onClick={() => add()}>
          Adicionar só pelo título
        </Button>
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
  return (
    <Modal title={draft.id ? 'Editar sessão' : 'Registrar sessão'} onClose={close}>
      <form
        className="ft-stack"
        onSubmit={(e) => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          if (day > today()) {
            toast('Escolha hoje ou uma data anterior.')
            return
          }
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
            toast('Informe minutos, uma nota ou um marco.')
            return
          }
          run(
            async () => {
              if (change.status || change.tags || draft.price != null) await patch('/' + id, change)
              if (draft.id) await patch('/logs/' + draft.id, body)
              else if (log) await post('/logs', { ...body, game_id: id })
            },
            log ? 'Sessão salva' : 'Jogo atualizado',
          )
        }}
      >
        {!draft.id && (
          <>
            <label>
              Jogo
              <Select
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
            </label>
            <Button variant="ghost" onClick={add} icon="add">
              Adicionar jogo
            </Button>
          </>
        )}
        {draft.id && <strong>{draft.game_title}</strong>}
        <div className="ft-pair">
          <label>
            Minutos
            <Input name="min" type="number" min={0} defaultValue={draft.duration_minutes} placeholder="30" />
          </label>
          <div>
            Dia
            <DatePicker value={day} onChange={setDay} />
          </div>
          <label>
            Plataforma
            <Select value={platform} onChange={(e) => setPlatform(e.target.value as Game['platform_played'])}>
              {choices(platforms)}
            </Select>
          </label>
          <label>
            Marco
            <Select name="mark" defaultValue={draft.milestone ?? ''}>
              <option value="">Sem marco</option>
              {choices(milestones)}
            </Select>
          </label>
        </div>
        {draft.status && (
          <label>
            Status
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              {choices(statuses)}
            </Select>
          </label>
        )}
        {draft.price != null && <span>Valor pago · R$ {draft.price.toFixed(2)}</span>}
        {!!draft.tags?.length && <span>Tags · {draft.tags.join(', ')}</span>}
        <RateInput value={rating} onChange={rate} />
        <label>
          Jogou com
          <PeopleField names={draft.people} value={people} onChange={setPeople} onBlocking={setBlocking} />
        </label>
        <Textarea
          name="notes"
          aria-label="Anotações da sessão"
          placeholder="Onde você parou?"
          defaultValue={draft.notes ?? ''}
        />
        {blocking > 0 && <small>Resolva os nomes acima (escolher, cadastrar ou ignorar) para salvar.</small>}
        <Button type="submit" variant="primary" disabled={!id || busy || blocking > 0}>
          Salvar
        </Button>
      </form>
    </Modal>
  )
}
export function Edit({ game: g, run, close, busy }: FormProps & { game: Game }) {
  const [release, setRelease] = useState(g.release_date ?? '')
  // Datas em que o jogo foi começado/terminado (a troca de status preenche sozinha; aqui dá para corrigir).
  const [started, setStarted] = useState(g.date_started ?? '')
  const [finished, setFinished] = useState(g.date_finished ?? '')
  const [rating, rate] = useState(g.rating ?? 0)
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
    <Modal title="Editar jogo" onClose={close}>
      <form
        className="ft-stack"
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
          run(() => patch('/' + g.id, changes), 'Jogo atualizado')
        }}
      >
        <label>
          Título
          <Input name="title" required defaultValue={g.title} />
        </label>
        <div className="ft-pair">
          <label>
            Status
            <Select name="status" defaultValue={g.status}>
              {choices(statuses)}
            </Select>
          </label>
          <label>
            Plataforma
            <Select name="platform_played" defaultValue={g.platform_played}>
              {choices(platforms)}
            </Select>
          </label>
          <label>
            Preço (R$)
            <Input name="price" type="number" min="0" step="0.01" defaultValue={g.price_paid} />
          </label>
          <label>
            Minutos manuais
            <Input type="number" required name="minutes" min="0" defaultValue={g.manual_minutes ?? 0} />
          </label>
        </div>
        <RateInput value={rating} onChange={rate} />
        <div className="ft-pair">
          <div>
            Comecei em
            <DatePicker value={started} onChange={setStarted} />
          </div>
          <div>
            Terminei em
            <DatePicker value={finished} onChange={setFinished} />
          </div>
        </div>
        <div className="ft-actions">
          {(['liked', 'completed_100', 'via_gamepass'] as const).map((key, i) => (
            <label key={key}>
              <input name={key} type="checkbox" defaultChecked={g[key]} />
              {['Curtir', '100%', 'Game Pass'][i]}
            </label>
          ))}
        </div>
        <label>
          Indicado por
          <PeopleField value={recommenders} onChange={setRecommenders} />
        </label>
        <label>
          Tags
          <Input name="tags" placeholder="Separe por vírgulas" defaultValue={g.tags?.join(', ')} />
        </label>
        <label>
          Resenha
          <Textarea name="review" defaultValue={g.review ?? ''} />
        </label>
        <label>
          Anotações
          <Textarea name="notes" defaultValue={g.notes ?? ''} />
        </label>
        <label>
          Motivo de abandono (opcional)
          <Input name="abandon_reason" defaultValue={g.abandon_reason ?? ''} />
        </label>
        <details>
          <summary>Dados do catálogo</summary>
          <div className="ft-stack">
            <div>
              Lançamento
              <DatePicker value={release} onChange={setRelease} />
              <input type="hidden" name="release_date" value={release} />
            </div>
            <label>
              Capa
              <Input name="cover_url" type="url" defaultValue={g.cover_url ?? ''} />
            </label>
            <label>
              Gêneros
              <Input name="genres" defaultValue={g.genres?.join(', ')} />
            </label>
            <label>
              Estúdios
              <Input name="developers" defaultValue={g.developers?.join(', ')} />
            </label>
            <label>
              Sinopse
              <Textarea name="overview" defaultValue={g.overview ?? ''} />
            </label>
          </div>
        </details>
        <Button type="submit" variant="primary" disabled={busy}>
          Salvar
        </Button>
      </form>
    </Modal>
  )
}
