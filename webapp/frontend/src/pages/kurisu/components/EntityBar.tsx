// Faixa do item (spec 080, fatia 3): quando a nota pertence a um livro, filme, anime, série ou pessoa, mostra a que item
// ela está ligada, leva para a página dele e avisa se o último espelhamento com o agente não deu certo.

import { useEffect, useState } from 'react'
import { Button, Icon, type IconName } from '../../../design'
import { refDeepLink } from '../../violet/lib/refs'
import { kurisuApi } from '../kurisuApi'
import type { EntityInfo, Note } from '../types'

const KIND: Record<EntityInfo['type'], { label: string; icon: IconName; open: string }> = {
  book: { label: 'Livro', icon: 'book', open: 'Abrir o livro' },
  movie: { label: 'Filme', icon: 'movie', open: 'Abrir o filme' },
  anime: { label: 'Anime', icon: 'anime', open: 'Abrir o anime' },
  series: { label: 'Série', icon: 'series', open: 'Abrir a série' },
  person: { label: 'Pessoa', icon: 'person', open: 'Abrir o perfil' },
}
const AGENT_NAME: Record<EntityInfo['agent'], string> = { frieren: 'Frieren', akane: 'Akane', marin: 'Marin', mai: 'Mai', komi: 'Komi' }

export function entityHref(e: Pick<EntityInfo, 'agent' | 'type' | 'id'>): string {
  return e.agent === 'komi' ? `/people#pessoa/${encodeURIComponent(e.id)}` : refDeepLink(e.agent, e.type, e.id)
}

export function EntityBar({ note, reloadKey, onOpenHref }: { note: Note; reloadKey: number; onOpenHref: (href: string) => void }) {
  const linked = typeof note.frontmatter?.agente === 'string'
  const [entity, setEntity] = useState<EntityInfo | null>(null)

  useEffect(() => {
    if (!linked) { setEntity(null); return }
    let alive = true
    kurisuApi.entity(note.id).then((r) => { if (alive) setEntity(r.entity) }).catch(() => { if (alive) setEntity(null) })
    return () => { alive = false }
  }, [note.id, linked, reloadKey])

  if (!entity) return null
  const kind = KIND[entity.type]
  const failed = entity.last_sync && !entity.last_sync.ok
  return (
    <div className="kr-entity" data-failed={failed ? 'true' : 'false'}>
      <Icon name={kind.icon} size={16} />
      <p className="kr-entity-text">
        <span className="kr-entity-kind">{kind.label}</span>
        <b>{entity.title ?? 'Item removido'}</b>
        {!entity.exists && <span className="kr-entity-note"> · não existe mais na {AGENT_NAME[entity.agent]}; a nota continua aqui</span>}
        {failed && <span className="kr-entity-note"> · não foi possível atualizar a {AGENT_NAME[entity.agent]}: {entity.last_sync?.message}</span>}
      </p>
      {entity.exists && <Button size="sm" onClick={() => onOpenHref(entityHref(entity))}>{kind.open}</Button>}
    </div>
  )
}
