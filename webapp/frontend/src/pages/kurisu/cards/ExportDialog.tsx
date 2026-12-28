import { useEffect, useRef, useState } from 'react'
import { Button, Chip, Field, Icon, Modal, Select, SettingRow, Toggle, pluralize, toast } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Deck, type ExportFormat } from './api/cardsApi'
import { saveFile } from '../../../native/files'

const FORMATS: [id: ExportFormat, label: string, hint: string][] = [
  ['apkg', 'Anki', 'Abre no Anki, com mídias e modelos.'],
  ['csv', 'CSV', 'Uma linha por nota, para planilhas. Sem mídias.'],
  ['json', 'JSON', 'Todos os dados do baralho em texto. Sem os arquivos de mídia.'],
]

/** Baixa a coleção inteira ou um baralho. Só lê: nada muda nos cards. */
export function ExportDialog({ decks, onClose }: { decks: Deck[]; onClose: () => void }) {
  const [deckId, setDeckId] = useState(0)
  const [format, setFormat] = useState<ExportFormat>('apkg')
  const [scheduling, setScheduling] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [missing, setMissing] = useState(0)
  const request = useRef<AbortController>(undefined)
  useEffect(() => () => request.current?.abort(), []) // fechar cancela o que ainda não chegou
  const packaged = !deckId || format === 'apkg'

  async function download() {
    const { signal } = request.current = new AbortController()
    setBusy(true); setError(''); setMissing(0)
    try {
      const file = await cardsApi.exportFile(deckId ? { deckId, format, scheduling } : { scheduling }, signal)
      if (signal.aborted) return
      const saved = await saveFile(new File([file.blob], file.name, { type: file.blob.type }))
      if (!saved) return // desistiu de escolher onde salvar
      if (file.missing) return setMissing(file.missing)
      toast('Arquivo pronto: ' + file.name, { undo: saved.undo && (() => void saved.undo!().catch((e: Error) => toast(e.message, { tone: 'error' }))) })
      onClose()
    } catch (err) {
      if (signal.aborted) return
      setError(err instanceof ApiError && !err.message.startsWith('HTTP') ? err.message : 'Não foi possível baixar o arquivo. Tente de novo.')
    } finally { if (!signal.aborted) setBusy(false) }
  }

  return <Modal title="Exportar" size="sm" onClose={onClose} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="ghost" onClick={onClose}>{missing ? 'Fechar' : 'Cancelar'}</Button>
    <Button variant="primary" icon="download" disabled={busy} onClick={() => void download()}>{busy ? 'Preparando…' : 'Baixar'}</Button>
  </>}>
    <div className="kc-form">
      <Field label="O que exportar">{control => <Select {...control} value={deckId} disabled={busy} onChange={e => { setDeckId(+e.target.value); setMissing(0) }}>
        <option value={0}>Toda a coleção</option>
        {decks.map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
      </Select>}</Field>
      {deckId ? <>
        <div className="kc-links" role="group" aria-label="Formato">{FORMATS.map(([id, label]) =>
          <Chip key={id} on={format === id} disabled={busy} onClick={() => { setFormat(id); setMissing(0) }}>{label}</Chip>)}</div>
        <p role="status">{FORMATS.find(([id]) => id === format)![2]}</p>
      </> : <p>Um arquivo do Anki com todos os baralhos, mídias e modelos. Serve como cópia de segurança.</p>}
      {packaged && <SettingRow title="Levar o agendamento" help={scheduling ? 'As datas e o histórico de revisão vão junto.' : 'Os cards saem como novos, sem histórico.'}>
        <Toggle label="Levar o agendamento" checked={scheduling} onChange={setScheduling} /></SettingRow>}
      {missing > 0 && <div className="kc-same" role="status"><Icon name="info" size={16} />
        <p>O arquivo foi baixado, mas {pluralize(missing, 'mídia citada nos cards não foi encontrada', 'mídias citadas nos cards não foram encontradas')}. Os textos estão completos. Em “Verificar coleção” dá para ver quais são.</p></div>}
    </div>
  </Modal>
}
