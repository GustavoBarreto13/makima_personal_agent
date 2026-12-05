// Textos e contas da tela de sincronização com o Obsidian (spec 080, fatia 5b) — funções puras, testáveis sem tela.

import type { SyncHistoryEntry, SyncPreview, SyncState, SyncStatus } from '../types'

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

const nf = (n: number) => n.toLocaleString('pt-BR')
const plural = (n: number, one: string, many: string) => `${nf(n)} ${n === 1 ? one : many}`

/** Resumo do último ciclo em português: "2 enviadas · 1 importada…"; vazio se nada mudou. */
export function summarize(stats: SyncStatus['stats']): string {
  const parts: string[] = []
  const add = (n: number | undefined, one: string, many: string) => { if (n) parts.push(plural(n, one, many)) }
  add(stats.pushed, 'enviada', 'enviadas')
  add(stats.updated, 'atualizada', 'atualizadas')
  add(stats.imported, 'importada', 'importadas')
  add(stats.moved, 'movida', 'movidas')
  add(stats.ai_merged?.length, 'mesclada pela IA', 'mescladas pela IA')
  add(stats.deleted_remote, 'removida do repositório', 'removidas do repositório')
  add(stats.deleted_local, 'foi para a lixeira', 'foram para a lixeira')
  add(stats.attachments_pushed, 'anexo enviado', 'anexos enviados')
  add(stats.attachments_pulled, 'anexo importado', 'anexos importados')
  return parts.join(' · ')
}

/** Resumo de uma linha do histórico (só tem contagens). */
export function summarizeEntry(e: SyncHistoryEntry): string {
  if (e.status === 'error') return e.message ?? 'Falhou.'
  const s = e.summary ?? {}
  const parts: string[] = []
  const add = (n: number | undefined, one: string, many: string) => { if (n) parts.push(plural(n, one, many)) }
  add(s.pushed, 'enviada', 'enviadas')
  add(s.updated, 'atualizada', 'atualizadas')
  add(s.imported, 'importada', 'importadas')
  add(s.ai_merged, 'mesclada pela IA', 'mescladas pela IA')
  add(s.moved, 'movida', 'movidas')
  add(s.deleted_remote, 'removida do repositório', 'removidas do repositório')
  add(s.deleted_local, 'foi para a lixeira', 'foram para a lixeira')
  add(s.conflicts, 'conflito', 'conflitos')
  add(s.skipped, 'ignorado', 'ignorados')
  return parts.join(' · ') || 'Sem mudanças'
}

/** Rótulo curto de cada situação, e para onde a nota vai. */
export const STATE_LABEL: Record<SyncState, string> = {
  new: 'Nova', changed: 'Editada', moved: 'Movida', trashed: 'Apagada',
  pull: 'Mudou no repositório', moved_remote: 'Movida no repositório', deleted_remote: 'Apagada no repositório',
  import: 'Nova no repositório', link: 'Já existe no repositório', both: 'Mudou nos dois lados', skipped: 'Ignorada',
}
export const STATE_HINT: Record<SyncState, string> = {
  new: 'vai para o repositório', changed: 'vai para o repositório', moved: 'o arquivo muda de lugar', trashed: 'o arquivo sai do repositório',
  pull: 'vem para o Caderno', moved_remote: 'a nota muda de lugar', deleted_remote: 'a nota vai para a lixeira',
  import: 'vira nota no Caderno', link: 'serão ligados', both: 'será mesclada; conflito vira cópia', skipped: 'não entra',
}

/** O que a sincronização vai fazer, em uma frase ("Vai importar 1.044 notas e enviar 2."). */
export function describePreview(p: Pick<SyncPreview, 'counts' | 'attachments'>): string {
  const c = p.counts
  const parts: string[] = []
  const add = (n: number | undefined, text: (n: number) => string) => { if (n) parts.push(text(n)) }
  add(c.import, (n) => `importar ${plural(n, 'nota', 'notas')} do repositório`)
  add((c.new ?? 0) + (c.changed ?? 0) + (c.moved ?? 0), (n) => `enviar ${plural(n, 'nota', 'notas')}`)
  add(c.trashed, (n) => `remover ${plural(n, 'arquivo', 'arquivos')} do repositório`)
  add((c.pull ?? 0) + (c.moved_remote ?? 0), (n) => `trazer ${plural(n, 'alteração', 'alterações')}`)
  add(c.deleted_remote, (n) => `mandar ${plural(n, 'nota', 'notas')} para a lixeira`)
  add(c.link, (n) => `ligar ${plural(n, 'nota', 'notas')} a arquivos de mesmo nome`)
  add(c.both, (n) => `mesclar ${plural(n, 'nota', 'notas')} que mudaram nos dois lados`)
  add(p.attachments.push + p.attachments.pull, (n) => `sincronizar ${plural(n, 'anexo', 'anexos')}`)
  if (parts.length === 0) return c.skipped ? 'Nada a fazer agora.' : 'Nada a fazer: o Caderno e o repositório estão iguais.'
  return `Vai ${parts.join(', ').replace(/, ([^,]*)$/, ' e $1')}.`
}

export type ChipState = 'off' | 'running' | 'error' | 'pending' | 'synced'

/** Estado e texto do indicador sempre visível (como a barra de status do plugin Obsidian Git). */
export function chipInfo(st: SyncStatus, now = Date.now()): { state: ChipState; text: string } {
  if (!st.enabled) return { state: 'off', text: 'Espelho desligado' }
  if (st.running) return { state: 'running', text: 'Sincronizando…' }
  if (st.last_error) return { state: 'error', text: 'Erro na sincronização' }
  if (st.pending > 0) return { state: 'pending', text: `${nf(st.pending)} ${st.pending === 1 ? 'pendente' : 'pendentes'}` }
  return { state: 'synced', text: `Sincronizado ${ago(st.synced_at, now)}` }
}
