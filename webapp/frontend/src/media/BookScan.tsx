// Livro pelo código de barras (spec 099, história 3): primeiro a biblioteca, depois fora dela. Nada é adicionado sozinho.

import { useEffect, useRef, useState } from 'react'
import { Button, Field, Img, Input, LoadingState } from '../design'
import { friendly } from '../quick/actions'
import { frierenApi, type IsbnHit } from '../pages/frieren/frierenApi'
import { canScan, scanCode } from '../native/scanner'

export function BookScan({ go }: { go: (href: string) => void }) {
  const [code, setCode] = useState('')
  const [hit, setHit] = useState<IsbnHit | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const find = async (isbn: string) => {
    if (!isbn.trim() || busy) return
    setBusy(true); setError(''); setHit(null)
    try { setHit(await frierenApi.byIsbn(isbn.trim())) } catch (e) { setError(friendly(e, 'Não consegui procurar agora. Tente de novo.')) } finally { setBusy(false) }
  }
  const scan = async () => {
    setError('')
    try {
      const read = await scanCode()
      if (read) { setCode(read); await find(read) }
    } catch (e) { setError(e instanceof Error ? e.message : 'O leitor não abriu. Digite os números.') }
  }
  // No celular a câmera é o caminho comum: já abre. Quem desiste encontra o campo.
  const opened = useRef(false)
  useEffect(() => { if (!opened.current && canScan()) { opened.current = true; void scan() } })

  return (
    <div className="md-pick">
      <form className="md-row md-ask" onSubmit={(e) => { e.preventDefault(); void find(code) }}>
        <Field label="Números do código de barras">{(a) => <Input {...a} inputMode="numeric" autoComplete="off" value={code} maxLength={17} placeholder="978…" onChange={(e) => setCode(e.target.value)} />}</Field>
        <Button type="submit" icon="search" disabled={busy || !code.trim()}>Procurar</Button>
        {canScan() && <Button icon="barcode" disabled={busy} onClick={() => void scan()}>Ler de novo</Button>}
      </form>
      {busy && <LoadingState variant="row" count={1} />}
      {error && <p className="md-hint" role="alert">{error}</p>}
      {hit?.owned && <>
        <p role="status">“{hit.owned.title}” já está na sua biblioteca.</p>
        <Button variant="primary" icon="book" onClick={() => go(`/frieren/livro/${hit.owned!.id}`)}>Abrir o livro</Button>
      </>}
      {hit?.found && <>
        <div className="md-row" role="status">
          {hit.found.cover_url && <Img src={hit.found.cover_url} alt="" className="md-cover" />}
          <p><b>{hit.found.title}</b><br />{hit.found.author}</p>
        </div>
        <Button variant="primary" icon="add" onClick={() => go(`/frieren/compartilhar/${code.replace(/\D/g, '')}`)}>Adicionar à biblioteca</Button>
      </>}
      {hit && !hit.owned && !hit.found && <>
        <p role="status">Não achei este código. Dá para procurar pelo nome.</p>
        <Button variant="primary" icon="search" onClick={() => go('/frieren?registrar=1')}>Procurar pelo nome</Button>
      </>}
    </div>
  )
}
