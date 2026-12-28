// Trocar de modo (spec 101): o nome no topo do Hoje abre a lista; escolher mostra a prévia, e "Usar" aplica com Desfazer.

import { useState } from 'react'
import { Button, Icon, Modal, Toggle, toast } from '../../../design'
import { ACTIONS } from '../../../quick/catalog'
import { canQuiet, startQuiet, stopQuiet } from '../modeQuiet'
import { CALM, blockNames, switchTo, undoSwitch, type Mode } from '../modes'
import type { Modes } from '../useModes'

/** Troca de modo e oferece a volta. Só o que aparece muda: nenhuma tarefa, foco ou rascunho é tocado. */
export function applyMode({ prefs, setPrefs, today }: Pick<Modes, 'prefs' | 'setPrefs' | 'today'>, mode: Pick<Mode, 'id' | 'name'>): void {
  setPrefs(switchTo(prefs, mode.id, today))
  const calm = mode.id === CALM && !!prefs.modes?.[CALM]?.quiet && canQuiet()
  // O silêncio muda por fora do modo: sem internet ele não muda, e o modo vale do mesmo jeito.
  const change = (async () => {
    if (calm) { const until = await startQuiet(); setPrefs({ modeQuiet: until ?? undefined }); return until }
    if (prefs.modeQuiet) { await stopQuiet(prefs.modeQuiet); setPrefs({ modeQuiet: undefined }) }
    return null
  })().catch(() => { if (calm) toast('O modo mudou, mas não deu para reduzir os avisos agora.', { tone: 'info' }); return null })
  toast(calm ? `Modo ${mode.name}, com menos avisos até o fim do dia` : `Modo ${mode.name}`, { undo: () => {
    setPrefs(undoSwitch(prefs))
    void change.then(async (until) => {
      if (until) await stopQuiet(until)
      // Voltou para a Baixa energia que tinha silêncio: ele volta junto.
      setPrefs({ modeQuiet: !calm && prefs.modeQuiet ? (await startQuiet()) ?? undefined : prefs.modeQuiet })
    }).catch(() => toast('Não deu para voltar os avisos agora. Dá para mudar em Avisos.', { tone: 'error' }))
  } })
}

/** Nomes dos atalhos do Registrar, para a prévia. */
const shortcutNames = (ids: string[]) => ids.map((id) => ACTIONS.find((a) => a.id === id)?.label).filter(Boolean).join(', ')

export function ModePicker({ modes: m, onEdit }: { modes: Modes; onEdit: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const [picked, setPicked] = useState(m.mode.id)
  const mode = m.modes.find((x) => x.id === picked) ?? m.mode
  const close = () => setOpen(false)
  return <>
    <button type="button" className="mk-mode" aria-haspopup="dialog" aria-label={`Modo: ${m.mode.name}. Trocar`} onClick={() => { setPicked(m.mode.id); setOpen(true) }}>
      <Icon name={m.mode.icon} size={18} /><span>{m.mode.name}</span><Icon name="down" size={16} />
    </button>
    {open && (
      <Modal title="Trocar de modo" size="sm" onClose={close} footer={<>
        <Button variant="ghost" onClick={() => { close(); onEdit(mode.id) }}>Ajustar</Button>
        <Button variant="primary" onClick={() => { close(); if (mode.id !== m.mode.id || (mode.id === CALM && canQuiet() && !!mode.quiet !== !!m.prefs.modeQuiet)) applyMode(m, mode) }}>{mode.id === m.mode.id ? 'Continuar neste' : `Usar ${mode.name}`}</Button>
      </>}>
        <ul className="mk-modes">
          {m.modes.map((x) => (
            <li key={x.id}>
              <button type="button" aria-pressed={x.id === mode.id} onClick={() => setPicked(x.id)}>
                <span className="mk-ic"><Icon name={x.icon} size={18} /></span>
                <span><b>{x.name}</b><small>{x.hint}</small></span>
                {x.id === m.mode.id && <small className="mk-using">Em uso</small>}
              </button>
              {/* A prévia abre embaixo do modo tocado: dá para ver o que muda antes de aplicar. */}
              {x.id === mode.id && <dl>
                <dt>No Hoje</dt><dd>{blockNames(x).join(', ')}</dd>
                <dt>No Registrar</dt><dd>{shortcutNames(m.shortcuts(x))}</dd>
              </dl>}
              {/* Só um convite: nasce desligado, e a escolha fica lembrada para a próxima vez. */}
              {x.id === CALM && x.id === mode.id && canQuiet() && <label className="mk-quiet"><span>Menos avisos até o fim do dia<small>Lembretes com hora marcada continuam chegando.</small></span>
                <Toggle label="Menos avisos até o fim do dia" checked={!!x.quiet} onChange={(quiet) => m.edit(CALM, { quiet: quiet || undefined })} /></label>}
            </li>
          ))}
        </ul>
      </Modal>
    )}
  </>
}
