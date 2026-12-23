// Conexões da nota (painel direito): item ligado, quem cita esta nota (com o trecho), os links que saem dela, onde ela é
// citada sem link ("Linkar"), as relacionadas por pasta e tag, e as pessoas e itens que ela cita.
// Recarrega a cada gravação, ao voltar o foco para a janela e quando a internet volta. Se a busca falhar, o que já
// estava na tela fica só para consulta.

import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Button, EmptyState, ErrorState, Icon, LoadingState, Modal, type IconName } from '../../../design'
import { linkKey } from '../../../design/core/notes'
import { toast } from '../../../design/headless/toast'
import { AGENT_META, refDeepLink, refIcon } from '../../violet/lib/refs'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { localTarget, outgoingTargets, relatedGroups } from '../lib/connections'
import { fileLabel } from '../lib/explorer'
import { toastUndo } from '../lib/undo'
import { useOnline } from '../lib/useOnline'
import type { BacklinkGroup, ExplorerFile, GraphPayload, Note, UnlinkedGroup, UnlinkedMention } from '../types'
import { EntityBar } from './EntityBar'

interface Props {
  note: Note
  /** Texto na tela: os links de saída saem dele. */
  markdown: string
  /** Sobe a cada gravação do texto: as conexões se refazem. */
  reloadKey: number
  onOpenNote: (id: string) => void
  /** Abre o alvo de um `[[link]]`, criando a nota se ela ainda não existe. */
  onOpenTarget: (target: string) => void
  /** Rota do app (`/komi/pessoa/3`) ou endereço externo. */
  onOpenHref: (href: string) => void
  onGraph: () => void
  /** Ausente quando a nota já pertence a um item. */
  onLinkEntity?: () => void
}

interface Outgoing { target: string; id: string | null; title: string }
interface Data { backlinks: BacklinkGroup[]; unlinked: UnlinkedGroup[]; outgoing: Outgoing[]; tags: GraphPayload | null }

// "1 nota" / "2 notas": escolhe singular ou plural pelo número.
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** Linha de contexto de um backlink com o `[[link]]` em destaque (sem os colchetes). */
function Context({ text }: { text: string }) {
  return (
    <>
      {text.split(/(!?\[\[[^\]\n]*\]\])/g).map((part, i) => {
        const m = /^!?\[\[([^\]\n]*)\]\]$/.exec(part)
        if (!m) return <Fragment key={i}>{part}</Fragment>
        const [target, alias] = m[1].split('|')
        return <mark key={i} className="kr-conn-hit">{alias ?? target}</mark>
      })}
    </>
  )
}

/** Linha de contexto de uma menção sem link, com o trecho citado em destaque (o que já está dentro de um link não conta). */
function MentionContext({ text, mention }: { text: string; mention: string }) {
  const linked = [...text.matchAll(/!?\[\[[^\]\n]*\]\]|\[[^\]\n]*\]\([^)\n]*\)/g)].map((m) => [m.index ?? 0, (m.index ?? 0) + m[0].length])
  const lower = text.toLowerCase()
  const wanted = mention.toLowerCase()
  let at = lower.indexOf(wanted)
  while (at >= 0 && linked.some(([from, to]) => at < to && at + wanted.length > from)) at = lower.indexOf(wanted, at + 1)
  if (at < 0) return <>{text}</>
  return <>{text.slice(0, at)}<mark className="kr-conn-hit">{text.slice(at, at + mention.length)}</mark>{text.slice(at + mention.length)}</>
}

/** Lista curta: mostra as primeiras e deixa o resto a um toque. */
function Short<T>({ items, max = 5, render }: { items: T[]; max?: number; render: (item: T) => ReactNode }) {
  const [all, setAll] = useState(false)
  const rest = items.length - max
  return (
    <>
      <ul className="kr-conn-list">{(all ? items : items.slice(0, max)).map(render)}</ul>
      {rest > 0 && <Button size="sm" variant="ghost" onClick={() => setAll((v) => !v)}>{all ? 'Mostrar menos' : `Mostrar mais ${rest}`}</Button>}
    </>
  )
}

