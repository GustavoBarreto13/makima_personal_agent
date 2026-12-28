// Painel Registrar: uma barra que sobe do pé da tela já pronta para digitar, com a página visível atrás.
// Três vistas no mesmo lugar: escrever (com os atalhos), recentes e todas as ações.

import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Icon, IconButton, Modal, useShellPrimary, type IconName } from '../design'
import { openInbox } from '../incoming/store'
import { PhotoFlow } from '../media/PhotoFlow'
import { useModes } from '../pages/makima/useModes'
import { useSearch } from '../search/SearchProvider'
import { CaptureForm, Question } from './CaptureForm'
import { ACTIONS, MAX_PINS, type QuickAction } from './catalog'
import { useQuick } from './QuickProvider'
import { Recents } from './Recents'
import { Pill } from './Review'
import type { Choice, Kind } from './types'
import './quick.css'

type View = 'write' | 'recents' | 'all' | 'photos'

/** Camada global: só existe enquanto o painel está aberto, então cada abertura começa do zero (ou do rascunho). */
export function QuickSheet() {
  const { seed } = useQuick()
  return seed ? <Panel /> : null
}

function Panel() {
  const { seed, close } = useQuick()
  const navigate = useNavigate()
  const primary = useShellPrimary()
  // Os atalhos seguem o modo do Hoje. O que já foi escrito não muda: o rascunho mora no campo, não aqui.
  const modes = useModes()
  const chosen = modes.shortcuts(modes.mode)
  const { pins: { list: fixed }, pin, unpin } = useSearch()
  // Formulário fixado: abre já com o tipo (ou a pergunta) dele.
  const first = ACTIONS.find((a) => a.id === seed?.action)
  const [view, setView] = useState<View>('write')
  const [asking, setAsking] = useState<Choice[] | null>(first?.choices ?? null) // opções de um atalho que pergunta antes (Assistir)
  const [kind, setKind] = useState<Kind | undefined>(first?.kind) // tipo escolhido em "Todas as ações"
  const closer = useRef<(() => void) | null>(null)

  // Ir para outra tela fecha sem animar: a tela nova já entra no lugar.
  const leave = (href: string) => { close(); navigate(href) }
  // O formulário do agente abre depois de o painel sair, para os dois não disputarem o foco.
  const runPrimary = () => { close(); setTimeout(() => primary?.run(), 0) }
  const run = (a: QuickAction, pick: (k: Kind) => void) => {
    if (a.kind) pick(a.kind)
    else if (a.choices) { setAsking(a.choices); setView('write') }
    else leave(a.href!)
  }

  // Dentro do agente dono, o atalho repetiria a primeira opção.
  const pins = chosen.map((id) => ACTIONS.find((a) => a.id === id)).filter((a): a is QuickAction => !!a && !(primary && a.owner === primary.agent))
  const togglePin = (id: string) => void modes.edit(modes.mode.id, { shortcuts: chosen.includes(id) ? chosen.filter((p) => p !== id) : [...chosen, id] })
  const full = chosen.length >= MAX_PINS

  if (view === 'photos') return <PhotoFlow go={leave} onClose={close} />

  return (
    <Modal title="Registrar" bare closer={closer} onClose={close}>
      {view === 'write' && (
        <CaptureForm
          name="quick" seed={{ ...seed, ...(kind ? { kind } : {}) }} onLeave={leave} onSaved={() => closer.current?.()}
          before={<IconButton icon="history" label="Recentes" onClick={() => setView('recents')} />}
        >
          {(pick) => asking
            ? <Question text="O que você viu?" choices={asking} onPick={(c) => leave(c.href!)} />
            : (
              <div className="qk-strip">
                {primary && <Pill icon={primary.icon as IconName} on onClick={runPrimary}>{primary.label}</Pill>}
                {pins.map((a) => <Pill key={a.id} icon={a.icon} onClick={() => run(a, pick)}>{a.label}</Pill>)}
                <Pill icon="image" onClick={() => setView('photos')}>Foto</Pill>
                <Pill icon="apps" onClick={() => setView('all')}>Todas</Pill>
              </div>
            )}
        </CaptureForm>
      )}

      {view !== 'write' && (
        <div className="qk-view">
          <header className="qk-head">
            <IconButton icon="back" label="Voltar" data-autofocus="" onClick={() => setView('write')} />
            <h3>{view === 'recents' ? 'Recentes' : 'Todas as ações'}</h3>
          </header>
          {view === 'recents' && <Recents onLeave={leave} />}
          {view === 'all' && (
            <div className="qk-list">
              <p className="qk-hint">{full ? `Os ${MAX_PINS} atalhos estão em uso. Tire um para pôr outro.` : 'A estrela põe a ação nos atalhos, e o alfinete, nos Fixados do Hoje.'}</p>
              <div className="qk-row"><button type="button" className="qk-go" onClick={() => { close(); openInbox() }}><span className="qk-lead"><Icon name="inbox" size={18} /></span>Guardados</button></div>
              {ACTIONS.map((a) => {
                const pinned = chosen.includes(a.id)
                const onToday = fixed.find((p) => p.kind === 'action' && p.ref_id === a.id)
                return (
                  <div className="qk-row" key={a.id}>
                    <button type="button" className="qk-go" onClick={() => run(a, (k) => { setKind(k); setView('write') })}><span className="qk-lead"><Icon name={a.icon} size={18} /></span>{a.label}</button>
                    <IconButton icon="star" className={pinned ? 'qk-pinned' : undefined} label={pinned ? `Tirar ${a.label} dos atalhos` : `Pôr ${a.label} nos atalhos`} aria-pressed={pinned} disabled={!pinned && full} onClick={() => togglePin(a.id)} />
                    <IconButton icon="pin" className={onToday ? 'qk-pinned' : undefined} label={onToday ? `Retirar ${a.label} dos fixados` : `Fixar ${a.label} no Hoje`} aria-pressed={!!onToday} onClick={() => (onToday ? unpin(onToday) : pin({ kind: 'action', ref_id: a.id }))} />
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
