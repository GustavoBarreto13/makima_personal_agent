// Sincronização com o Obsidian (spec 080, fatias 5 e 5b): o que está pendente, o que um ciclo vai fazer (prévia), a atividade
// recente, "Conectar" e "Sincronizar agora" — o que o plugin Obsidian Git dá, dentro do Caderno.
// O servidor guarda o token e o repositório (variáveis de ambiente); aqui o dono liga, desliga e acompanha.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, ErrorState, Icon, LoadingState, Modal, Tabs } from '../../../design'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { kurisuApi } from '../kurisuApi'
import { ago, describePreview, STATE_HINT, STATE_LABEL, summarize, summarizeEntry } from '../lib/sync'
import { useSync } from '../lib/SyncProvider'
import type { PendingItem, SyncMerge, SyncPreview, SyncStatus } from '../types'

type TabId = 'pending' | 'preview' | 'activity'

// Extrai a mensagem de um erro desconhecido; usa o texto padrão quando não há mensagem útil.
const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)

/** Resume em uma frase quais pastas do vault são espelhadas e quais são somente leitura. */
function scopeText(st: SyncStatus): string {
  const inc = st.include.length ? `Pastas espelhadas: ${st.include.join(', ')}` : 'Todo o vault'
  return st.readonly.length ? `${inc} · somente leitura: ${st.readonly.join(', ')}` : inc
}

function ItemList({ items, total, truncated, onOpenNote }: { items: PendingItem[]; total: number; truncated?: boolean; onOpenNote: (id: string) => void }) {
  return (
    <>
      <ul className="kr-sync-items" aria-label="Notas">
        {items.map((it) => (
          <li key={`${it.state}:${it.path}`} className="kr-sync-item" data-state={it.state}>
            <span className="kr-sync-tag">{STATE_LABEL[it.state]}</span>
            {it.note_id && it.state !== 'trashed'
              ? <button type="button" className="kr-sync-link" onClick={() => onOpenNote(it.note_id as string)}>{it.title}</button>
              : <span className="kr-sync-name">{it.title}</span>}
            <span className="kr-sync-muted kr-sync-where">{it.path}</span>
            <span className="kr-sync-muted">{it.reason ?? STATE_HINT[it.state]}</span>
          </li>
        ))}
      </ul>
      {(truncated || total > items.length) && <p className="kr-sync-muted">…e mais {(total - items.length).toLocaleString('pt-BR')}. Os números acima são completos.</p>}
    </>
  )
}

function PreviewBlock({ data, onOpenNote }: { data: SyncPreview; onOpenNote: (id: string) => void }) {
  return (
    <div className="kr-sync-preview">
      <p><strong>{describePreview(data)}</strong></p>
      <p className="kr-sync-muted">
        O repositório tem {data.remote_notes.toLocaleString('pt-BR')} {data.remote_notes === 1 ? 'nota' : 'notas'} no escopo e o Caderno {data.local_notes.toLocaleString('pt-BR')}.
        {data.enabled && data.behind ? ' O repositório tem novidades desde a última sincronização.' : ''}
      </p>
      {data.items.length > 0 && <ItemList items={data.items} total={data.total} truncated={data.truncated} onOpenNote={onOpenNote} />}
    </div>
  )
}

