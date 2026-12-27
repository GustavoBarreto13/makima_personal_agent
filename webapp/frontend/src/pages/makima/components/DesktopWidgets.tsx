// Preferências > Widgets da área de trabalho (spec 093, história 11). Só aparece dentro do programa do Windows.

import { useEffect, useState } from 'react'
import { Button, SettingRow, Toggle, toast } from '../../../design'
import { TransparencySlider, useHasGlass } from '../../../janela/glass'
import { WIDGET_KINDS } from '../../../janela/Widget'
import { addWidget, hideWidgets, listWidgets, removeWidget, restoreWidget, revealWidget, type DesktopWidget, type WidgetKind } from '../../../native/desktop'

const HELP: Record<WidgetKind, string> = {
  dia: 'Até três prioridades de hoje, com campo para adicionar.',
  agenda: 'Compromissos e tarefas de hoje e dos próximos dias.',
  foco: 'O cronômetro, com pausar e concluir.',
  habitos: 'O que falta marcar hoje.',
}

export function DesktopWidgets() {
  const [list, setList] = useState<{ widgets: DesktopWidget[]; hidden: boolean } | null>(null)
  const glass = useHasGlass()
  useEffect(() => {
    let live = true
    const read = () => void listWidgets().then((r) => { if (live) setList(r) }, () => {})
    read()
    // O programa avisa toda mudança, venha ela daqui, da bandeja ou de um widget
    window.addEventListener('makima:widgets', read)
    return () => { live = false; window.removeEventListener('makima:widgets', read) }
  }, [])
  if (!list) return null

  /** Faz a mudança e oferece a volta. */
  const run = (action: () => Promise<() => Promise<unknown>>, message: string) => void action().then(
    (undo) => toast(message, { tone: 'success', undo: () => void undo().catch(() => toast('Não deu para desfazer.', { tone: 'error' })) }),
    (code) => toast(code === 'limite' ? 'Já há oito widgets. Remova um para pôr outro.' : 'Não deu certo. Tente de novo.', { tone: 'error' }),
  )
  return (
    <>
      <h3 className="mk-label">Widgets na área de trabalho</h3>
      {(Object.keys(WIDGET_KINDS) as WidgetKind[]).map((kind) => {
        const mine = list.widgets.filter((w) => w.kind === kind)
        const { title } = WIDGET_KINDS[kind]
        return (
          <div key={kind}>
            <SettingRow title={title} help={HELP[kind]}>
              <Button size="sm" icon="add" aria-label={`Adicionar ${title}`} onClick={() => run(async () => { const w = await addWidget(kind); return () => removeWidget(w.id) }, `${title} está na área de trabalho`)}>Adicionar</Button>
            </SettingRow>
            {mine.map((w, i) => {
              const name = mine.length > 1 ? `${title} ${i + 1}` : title
              return (
                <SettingRow key={w.id} title={`${name}: mostrar itens privados`}>
                  <Toggle label={`${name}: mostrar itens privados`} checked={w.reveal}
                    onChange={(on) => run(async () => { await revealWidget(w.id, on); return () => revealWidget(w.id, !on) }, on ? 'Vai mostrar os itens privados' : 'Itens privados escondidos')} />
                  <Button size="sm" variant="ghost" aria-label={`Remover ${name}`} onClick={() => run(async () => { const gone = await removeWidget(w.id); return () => restoreWidget(gone) }, `${name} saiu da área de trabalho`)}>Remover</Button>
                </SettingRow>
              )
            })}
          </div>
        )
      })}
      {glass && list.widgets.length > 0 && <TransparencySlider />}
      {list.widgets.length > 0 && (
        <SettingRow title="Esconder todos" help="Eles voltam no mesmo lugar.">
          <Toggle label="Esconder todos" checked={list.hidden} onChange={(on) => run(async () => { await hideWidgets(on); return () => hideWidgets(!on) }, on ? 'Widgets escondidos' : 'Widgets de volta')} />
        </SettingRow>
      )}
    </>
  )
}
