// Diálogos do Caderno: nome (pasta nova/renomear), mover/renomear nota, versões e seletor rápido (Ctrl+O).

import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, EmptyState, ErrorState, Field, Icon, Input, LoadingState, Modal } from '../../../design'
import { fmtRelative } from '../../../design/core/format'
import { localDay } from '../lib/dates'
import { toast } from '../../../design/headless/toast'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { toastUndo } from '../lib/undo'
import type { Note, QuickHit, TemplateItem, TreeNode, VersionFull, VersionRow } from '../types'

// Mensagem do erro quando existe; senão o texto padrão.
const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)

// ── nome simples (nova pasta, renomear pasta) ────────────────────────────────────────────────────────────────

/** Diálogo de um nome só (nova pasta, renomear pasta). */
export function NameDialog({ title, label, hint, initial, confirmLabel, onSubmit, onClose }: {
  title: string; label: string; hint?: string; initial?: string; confirmLabel: string
  onSubmit: (value: string) => Promise<void>; onClose: () => void
}) {
  const [value, setValue] = useState(initial ?? '') // nome digitado
  const [busy, setBusy] = useState(false) // gravando (trava o botão)
  const [error, setError] = useState<string | null>(null) // erro mostrado no campo
  // Valida o nome, envia ao pai e fecha; em erro o diálogo fica aberto.
  const submit = async () => {
    if (!value.trim()) { setError('Escreva um nome.'); return }
    setBusy(true); setError(null)
    try { await onSubmit(value.trim()); onClose() } catch (e) { setError(errorText(e, 'Não foi possível salvar.')); setBusy(false) }
  }
  return (
    <Modal title={title} size="sm" onClose={onClose} dirty={value !== (initial ?? '')}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={busy} onClick={() => void submit()}>{confirmLabel}</Button></>}>
      <form onSubmit={(e) => { e.preventDefault(); void submit() }}>
        <Field label={label} hint={hint} error={error}>{(c) => <Input {...c} autoFocus value={value} onChange={(e) => setValue(e.target.value)} />}</Field>
      </form>
    </Modal>
  )
}

// ── mover / renomear nota ────────────────────────────────────────────────────────────────────────────────────

// Achata a árvore de pastas numa lista de caminhos (para o seletor de destino).
const flat = (nodes: TreeNode[]): string[] => nodes.flatMap((n) => [n.path, ...flat(n.children)])

/** Diálogo de mover/renomear nota: o servidor reescreve os links que apontavam para ela. */
export function MoveDialog({ note, onClose, onMoved }: { note: Pick<Note, 'id' | 'path' | 'folder'>; onClose: () => void; onMoved?: (note: Note) => void }) {
  const k = useKurisu()
  const fileName = note.path.split('/').pop()!.replace(/\.md$/i, '')
  const [folder, setFolder] = useState(note.folder) // pasta de destino
  const [name, setName] = useState(fileName) // novo nome da nota
  const [busy, setBusy] = useState(false) // gravando
  const [error, setError] = useState<string | null>(null) // erro do formulário
  // Pastas existentes, para sugerir no campo.
  const folders = useMemo(() => flat(k.tree?.folders ?? []), [k.tree])
  // Houve mudança? (fechar pede confirmação)
  const dirty = folder !== note.folder || name !== fileName

  // Move/renomeia no servidor (que reescreve os links) e avisa o pai.
  const submit = async () => {
    if (!name.trim()) { setError('A nota precisa de um nome.'); return }
    setBusy(true); setError(null)
    try {
      const r = await k.restructure(() => kurisuApi.move(note.id, { folder: folder.trim().replace(/^\/+|\/+$/g, ''), title: name.trim() }))
      onMoved?.(r.note)
      toastUndo(k, r.rewritten_links > 0 ? `Nota movida · ${r.rewritten_links} ${r.rewritten_links === 1 ? 'link atualizado' : 'links atualizados'}` : 'Nota movida', [r.undo_id])
      onClose()
    } catch (e) { setError(errorText(e, 'Não foi possível mover.')); setBusy(false) }
  }
  return (
    <Modal title="Mover ou renomear" size="sm" onClose={onClose} dirty={dirty}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={busy || !dirty} onClick={() => void submit()}>Salvar</Button></>}>
      <form className="kr-form" onSubmit={(e) => { e.preventDefault(); void submit() }}>
        <Field label="Nome do arquivo" hint="É o nome que o Obsidian também mostra.">{(c) => <Input {...c} autoFocus value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Pasta" hint="Vazio = raiz. Use / para subpastas. Pasta nova é criada ao mover." error={error}>
          {(c) => (
            <>
              <Input {...c} list="kr-folders" value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="Faculdade/Cálculo" />
              <datalist id="kr-folders">{folders.map((f) => <option key={f} value={f} />)}</datalist>
            </>
          )}
        </Field>
      </form>
    </Modal>
  )
}

