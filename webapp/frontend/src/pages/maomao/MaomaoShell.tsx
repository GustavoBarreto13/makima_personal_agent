// Shell da Maomao (spec 084): AppShell padrão com "Hoje" e "Diário". Todo registro abre um formulário curto.
import { useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AppShell, Page, SegmentedControl, SettingRow, toast, usePrefs, type NavGroup } from '../../design'
import { getAgent } from '../../design/core/agents'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { ScreenBoundary } from '../akane/components/ScreenBoundary'
import { BottleForm, MealForm, SupplementForm, SymptomForm, WeightForm } from './Forms'
import { DiaryView } from './DiaryView'
import { TodayView } from './TodayView'
import { today, type Block } from './maomao'
import './maomao.css'

const nav: NavGroup[] = [
  {
    label: 'Cuidado',
    items: [
      { id: 'hoje', label: 'Hoje', icon: 'home', key: 'h' },
      { id: 'diario', label: 'Diário', icon: 'camera', key: 'd' },
    ],
  },
]
const agent = getAgent('maomao')

type Dialog = { kind: 'meal'; block: Block } | { kind: 'symptom' | 'supplement' | 'bottle' | 'weight' }
export type Actions = {
  open: (dialog: Dialog) => void
  run: (operation: () => Promise<unknown>, message?: string, after?: () => void) => void
}

export function MaomaoShell() {
  const navigate = useNavigate()
  const { hash } = useLocation()
  const part = hash.slice(1)
  const view = nav.flatMap((g) => g.items).some((i) => i.id === part) ? part : 'hoje'
  const go = (path: string) => navigate('/maomao#' + path)
  const [prefs, setPrefs] = usePrefs('maomao', { art: 'herbario' })
  useDocumentTitle('Maomao · Nutrição', AGENT_TABS.maomao.icon)
  const [dialog, open] = useState<Dialog>()
  const [rev, refresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const day = today()
  const close = () => open(undefined)

  // Roda uma gravação: trava toque duplo, mostra aviso gentil, recarrega a tela e fecha o formulário.
  const run: Actions['run'] = (operation, message = 'Salvo', after = close) => {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    void operation()
      .then(() => {
        refresh((r) => r + 1)
        after()
        toast(message, { tone: 'success' })
      })
      .catch((e) => toast(e instanceof Error ? e.message : 'Não foi possível salvar agora.', { tone: 'error' }))
      .finally(() => {
        lock.current = false
        setBusy(false)
      })
  }
  const actions: Actions = { open, run }
  const form = { run, close, busy, day }
  return (
    <AppShell
      agent={{ id: agent.id, name: agent.name, subtitle: 'Nutrição', portrait: agent.portrait }}
      nav={nav}
      active={view}
      onNavigate={go}
      mobileTabs={['hoje', 'diario']}
      primary={{ label: 'Registrar refeição', icon: 'add', key: 'n', onClick: () => open({ kind: 'meal', block: 'almoco' }) }}
      title={nav.flatMap((g) => g.items).find((i) => i.id === view)!.label}
      onGoAgent={(to) => navigate(to)}
      artValue={prefs.art}
      art={{
        value: prefs.art,
        options: [
          { value: 'herbario', label: 'Herbário' },
          { value: 'default', label: 'Padrão' },
        ],
        onChange: (art) => setPrefs({ art }),
      }}
      commands={[
        { id: 'maomao.meal', label: 'Registrar refeição', icon: 'dining', run: () => open({ kind: 'meal', block: 'almoco' }) },
        { id: 'maomao.symptom', label: 'Registrar sintoma', icon: 'pulse', run: () => open({ kind: 'symptom' }) },
        { id: 'maomao.weight', label: 'Anotar peso', icon: 'weight', run: () => open({ kind: 'weight' }) },
      ]}
      preferences={
        <SettingRow title="Visual">
          <SegmentedControl
            label="Estilo de arte"
            value={prefs.art}
            options={[
              { value: 'herbario', label: 'Herbário' },
              { value: 'default', label: 'Padrão' },
            ]}
            onChange={(art) => setPrefs({ art })}
          />
        </SettingRow>
      }
    >
      <ScreenBoundary resetKey={hash} onHome={() => go('hoje')}>
        <Page className="mm-page" key={hash}>
          {view === 'diario' ? <DiaryView {...actions} rev={rev} /> : <TodayView {...actions} day={day} rev={rev} />}
        </Page>
      </ScreenBoundary>
      {dialog?.kind === 'meal' && <MealForm {...form} block={dialog.block} />}
      {dialog?.kind === 'symptom' && <SymptomForm {...form} />}
      {dialog?.kind === 'supplement' && <SupplementForm {...form} />}
      {dialog?.kind === 'bottle' && <BottleForm {...form} />}
      {dialog?.kind === 'weight' && <WeightForm {...form} />}
    </AppShell>
  )
}
