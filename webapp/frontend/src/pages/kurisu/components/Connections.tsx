// Conexões da nota (fim do texto, como no Obsidian): quem cita esta nota (com o trecho), onde ela é citada sem link
// ("Linkar" / "Linkar todas"), as pessoas da Komi e os itens de outros agentes que ela cita.
// Quatro estados do padrão: carregando, erro, vazio e dados. Recarrega ao abrir a nota, a cada gravação e ao voltar o
// foco para a janela (outra nota pode ter passado a citar esta).

import { Fragment, useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, Icon, LoadingState } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { AGENT_META, refDeepLink, refIcon } from '../../violet/lib/refs'
import { kurisuApi } from '../kurisuApi'
import { useLoad } from '../lib/useLoad'
import type { BacklinkGroup, Note, UnlinkedGroup, UnlinkedMention } from '../types'

interface Props {
  note: Note
  /** Sobe a cada gravação do texto: as conexões se refazem. */
  reloadKey: number
  onOpenNote: (id: string) => void
  /** Rota do app (`/people#pessoa/3`) ou endereço externo. */
  onOpenHref: (href: string) => void
}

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

// Bloco de conexões no fim da nota: backlinks, menções sem link e os chips de pessoas e itens citados.
export function Connections({ note, reloadKey, onOpenNote, onOpenHref }: Props) {
  // `focusTick` sobe quando a janela volta a ter foco: outra nota pode ter passado a citar esta, então recarrega.
  const [focusTick, setFocusTick] = useState(0)
  // Chave da menção sendo linkada agora (trava os botões para não linkar duas vezes ao mesmo tempo).
  const [busy, setBusy] = useState<string | null>(null)
  useEffect(() => {
    const onFocus = () => setFocusTick((n) => n + 1)
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])

  const { state, retry } = useLoad(
    () => Promise.all([kurisuApi.backlinks(note.id), kurisuApi.unlinked(note.id)]).then(([b, u]) => ({ backlinks: b.items, unlinked: u.items })),
    [note.id, reloadKey, focusTick],
  )

  // Transforma uma menção (ou todas as do grupo) em [[link]]; `base_hash` evita sobrescrever a nota se ela mudou no meio.
  const link = async (group: UnlinkedGroup, mention?: UnlinkedMention) => {
    const key = `${group.note.id}:${mention?.start ?? 'all'}`
    setBusy(key)
    try {
      const body = mention ? { start: mention.start, end: mention.end } : { all: true }
      const r = await kurisuApi.linkMention(note.id, { source_id: group.note.id, base_hash: group.note.content_hash, ...body })
      toast(`${plural(r.linked, 'menção linkada', 'menções linkadas')} em “${group.note.title}”`, { tone: 'success' })
    } catch (e) {
      toast(e instanceof Error && e.message ? e.message : 'Não foi possível linkar agora.', { tone: 'error' })
    } finally {
      setBusy(null)
      retry()
    }
  }

  // "Estáticas" = pessoas e itens já citados na própria nota (não dependem da busca de conexões).
  const hasStatic = note.people.length > 0 || note.refs.length > 0

  return (
    <section className="kr-conn" aria-label="Conexões da nota">
      <h2 className="kr-conn-title ds-mono">Conexões</h2>

      {state.status === 'loading' && <LoadingState variant="row" count={2} label="Carregando conexões…" />}
      {state.status === 'error' && <ErrorState title="Não carregou as conexões" hint="O texto da nota está salvo; só esta lista falhou." onRetry={retry} />}

      {state.status === 'ok' && !hasStatic && state.data.backlinks.length === 0 && state.data.unlinked.length === 0 && (
        <EmptyState icon="link" title="Nenhuma conexão ainda"
          hint="Escreva [[ para ligar esta nota a outra, @ para citar uma pessoa e / para citar um item de outro agente." />
      )}

      {state.status === 'ok' && (
        <>
          {state.data.backlinks.length > 0 && <Backlinks groups={state.data.backlinks} onOpenNote={onOpenNote} />}

          {state.data.unlinked.length > 0 && (
            <div className="kr-conn-block">
              <h3>Citada sem link <span className="kr-muted">· {plural(state.data.unlinked.reduce((n, g) => n + g.mentions.length, 0), 'trecho', 'trechos')}</span></h3>
              <ul className="kr-conn-list">
                {state.data.unlinked.map((g) => (
                  <li key={g.note.id} className="kr-conn-item">
                    <div className="kr-conn-head">
                      <button type="button" className="kr-conn-note" onClick={() => onOpenNote(g.note.id)}><Icon name="journal" size={14} /> {g.note.title}</button>
                      {g.mentions.length > 1 && (
                        <Button size="sm" disabled={busy !== null} onClick={() => void link(g)}>Linkar todas</Button>
                      )}
                    </div>
                    {g.mentions.map((m) => (
                      <div key={m.start} className="kr-conn-snippet">
                        <p><MentionContext text={m.context} mention={m.text} /></p>
                        <Button size="sm" disabled={busy !== null} onClick={() => void link(g, m)}>Linkar</Button>
                      </div>
                    ))}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      {note.people.length > 0 && (
        <div className="kr-conn-block">
          <h3>Pessoas citadas</h3>
          <div className="kr-conn-chips">
            {note.people.map((p) => (
              <button key={p.id} type="button" className="ds-chip" onClick={() => onOpenHref(`/people#pessoa/${encodeURIComponent(p.id)}`)}>
                <Icon name="person" size={13} /> {p.name}
              </button>
            ))}
          </div>
        </div>
      )}

      {note.refs.length > 0 && (
        <div className="kr-conn-block">
          <h3>Itens citados</h3>
          <div className="kr-conn-chips">
            {note.refs.map((r) => (
              <button key={`${r.agent}:${r.entity_type}:${r.entity_id}`} type="button" className="ds-chip"
                title={AGENT_META[r.agent]?.label ?? r.agent} onClick={() => onOpenHref(refDeepLink(r.agent, r.entity_type, r.entity_id))}>
                <Icon name={refIcon(r.agent, r.entity_type)} size={13} /> {r.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

// Lista de notas que citam esta, com o trecho de cada citação; marca se é embutida e o título da seção citada.
function Backlinks({ groups, onOpenNote }: { groups: BacklinkGroup[]; onOpenNote: (id: string) => void }) {
  return (
    <div className="kr-conn-block">
      <h3>Citada em {plural(groups.length, 'nota', 'notas')}</h3>
      <ul className="kr-conn-list">
        {groups.map((g) => (
          <li key={g.note.id} className="kr-conn-item">
            <div className="kr-conn-head">
              <button type="button" className="kr-conn-note" onClick={() => onOpenNote(g.note.id)}><Icon name="journal" size={14} /> {g.note.title}</button>
              {g.note.folder && <span className="kr-muted ds-mono">{g.note.folder}</span>}
            </div>
            {g.links.map((l, i) => (
              <div key={i} className="kr-conn-snippet">
                <p>
                  {l.kind === 'embed' && <span className="kr-conn-tag ds-mono">embutida</span>}
                  {l.heading && <span className="kr-conn-tag ds-mono">#{l.heading}</span>}
                  <Context text={l.context} />
                </p>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </div>
  )
}
