// Adicionar um anime a uma lista existente ou criar uma lista nova já com ele.

import { useState } from 'react'
import { Button, EmptyState, ErrorState, Field, Icon, Input, LoadingState, Modal } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { useMarin } from '../context'
import { undoAction } from '../lib/undo'
import { useLoad } from '../lib/useLoad'
import { marinApi } from '../marinApi'

// Modal "Adicionar à lista": mostra as listas existentes (um toque adiciona) e permite criar uma nova já com o anime.
export function AddToListModal({ animeId, title, onClose }: { animeId: string; title: string; onClose: () => void }) {
  const marin = useMarin()
  const { state, retry } = useLoad(() => marinApi.lists(), [])
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  // `busy` trava os botões enquanto uma gravação está em andamento (evita adicionar duas vezes).
  const [busy, setBusy] = useState(false)

  // Fecha o fluxo com sucesso: recarrega o app (contagens das listas), avisa com Desfazer e fecha o modal.
  const finish = (message: string, undo?: () => Promise<unknown>) => {
    marin.reload()
    toast(message, { tone: 'success', undo: undo && undoAction(undo, marin.reload) })
    onClose()
  }

  // Adiciona o anime a uma lista que já existe; em erro mantém o modal aberto mostrando a causa.
  const add = async (listId: string, listName: string) => {
    setBusy(true)
    try {
      const { created } = await marinApi.addToList(listId, animeId)
      // Já estava na lista: nada mudou, e oferecer Desfazer tiraria o que a pessoa já tinha.
      if (created === false) finish(`${title} já estava em “${listName}”`)
      else finish(`${title} entrou em “${listName}”`, () => marinApi.removeFromList(listId, animeId))
    } catch (e) { setError(e instanceof Error ? e.message : 'Não foi possível adicionar à lista.'); setBusy(false) }
  }

  // Cria a lista e já coloca o anime nela. Se o servidor não devolver o id, trata como falha para não deixar lista vazia sem aviso.
  const create = async () => {
    const n = name.trim()
    if (!n) { setError('Dê um nome à lista.'); return }
    setBusy(true)
    try {
      const made = await marinApi.createList({ name: n })
      const id = made.id
      if (!id) throw new Error('Não foi possível criar a lista.')
      await marinApi.addToList(id, animeId)
      finish(`${title} entrou em “${n}”`, () => marinApi.deleteList(id))
    } catch (e) { setError(e instanceof Error ? e.message : 'Não foi possível criar a lista.'); setBusy(false) }
  }

  return (
    <Modal title="Adicionar à lista" size="sm" onClose={onClose} footer={<Button onClick={onClose}>Fechar</Button>}>
      <div className="ds-stack">
        {state.status === 'loading' && <LoadingState variant="row" count={3} />}
        {state.status === 'error' && <ErrorState onRetry={retry} />}
        {state.status === 'ok' && state.data.length === 0 && <EmptyState icon="list" title="Nenhuma lista ainda" hint="Crie a primeira logo abaixo." />}
        {state.status === 'ok' && state.data.length > 0 && (
          <div className="ds-list">
            {state.data.map((l) => (
              <button key={l.id} type="button" className="ds-lrow" disabled={busy} onClick={() => void add(l.id, l.name)}>
                <span className="ds-lead"><Icon name="list" size={18} /></span>
                <span className="ds-t"><b>{l.name}</b><span>{l.count} {l.count === 1 ? 'anime' : 'animes'}</span></span>
                <Icon name="add" size={16} />
              </button>
            ))}
          </div>
        )}
        <Field label="Ou crie uma lista nova" error={error}>
          {(a) => (
            <div className="ds-inline">
              <Input {...a} value={name} placeholder="Ex.: Isekai favoritos" onChange={(e) => { setName(e.target.value); setError(null) }} onKeyDown={(e) => { if (e.key === 'Enter') void create() }} />
              <Button icon="add" disabled={busy} onClick={() => void create()}>Criar e adicionar</Button>
            </div>
          )}
        </Field>
      </div>
    </Modal>
  )
}
