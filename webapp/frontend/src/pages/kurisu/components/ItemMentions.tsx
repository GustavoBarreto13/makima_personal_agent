// Painel "Citado em" na página de um item de agente (spec 080, fatia 7c): lista as notas do Caderno que mencionam o
// livro, filme, anime ou série (via `/ref` ou `[[link]]`), fora a própria nota do item. Fica oculto quando não há citações.

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Icon } from '../../../design'
import { kurisuApi } from '../kurisuApi'
import type { ItemMention } from '../types'
import './sectionEditor.css'

export function ItemMentions({ agent, type, id }: { agent: string; type: string; id: string }) {
  const navigate = useNavigate()
  const [items, setItems] = useState<ItemMention[]>([])

  useEffect(() => {
    let alive = true
    kurisuApi.itemMentions(agent, type, id)
      .then((r) => { if (alive) setItems(r.items ?? []) })
      .catch(() => { if (alive) setItems([]) })
    return () => { alive = false }
  }, [agent, type, id])

  if (items.length === 0) return null

  return (
    <div className="kr-mentions" aria-label="Citado em notas do Caderno">
      <p className="kr-mentions-title ds-mono">Citado em</p>
      <ul className="kr-mentions-list">
        {items.map((m) => (
          <li key={m.id}>
            <button type="button" className="kr-mentions-btn" onClick={() => navigate(`/kurisu#nota/${encodeURIComponent(m.id)}`)}>
              <Icon name="journal" size={14} />
              <span className="kr-mentions-name">{m.title}</span>
              {m.folder && <span className="kr-mentions-folder ds-mono">{m.folder}</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