/** Diálogo da sincronização Git com o Obsidian: pendências, prévia da 1ª sincronização e atividade. */
export function SyncDialog({ onClose, onOpenNote }: { onClose: () => void; onOpenNote: (id: string) => void }) {
  const { st, error, reload, setWatching } = useSync()
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [connectError, setConnectError] = useState<string | null>(null)
  const [tab, setTab] = useState<TabId>('pending')
  const [preview, setPreview] = useState<SyncPreview | null>(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  // Garante que a prévia automática rode só uma vez por abertura do diálogo.
  const autoPreview = useRef(false)

  useEffect(() => { void reload(); setWatching(true); return () => setWatching(false) }, [reload, setWatching])

  // Consulta o repositório sem gravar nada, para mostrar o que a sincronização faria.
  const loadPreview = useCallback(async () => {
    setPreviewBusy(true); setPreviewError(null)
    try { setPreview(await kurisuApi.syncPreview()) } catch (e) { setPreviewError(errorText(e, 'Não consegui consultar o repositório.')) } finally { setPreviewBusy(false) }
  }, [])

  // Antes de conectar, a prévia aparece sozinha: o dono vê o que a primeira sincronização vai fazer antes de aceitar.
  const needsPreview = !!st && st.configured && !st.enabled
  useEffect(() => {
    if (needsPreview && !autoPreview.current) { autoPreview.current = true; void loadPreview() }
  }, [needsPreview, loadPreview])

  // Fecha o diálogo antes de abrir a nota, para não ficar por cima dela.
  const open = (id: string) => { onClose(); onOpenNote(id) }

  // Liga a sincronização; a mensagem devolvida pelo servidor aparece como aviso.
  const connect = async () => {
    setBusy(true); setNote(null); setConnectError(null)
    try { const r = await kurisuApi.syncConnect(true); setNote(r.message); await reload() } catch (e) { setConnectError(errorText(e, 'Não foi possível conectar.')) } finally { setBusy(false) }
  }
  // Desligar pede confirmação, mas não apaga notas nem arquivos.
  const disconnect = async () => {
    if (!(await confirm({ title: 'Desligar a sincronização?', body: 'Nada mais é enviado nem importado. As notas e os arquivos continuam onde estão.', confirmLabel: 'Desligar' }))) return
    setBusy(true)
    try { await kurisuApi.syncConnect(false); setNote(null); autoPreview.current = false; await reload() } catch (e) { toast(errorText(e, 'Não foi possível desligar.'), { tone: 'error' }) } finally { setBusy(false) }
  }
  // Dispara um ciclo manual; se já houver um em andamento, só avisa. Zera a prévia, que ficou velha.
  const runNow = async () => {
    setBusy(true)
    try {
      const r = await kurisuApi.syncRun()
      if (r.status === 'busy') toast(r.message ?? 'Já existe uma sincronização em andamento.', { tone: 'info' })
      setPreview(null)
      await reload()
    } catch (e) { toast(errorText(e, 'Não foi possível sincronizar agora.'), { tone: 'error' }) } finally { setBusy(false) }
  }

  // Em conflito de mesclagem, escolhe qual lado vence: o Caderno (ours) ou o Obsidian (theirs).
  const restoreMerge = async (m: SyncMerge, side: 'ours' | 'theirs') => {
    try {
      await kurisuApi.syncRestoreMerge(m.id, side)
      toast(`“${m.title}” voltou à versão do ${side === 'ours' ? 'Caderno' : 'Obsidian'}. O próximo ciclo a envia ao repositório.`)
      await reload()
    } catch (e) { toast(errorText(e, 'Não foi possível voltar a essa versão.'), { tone: 'error' }) }
  }

  // Escolhe o conteúdo conforme o estado: erro, carregando, não configurado, desligado ou ativo.
  const body = () => {
    if (error && !st) return <ErrorState hint={error} onRetry={() => void reload()} />
    if (!st) return <LoadingState label="Lendo o estado…" />
    if (!st.configured) {
      return (
        <div className="kr-sync">
          <p>O servidor ainda não sabe com qual repositório sincronizar. Defina estas variáveis no <strong>makima-web</strong> e no <strong>makima-scheduler</strong> e faça o redeploy:</p>
          <ul className="kr-sync-list">{st.missing.map((m) => <li key={m}><code>{m}</code></li>)}</ul>
          <p className="kr-sync-muted">O guia completo (token, repositório, pastas e o plugin Obsidian Git) está em <code>docs/referencia/KURISU_OBSIDIAN_GIT.md</code>.</p>
        </div>
      )
    }
    if (!st.enabled) {
      return (
        <div className="kr-sync">
          <p>As notas viram arquivos <code>.md</code> em <strong>{st.repo}</strong> (branch <code>{st.branch}</code>{st.root ? <>, pasta <code>{st.root}</code></> : null}), e o que você editar no Obsidian volta para o Caderno.</p>
          <p className="kr-sync-muted">{scopeText(st)}. Nada é enviado nem importado antes de você conectar; confira a prévia abaixo.</p>
          {previewBusy && <LoadingState label="Consultando o repositório…" />}
          {previewError && <ErrorState hint={previewError} onRetry={() => void loadPreview()} />}
          {preview && <PreviewBlock data={preview} onOpenNote={open} />}
          {note && <p className="kr-sync-ok" role="status">{note}</p>}
          {connectError && <p className="kr-sync-error" role="alert">{connectError}</p>}
        </div>
      )
    }
    const summary = summarize(st.stats)
    const conflicts = st.stats.conflict_notes ?? []
    const conflictNames = st.stats.conflicts ?? []
    const skipped = st.stats.skipped ?? []
    return (
      <div className="kr-sync">
        <div className="kr-sync-state" role="status" aria-live="polite">
          <Icon name={st.last_error ? 'warning' : 'refresh'} size={16} />
          <span>
            {st.running ? 'Sincronizando…' : st.last_error ? 'A última tentativa falhou' : `Sincronizado ${ago(st.synced_at)}`}
            {!st.running && st.pending > 0 && <> · {st.pending.toLocaleString('pt-BR')} {st.pending === 1 ? 'nota espera' : 'notas esperam'} o próximo ciclo</>}
          </span>
        </div>
        <dl className="kr-sync-meta">
          <dt>Repositório</dt><dd>{st.repo} · <code>{st.branch}</code>{st.root ? <> · <code>{st.root}</code></> : null}</dd>
          <dt>Escopo</dt><dd>{scopeText(st)}</dd>
          {summary && <><dt>Último ciclo</dt><dd>{summary}</dd></>}
        </dl>
        {st.last_error && <p className="kr-sync-error" role="alert">{st.last_error}<span className="kr-sync-muted"> ({ago(st.last_error_at)}) — nada foi perdido; o próximo ciclo tenta de novo.</span></p>}
        {conflictNames.length > 0 && (
          <div className="kr-sync-warn" role="note">
            <strong>Conflitos:</strong> {conflictNames.join(', ')}. A versão do repositório ficou numa cópia “… (conflito …)” ao lado da nota; compare e apague a que não servir.
            {conflicts.length > 0 && <> Abrir: {conflicts.map((c, i) => <span key={c.id}>{i > 0 ? ', ' : ''}<button type="button" className="kr-sync-link" onClick={() => open(c.id)}>{c.title}</button></span>)}.</>}
          </div>
        )}
        {st.merges.length > 0 && (
          <details className="kr-sync-warn" open={(st.stats.ai_merged?.length ?? 0) > 0}>
            <summary>A IA juntou {st.merges.length} {st.merges.length === 1 ? 'nota' : 'notas'} que mudaram nos dois lados — confira</summary>
            <p className="kr-sync-muted">As duas versões originais ficam guardadas. Se a junção não ficou boa, volte a uma delas; o próximo ciclo a envia ao repositório.</p>
            <ul className="kr-sync-merges" aria-label="Notas mescladas pela IA">
              {st.merges.map((m) => (
                <li key={m.id}>
                  <button type="button" className="kr-sync-link" onClick={() => open(m.note_id)}>{m.title}</button>
                  <span className="kr-sync-muted">{ago(m.at)}{m.restored ? ` · voltou à versão do ${m.restored === 'ours' ? 'Caderno' : 'Obsidian'}` : ''}</span>
                  <span className="kr-sync-merge-actions">
                    <Button size="sm" disabled={m.restored === 'ours'} onClick={() => void restoreMerge(m, 'ours')}>Versão do Caderno</Button>
                    <Button size="sm" disabled={m.restored === 'theirs'} onClick={() => void restoreMerge(m, 'theirs')}>Versão do Obsidian</Button>
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
        {skipped.length > 0 && <details className="kr-sync-muted"><summary>{skipped.length} {skipped.length === 1 ? 'arquivo ignorado' : 'arquivos ignorados'}</summary><ul className="kr-sync-list">{skipped.map((s) => <li key={s}>{s}</li>)}</ul></details>}

        <Tabs label="Sincronização" value={tab} onChange={(id) => setTab(id as TabId)}
          tabs={[{ id: 'pending', label: st.pending > 0 ? `Pendentes (${st.pending.toLocaleString('pt-BR')})` : 'Pendentes' }, { id: 'preview', label: 'Prévia' }, { id: 'activity', label: 'Atividade' }]} />
        <div role="tabpanel" id={`ds-panel-${tab}`} aria-labelledby={`ds-tab-${tab}`} className="kr-sync-panel">
          {tab === 'pending' && (st.pending === 0
            ? <p className="kr-sync-muted">Nada pendente: tudo que você escreveu já está no repositório. O que mudou lá aparece na aba Prévia.</p>
            : <ItemList items={st.pending_items} total={st.pending} onOpenNote={open} />)}
          {tab === 'preview' && (
            <>
              <p className="kr-sync-muted">Consulta o repositório sem alterar nada e mostra o que o próximo ciclo faria, nos dois sentidos.</p>
              <div><Button size="sm" icon="refresh" disabled={previewBusy} onClick={() => void loadPreview()}>Verificar o repositório</Button></div>
              {previewBusy && <LoadingState label="Consultando o repositório…" />}
              {previewError && <ErrorState hint={previewError} onRetry={() => void loadPreview()} />}
              {preview && !previewBusy && <PreviewBlock data={preview} onOpenNote={open} />}
            </>
          )}
          {tab === 'activity' && (st.history.length === 0
            ? <p className="kr-sync-muted">Nenhum ciclo com trabalho ainda. Ciclos sem mudanças não aparecem aqui.</p>
            : (
              <ul className="kr-sync-activity" aria-label="Atividade recente">
                {st.history.map((h) => (
                  <li key={h.at} data-status={h.status}>
                    <Icon name={h.status === 'error' ? 'warning' : 'check'} size={14} />
                    <span>{summarizeEntry(h)}</span>
                    <span className="kr-sync-muted">{ago(h.at)}</span>
                  </li>
                ))}
              </ul>
            ))}
        </div>
        <p className="kr-sync-muted">O ciclo roda sozinho a cada 5 minutos.</p>
      </div>
    )
  }

  const footer = !st || !st.configured
    ? <Button onClick={onClose}>Fechar</Button>
    : !st.enabled
      ? <><Button onClick={onClose}>Agora não</Button><Button variant="primary" disabled={busy || previewBusy} onClick={() => void connect()}>Conectar</Button></>
      : <><Button disabled={busy} onClick={() => void disconnect()}>Desligar</Button><Button onClick={onClose}>Fechar</Button><Button variant="primary" disabled={busy || st.running} onClick={() => void runNow()}>Sincronizar agora</Button></>

  return <Modal title="Sincronizar com o Obsidian" size="md" onClose={onClose} footer={footer}>{body()}</Modal>
}
