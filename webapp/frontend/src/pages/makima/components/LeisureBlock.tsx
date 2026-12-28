// Bloco do modo Lazer: a pessoa diz quanto tempo tem e recebe até três opções do próprio catálogo.

import { useEffect, useRef, useState } from 'react'
import { Chip, Icon, Img, LoadingState, SegmentedControl } from '../../../design'
import { getAgent, type AgentId } from '../../../design/core/agents'
import { makimaApi } from '../makimaApi'
import type { LeisureItem } from '../types'
import { Failed } from './Line'
import type { BlockProps } from './ProjectBlock'

type Minutes = '30' | '60' | '120'
const TIMES: { value: Minutes; label: string }[] = [{ value: '30', label: '30 min' }, { value: '60', label: '1 hora' }, { value: '120', label: '2 horas' }]
const ICON: Partial<Record<AgentId, 'book' | 'movie' | 'anime' | 'series' | 'game'>> = { frieren: 'book', akane: 'movie', marin: 'anime', mai: 'series', futaba: 'game' }

export function LeisureBlock({ go, hide }: BlockProps) {
  const [minutes, setMinutes] = useState<Minutes>('30')
  const [light, setLight] = useState(false)
  const [items, setItems] = useState<LeisureItem[] | 'loading' | 'error'>('loading')
  // Já mostrados com este tempo: "Outras opções" não os repete.
  const shown = useRef<string[]>([])
  const asked = useRef(0)

  const load = (more: boolean) => {
    if (!more) shown.current = []
    const mine = ++asked.current
    if (!more) setItems('loading')
    makimaApi.leisure(minutes, light, shown.current).then(async (r) => {
      // Acabaram as novas: volta ao começo em vez de deixar a tela vazia.
      if (!r.items.length && shown.current.length) { shown.current = []; r = await makimaApi.leisure(minutes, light, []) }
      if (mine !== asked.current) return
      shown.current.push(...r.items.map((i) => `${i.agent}:${i.ref}`))
      setItems(r.items)
    }).catch(() => { if (mine === asked.current) setItems('error') })
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(false); return () => { asked.current++ } }, [minutes, light])

  return (
    <div className="mk-block">
      <div className="mk-acts-row">
        <SegmentedControl label="Quanto tempo você tem" value={minutes} options={TIMES} onChange={setMinutes} />
        <Chip on={light} onClick={() => setLight(!light)}>Algo leve</Chip>
      </div>
      {items === 'loading' ? <LoadingState variant="row" count={3} />
        : items === 'error' ? <Failed text="As sugestões não carregaram agora." onRetry={() => load(false)} />
          : !items.length ? <p>Nada da sua lista cabe nesse tempo.</p>
            : <>
              <ul className="mk-rows">{items.map((i) => (
                <li key={`${i.agent}:${i.ref}`} data-agent={i.agent}>
                  <Img src={i.cover} size="mini" className="mk-cover" fallback={<Icon name={ICON[i.agent] ?? 'star'} size={18} />} />
                  <button type="button" className="mk-t" onClick={() => go(i.href)}><b>{hide ? 'Detalhes ocultos' : i.title}</b><span>{i.reason} · {getAgent(i.agent).name}</span></button>
                </li>
              ))}</ul>
              <button type="button" className="mk-more" onClick={() => load(true)}>Outras opções</button>
            </>}
    </div>
  )
}
