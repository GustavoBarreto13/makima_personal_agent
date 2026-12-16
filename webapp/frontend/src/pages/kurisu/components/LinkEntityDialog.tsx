// Ligar uma nota criada à mão a um item de agente (livro, filme, anime, série ou pessoa) sem duplicar a nota (spec 080, FR-043).

import { useEffect, useRef, useState } from 'react'
import { Button, Chip, Icon, Input, LoadingState, Modal, type IconName } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import type { EntityInfo, Note } from '../types'

// Um tipo de item que a nota pode representar: qual agente é dono dele e como aparece na tela.
interface TargetDef {
  agent: EntityInfo['agent']
  type: EntityInfo['type']
  label: string
  icon: IconName
  placeholder: string
}

// Os cinco tipos que têm nota própria no Caderno (as pontes de escrita do backend: `entities.BRIDGES`).
const TARGETS: TargetDef[] = [
  { agent: 'frieren', type: 'book', label: 'Livro', icon: 'book', placeholder: 'Buscar livro na Frieren…' },
  { agent: 'akane', type: 'movie', label: 'Filme', icon: 'movie', placeholder: 'Buscar filme na Akane…' },
  { agent: 'marin', type: 'anime', label: 'Anime', icon: 'anime', placeholder: 'Buscar anime na Marin…' },
  { agent: 'mai', type: 'series', label: 'Série', icon: 'series', placeholder: 'Buscar série na Mai…' },
  { agent: 'komi', type: 'person', label: 'Pessoa', icon: 'person', placeholder: 'Buscar pessoa na Komi…' },
]

// Um resultado da busca, já num formato único (livro, filme ou pessoa) para a lista não precisar distinguir.
interface Candidate {
  agent: EntityInfo['agent']
  type: EntityInfo['type']
  id: string
  label: string
  hint: string
}

// Mensagem de erro legível: usa a do servidor quando existe, senão a padrão.
const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)

export function LinkEntityDialog({ note, onLinked, onClose }: {
  note: Note
  onLinked: (note: Note) => void
  onClose: () => void
}) {
  const [target, setTarget] = useState<TargetDef>(TARGETS[0])
  const [query, setQuery] = useState(note.title === 'Sem título' ? '' : note.title)
  const [hits, setHits] = useState<Candidate[]>([])
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Contador de buscas: só a resposta da busca MAIS RECENTE pode mexer na tela (respostas que chegam fora de ordem são descartadas).
  const seq = useRef(0)

  useEffect(() => {
    const mine = ++seq.current
    setLoading(true)
    setError(null)
    // Espera 150 ms parado antes de buscar (debounce) para não chamar a API a cada tecla.
    const t = setTimeout(() => {
      // A Komi tem busca de pessoas própria; os demais agentes usam a busca genérica de referências (a mesma do "/").
      const run = target.agent === 'komi'
        ? kurisuApi.people(query).then((r) =>
          r.people.map((p): Candidate => ({ agent: 'komi', type: 'person', id: p.id, label: p.name, hint: p.relationship ?? '' })))
        : kurisuApi.refSearch(target.agent, query).then((r) =>
          r.results.map((x): Candidate => ({
            agent: target.agent, type: target.type, id: x.entity_id, label: x.label, hint: x.sublabel ?? '',
          })))
      run
        .then((items) => { if (mine === seq.current) { setHits(items); setLoading(false) } })
        .catch(() => { if (mine === seq.current) { setHits([]); setLoading(false) } })
    }, 150)
    return () => clearTimeout(t)
  }, [target, query])

  // Liga a nota ao item escolhido; o texto que já estava na nota é preservado pelo servidor.
  const pick = async (c: Candidate) => {
    setBusyId(c.id)
    setError(null)
    try {
      const r = await kurisuApi.linkEntity(note.id, { agent: c.agent, entity_type: c.type, entity_id: c.id })
      onLinked(r.note)
      toast(`Nota ligada a “${c.label}”`, { tone: 'success' })
      onClose()
    } catch (e) {
      setError(errorText(e, 'Não foi possível ligar esta nota ao item.'))
      setBusyId(null)
    }
  }

  return (
    <Modal title="Ligar a um item" size="md" onClose={onClose}
      footer={<Button onClick={onClose}>Cancelar</Button>}>
      <div className="kr-quick">
        <p className="kr-muted">Escolha o livro, filme, anime, série ou pessoa que esta nota representa. O texto já escrito aqui é preservado.</p>
        <div className="kr-link-chips" role="group" aria-label="Tipo de item">
          {TARGETS.map((t) => (
            <Chip key={t.agent} icon={t.icon} on={target.agent === t.agent} onClick={() => setTarget(t)}>{t.label}</Chip>
          ))}
        </div>
        <label className="ds-search kr-search">
          <Icon name="search" size={15} />
          <Input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder={target.placeholder} aria-label={target.placeholder} />
        </label>
        {error && <p className="kr-link-err" role="alert">{error}</p>}
        {/* Enquanto busca mostra esqueleto; botões ficam travados (busyId) durante a ligação para evitar duplo clique. */}
        {loading ? (
          <LoadingState variant="row" count={3} />
        ) : (
          <ul className="kr-quick-list" aria-label="Itens encontrados">
            {hits.map((h) => (
              <li key={`${h.agent}:${h.id}`}>
                <button type="button" disabled={busyId !== null} onClick={() => void pick(h)}>
                  <b>{h.label}</b>
                  {h.hint && <span className="ds-mono">{h.hint}</span>}
                </button>
              </li>
            ))}
            {hits.length === 0 && <li className="kr-muted kr-quick-empty">Nenhum item encontrado.</li>}
          </ul>
        )}
      </div>
    </Modal>
  )
}
