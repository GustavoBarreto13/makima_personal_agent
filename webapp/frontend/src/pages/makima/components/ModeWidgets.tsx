// Em "Ajustar um modo": quais widgets do celular acompanham este modo. Começa tudo desligado.

import { useEffect, useState } from 'react'
import { SettingRow, Toggle } from '../../../design'
import { isNativeApp } from '../../../native/nativeAuth'
import { phoneWidgets, type InstalledWidget } from '../../../native/widgets'
import { FOLLOWERS } from '../modeWidgets'
import type { Mode } from '../modes'

export function ModeWidgets({ mode, onChange }: { mode: Mode; onChange: (widgets: number[] | undefined, message: string) => void }) {
  const [found, setFound] = useState<InstalledWidget[]>([])
  useEffect(() => { if (isNativeApp()) phoneWidgets.installed().then((all) => setFound(all.filter((w) => w.model in FOLLOWERS)), () => {}) }, [])
  if (!found.length) return null
  // Widget que saiu da tela inicial sai da lista junto.
  const linked = (mode.widgets ?? []).filter((id) => found.some((w) => w.appWidgetId === id))
  return (
    <>
      <h3 className="mk-label">Widgets que acompanham este modo</h3>
      {found.map((w) => {
        const name = [FOLLOWERS[w.model], w.detail].filter(Boolean).join(' · ')
        return (
          <SettingRow key={w.appWidgetId} title={name} help={w.model === 'captura' ? 'Mostra os atalhos deste modo.' : 'Mostra o projeto deste modo, se houver um.'}>
            <Toggle label={name} checked={linked.includes(w.appWidgetId)} onChange={(on) => {
              const next = on ? [...linked, w.appWidgetId] : linked.filter((id) => id !== w.appWidgetId)
              onChange(next.length ? next : undefined, on ? 'Este widget muda junto com o modo' : 'Este widget não muda mais com o modo')
            }} />
          </SettingRow>
        )
      })}
    </>
  )
}
