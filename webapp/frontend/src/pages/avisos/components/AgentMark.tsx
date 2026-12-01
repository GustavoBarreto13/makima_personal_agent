// Ícone do agente de origem de um aviso: retrato (quando há) ou a inicial na cor do agente.

import type { CSSProperties } from 'react'
import { agentOf } from '../lib'

export function AgentMark({ agent, size = 40 }: { agent: string; size?: number }) {
  const info = agentOf(agent)
  const style = { width: size, height: size, '--ds-ah': info?.hue ?? 0 } as CSSProperties
  return info?.portrait
    ? <img className="av-mark" src={info.portrait} alt="" style={style} />
    : <span className="av-mark av-mark-letter" style={style} aria-hidden="true">{(info?.name ?? agent)[0]?.toUpperCase()}</span>
}
