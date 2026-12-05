// Sincronização com o Obsidian (spec 080, fatia 5): o estado do espelho Git, "Conectar" e "Sincronizar agora".
// O servidor guarda o token e o repositório (variáveis de ambiente); aqui o dono só liga, desliga e acompanha.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, ErrorState, Icon, LoadingState, Modal } from '../../../design'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import type { SyncStatus } from '../types'

const POLL_MS = 3000

/** "agora há pouco", "há 4 min", "há 2 h" a partir de um instante ISO. */
export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return 'nunca'
  const min = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000))
  if (min < 1) return 'agora há pouco'
  if (min < 60) return `há ${min} min`
  const h = Math.round(min / 60)
  if (h < 24) return `há ${h} h`
  const d = Math.round(h / 24)
  return `há ${d} ${d === 1 ? 'dia' : 'dias'}`
}

const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)

/** Resumo do último ciclo em português: "2 enviadas · 1 importada…"; vazio se nada mudou. */
export function summarize(stats: SyncStatus['stats']): string {
  const parts: string[] = []
  const add = (n: number | undefined, one: string, many: string) => { if (n) parts.push(`${n} ${n === 1 ? one : many}`) }
  add(stats.pushed, 'enviada', 'enviadas')
  add(stats.updated, 'atualizada', 'atualizadas')
  add(stats.imported, 'importada', 'importadas')
  add(stats.moved, 'movida', 'movidas')
  add(stats.deleted_remote, 'removida do repositório', 'removidas do repositório')
  add(stats.deleted_local, 'foi para a lixeira', 'foram para a lixeira')
  add(stats.attachments_pushed, 'anexo enviado', 'anexos enviados')
  add(stats.attachments_pulled, 'anexo importado', 'anexos importados')
  return parts.join(' · ')
}

export function SyncDialog({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const [st, setSt] = useState<SyncStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const wasRunning = useRef(false)

  const load = useCallback(async () => {
    try {
      const next = await kurisuApi.syncStatus()
      setSt(next); setError(null)
      if (wasRunning.current && !next.running) onChanged()       // um ciclo terminou: as notas podem ter mudado
      wasRunning.current = next.running
    } catch (e) { setError(errorText(e, 'Não foi possível ler o estado da sincronização.')) }
  }, [onChanged])

  useEffect(() => { void load() }, [load])
  useEffect(() => {
    if (!st?.enabled) return
    const t = setInterval(() => { void load() }, POLL_MS)
    return () => clearInterval(t)
  }, [st?.enabled, load])

  const connect = async () => {
    setBusy(true); setNote(null)
    try { const r = await kurisuApi.syncConnect(true); setNote(r.message); await load() } catch (e) { setError(errorText(e, 'Não foi possível conectar.')) } finally { setBusy(false) }
  }
  const disconnect = async () => {
    if (!(await confirm({ title: 'Desligar a sincronização?', body: 'Nada mais é enviado nem importado. As notas e os arquivos continuam onde estão.', confirmLabel: 'Desligar' }))) return
    setBusy(true)
    try { await kurisuApi.syncConnect(false); setNote(null); await load() } catch (e) { setError(errorText(e, 'Não foi possível desligar.')) } finally { setBusy(false) }
  }
  const runNow = async () => {
    setBusy(true)
    try {
      const r = await kurisuApi.syncRun()
      if (r.status === 'busy') toast(r.message ?? 'Já existe uma sincronização em andamento.', { tone: 'info' })
      await load()
    } catch (e) { toast(errorText(e, 'Não foi possível sincronizar agora.'), { tone: 'error' }) } finally { setBusy(false) }
  }

  const body = () => {
    if (error && !st) return <ErrorState hint={error} onRetry={() => void load()} />
    if (!st) return <LoadingState label="Lendo o estado…" />
    if (!st.configured) {
      return (
        <div className="kr-sync">
          <p>O servidor ainda não sabe com qual repositório sincronizar. Defina estas variáveis no <strong>makima-web</strong> e no <strong>makima-scheduler</strong> e faça o redeploy:</p>
          <ul className="kr-sync-list">{st.missing.map((m) => <li key={m}><code>{m}</code></li>)}</ul>
          <p className="kr-sync-muted">O guia completo (token, repositório e o plugin Obsidian Git) está em <code>docs/referencia/KURISU_OBSIDIAN_GIT.md</code>.</p>
        </div>
      )
    }
    if (!st.enabled) {
      return (
        <div className="kr-sync">
          <p>As notas viram arquivos <code>.md</code> em <strong>{st.repo}</strong> (branch <code>{st.branch}</code>{st.root ? <>, pasta <code>{st.root}</code></> : null}), e o que você editar no Obsidian volta para o Caderno.</p>
          <p className="kr-sync-muted">Ao conectar, a primeira sincronização junta o que o repositório já tem com as notas daqui: nada é apagado de nenhum dos lados.</p>
          {note && <p className="kr-sync-ok" role="status">{note}</p>}
          {error && <p className="kr-sync-error" role="alert">{error}</p>}
        </div>
      )
    }
    const summary = summarize(st.stats)
    const conflicts = st.stats.conflicts ?? []
    const skipped = st.stats.skipped ?? []
    return (
      <div className="kr-sync">
        <div className="kr-sync-state" role="status" aria-live="polite">
          <Icon name={st.last_error ? 'warning' : 'refresh'} size={16} />
          <span>
            {st.running ? 'Sincronizando…' : st.last_error ? 'A última tentativa falhou' : `Sincronizado ${ago(st.synced_at)}`}
            {!st.running && st.pending > 0 && <> · {st.pending} {st.pending === 1 ? 'nota espera' : 'notas esperam'} o próximo ciclo</>}
          </span>
        </div>
        <dl className="kr-sync-meta">
          <dt>Repositório</dt><dd>{st.repo} · <code>{st.branch}</code>{st.root ? <> · <code>{st.root}</code></> : null}</dd>
          {summary && <><dt>Último ciclo</dt><dd>{summary}</dd></>}
        </dl>
        {st.last_error && <p className="kr-sync-error" role="alert">{st.last_error}<span className="kr-sync-muted"> ({ago(st.last_error_at)}) — nada foi perdido; o próximo ciclo tenta de novo.</span></p>}
        {conflicts.length > 0 && (
          <div className="kr-sync-warn" role="note">
            <strong>Conflitos:</strong> {conflicts.join(', ')}. A versão do repositório ficou numa cópia “… (conflito …)” ao lado da nota; compare e apague a que não servir.
          </div>
        )}
        {skipped.length > 0 && <details className="kr-sync-muted"><summary>{skipped.length} {skipped.length === 1 ? 'arquivo ignorado' : 'arquivos ignorados'}</summary><ul className="kr-sync-list">{skipped.map((s) => <li key={s}>{s}</li>)}</ul></details>}
        <p className="kr-sync-muted">O ciclo roda sozinho a cada 5 minutos.</p>
      </div>
    )
  }

  const footer = !st || !st.configured
    ? <Button onClick={onClose}>Fechar</Button>
    : !st.enabled
      ? <><Button onClick={onClose}>Agora não</Button><Button variant="primary" disabled={busy} onClick={() => void connect()}>Conectar</Button></>
      : <><Button disabled={busy} onClick={() => void disconnect()}>Desligar</Button><Button onClick={onClose}>Fechar</Button><Button variant="primary" disabled={busy || st.running} onClick={() => void runNow()}>Sincronizar agora</Button></>

  return <Modal title="Sincronizar com o Obsidian" size="md" onClose={onClose} footer={footer}>{body()}</Modal>
}
