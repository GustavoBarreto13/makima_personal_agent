// Preferências > Widgets na tela inicial (spec 098, US6). Só no app Android: adicionar, ajustar os que já estão na tela
// e desfazer o que foi feito por eles nos últimos 7 dias. O ajuste em si é uma tela do Android, a mesma que abre ao
// segurar o widget: assim existe um lugar só para mudar cada um.

import { useCallback, useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, LoadingState, SettingRow, Sheet, toast } from '../design'
import { useTheme } from '../design/headless/useTheme'
import { lastUse } from '../handoff/devicesApi'
import { isNativeApp } from '../native/nativeAuth'
import { phoneWidgets, type InstalledWidget, type WidgetAction } from '../native/widgets'
import { WIDGETS, type WidgetModel } from './catalog'
import './gallery.css'

// Desenhos dos widgets com dados inventados, feitos com o mesmo código do celular.
const PREVIEWS = import.meta.glob<string>('./previas/*.webp', { eager: true, query: '?url', import: 'default' })
const FEW = 5

/** A linha em Preferências. No site e no programa do Windows não aparece. */
export function PhoneWidgets() {
  const [open, setOpen] = useState(false)
  if (!isNativeApp()) return null
  return <>
    <SettingRow title="Widgets na tela inicial" help="Registrar, concluir e ver o dia sem abrir o app.">
      <Button size="sm" onClick={() => setOpen(true)}>Abrir</Button>
    </SettingRow>
    {open && <Gallery onClose={() => setOpen(false)} />}
  </>
}

type State = 'loading' | 'old' | { widgets: InstalledWidget[]; actions: WidgetAction[] }

