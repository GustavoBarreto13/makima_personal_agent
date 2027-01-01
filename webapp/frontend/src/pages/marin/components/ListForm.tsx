// Criar ou editar uma lista de animes (nome, descrição e se é um ranking).

import { useState } from 'react'
import { Button, CancelButton, Chip, Field, Input, Modal, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { toast } from '../../../design/headless/toast'
import { useMarin } from '../context'
import { undoAction } from '../lib/undo'
import { marinApi } from '../marinApi'
import type { AnimeList } from '../types'

export function ListForm({ list, onClose, onSaved }: {
  list?: Pick<AnimeList, 'id' | 'name' | 'description' | 'ranked'>
  onClose: () => void
  /** Chamado depois de criar (com o id novo) ou editar. */
  onSaved?: (id: string) => void
}) {
  const marin = useMarin()
  const [name, setName] = useState(list?.name ?? '')
  const [description, setDescription] = useState(list?.description ?? '')
  const [ranked, setRanked] = useState(list?.ranked ?? false)
  const [error, setError] = useState<{ field: 'name' | 'form'; message: string } | null>(null)
  const [saving, setSaving] = useState(false)

  // Mudou algo em relação à lista original (ou ao vazio, se for nova)?

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('lista-anime', { name, description, ranked }, (v) => { setName(v.name); setDescription(v.description); setRanked(v.ranked) }, { item: list?.id, title: (v) => v.name.trim() || 'uma lista' })
  // Cria ou edita. Na criação, o id novo é devolvido a quem chamou (onSaved) para poder abrir a lista; sem id do servidor, é falha.
  const save = async () => {
    const n = name.trim()
    if (!n) { setError({ field: 'name', message: 'Dê um nome à lista.' }); return }
    setSaving(true)
    try {
      let id = list?.id ?? ''
      if (list) await marinApi.updateList(list.id, { name: n, description, ranked })
      else {
        const made = await marinApi.createList({ name: n, description, ranked })
        if (!made.id) throw new Error('Não foi possível criar a lista.')
        id = made.id
      }
      marin.reload()
      // Desfazer: a lista editada recebe os valores antigos; a recém-criada é excluída e a tela volta para Listas.
      toast(list ? 'Lista atualizada' : 'Lista criada', {
        tone: 'success',
        undo: list
          ? undoAction(() => marinApi.updateList(list.id, { name: list.name, description: list.description, ranked: list.ranked }), marin.reload)
          : undoAction(() => marinApi.deleteList(id), () => { marin.reload(); marin.goto('lists') }),
      })
      onSaved?.(id)
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError({ field: 'form', message: e instanceof Error ? e.message : 'Não foi possível salvar.' })
      setSaving(false)
    }
  }

  return (
    <Modal
      title={list ? 'Editar lista' : 'Nova lista'}
      size="sm"
      draft={kept}
      onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" disabled={saving} onClick={() => void save()}>Salvar</Button></>}
    >
      <div className="ds-stack">
        <Field label="Nome" error={error?.field === 'name' ? error.message : null}>
          {(a) => <Input {...a} value={name} placeholder="Ex.: Isekai favoritos" onChange={(e) => { setName(e.target.value); setError(null) }} />}
        </Field>
        <Field label="Descrição">{(a) => <Textarea {...a} rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        <Field label="Ordem" hint="Num ranking, a posição de cada anime importa (como um top 10).">
          {() => <Chip on={ranked} icon="trophy" aria-pressed={ranked} onClick={() => setRanked((v) => !v)}>É um ranking</Chip>}
        </Field>
        {error?.field === 'form' && <p className="ds-errmsg" role="alert">{error.message}</p>}
      </div>
    </Modal>
  )
}
