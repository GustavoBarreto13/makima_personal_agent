// "Foto" do painel Registrar (spec 099, história 8). Uma foto segue para a tela de receber, com todos os destinos; várias
// escolhem aqui entre uma nota com todas, o Chat ou os Guardados.

import { useState } from 'react'
import { Button, Modal, SettingRow, Toggle, toast } from '../design'
import { DocumentReview } from '../incoming/DocumentReview'
import { carry } from '../incoming/carry'
import { keepFile } from '../incoming/files'
import { inboxApi } from '../incoming/inboxApi'
import { prepare } from '../incoming/incoming'
import { PRIVATE_FOLDER } from '../incoming/Review'
import { receive } from '../incoming/store'
import { cancelOfflineWrite } from '../lib/offlineWrites'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import { newId } from '../quick/actions'
import { ReceiptReview } from '../quick/ReceiptReview'
import { BookScan } from './BookScan'
import { MAX_PHOTOS, PhotoButtons, PhotoStrip } from './PhotoPicker'
import { cleanImage } from './prepareImage'

/** O que a câmera faz além de tirar foto. */
const READERS = { book: 'Livro', receipt: 'Recibo', document: 'Documento' } as const

export function PhotoFlow({ go, onClose }: { go: (href: string) => void; onClose: () => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [health, setHealth] = useState(false)
  const [busy, setBusy] = useState(false)
  const [reader, setReader] = useState<keyof typeof READERS | null>(null)
  const run = async (work: () => Promise<void>) => {
    if (busy) return
    setBusy(true)
    try { await work(); onClose() } catch (e) { toast(e instanceof Error ? e.message : 'Não consegui agora. As fotos continuam aqui.', { tone: 'error' }) } finally { setBusy(false) }
  }

  /** Uma foto: a tela de receber já sabe mostrar todos os destinos. */
  const single = () => run(async () => { receive([await prepare(await cleanImage(files[0]), true)]) })

  const note = () => run(async () => {
    const paths: string[] = []
    for (const f of files) paths.push((await kurisuApi.uploadAttachment(f, health)).path) // uma por vez, para manter a ordem
    const { note: made } = await kurisuApi.create({ title: 'Fotos', folder: health ? PRIVATE_FOLDER : '', body: `# Fotos\n\n${paths.map((p) => `![[${p}]]`).join('\n\n')}\n` })
    toast('Nota criada com as fotos', {
      tone: 'success',
      undo: () => void kurisuApi.remove(made.id).then(() => toast('A nota foi para a lixeira.'), () => toast('Não deu para desfazer agora. A nota está no Caderno.', { tone: 'error' })),
    })
  })

  const later = () => run(async () => {
    const sent: { id: string; queued: boolean }[] = []
    for (const [i, f] of files.entries()) {
      const id = newId()
      await keepFile(id, f, health)
      const r = await inboxApi.add(id, { kind: 'image', title: `Foto ${i + 1}`, source: 'Galeria', private: health, has_file: true })
      if (r.queued || !r.data.existing) sent.push({ id, queued: r.queued })
    }
    toast(sent.some((s) => s.queued) ? 'Guardadas no aparelho. Envio quando a internet voltar.' : 'Fotos guardadas', {
      tone: 'success',
      undo: () => void Promise.all(sent.map(async (s) => { if (!s.queued || !(await cancelOfflineWrite(s.id))) await inboxApi.remove(s.id) }))
        .then(() => toast('Desfeito.'), () => toast('Não deu para desfazer tudo. O resto está nos Guardados.', { tone: 'error' })),
    })
  })

  const chat = () => { carry({ to: 'chat', title: '', text: '', files }); onClose(); go('/#conversar') }

  if (reader) return (
    <Modal title={READERS[reader]} onClose={onClose} dirty={reader !== 'book'}>
      {reader === 'book' ? <BookScan go={go} /> : reader === 'receipt' ? <ReceiptReview onDone={onClose} /> : <DocumentReview onDone={onClose} />}
    </Modal>
  )

  return (
    <Modal title="Fotos" onClose={onClose} dirty={files.length > 0}>
      <div className="md-pick">
        <PhotoStrip files={files} onChange={setFiles} />
        {files.length < MAX_PHOTOS && <div className="md-row"><PhotoButtons max={MAX_PHOTOS - files.length} disabled={busy} onFiles={(more) => setFiles([...files, ...more])} /></div>}
        {files.length === 0 && <>
          <p className="md-hint">Até {MAX_PHOTOS} fotos. O local gravado pela câmera sai antes do envio.</p>
          <div className="md-row" role="group" aria-label="Ler com a câmera">
            <Button icon="barcode" onClick={() => setReader('book')}>Livro</Button>
            <Button icon="invoice" onClick={() => setReader('receipt')}>Recibo</Button>
            <Button icon="scan" onClick={() => setReader('document')}>Documento</Button>
          </div>
        </>}
        {files.length === 1 && <Button variant="primary" disabled={busy} onClick={() => void single()}>Escolher o destino</Button>}
        {files.length > 1 && <>
          <SettingRow title="É assunto de saúde" help="Fica na pasta Privado. Não vai para o GitHub, o chat nem a busca geral.">
            <Toggle label="É assunto de saúde" checked={health} onChange={setHealth} />
          </SettingRow>
          <Button variant="primary" icon="note-add" disabled={busy} onClick={() => void note()}>{busy ? 'Enviando…' : 'Criar nota com as fotos'}</Button>
          <div className="md-row">
            {!health && <Button icon="journal" disabled={busy} onClick={chat}>Perguntar no Chat</Button>}
            <Button icon="inbox" disabled={busy} onClick={() => void later()}>Guardar para depois</Button>
          </div>
        </>}
      </div>
    </Modal>
  )
}
