// Laboratório: "3 direções antes de construir". Cada experimento mostra três variantes lado a lado, com os tokens
// reais, o tema, o estilo de arte e o modo celular da moldura. O usuário escolhe uma; as outras saem antes do merge.
// Experimento atual: entrada do título do Hero (decide se o TextReveal basta ou se o SplitText faz falta).

import { useState, type ReactNode } from 'react'
import { Button, Page, Swap, TextReveal } from '../../../design'

function Direction({ letter, name, idea, children }: { letter: string; name: string; idea: string; children: ReactNode }) {
  return (
    <article className="ds-panel ds-card dp-lab-dir" aria-label={`Direção ${letter}: ${name}`}>
      <header className="dp-lab-h">
        <span className="dp-lab-k" aria-hidden="true">{letter}</span>
        <div><h3>{name}</h3><p>{idea}</p></div>
      </header>
      <div className="dp-lab-stage">{children}</div>
    </article>
  )
}

const TITLE = 'Seu ano em treino'
const SUBS = ['Corrida, força e mobilidade', '214 treinos registrados', 'Sequência atual: 12 dias']

export function LabView() {
  const [run, setRun] = useState(0)
  const [sub, setSub] = useState(0)
  return (
    <Page>
      <section className="ds-panel ds-card dp-lab-intro">
        <h3>Entrada do título do Hero</h3>
        <p>Três direções para o título de destaque. Veja em claro e escuro, no computador e no celular, e com
          "Reduzir animações" ligado: nas três o texto precisa estar legível parado.</p>
        <div className="dp-lab-act">
          <Button icon="refresh" onClick={() => setRun((n) => n + 1)}>Repetir a entrada</Button>
          <Button variant="ghost" onClick={() => setSub((n) => (n + 1) % SUBS.length)}>Trocar o subtítulo</Button>
        </div>
      </section>
      <div className="dp-lab-grid" key={run}>
        <Direction letter="A" name="Estático" idea="O título aparece junto com a página. Calmo; o movimento fica para as ações.">
          <h2 className="dp-lab-t">{TITLE}</h2>
          <p className="dp-lab-s">{SUBS[sub]}</p>
        </Direction>
        <Direction letter="B" name="Palavra por palavra" idea="TextReveal: cada palavra sobe e entra em foco, 40 ms entre elas.">
          <TextReveal as="h2" className="dp-lab-t" text={TITLE} />
          <p className="dp-lab-s">{SUBS[sub]}</p>
        </Direction>
        <Direction letter="C" name="Título parado, dado vivo" idea="Título estático; o subtítulo troca no lugar (Swap) quando o dado muda.">
          <h2 className="dp-lab-t">{TITLE}</h2>
          <p className="dp-lab-s"><Swap k={sub}>{SUBS[sub]}</Swap></p>
        </Direction>
      </div>
    </Page>
  )
}
