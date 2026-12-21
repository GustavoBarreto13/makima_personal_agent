import { useState } from 'react'
import { Button, Input, Modal, Select, SettingRow, Toggle, toast } from '../../../design'
import { cardsApi, type Deck, type NoteType, type Preview } from './api/cardsApi'

export function ImportDialog({ decks, onClose, onImported }: { decks: Deck[]; onClose: () => void; onImported: () => void }) {
  const [preview, setPreview] = useState<Preview>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reset, setReset] = useState(true)
  const [update, setUpdate] = useState(false)
  const [types, setTypes] = useState<NoteType[]>([])
  const [typeId, setTypeId] = useState<number>()
  const [deck, setDeck] = useState(decks[0]?.id)
  const [header, setHeader] = useState(true)
  const [columns, setColumns] = useState<Record<string, number>>({})
  const [tags, setTags] = useState(-1)
  const type = types.find(t => t.id === typeId)
  const csv = !!preview?.columns
  const fields = type?.fields.map(f => typeof f === 'string' ? f : f.name) ?? []
  const map = Object.fromEntries(fields.map((name, i) => [name, columns[name] ?? i]))
  const valid = !csv || (deck && typeId && fields.length && Object.values(map).every(i => i < (preview?.columns?.length ?? 0)))

  async function read(file: File) {
    setError('')
    setBusy(true)
    try {
      const result = await cardsApi.preview(file)
      if (result.columns) {
        const { notetypes } = await cardsApi.notetypes()
        setTypes(notetypes)
        setTypeId(notetypes[0]?.id)
        setColumns({})
        setTags(-1)
      }
      setPreview(result)
    } catch { setError('Não foi possível abrir o arquivo. Confira o formato e tente novamente.') }
    finally { setBusy(false) }
  }
  async function commit() {
    if (!preview || !valid || busy) return
    setBusy(true)
    setError('')
    try {
      await cardsApi.commit({
        import_token: preview.import_token, reset_scheduling: reset, duplicate_policy: update ? 'update' : 'skip',
        ...(csv ? { deck_id: deck, notetype_id: typeId, field_map: map, has_header: header, tags_column: tags < 0 ? undefined : tags } : {}),
      })
      toast('Importação concluída.')
      onImported()
    } catch { setError('Não foi possível importar. Se a prévia expirou, escolha o arquivo novamente.') }
    finally { setBusy(false) }
  }
  const choices = preview?.columns?.map((name, i) => <option key={i} value={i}>{i + 1} · {name}</option>)
  return <Modal title={preview ? 'Conferir importação' : 'Importar baralho'} onClose={() => { if (!busy) onClose() }}
    footer={preview && <>
      <Button disabled={busy} onClick={() => { setPreview(undefined); setError('') }}>Trocar arquivo</Button>
      <Button variant="primary" disabled={busy || !valid} onClick={commit}>Confirmar importação</Button>
    </>}>
    {!preview ? <label>Arquivo do Anki, CSV ou TSV
      <Input type="file" accept=".apkg,.colpkg,.csv,.tsv" disabled={busy} onChange={e => {
        const file = e.target.files?.[0]
        e.target.value = ''
        if (file) void read(file)
      }} />
    </label> : <>
      <p>{preview.format ?? preview.kind} · {csv ? preview.rows + ' linhas' : (preview.counts?.cards ?? 0) + ' cards'} · {preview.guid_conflicts ?? 0} duplicatas</p>
      {preview.warnings?.map((warning, i) => <p key={i}>{warning}</p>)}
      {csv ? <>
        {(!decks.length || !types.length) && <p>Para uma tabela, você precisa de um baralho e um tipo de nota. Importe um pacote Anki primeiro.</p>}
        <label>Baralho<Select value={deck} onChange={e => setDeck(+e.target.value)}>{decks.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></label>
        <label>Tipo de nota<Select value={typeId} onChange={e => { setTypeId(+e.target.value); setColumns({}) }}>{types.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</Select></label>
        {fields.map(name => <label key={name}>{name}<Select value={map[name]} onChange={e => setColumns({ ...columns, [name]: +e.target.value })}>{choices}</Select></label>)}
        <label>Tags<Select value={tags} onChange={e => setTags(+e.target.value)}><option value={-1}>Sem coluna</option>{choices}</Select></label>
        <SettingRow title="Primeira linha é cabeçalho"><Toggle label="Cabeçalho" checked={header} onChange={setHeader} /></SettingRow>
      </> : <SettingRow title="Reiniciar agendamento" help="Desative para preservar o histórico disponível."><Toggle label="Reiniciar agendamento" checked={reset} onChange={setReset} /></SettingRow>}
      <SettingRow title="Atualizar duplicatas" help="Desativado mantém as notas existentes."><Toggle label="Atualizar duplicatas" checked={update} onChange={setUpdate} /></SettingRow>
      <p>A importação não tem volta: não há como desfazer tudo de uma vez depois. Confira as opções antes de confirmar.</p>
    </>}
    {busy && <p role="status">{preview ? 'Importando…' : 'Lendo arquivo…'}</p>}
    {error && <p role="alert">{error}</p>}
  </Modal>
}
