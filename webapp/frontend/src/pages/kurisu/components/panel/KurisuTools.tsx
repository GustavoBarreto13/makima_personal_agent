// Kurisu no painel: atalhos para os fluxos de proposta e aprovação. Abrir o painel não envia nada; só os botões enviam.

import { Icon, type IconName } from '../../../../design'
import { useOnline } from '../../lib/useOnline'
import type { AiAction } from '../../types'

export type KurisuTool = AiAction | 'cards' | 'ask'

interface Props {
  drawing: boolean
  onRun: (tool: KurisuTool) => void
  /** Pedido em andamento ou respondido: o botão dele fica marcado. */
  active?: KurisuTool
  /** Onde a resposta aparece. */
  slotRef: (el: HTMLElement | null) => void
}

export function KurisuTools({ drawing, onRun, active, slotRef }: Props) {
  const online = useOnline()
  const button = (id: KurisuTool, icon: IconName, label: string) => (
    <button type="button" disabled={!online} aria-pressed={active === id} onClick={() => onRun(id)}><Icon name={icon} size={15} />{label}</button>
  )
  return (
    <>
      <p className="kr-panel-hint" role={online ? undefined : 'status'}>{online ? 'Ela lê a nota só quando você pede. Você aprova antes de qualquer mudança.' : 'Sem internet. A Kurisu volta junto com a conexão.'}</p>
      <div className="kr-ask">
        {button('summary', 'text-lines', 'Resumir esta nota')}
        {button('tasks', 'checklist', 'Extrair tarefas')}
        {!drawing && button('cards', 'cards', 'Sugerir flashcards')}
      </div>
      <div ref={slotRef} />
      <h3>Organizar e consultar</h3>
      <div className="kr-ask" data-quiet="">
        {button('links', 'link', 'Sugerir links')}
        {button('tags', 'tag', 'Sugerir tags')}
        {button('ask', 'search', 'Perguntar às notas')}
      </div>
    </>
  )
}
