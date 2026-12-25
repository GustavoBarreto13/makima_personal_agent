// O guia dentro do app (spec 092, US 8): o passeio, o convite para ele e o painel "Como funciona".
// Nenhum texto do guia mora aqui: tudo vem de lib/guide.ts.

import { useEffect, useState } from 'react'
import { Button, Collapse, Icon, Modal, Sheet } from '../../../design'
import { useNami } from '../context'
import { PARTS, TOUR, type GuidePart, type PartId } from '../lib/guide'

/** Uma linha discreta no Início para quem já usava a Nami: aparece numa visita só. */
export function TourInvite() {
  const { invite, invited, start, close } = useNami().tour
  useEffect(() => { if (invite) invited() }, [invite, invited])
  if (!invite) return null
  return (
    <section className="ds-card nm-invite" aria-label="Passeio pela Nami">
      <span>Quer ver como a Nami funciona? São {TOUR.length} passos curtos.</span>
      <span className="nm-pend-more">
        <Button size="sm" onClick={start}>Ver</Button>
        <Button size="sm" variant="ghost" onClick={close}>Agora não</Button>
      </span>
    </section>
  )
}

/** O passeio: uma ideia por vez. Fechar no X, no Esc ou fora também vale como pular. */
export function TourModal() {
  const { tour } = useNami()
  const [at, setAt] = useState(0)
  const step = TOUR[at]
  const last = at === TOUR.length - 1
  return (
    <Modal
      size="sm"
      title={step.title}
      onClose={tour.close}
      footer={
        <>
          {!last && <Button variant="ghost" className="nm-skip" onClick={tour.close}>Pular</Button>}
          {at > 0 && <Button variant="ghost" onClick={() => setAt(at - 1)}>Voltar</Button>}
          <Button variant="primary" data-autofocus="" onClick={() => (last ? tour.close() : setAt(at + 1))}>{last ? 'Começar' : 'Próximo'}</Button>
        </>
      }
    >
      <div className="nm-tour" aria-live="polite">
        <p className="nm-note">Passo {at + 1} de {TOUR.length}</p>
        <p>{step.text}</p>
        {/* Figura: o leitor de tela já ouviu a frase, e o exemplo não é dado de verdade. */}
        <div className="nm-example" aria-hidden="true">
          <Icon name={step.icon} size={20} />
          <span>{step.sample.text}</span>
          {step.sample.value && <b className="nm-amt">{step.sample.value}</b>}
        </div>
      </div>
    </Modal>
  )
}

/** "Como funciona": uma parte por vez, com um botão que leva até lá. As outras ficam recolhidas. */
export function GuidePanel({ part, onPart, onGo, onClose }: { part: PartId; onPart: (id: PartId) => void; onGo: (go: GuidePart['go']) => void; onClose: () => void }) {
  const { tour } = useNami()
  const [all, setAll] = useState(false)
  const at = Math.max(0, PARTS.findIndex((p) => p.id === part))
  const p = PARTS[at]
  const pick = (id: PartId) => { setAll(false); onPart(id) }
  return (
    <Sheet title="Como funciona" onClose={onClose}>
      <div className="nm-guide-panel">
        <section className="nm-guide-part" aria-live="polite" aria-labelledby="nm-guia-t">
          <h3 id="nm-guia-t"><Icon name={p.icon} size={20} />{p.title}</h3>
          <p>{p.text}</p>
          {p.sample && <p className="nm-example">{p.sample}</p>}
        </section>
        <Button variant="primary" block onClick={() => onGo(p.go)}>{p.go.label}</Button>
        <div className="nm-guide-nav">
          <Button variant="ghost" icon="left" disabled={at === 0} onClick={() => pick(PARTS[at - 1].id)}>Anterior</Button>
          <span className="nm-note">{at + 1} de {PARTS.length}</span>
          <Button variant="ghost" iconRight="right" disabled={at === PARTS.length - 1} onClick={() => pick(PARTS[at + 1].id)}>Próxima</Button>
        </div>
        <div>
          <Button block iconRight={all ? 'up' : 'down'} aria-expanded={all} aria-controls="nm-guia-todas" onClick={() => setAll(!all)}>Todas as partes</Button>
          <Collapse open={all} id="nm-guia-todas">
            <div className="nm-guide-list">
              {PARTS.map((x) => <Button key={x.id} block variant="ghost" className="nm-guide-item" icon={x.icon} aria-current={x.id === p.id || undefined} onClick={() => pick(x.id)}>{x.title}</Button>)}
            </div>
          </Collapse>
        </div>
        <Button variant="ghost" icon="play" onClick={() => { onClose(); tour.start() }}>Ver o passeio</Button>
      </div>
    </Sheet>
  )
}
