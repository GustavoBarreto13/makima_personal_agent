// Editar um cartão dos agentes (marcações, sessões, anotações) num modal: o mesmo editor da nota, só com o conteúdo do
// cartão. Salvar devolve o texto novo; quem chama troca só o trecho do cartão na nota (spec 080, fatia 7).

import { useRef, useState } from 'react'
import { Button, Modal } from '../../../design'
import { CARD_TITLES, type CardKey } from '../../../design/core/noteBlocks'
import { NoteEditor, type CompletionData, type LivePreviewOptions, type NoteEditorHandle } from '../../../design/ui/note-editor'

const HINT: Record<CardKey, string> = {
  marcacoes: 'Uma marcação por citação. A página e a cor ficam na linha do cabeçalho de cada uma.',
  sessoes: 'Um título ### por sessão (data e local). Escreva o que quiser logo abaixo.',
  anotacoes: 'Uma anotação por item da lista, agrupadas pelo título ###.',
  interacoes: 'Gerado pela Komi: um item por contato. O que você mudar aqui não volta para o perfil dela.',
  cofre: 'Gerado pela Akane: itens do Cofre do filme. O que você mudar aqui não volta para a Akane.',
  estantes: 'Gerado pela Frieren: estantes em que o livro está. O que você mudar aqui não volta para a Frieren.',
}

interface Props {
  cardKey: CardKey
  inner: string
  data: CompletionData
  preview: LivePreviewOptions
  font: 'sans' | 'serif'
  onSave: (content: string) => void
  onClose: () => void
}

export function CardDialog({ cardKey, inner, data, preview, font, onSave, onClose }: Props) {
  const editorRef = useRef<NoteEditorHandle>(null)
  const [dirty, setDirty] = useState(false)
  const save = () => { onSave(editorRef.current?.getText() ?? inner); onClose() }
  return (
    <Modal title={`Editar ${CARD_TITLES[cardKey]}`} size="lg" onClose={onClose} dirty={dirty}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" onClick={save}>Salvar</Button></>}>
      <p className="kr-muted kr-card-hint">{HINT[cardKey]}</p>
      <div className="kr-card-editor">
        <NoteEditor
          ref={editorRef}
          noteId={`card:${cardKey}`}
          initialText={inner}
          onChange={() => {}}
          onType={() => setDirty(true)}
          data={data}
          preview={preview}
          font={font}
          autoFocus
        />
      </div>
    </Modal>
  )
}