// ── versões ──────────────────────────────────────────────────────────────────────────────────────────────────

// De onde veio cada versão da nota (rótulo mostrado na lista de versões).
const SOURCE: Record<string, string> = { web: 'Editor', git: 'Obsidian', ai: 'IA', hermes: 'Hermes', agent: 'Agente', restore: 'Restauração' }

/** Diálogo de versões da nota: lista, pré-visualiza e restaura uma versão antiga. */
export function VersionsDialog({ noteId, onClose, onRestore }: { noteId: string; onClose: () => void; onRestore: (versionId: string) => Promise<void> }) {
  const k = useKurisu()
  const [rows, setRows] = useState<VersionRow[] | null>(null) // versões (null = carregando)
  const [failed, setFailed] = useState(false) // a lista falhou?
  const [picked, setPicked] = useState<VersionFull | null>(null) // versão aberta para pré-visualizar
  const [busy, setBusy] = useState(false) // restaurando

  // Carrega as versões; `live` evita gravar estado depois de fechar o diálogo.
  useEffect(() => {
    let live = true
    kurisuApi.versions(noteId).then((r) => { if (live) setRows(r.items) }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [noteId])

  // Abre uma versão para ver o conteúdo completo.
  const open = async (id: string) => {
    try { setPicked((await kurisuApi.version(noteId, id)).version) } catch { toast('Não foi possível abrir esta versão.', { tone: 'error' }) }
  }
  // Restaurar é feito pelo pai (`onRestore`); em erro o diálogo fica aberto.
  const restore = async () => {
    if (!picked) return
    setBusy(true)
    try { await onRestore(picked.id); onClose() } catch (e) { toast(errorText(e, 'Não foi possível restaurar.'), { tone: 'error' }); setBusy(false) }
  }

  return (
    <Modal title="Versões da nota" size="lg" onClose={onClose}
      footer={<><Button onClick={onClose}>Fechar</Button><Button variant="primary" icon="restore" disabled={!picked || busy} onClick={() => void restore()}>Restaurar esta versão</Button></>}>
      {failed ? <p className="kr-muted">Não foi possível carregar as versões.</p>
        : !rows ? <LoadingState variant="row" count={4} />
        : rows.length === 0 ? <EmptyState icon="history" title="Ainda sem versões" hint="A primeira edição guarda o texto anterior; depois, uma versão a cada 10 minutos de escrita." />
        : (
          <div className="kr-versions">
            <ul className="kr-version-list" aria-label="Versões">
              {rows.map((v) => (
                <li key={v.id}>
                  <button type="button" aria-current={picked?.id === v.id ? 'true' : undefined} onClick={() => void open(v.id)}>
                    <b>{fmtRelative(localDay(v.created_at), k.today)} · {new Date(v.created_at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}</b>
                    <span className="ds-mono">{SOURCE[v.source] ?? v.source} · {v.words} palavras</span>
                  </button>
                </li>
              ))}
            </ul>
            <pre className="kr-version-text" aria-label="Texto da versão">{picked ? picked.body_md : 'Escolha uma versão para ver o texto.'}</pre>
          </div>
        )}
    </Modal>
  )
}

// ── seletor rápido (Ctrl+O) ──────────────────────────────────────────────────────────────────────────────────

/** Busca rápida de notas (Ctrl+O): digite, use ↑/↓ e Enter para abrir. */
export function QuickSwitcher({ onClose, onPick }: { onClose: () => void; onPick: (id: string) => void }) {
  const k = useKurisu()
  const space = k.prefs.space
  const [query, setQuery] = useState('') // texto digitado
  const [hits, setHits] = useState<QuickHit[]>([]) // resultados
  const [cursor, setCursor] = useState(0) // resultado destacado (↑/↓)
  // Número da última busca: respostas de buscas antigas (que chegam atrasadas) são ignoradas.
  const seq = useRef(0)

  // Busca com pequena espera (120 ms) enquanto digita; a busca vazia é imediata.
  useEffect(() => {
    const mine = ++seq.current
    const t = setTimeout(() => {
      kurisuApi.quick(query, space).then((r) => { if (mine === seq.current) { setHits(r.items); setCursor(0) } }).catch(() => { if (mine === seq.current) setHits([]) })
    }, query ? 120 : 0)
    return () => clearTimeout(t)
  }, [query, space])

  // Abre a nota escolhida e fecha o seletor.
  const choose = (h?: QuickHit) => { if (h) { onPick(h.id); onClose() } }
  // Navegação por teclado na lista de resultados.
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setCursor((c) => Math.min(c + 1, hits.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); choose(hits[cursor]) }
  }

  return (
    <Modal title="Abrir nota" size="md" onClose={onClose}>
      <div className="kr-quick" onKeyDown={onKey}>
        <label className="ds-search kr-search"><Icon name="search" size={15} />
          <Input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Digite o nome da nota" aria-label="Nome da nota" role="combobox" aria-expanded="true" aria-controls="kr-quick-list" />
        </label>
        <ul id="kr-quick-list" role="listbox" aria-label="Notas encontradas" className="kr-quick-list">
          {hits.map((h, i) => (
            <li key={h.id} role="option" aria-selected={i === cursor}>
              <button type="button" tabIndex={-1} data-current={i === cursor ? 'true' : 'false'} onMouseEnter={() => setCursor(i)} onClick={() => choose(h)}>
                <b>{h.title}</b><span className="ds-mono">{h.path.split('/').slice(0, -1).join(' / ') || 'Raiz'}</span>
              </button>
            </li>
          ))}
          {hits.length === 0 && <li className="kr-muted kr-quick-empty">{query ? 'Nenhuma nota com esse nome.' : 'Sem notas ainda.'}</li>}
        </ul>
      </div>
    </Modal>
  )
}

// ── nova nota a partir de um modelo ──────────────────────────────────────────────────────────────────────────

/** Escolha de modelo para criar uma nota nova. */
export function TemplatePicker({ onClose, onPick }: { onClose: () => void; onPick: (template: TemplateItem) => void }) {
  const [items, setItems] = useState<TemplateItem[] | null>(null) // modelos (null = carregando)
  const [failed, setFailed] = useState(false) // a lista falhou?
  const [tries, setTries] = useState(0) // sobe ao tentar de novo e refaz a busca

  // Carrega os modelos; `live` evita gravar estado depois de fechar.
  useEffect(() => {
    let live = true
    setFailed(false)
    kurisuApi.templates().then((r) => { if (live) setItems(r.items) }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [tries])

  return (
    <Modal title="Nova nota a partir de um modelo" size="md" onClose={onClose}>
      {failed ? (
        <ErrorState onRetry={() => setTries((n) => n + 1)} />
      ) : items === null ? (
        <LoadingState variant="row" count={3} />
      ) : items.length === 0 ? (
        <EmptyState icon="journal" title="Nenhum modelo ainda"
          hint="Modelos são notas comuns na pasta Modelos. Use “Salvar como modelo” no menu de uma nota." />
      ) : (
        <ul className="kr-quick-list" aria-label="Modelos">
          {items.map((t) => (
            <li key={t.id}>
              <button type="button" onClick={() => { onPick(t); onClose() }}>
                <b>{t.name}</b><span className="ds-mono">{t.preview || 'Modelo vazio'}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}
