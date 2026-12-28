// Laboratório: três formas de trocar de modo no Hoje (spec 101) e a tela de Baixa energia. Dados inventados.
// O Hoje já usa a A. Se outra for escolhida, só `components/ModePicker.tsx` muda.

import { useState, type ReactNode } from 'react'
import { Button, Chip, Icon, SectionHeader, type IconName } from '../../../design'
import { Phone } from '../lab/Phone'

const MODES: [string, IconName][] = [['Meu dia', 'sun'], ['Trabalho', 'work'], ['Estudos', 'notebook'], ['Lazer', 'game'], ['Viagem', 'trip'], ['Baixa energia', 'moon']]

/** Um Hoje em miniatura: o que muda entre as três é só `top`, `foot` e o que elas abrem. */
function Today({ title, note, top, foot, calm }: { title: string; note: string; top?: ReactNode; foot?: ReactNode; calm?: boolean }) {
  return (
    <Phone title={title} note={note}>
      {top}
      <div className="labm-field">Gasto, tarefa, nota…</div>
      {calm && <p>Vamos com calma hoje.</p>}
      <h4>Responder o contador</h4>
      <Button variant="primary" block icon="play">Começar 15 min</Button>
      {calm ? <Button variant="ghost" block>Outra sugestão</Button> : <p>15:00 Reunião do projeto</p>}
      {foot}
    </Phone>
  )
}

export function LabModes() {
  const [at, setAt] = useState(0)
  const [name, icon] = MODES[at]
  // Nas três, tocar troca de verdade o nome mostrado, para sentir o gesto.
  const next = () => setAt((at + 1) % MODES.length)
  return (
    <section>
      <SectionHeader title="Trocar de modo no Hoje" />
      <div className="labm">
        <Today title="A · Nome no topo" note="Abre a lista com a prévia. É a que está no app." top={<Button variant="ghost" size="sm" icon={icon} onClick={next}>{name} <Icon name="down" size={14} /></Button>} />
        <Today title="B · Faixa de modos" note="Um toque a menos, mas sempre seis opções à vista." top={<div className="labm-strip">{MODES.map(([n, i], k) => <Chip key={n} icon={i} on={k === at} onClick={() => setAt(k)}>{n}</Chip>)}</div>} />
        <Today title="C · No pé da tela" note="Perto do polegar, só que mais escondido." foot={<Button variant="ghost" size="sm" icon={icon} onClick={next}>Modo: {name}</Button>} />
        <Today title="Baixa energia" note="Uma coisa por vez, sem lista nem contagem." calm />
      </div>
    </section>
  )
}
