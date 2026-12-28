// Itens fixados: blocos grandes, fáceis de acertar com o dedo. "Organizar" troca os blocos por uma lista para mudar a ordem
// e retirar. Aparece na busca, no Hoje e em Apps, sempre com a mesma lista.

import { useState } from 'react'
import { confirm, Icon, IconButton } from '../design'
import { linkPath, pinToHome, useCanPin } from '../native/shortcuts'
import { useSearch } from './SearchProvider'
import type { Pin } from './searchApi'
import './search.css'

interface Props {
  /** Abre o endereço do item. */
  go: (href: string) => void
  /** Quantos blocos antes do "Ver mais". */
  limit: number
  /** Modo discreto: o nome do item não aparece. */
  hide?: boolean
}

export function Pins({ go, limit, hide }: Props) {
  const { pins: { list }, unpin, movePin } = useSearch()
  // Só onde a tela inicial do celular aceita: no site e no Windows a opção não existe.
  const canPin = useCanPin()
  const [all, setAll] = useState(false)
  const [editing, setEditing] = useState(false)
  if (!list.length) return null

  async function visit(p: Pin) {
    if (!p.missing) return go(p.href)
    // O item foi apagado no agente dono. Os outros atalhos continuam como estão.
    if (await confirm({ title: 'Este item não existe mais', body: 'Ele foi apagado, e só o atalho ficou aqui.', confirmLabel: 'Retirar atalho', cancelLabel: 'Manter' })) unpin(p)
  }
  const name = (p: Pin) => (hide ? 'Detalhes ocultos' : p.label)
  const shown = all ? list : list.slice(0, limit)

  return (
    <div className="sr-pins">
      {editing ? (
        <ul className="sr-order">
          {list.map((p, i) => (
            <li key={p.id} className="qk-row">
              <span className="sr-tx"><b>{name(p)}</b></span>
              {canPin && !p.missing && linkPath(p.href) && <IconButton icon="phone" label={`Pôr ${name(p)} na tela inicial`} onClick={() => void pinToHome({ path: linkPath(p.href)!, label: p.label, icon: p.icon }, p.agent)} />}
              <IconButton icon="up" label={`Subir ${name(p)}`} disabled={i === 0} onClick={() => movePin(p.id, -1)} />
              <IconButton icon="down" label={`Descer ${name(p)}`} disabled={i === list.length - 1} onClick={() => movePin(p.id, 1)} />
              <IconButton icon="delete" label={`Retirar ${name(p)} dos fixados`} onClick={() => unpin(p)} />
            </li>
          ))}
        </ul>
      ) : (
        <ul className="sr-grid">
          {shown.map((p) => (
            <li key={p.id}>
              <button type="button" className="sr-pin" data-agent={p.agent} data-missing={p.missing || undefined} onClick={() => void visit(p)}>
                <Icon name={p.missing ? 'info' : p.icon} size={20} />
                <span>{name(p)}{p.missing && <small>Não existe mais</small>}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="sr-more">
        {!editing && list.length > limit && <button type="button" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Mostrar menos' : `Ver mais (${list.length - limit})`}</button>}
        <button type="button" onClick={() => setEditing(!editing)}>{editing ? 'Pronto' : 'Organizar fixados'}</button>
      </div>
    </div>
  )
}
