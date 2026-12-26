// Duas versões da mesma nota, lado a lado (spec 093, história 14). Nada muda até a pessoa escolher.

import { useEffect, useState } from 'react'
import { Button, ErrorState, LoadingState, Modal, toast } from '../design'
import { settleConflict, type NoteConflict } from '../lib/offlineWrites'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import type { Note } from '../pages/kurisu/types'
import { friendly } from '../quick/actions'
import './offline.css'

const failed = (e: unknown) => toast(friendly(e, 'Não deu certo agora. As duas versões continuam guardadas.'), { tone: 'error' })

/** Uma versão. As linhas que a outra não tem ficam marcadas. */
function Version({ title, text, other }: { title: string; text: string; other: string }) {
  const theirs = new Set(other.split('\n').map((l) => l.trim()))
  return (
    <section className="ofl-version" aria-label={title}>
      <h3>{title}</h3>
      <div className="ofl-text" tabIndex={0}>
        {text.split('\n').map((line, i) => (line.trim() && !theirs.has(line.trim()) ? <mark key={i}>{line}</mark> : <span key={i}>{line || ' '}</span>))}
      </div>
    </section>
  )
}

export default function CompareNotes({ conflict, onClose }: { conflict: NoteConflict; onClose: () => void }) {
  const [pair, setPair] = useState<{ note: Note; copy: Note } | null>()
  const [busy, setBusy] = useState(false)
  const load = () => {
    setPair(undefined)
    Promise.all([kurisuApi.get(conflict.note), kurisuApi.get(conflict.copy)]).then(([note, copy]) => setPair({ note, copy }), () => setPair(null))
  }
  useEffect(load, [conflict])

  const run = async (choose: () => Promise<() => Promise<unknown>>, message: string) => {
    setBusy(true)
    try {
      const undo = await choose()
      const ask = settleConflict(conflict)
      onClose()
      toast(message, { tone: 'success', undo: () => void undo().then(ask, failed) })
    } catch (e) { failed(e); setBusy(false) }
  }
  /** Grava um texto na nota. Se ela mudou de novo nesse meio-tempo, para e avisa. */
  const write = async (text: string, hash: string): Promise<string> => {
    const r = await kurisuApi.saveText(conflict.note, text, hash)
    if (r.queued || r.data.status === 'conflict') throw new Error('A nota mudou de novo. Abra a comparação outra vez.')
    return r.data.note.content_hash
  }
  // A cópia vai para a lixeira nos dois casos: dá para trazer de volta.
  const useMine = ({ note, copy }: { note: Note; copy: Note }) => run(async () => {
    const hash = await write(copy.body_md, note.content_hash)
    await kurisuApi.remove(copy.id)
    return async () => { await kurisuApi.restore(copy.id); await write(note.body_md, hash) }
  }, 'Ficou a versão deste aparelho')
  const useTheirs = ({ copy }: { copy: Note }) => run(async () => {
    await kurisuApi.remove(copy.id)
    return () => kurisuApi.restore(copy.id)
  }, 'Ficou a versão do outro aparelho')

  return (
    <Modal title={conflict.title} size="lg" onClose={onClose}
      footer={pair ? <>
        <Button variant="ghost" disabled={busy} onClick={() => void run(async () => async () => {}, 'As duas notas ficaram no Caderno')}>Manter as duas</Button>
        <Button disabled={busy} onClick={() => void useTheirs(pair)}>Usar a do outro aparelho</Button>
        <Button disabled={busy} onClick={() => void useMine(pair)}>Usar a deste aparelho</Button>
      </> : undefined}>
      {pair === undefined && <LoadingState variant="row" count={4} />}
      {pair === null && <ErrorState onRetry={load} />}
      {pair && <>
        <p className="ofl-hint">As linhas marcadas só existem naquela versão. Manter as duas não apaga nada.</p>
        <div className="ofl-pair">
          <Version title="Deste aparelho" text={pair.copy.body_md} other={pair.note.body_md} />
          <Version title="Do outro aparelho" text={pair.note.body_md} other={pair.copy.body_md} />
        </div>
      </>}
    </Modal>
  )
}
