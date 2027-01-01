// "Testar antes": em vez de assumir a meta, a pessoa testa um passo pequeno por poucos dias. Ela escreve o teste, ou pede
// até 3 ideias e escolhe uma. Nada é criado aqui: a escolha só abre o formulário do experimento já preenchido.

import { useState } from 'react'
import { Button, Modal, toast } from '../../../design'
import { kaguyaApi } from '../api'
import { reason } from '../lib/reason'
import { HEALTH_AREA } from '../lib/valueAreas'
import type { ExperimentIdea, IdeasResult } from '../types'

export function ExperimentIdeas({ title, area, aboutHealth, onPick, onClose }: {
  title: string
  area: string | null
  aboutHealth: boolean
  /** Ideia escolhida, ou `null` para escrever do zero. */
  onPick: (idea: ExperimentIdea | null, aboutHealth: boolean) => void
  onClose: () => void
}) {
  const [result, setResult] = useState<IdeasResult | null>(null)
  const [asking, setAsking] = useState(false)
  const [health, setHealth] = useState(aboutHealth || area === HEALTH_AREA) // é de saúde? então nada sai da Makima

  const ask = async (answer?: boolean) => {
    setAsking(true)
    try {
      setResult(await kaguyaApi.goals.experimentIdeas({ title, value_area: area, about_health: answer ?? (health || null) }))
    } catch (e) { toast(reason(e, 'Não foi possível buscar ideias agora.'), { tone: 'error' }) } finally { setAsking(false) }
  }

  return (
    <Modal title="Testar antes" size="md" onClose={onClose}>
      <p className="kn-note">Um teste pequeno, com dia para acabar. Qualquer resultado serve: ele só mostra o que funciona para você.</p>
      {result?.status === 'needs_health_answer' ? (
        <div className="kn-ge-result" role="group" aria-label="É sobre saúde?">
          <p>Esta meta é sobre saúde? Se for, nada sai da Makima e as ideias são exemplos prontos.</p>
          <div className="kn-chips">
            <Button disabled={asking} onClick={() => { setHealth(true); void ask(true) }}>É sobre saúde</Button>
            <Button disabled={asking} onClick={() => void ask(false)}>Não é</Button>
          </div>
        </div>
      ) : result ? (
        <>
          {result.status === 'health' && <p className="kn-note">Exemplos prontos. Nada foi enviado para fora da Makima.</p>}
          {result.status === 'unavailable' && <p className="kn-note">A IA não respondeu agora. Estes são exemplos prontos.</p>}
          <ul className="kn-ideas">
            {(result.ideas ?? []).map((idea) => (
              <li key={idea.title}><button type="button" onClick={() => onPick(idea, health)}>{idea.title}</button></li>
            ))}
          </ul>
          <p className="kn-note">Escolher abre o teste para você ajustar. Nada é criado ainda.</p>
        </>
      ) : null}
      <div className="kn-chips">
        <Button variant={result ? 'default' : 'primary'} icon="edit" onClick={() => onPick(null, health)}>Escrever o meu</Button>
        {!result && <Button icon="sparkles" disabled={asking} onClick={() => void ask()}>{asking ? 'Buscando…' : 'Ver 3 ideias'}</Button>}
      </div>
      {!result && !health && <p className="kn-note">As ideias vêm da IA, que recebe só o texto da meta.</p>}
    </Modal>
  )
}
