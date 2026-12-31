// Bloco do modo Estudos: revisar cinco cartões, abrir material recente, focar e anotar uma dúvida.

import { Button, LoadingState } from '../../../design'
import { useQuick } from '../../../quick/QuickProvider'
import type { ModePrefs } from '../lib'
import { useLoad } from '../lib'
import { makimaApi } from '../makimaApi'
import { Failed, Rows } from './Line'
import { RefSelect, noteRows, type BlockProps } from './ProjectBlock'
import { startFocus } from './Tasks'

type Ref = NonNullable<ModePrefs['ref']>

export function StudyBlock({ target, onPick, refresh, ...props }: BlockProps & { target?: Ref; onPick: (ref: Ref) => void; refresh: () => void }) {
  const quick = useQuick()
  const folder = target?.kind === 'notebook' ? target.id : ''
  return (
    <div className="mk-block">
      <div className="mk-acts-row">
        <Button size="sm" icon="cards" onClick={() => props.go('/kurisu/cards/leve')}>Revisar 5 cartões</Button>
        <Button size="sm" icon="focus" onClick={() => void startFocus(null, refresh, props.go)}>Focar 15 min</Button>
        {/* Abre o Registrar já como nota: é só escrever e salvar. */}
        <Button size="sm" icon="help" onClick={() => quick.open({ kind: 'note' })}>Anotar dúvida</Button>
      </div>
      <Material key={folder} folder={folder} {...props} onPick={onPick} />
    </div>
  )
}

/** Notas mexidas por último no caderno escolhido, ou em todos enquanto nenhum foi escolhido. */
function Material({ folder, go, hide, limit, onPick }: BlockProps & { folder: string; onPick: (ref: Ref) => void }) {
  const { state, retry } = useLoad(() => makimaApi.study(folder))
  if (state.status === 'loading') return <LoadingState variant="row" count={2} />
  if (state.status === 'error') return <Failed text="O material não carregou agora." onRetry={retry} />
  const s = state.data
  return <>
    {s.found && s.notes.length > 0 && <Rows items={noteRows(s.notes, go, hide)} limit={limit} />}
    {s.found && !s.notes.length && <p>Nenhuma nota neste caderno ainda.</p>}
    {(!s.found || !folder) && <RefSelect kind="notebook" gone={!s.found} onPick={onPick} />}
  </>
}
