// Editores da ficha do jogo: "Capa e fundo" (enviar foto, colar endereço, remover) e "Trocar jogo"
// (religar ao título certo do IGDB, como o "Trocar filme" da Akane).
import { useRef, useState } from 'react'
import { Button, Input, Modal, EmptyState, LoadingState, toast } from '../../design'
import { authFetch } from '../../lib/api'
import { base, get, patch, post, type Game, type Search } from './games'
import { Cover } from './Views'

type Kind = 'cover' | 'backdrop'
type Run = (operation: () => Promise<unknown>, message?: string, after?: () => void, undo?: () => void) => void

// Lado maior da foto depois de reduzida: o servidor aceita até 2 MB, e 1280 px em JPEG cabe com folga.
const MAX_SIDE = 1280

/** Reduz a foto no próprio navegador (a do celular tem vários MB) e devolve um JPEG pronto para enviar. */
async function shrink(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  return new Promise((done, fail) =>
    canvas.toBlob((b) => (b ? done(b) : fail(new Error('Não consegui ler essa imagem.'))), 'image/jpeg', 0.85),
  )
}

/** Envia o arquivo para a capa ou o fundo do jogo; erros do servidor viram mensagem legível. */
async function upload(id: string, kind: Kind, file: File) {
  const form = new FormData()
  form.append('file', await shrink(file), 'imagem.jpg')
  const res = await authFetch(`${base}/${encodeURIComponent(id)}/image/${kind}`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Não foi possível enviar a imagem.')
  }
}

/** Uma linha do editor: prévia pequena + enviar foto, colar endereço e remover. */
function Slot({ game: g, kind, run, busy }: { game: Game; kind: Kind; run: Run; busy?: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const [url, setUrl] = useState('')
  const current = kind === 'cover' ? g.cover_url : g.backdrop_url
  const path = '/' + encodeURIComponent(g.id)
  const key = kind === 'cover' ? 'cover_url' : 'backdrop_url'
  const label = kind === 'cover' ? 'Capa' : 'Fundo da ficha'
  return (
    <section className="ft-stack">
      <strong>{label}</strong>
      {kind === 'cover' ? (
        <div className="ft-cover-preview">
          <Cover game={g} />
        </div>
      ) : current ? (
        <img className="ft-backdrop" loading="lazy" alt="" src={current} />
      ) : (
        <small>Sem imagem de fundo.</small>
      )}
      <div className="ft-actions">
        <Button icon="add" disabled={busy} onClick={() => input.current?.click()}>
          Enviar foto
        </Button>
        {current && (
          <Button
            variant="ghost"
            icon="delete"
            disabled={busy}
            onClick={() => run(() => remove(path, kind), `${label} removida`)}
          >
            Remover
          </Button>
        )}
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) run(() => upload(g.id, kind, file), `${label} atualizada`)
          }}
        />
      </div>
      <div className="ft-actions">
        <Input
          aria-label={`Endereço da imagem (${label.toLowerCase()})`}
          type="url"
          placeholder="…ou cole o endereço de uma imagem"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <Button
          disabled={busy || !/^https?:\/\//i.test(url)}
          onClick={() => run(() => patch(path, { [key]: url.trim() }).then(() => setUrl('')), `${label} atualizada`)}
        >
          Usar endereço
        </Button>
      </div>
    </section>
  )
}

// Remove a imagem enviada (e o endereço salvo) pelo endereço próprio do servidor.
async function remove(path: string, kind: Kind) {
  const res = await authFetch(`${base}${path}/image/${kind}`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Não foi possível remover a imagem.')
}

/** Modal "Capa e fundo". O jogo vem sempre fresco do pai, que recarrega depois de cada ação. */
export function MediaEditor({ game, run, busy, close }: { game: Game; run: Run; busy?: boolean; close: () => void }) {
  return (
    <Modal title="Capa e fundo" onClose={close}>
      <div className="ft-stack">
        <Slot game={game} kind="cover" run={run} busy={busy} />
        <Slot game={game} kind="backdrop" run={run} busy={busy} />
        <small>Fotos até 2 MB (JPEG, PNG ou WebP). “Buscar dados” traz de volta a capa do IGDB.</small>
      </div>
    </Modal>
  )
}

/** Modal "Trocar jogo": busca no IGDB e religa a ficha ao título escolhido, sem tocar em nota, sessões ou texto. */
export function MatchPicker({ game, run, busy, close }: { game: Game; run: Run; busy?: boolean; close: () => void }) {
  const [q, setQ] = useState(game.title)
  const [results, setResults] = useState<Search[] | null>(null)
  const [loading, setLoading] = useState(false)
  const search = async () => {
    if (!q.trim()) return
    setLoading(true)
    try {
      const res = await get<{ results: Search[] }>('/search?q=' + encodeURIComponent(q.trim()) + '&limit=10')
      setResults(res.results ?? [])
    } catch {
      toast('Não consegui buscar agora. Tente de novo.', { tone: 'error' })
    } finally {
      setLoading(false)
    }
  }
  return (
    <Modal title="Trocar jogo" onClose={close}>
      <div className="ft-stack">
        <small>
          Escolha o título certo do IGDB. Capa, sinopse, estúdios e datas mudam; sua nota, sessões, resenha e anotações ficam.
        </small>
        <form
          className="ft-row"
          onSubmit={(e) => {
            e.preventDefault()
            void search()
          }}
        >
          <Input aria-label="Buscar no IGDB" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button type="submit" variant="primary" disabled={!q.trim() || loading}>
            {loading ? 'Buscando…' : 'Buscar'}
          </Button>
        </form>
        {loading ? (
          <LoadingState variant="row" count={3} />
        ) : results && !results.length ? (
          <EmptyState title="Nada encontrado" hint="Tente o nome em inglês ou sem subtítulo." />
        ) : (
          results?.map((r) => (
            <div key={r.igdb_id} className="ft-row">
              {r.cover_url && <img className="ft-thumb" loading="lazy" src={r.cover_url} alt="" />}
              <span className="ft-grow">
                <strong>{r.title}</strong>
                {r.release_year ? <small>{r.release_year}</small> : null}
              </span>
              <Button
                disabled={busy || r.local_id === game.id}
                onClick={() => run(() => post('/' + encodeURIComponent(game.id) + '/match', { igdb_id: r.igdb_id }), 'Jogo trocado', close)}
              >
                {r.local_id === game.id ? 'Atual' : 'Usar este'}
              </Button>
            </div>
          ))
        )}
      </div>
    </Modal>
  )
}
