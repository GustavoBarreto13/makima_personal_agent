// Aba Chat (spec 087, história 4): chat principal + sessões pessoais + conversas de aviso.
// Lista de conversas na lateral (desktop) ou num modal aberto pelo cabeçalho (celular).
// Cada conversa já visitada continua MONTADA (só escondida): trocar de conversa ou de aba preserva o
// histórico, o rascunho e uma resposta que ainda esteja chegando.

import { useEffect, useState } from 'react'
import { Button, Modal, confirm, toast } from '../../../design'
import { makimaApi } from '../makimaApi'
import { useLoad } from '../lib'
import type { ChatSession } from '../types'
import { Chat } from './Chat'

type Props = {
  /** A aba Chat está visível? (fica montada escondida quando não está). */
  active: boolean
  /** Conversa aberta pelo hash (`aviso-41`, `s-<hex>`); ausente = chat principal. */
  threadId?: string
  go: (url: string) => void
  /** Contexto vindo do Hoje ("Chat" num item), entregue ao chat principal como citação revisável. */
  context: string
  clearContext: () => void
}

/** Organiza as conversas e mantém montada cada uma que o usuário já abriu. */
export function Messenger({ active, threadId, go, context, clearContext }: Props) {
  const { state, refresh } = useLoad(async () => (await makimaApi.sessions()).sessions)
  const sessions = state.status === 'ok' ? state.data : []
  const [panel, setPanel] = useState(false)  // modal "Conversas" do celular
  // Formulário de sessão: criar (sem id, opcionalmente a partir de uma mensagem) ou editar (com id).
  const [editor, edit] = useState<{ id?: string; title: string; message?: number }>()
  const [pending, setPending] = useState(false)  // operação em andamento (evita clique duplo)
  const [archived, showArchived] = useState(false)  // lista mostra arquivadas em vez das ativas
  const [visited, visit] = useState<string[]>([])  // conversas já abertas (continuam montadas)
  const key = threadId ?? 'main'
  useEffect(() => {
    if (active) visit(old => old.includes(key) ? old : [...old, key])
  }, [key, active])
  // Inclui a conversa atual já neste desenho, sem esperar o efeito acima (evita um quadro vazio).
  const mounted = active && !visited.includes(key) ? [...visited, key] : visited

  // Abre uma conversa mudando o hash (voltar/avançar do navegador funcionam).
  function open(id?: string) {
    window.location.hash = id ? '#conversar/' + id : '#conversar'
    setPanel(false)
  }
  async function save(operation: () => Promise<void>) {
    if (pending) return
    setPending(true)
    try {
      await operation()
      edit(undefined)
      refresh()
    } catch {
      toast('Não foi possível atualizar as conversas.', { tone: 'error' })
    } finally {
      setPending(false)
    }
  }
  const menu = <div className="mk-list">
    <Button onClick={() => open()}>Chat principal</Button>
    <Button icon="add" onClick={() => edit({ title: '' })}>Nova sessão</Button>
    <Button variant="ghost" onClick={() => showArchived(!archived)}>{archived ? 'Ver ativas' : 'Arquivadas'}</Button>
    {state.status === 'error' && <Button onClick={refresh}>Recarregar sessões</Button>}
    {sessions.filter(s => s.archived === archived).map(s => <div key={s.id} className="mk-tools">
      <Button variant={s.id === threadId ? 'primary' : 'ghost'} onClick={() => open(s.id)}>{s.title}</Button>
      <Button icon="prefs" size="sm" aria-label={'Editar ' + s.title} onClick={() => edit(s)} />
    </div>)}
  </div>
  const selected = sessions.find(s => s.id === editor?.id)
  async function change(session: ChatSession, remove: boolean) {
    if (remove && !await confirm({ title: 'Excluir a sessão?', body: session.title, confirmLabel: 'Excluir', danger: true })) return
    await save(async () => {
      if (remove) await makimaApi.deleteSession(session.id)
      else await makimaApi.updateSession(session.id, { archived: !session.archived })
      if (threadId === session.id) open()
      if (remove) visit(old => old.filter(v => v !== session.id))
    })
  }
  return <div className="mk-messenger" hidden={!active}>
    <aside className="mk-threads">{menu}</aside>
    {mounted.map(id => <div key={id} hidden={id !== key} className="mk-thread">
      <Chat threadId={id === 'main' ? undefined : id} go={go} active={active && key === id}
        context={id === 'main' ? context : ''} clearContext={clearContext}
        session={sessions.find(s => s.id === id)} onMenu={() => setPanel(true)}
        branch={message => edit({ title: '', message })} />
    </div>)}
    {panel && !editor && <Modal title="Conversas" onClose={() => setPanel(false)}>{menu}</Modal>}
    {editor && <Modal size="sm" title={selected ? 'Editar sessão' : 'Nova sessão'} onClose={() => edit(undefined)}>
      <form className="mk-list" onSubmit={e => {
        e.preventDefault()
        void save(async () => {
          if (selected) await makimaApi.updateSession(selected.id, { title: editor.title.trim() })
          else {
            const created = await makimaApi.createSession(editor.title.trim(), editor.message)
            showArchived(false)
            open(created.id)
          }
        })
      }}>
        <input className="mk-search" aria-label="Título da sessão" placeholder="Título da sessão" maxLength={100} autoFocus
          value={editor.title} onChange={e => edit({ ...editor, title: e.target.value })} />
        <Button type="submit" variant="primary" disabled={pending || !editor.title.trim()}>Salvar</Button>
        {selected && <>
          <Button type="button" disabled={pending} onClick={() => void change(selected, false)}>{selected.archived ? 'Restaurar' : 'Arquivar'}</Button>
          <Button type="button" disabled={pending} onClick={() => void change(selected, true)}>Excluir</Button>
        </>}
      </form>
    </Modal>}
  </div>
}
