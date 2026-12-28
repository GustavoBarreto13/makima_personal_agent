// Preferências → "Sem internet" (spec 102): de quando é a cópia, quanto as fotos ocupam e quando elas baixam. Só no app Android.

import { useSyncExternalStore } from 'react'
import { AGENTS } from '../design/core/agents'
import { Button, Select, SettingRow, Toggle, confirm, toast } from '../design'
import { isNativeApp } from '../native/nativeAuth'
import { filePrefs, LIMITS, setFilePrefs, CARD_FILES, QUEUE_FILES, type FilePrefs } from './files'
import { copyFrom, megabytes } from './text'
import { lastSyncAt, syncNow, useSync } from './sync'
import { vault } from './vault'

const watch = (w: () => void) => vault.subscribe(w)
/** Muda sempre que o cofre muda: serve só para a tela se redesenhar. */
const stamp = () => `${vault.isOpen}|${vault.entries().length}|${vault.files().length}|${lastSyncAt()}|${JSON.stringify(vault.isOpen ? filePrefs() : null)}`

export function OfflineStorage() {
  useSyncExternalStore(watch, stamp)
  const sync = useSync()
  if (!isNativeApp()) return null
  const prefs = filePrefs()
  const at = lastSyncAt()
  const files = vault.files().filter(([, f]) => f.agent !== QUEUE_FILES && f.agent !== CARD_FILES)
  const used = files.reduce((n, [, f]) => n + f.size, 0)
  // Quem ocupa mais vem primeiro; o que não chega a 1 MB não ajuda a decidir nada.
  const by = new Map<string, number>()
  for (const [, f] of files) by.set(f.agent, (by.get(f.agent) ?? 0) + f.size)
  const top = [...by].filter(([, n]) => n >= 1024 * 1024).sort((a, b) => b[1] - a[1]).map(([id, n]) => `${AGENTS.find((a) => a.id === id)?.name ?? 'Outros'} ${megabytes(n)}`)
  const clear = async () => {
    const ok = await confirm({ title: 'Apagar as fotos guardadas?', body: 'Só as cópias deste celular. As fotos continuam na Makima e baixam de novo com internet. O que espera envio e os arquivos dos cards ficam.', confirmLabel: 'Apagar cópias' })
    if (ok) await vault.dropFiles(files.map(([p]) => p)).then(() => toast('Cópias apagadas. Elas voltam a baixar na próxima atualização.'), () => toast('Não deu para apagar agora.', { tone: 'error' }))
  }
  const change = (next: FilePrefs) => {
    void setFilePrefs(next).then(() => toast('Mudado.', { undo: () => void setFilePrefs(prefs) }), () => toast('Não deu para mudar agora.', { tone: 'error' }))
  }
  const help = !vault.isOpen ? 'O cofre do aparelho não abriu. A Makima funciona só com internet por enquanto.'
    : sync.phase === 'copying' ? (sync.total ? `Copiando ${sync.done} de ${sync.total}. Dá para usar o app enquanto isso; se fechar, continua depois.` : 'Conferindo o que mudou…')
      : sync.problem === 'space' ? 'O aparelho está cheio. Os textos que couberam estão guardados; as fotos ficaram de fora.'
        : at ? `Cópia ${copyFrom(at)}.${sync.problem ? ' A última conferência não terminou.' : ''}` : 'Ainda não há uma cópia completa.'
  return (
    <>
      <h3 className="mk-label">Sem internet</h3>
      <SettingRow title="Textos e números" help={help}>
        <Button size="sm" disabled={!vault.isOpen || sync.phase === 'copying'} onClick={() => void syncNow(true)}>Atualizar</Button>
      </SettingRow>
      <SettingRow title="Espaço para fotos e capas" help={`Usando ${megabytes(used)}. Quando enche, sai primeiro o que você não vê há mais tempo.`}>
        <Select aria-label="Espaço para fotos e capas" disabled={!vault.isOpen} value={String(prefs.limitMb)} onChange={(e) => change({ ...prefs, limitMb: Number(e.target.value) })}>
          {LIMITS.map((mb) => <option key={mb} value={mb}>{mb < 1000 ? `${mb} MB` : `${mb / 1000} GB`}</option>)}
        </Select>
      </SettingRow>
      {files.length > 0 && <SettingRow title="Fotos guardadas" help={top.join(' · ') || 'Menos de 1 MB.'}>
        <Button size="sm" variant="ghost" onClick={() => void clear()}>Apagar cópias</Button>
      </SettingRow>}
      <SettingRow title="Baixar fotos só no Wi-Fi" help="Os textos são leves e atualizam em qualquer rede.">
        <Toggle label="Baixar fotos só no Wi-Fi" disabled={!vault.isOpen} checked={prefs.wifiOnly} onChange={(wifiOnly) => change({ ...prefs, wifiOnly })} />
      </SettingRow>
    </>
  )
}