const NoteLink = ({ icon, title, onClick }: { icon: IconName; title: string; onClick: () => void }) => (
  <button type="button" className="kr-conn-note" onClick={onClick}><Icon name={icon} size={14} /><span>{title}</span></button>
)

export function Connections({ note, markdown, reloadKey, onOpenNote, onOpenTarget, onOpenHref, onGraph, onLinkEntity }: Props) {
  const k = useKurisu()
  const online = useOnline()
  const [focusTick, setFocusTick] = useState(0)
  const [busy, setBusy] = useState(false)
  const [state, setState] = useState<{ status: 'loading' | 'ok' | 'error'; data: Data | null }>({ status: 'loading', data: null })
  const [review, setReview] = useState<UnlinkedGroup[] | null>(null) // prévia de "Linkar todas"
  const again = () => setFocusTick((n) => n + 1)
  useEffect(() => { window.addEventListener('focus', again); return () => window.removeEventListener('focus', again) }, [])

  const byKey = useMemo(() => {
    const map = new Map<string, ExplorerFile[]>()
    k.explorer.byId.forEach((f) => { const key = linkKey(f.path); const rows = map.get(key); if (rows) rows.push(f); else map.set(key, [f]) })
    return map
  }, [k.explorer])

  const targets = outgoingTargets(markdown)
  const wanted = targets.join('\n')
  const space = k.prefs.space
  const tagKey = note.tags.join('\n')
  useEffect(() => {
    let live = true
    const outgoing = Promise.all(targets.map(async (target): Promise<Outgoing> => {
      const here = localTarget(byKey, target)
      if (here) return { target, id: here.id, title: fileLabel(here) }
      const hit = (await kurisuApi.resolve(target, note.id)).note
      return { target, id: hit?.id ?? null, title: hit?.title ?? target }
    }))
    Promise.all([kurisuApi.backlinks(note.id), kurisuApi.unlinked(note.id), outgoing, tagKey ? kurisuApi.graph(note.id, 1, space, 'tags') : null])
      .then(([b, u, out, tags]) => {
        if (!live) return
        // Dois nomes podem levar à mesma nota; a própria nota não é uma saída.
        const seen = new Set<string>([note.id])
        setState({ status: 'ok', data: { backlinks: b.items, unlinked: u.items, tags, outgoing: out.filter((o) => !o.id || (!seen.has(o.id) && seen.add(o.id))) } })
      })
      .catch(() => { if (live) setState((cur) => ({ status: 'error', data: cur.data })) })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `wanted` e `tagKey` representam as listas
  }, [note.id, reloadKey, focusTick, wanted, tagKey, byKey, space, online])

  const { data } = state
  const related = useMemo(() => {
    if (!data) return []
    const taken = new Set([...data.backlinks.map((g) => g.note.id), ...data.outgoing.flatMap((o) => o.id ?? [])])
    return relatedGroups(note, k.explorer.byFolder.get(note.folder) ?? [], data.tags, taken)
  }, [data, note, k.explorer])

  // Linka uma menção, ou todas de cada nota. `base_hash` recusa a nota que mudou desde que a lista foi lida.
  const link = async (groups: UnlinkedGroup[], mention?: UnlinkedMention) => {
    setBusy(true)
    const undo: (number | null | undefined)[] = []
    const failed: string[] = []
    let linked = 0
    await k.restructure(async () => {
      for (const g of groups) {
        try {
          // Rascunho preso no aparelho: linkar agora faria a próxima gravação dele virar cópia de conflito.
          if (k.saver.status(g.note.id) !== 'saved') throw new Error(`“${g.note.title}” tem texto que ainda não foi salvo.`)
          const r = await kurisuApi.linkMention(note.id, { source_id: g.note.id, base_hash: g.note.content_hash, ...(mention ? { start: mention.start, end: mention.end } : { all: true }) })
          linked += r.linked
          undo.push(r.undo_id)
        } catch (e) { failed.push(e instanceof Error && e.message ? e.message : `Não foi possível linkar em “${g.note.title}”.`) }
      }
    })
    if (failed.length) toast(failed.length === 1 ? failed[0] : `${failed.length} notas ficaram como estavam. ${failed[0]}`, { tone: 'error' })
    if (linked) toastUndo(k, `${plural(linked, 'menção linkada', 'menções linkadas')} em ${groups.length === 1 ? `“${groups[0].note.title}”` : plural(undo.length, 'nota', 'notas')}`, undo)
    setBusy(false)
    setReview(null)
    again()
  }

  const locked = busy || !online || state.status === 'error'
  const empty = data && !data.backlinks.length && !data.unlinked.length && !data.outgoing.length && !related.length && !note.people.length && !note.refs.length
  const failure = !online ? 'Sem internet. As conexões voltam junto com a conexão.' : 'O texto da nota não foi afetado; só esta lista falhou.'

  return (
    <section className="kr-conn" aria-label="Conexões da nota">
      <EntityBar note={note} reloadKey={reloadKey} onOpenHref={onOpenHref} />
      {state.status === 'loading' && !data && <LoadingState variant="row" count={2} label="Carregando conexões…" />}
      {state.status === 'error' && !data && <ErrorState title="Não carregou as conexões" hint={failure} onRetry={again} />}
      {data && (state.status === 'error' || !online) && (
        <p className="kr-panel-hint" role="status">Lista de antes, só para consulta. {failure} {online && <Button size="sm" onClick={again}>Tentar de novo</Button>}</p>
      )}
      {empty && state.status === 'ok' && (
        <EmptyState icon="link" title="Nenhuma conexão ainda" hint="Escreva [[ para ligar esta nota a outra, @ para citar uma pessoa e / para citar um item de outro agente." />
      )}

      {data && data.backlinks.length > 0 && (
        <div className="kr-conn-block">
          <h3>Apontam para esta nota</h3>
          <Short items={data.backlinks} render={(g) => (
            <li key={g.note.id}>
              <NoteLink icon="backlink" title={g.note.title} onClick={() => onOpenNote(g.note.id)} />
              {g.links.map((l, i) => (
                <p key={i} className="kr-conn-snippet">
                  {l.kind === 'embed' && <span className="kr-conn-tag">embutida</span>}
                  {l.heading && <span className="kr-conn-tag">#{l.heading}</span>}
                  <Context text={l.context} />
                </p>
              ))}
            </li>
          )} />
        </div>
      )}

      {data && data.outgoing.length > 0 && (
        <div className="kr-conn-block">
          <h3>Links desta nota</h3>
          <Short items={data.outgoing} render={(o) => (
            <li key={o.target}>
              <NoteLink icon="outlink" title={o.title} onClick={() => (o.id ? onOpenNote(o.id) : onOpenTarget(o.target))} />
              {!o.id && <p className="kr-conn-snippet">Ainda não existe. Abrir cria a nota.</p>}
            </li>
          )} />
        </div>
      )}

      {data && data.unlinked.length > 0 && (
        <div className="kr-conn-block">
          <h3>Citada sem link</h3>
          <Short items={data.unlinked} max={3} render={(g) => (
            <li key={g.note.id}>
              <NoteLink icon="page" title={g.note.title} onClick={() => onOpenNote(g.note.id)} />
              {g.mentions.map((m) => (
                <div key={m.start} className="kr-conn-mention">
                  <p className="kr-conn-snippet"><MentionContext text={m.context} mention={m.text} /></p>
                  <Button size="sm" disabled={locked} onClick={() => void link([g], m)}>Linkar</Button>
                </div>
              ))}
              {g.mentions.length > 1 && data.unlinked.length > 1 && <Button size="sm" variant="ghost" disabled={locked} onClick={() => setReview([g])}>Linkar todas desta nota…</Button>}
            </li>
          )} />
          {data.unlinked.reduce((n, g) => n + g.mentions.length, 0) > 1 && <Button size="sm" icon="link" disabled={locked} onClick={() => setReview(data.unlinked)}>Linkar todas…</Button>}
        </div>
      )}

      {related.length > 0 && (
        <div className="kr-conn-block">
          <h3>Relacionadas</h3>
          {related.map((g) => (
            <div key={g.key} className="kr-conn-group">
              <h4>{g.label}</h4>
              <Short items={g.notes} max={4} render={(n) => <li key={n.id}><NoteLink icon="page" title={n.title} onClick={() => onOpenNote(n.id)} /></li>} />
            </div>
          ))}
        </div>
      )}

      {note.people.length > 0 && (
        <div className="kr-conn-block">
          <h3>Pessoas citadas</h3>
          <div className="kr-conn-chips">
            {note.people.map((p) => (
              <button key={p.id} type="button" className="ds-chip" onClick={() => onOpenHref(`/komi/pessoa/${encodeURIComponent(p.id)}`)}><Icon name="person" size={13} /> {p.name}</button>
            ))}
          </div>
        </div>
      )}
      {note.refs.length > 0 && (
        <div className="kr-conn-block">
          <h3>Itens citados</h3>
          <div className="kr-conn-chips">
            {note.refs.map((r) => (
              <button key={`${r.agent}:${r.entity_type}:${r.entity_id}`} type="button" className="ds-chip" title={AGENT_META[r.agent]?.label ?? r.agent} onClick={() => onOpenHref(refDeepLink(r.agent, r.entity_type, r.entity_id))}>
                <Icon name={refIcon(r.agent, r.entity_type)} size={13} /> {r.label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="kr-ask" data-quiet="">
        <button type="button" onClick={onGraph}><Icon name="graph" size={15} />Ver no grafo</button>
        {onLinkEntity && <button type="button" disabled={!online} onClick={onLinkEntity}><Icon name="link" size={15} />Ligar a um item</button>}
      </div>
      {review && <LinkAll groups={review} title={note.title} busy={busy} onClose={() => setReview(null)} onConfirm={(groups) => void link(groups)} />}
    </section>
  )
}

/** Prévia de "Linkar todas": mostra cada trecho e só mexe nas notas que continuarem marcadas. */
function LinkAll({ groups, title, busy, onClose, onConfirm }: { groups: UnlinkedGroup[]; title: string; busy: boolean; onClose: () => void; onConfirm: (groups: UnlinkedGroup[]) => void }) {
  const [off, setOff] = useState<ReadonlySet<string>>(new Set())
  const chosen = groups.filter((g) => !off.has(g.note.id))
  const total = chosen.reduce((n, g) => n + g.mentions.length, 0)
  const toggle = (id: string) => setOff((cur) => { const next = new Set(cur); if (!next.delete(id)) next.add(id); return next })
  return (
    <Modal title={`Linkar “${title}”`} onClose={onClose} footer={<>
      <Button onClick={onClose}>Cancelar</Button>
      <Button variant="primary" icon="link" disabled={busy || !total} onClick={() => onConfirm(chosen)}>{busy ? 'Linkando…' : `Linkar ${plural(total, 'trecho', 'trechos')}`}</Button>
    </>}>
      <div className="kr-ai">
        <p className="kr-muted">Cada trecho destacado vira um link para esta nota. Dá para desfazer depois.</p>
        <ul className="kr-ai-pick" aria-label="Notas que citam sem link">
          {groups.map((g) => (
            <li key={g.note.id}><label>
              <input type="checkbox" checked={!off.has(g.note.id)} disabled={busy} onChange={() => toggle(g.note.id)} />
              <span><b>{g.note.title}</b>{g.mentions.map((m) => <span key={m.start} className="kr-ai-why"><MentionContext text={m.context} mention={m.text} /></span>)}</span>
            </label></li>
          ))}
        </ul>
      </div>
    </Modal>
  )
}
