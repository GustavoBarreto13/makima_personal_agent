import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, ErrorState, InfoRow, LoadingState, Page, confirm, fmtNumber, pluralize, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type CareCall } from './api/cardsApi'
import { exclusive, explainSave, isFinal, lostCare, offerUndo, track, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import './cards.css'

const SHOWN = 3 // os demais ficam recolhidos
const MAX_FILES = 10_000 // o servidor aceita até isto por pedido
const items = (n: number) => pluralize(n, 'item', 'itens')
const files = (n: number) => pluralize(n, 'arquivo', 'arquivos')
const size = (bytes: number) => bytes < 1024 * 1024 ? fmtNumber(Math.max(1, bytes / 1024)) + ' KB' : fmtNumber(bytes / 1024 / 1024, 1) + ' MB'

interface Entry { id: string; title: string; value?: string }
function Entries({ entries }: { entries: Entry[] }) {
  const list = (part: Entry[]) => <div className="ds-list">{part.map(e => <InfoRow key={e.id} title={e.title} value={e.value} />)}</div>
  const more = entries.slice(SHOWN)
  return <>{list(entries.slice(0, SHOWN))}
    {more.length > 0 && <details className="kc-more"><summary>Mais {more.length}</summary>{list(more)}</details>}</>
}

/** Verificar coleção: `/kurisu/cards/manutencao`. Abrir só lê; corrigir e limpar pedem aprovação e têm Desfazer. */
export default function MaintenanceScreen() {
  const navigate = useNavigate()
  const { undone } = useUndo()
  const [changes, setChanges] = useState(0)
  const [busy, setBusy] = useState(false)
  const { state: database, retry: retryDatabase } = useLoad(cardsApi.checkDatabase, [undone, changes])
  const { state: media, retry: retryMedia } = useLoad(cardsApi.checkMedia, [undone, changes])

  /** Grava uma ação já aprovada: com `filenames`, limpa as mídias; sem, corrige os cards. No fim, as listas são conferidas de novo. */
  const run = (filenames?: string[]) => exclusive(async () => {
    const kind = filenames ? 'care_clean' : 'care_fix'
    const done = (n: number) => filenames ? pluralize(n, 'arquivo saiu da coleção.', 'arquivos saíram da coleção.') : pluralize(n, 'item corrigido.', 'itens corrigidos.')
    let unsure = lostCare(filenames)
    let call: CareCall = unsure?.lostCare ?? { filenames, client_op_id: crypto.randomUUID() }
    const send = async () => {
      const result = await track(cardsApi.care(call))
      if (result.revision_id) offerUndo({ kind, text: done(result.count), care: result.revision_id }, false, unsure)
      return result
    }
    setBusy(true)
    try {
      let result = await send()
      const before = result.duplicate && result.revision_id
      if (result.duplicate) {
        // A tentativa anterior já tinha sido gravada e tem o próprio Desfazer. O que está na tela agora é um pedido novo.
        unsure = undefined
        call = { filenames, client_op_id: crypto.randomUUID() }
        result = await send()
      }
      if (!result.revision_id && !before) toast('Já estava tudo certo. Nada mudou.')
    } catch (err) {
      if (isFinal(err)) toast(explainSave(err))
      else offerUndo({ kind, text: 'A resposta não chegou, e a mudança pode ter sido feita. Estamos conferindo de novo.', lostCare: call }, false, unsure)
    } finally { setBusy(false); setChanges(n => n + 1) }
  })
  async function fix(count: number) {
    if (await confirm({ title: `Corrigir ${items(count)}?`, body: 'Cada item da lista diz o que vai mudar. Dá para desfazer depois.', confirmLabel: 'Corrigir' })) await run()
  }
  async function clean(names: string[]) {
    if (await confirm({ title: `Limpar ${files(names.length)}?`, body: 'Se você anexou uma mídia a um card que ainda não salvou, salve antes: ela também aparece aqui. Dá para desfazer depois.', confirmLabel: 'Limpar' })) await run(names)
  }

  const issues = database.status === 'ok' ? database.data.issues : []
  const total = issues.reduce((sum, i) => sum + i.count, 0)
  const { orphans, missing } = media.status === 'ok' ? media.data : { orphans: [], missing: [] }
  const names = orphans.slice(0, MAX_FILES).map(o => o.filename)
  return <Page className="kc-care">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <UndoButton hotkey />
    </div>
    <div>
      <h2>Verificar coleção</h2>
      <p>Nada muda sem você aprovar, e dá para desfazer depois.</p>
    </div>
    <section className="kc-glass kc-form" aria-label="Cards e notas">
      {database.status === 'loading' ? <LoadingState variant="row" count={2} label="Verificando os cards…" />
        : database.status === 'error' ? <ErrorState title="Não foi possível verificar os cards" onRetry={retryDatabase} />
        : !total ? <><h3>Tudo certo com os cards</h3><p>Nenhum ajuste necessário.</p></> : <>
          <h3>Cards e notas</h3>
          <Entries entries={issues.map(i => ({ id: i.code, title: i.message, value: fmtNumber(i.count) }))} />
          <Button icon="check" disabled={busy} onClick={() => void fix(total)}>Corrigir {items(total)}</Button>
        </>}
    </section>
    <section className="kc-glass kc-form" aria-label="Mídias">
      {media.status === 'loading' ? <LoadingState variant="row" count={2} label="Verificando as mídias…" />
        : media.status === 'error' ? <ErrorState title="Não foi possível verificar as mídias" onRetry={retryMedia} />
        : !orphans.length && !missing.length ? <><h3>Tudo certo com as mídias</h3><p>Todas estão em uso e no lugar.</p></> : <>
          {orphans.length > 0 && <>
            <h3>Mídias sem uso</h3>
            <p>{files(orphans.length)}, {size(orphans.reduce((sum, o) => sum + o.size_bytes, 0))}. Nenhum card ou modelo cita estes arquivos.</p>
            <Entries entries={orphans.map(o => ({ id: o.filename, title: o.filename, value: size(o.size_bytes) }))} />
            <Button icon="archive" disabled={busy} onClick={() => void clean(names)}>Limpar {files(names.length)}</Button>
          </>}
          {missing.length > 0 && <>
            <h3>Mídias não encontradas</h3>
            <p>Os cards citam estes nomes, mas o arquivo não está aqui. Para resolver, anexe de novo no card.</p>
            <Entries entries={missing.map(m => ({ id: m.filename, title: m.filename }))} />
          </>}
        </>}
    </section>
  </Page>
}