export function Gallery({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<State>('loading')
  const [more, setMore] = useState(false)
  const [allActions, setAllActions] = useState(false)
  const [steps, setSteps] = useState(false)

  const load = useCallback(() => {
    void Promise.all([phoneWidgets.installed(), phoneWidgets.actions()]).then(
      ([widgets, actions]) => setState({ widgets, actions }),
      () => setState('old'), // app instalado antes da galeria
    )
  }, [])
  useEffect(() => {
    load()
    // Voltou do ajuste ou da confirmação do Android: relê o que está na tela.
    const back = () => { if (!document.hidden) load() }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
  }, [load])

  const add = async (w: WidgetModel) => {
    const result = await phoneWidgets.add(w.id).catch(() => 'unsupported' as const)
    if (result === 'unsupported') return setSteps(true)
    if (result === 'added') toast(`${w.name} está na tela inicial`, { tone: 'success' })
    load()
  }
  const undo = async (a: WidgetAction) => {
    await phoneWidgets.undo(a.id)
    toast('Voltou como estava')
    load()
  }

  const shown = more ? WIDGETS : WIDGETS.filter((w) => w.main)
  return (
    <Sheet title="Widgets na tela inicial" onClose={onClose}>
      {state === 'loading' && <LoadingState variant="row" count={3} />}
      {state === 'old' && <ErrorState title="Atualize o app para usar a galeria." hint="Os widgets que já estão na tela continuam funcionando." />}
      {typeof state === 'object' && <>
        {steps && <Steps onClose={() => setSteps(false)} />}
        <section className="wgx">
          <h3 className="ds-mono">Principais</h3>
          <ul className="wgx-list">{shown.map((w) => <Card key={w.id} widget={w} onAdd={() => void add(w)} />)}</ul>
          {!more && <Button variant="ghost" block onClick={() => setMore(true)}>Mais {WIDGETS.length - shown.length} widgets</Button>}
        </section>

        <section className="wgx">
          <h3 className="ds-mono">Na sua tela</h3>
          {!state.widgets.length && <p className="ds-hint">Nenhum ainda.</p>}
          {state.widgets.map((w) => {
            const name = [WIDGETS.find((m) => m.id === w.model)?.name ?? 'Widget', w.detail].filter(Boolean).join(' · ')
            return (
              <SettingRow key={w.appWidgetId} title={name}>
                <Button size="sm" aria-label={`Ajustar ${name}`} onClick={() => void phoneWidgets.configure(w.appWidgetId)}>Ajustar</Button>
              </SettingRow>
            )
          })}
          {state.widgets.length > 0 && <p className="ds-hint">Para tirar um widget, segure nele na tela inicial.</p>}
        </section>

        <section className="wgx">
          <h3 className="ds-mono">Feito pelos widgets</h3>
          {!state.actions.length && <EmptyState title="Nada por aqui" hint="O que você fizer pelos widgets fica aqui por 7 dias, com Desfazer." />}
          {(allActions ? state.actions : state.actions.slice(0, FEW)).map((a) => (
            <SettingRow key={a.id} title={a.label ? `${a.text} · ${a.label}` : a.text} help={actionHelp(a)}>
              {a.canUndo && <Button size="sm" variant="ghost" aria-label={`Desfazer: ${a.text} ${a.label}`} onClick={() => void undo(a)}>Desfazer</Button>}
            </SettingRow>
          ))}
          {!allActions && state.actions.length > FEW && <Button variant="ghost" block onClick={() => setAllActions(true)}>Ver tudo</Button>}
        </section>
      </>}
    </Sheet>
  )
}

/** "hoje às 14:05", e o que falta saber: se foi desfeita, recusada ou se ainda espera internet. */
export function actionHelp(a: WidgetAction): string {
  const extra = a.message || (a.state === 'undone' ? 'Desfeita' : '')
  return [lastUse(new Date(a.at).toISOString()), extra, a.waiting ? 'Espera internet' : ''].filter(Boolean).join(' · ')
}

function Card({ widget: w, onAdd }: { widget: WidgetModel; onAdd: () => void }) {
  const dark = useTheme().resolved === 'dark'
  return (
    <li className="ds-card wgx-card">
      <div className="wgx-stage"><img src={PREVIEWS[`./previas/${w.id}${dark ? '-escuro' : ''}.webp`]} alt="" loading="lazy" data-size={w.size} /></div>
      <div className="wgx-text">
        <strong>{w.name}</strong>
        <p>{w.purpose}</p>
      </div>
      <Button size="sm" icon="add" aria-label={`Adicionar ${w.name}`} onClick={onAdd}>Adicionar</Button>
    </li>
  )
}

/** Quando a tela inicial do celular não aceita o pedido do app: três passos, com desenho. */
function Steps({ onClose }: { onClose: () => void }) {
  return (
    <section className="ds-card wgx-steps" role="status">
      <strong>Este celular pede para adicionar pela tela inicial</strong>
      <ol>
        <li><PhoneArt step={1} />Segure um espaço vazio</li>
        <li><PhoneArt step={2} />Toque em Widgets</li>
        <li><PhoneArt step={3} />Procure Makima e arraste</li>
      </ol>
      <Button size="sm" variant="ghost" onClick={onClose}>Entendi</Button>
    </section>
  )
}

/** Celular em traço, com o alvo do passo na cor de destaque. */
function PhoneArt({ step }: { step: 1 | 2 | 3 }) {
  return (
    <svg viewBox="0 0 48 72" aria-hidden="true" className="wgx-art">
      <rect x="4" y="2" width="40" height="68" rx="7" className="wgx-line" />
      {step === 1 && <><circle cx="24" cy="32" r="4" className="wgx-fill" /><circle cx="24" cy="32" r="10" className="wgx-line wgx-hot" /></>}
      {step === 2 && <><path d="M8 54h32" className="wgx-line" /><rect x="18" y="57" width="12" height="8" rx="2" className="wgx-fill" /></>}
      {step === 3 && <><rect x="10" y="12" width="28" height="18" rx="4" className="wgx-fill" /><path d="M24 36v18m-6-6 6 6 6-6" className="wgx-line wgx-hot" /></>}
    </svg>
  )
}
