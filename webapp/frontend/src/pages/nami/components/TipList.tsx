// Dicas tiradas da base da pessoa (spec 092, US 13), dentro de "Minhas regras": três à vista, a fonte de cada uma,
// tirar (não volta) e pausar a leitura semanal. Tudo com Desfazer.

import { useState } from 'react'
import { Button, IconButton, SectionHeader, SettingRow, Toggle } from '../../../design'
import { useNami } from '../context'
import { useLoad } from '../lib/useLoad'
import { tipsApi, type RuleSaved } from '../rulesApi'

const SHOWN = 3

/** `run` e `saved` vêm da tela: o mesmo cuidado com toque duplo, erro e Desfazer das regras. */
export function TipList({ busy, run, saved }: { busy: boolean; run: (action: () => Promise<void>) => Promise<void>; saved: (message: string, r: RuleSaved) => void }) {
  const nami = useNami()
  const { state, retry } = useLoad(() => tipsApi.list(), [nami.rev])
  const [all, setAll] = useState(false)
  if (state.status === 'loading') return null
  return (
    <section aria-labelledby="nm-dicas">
      <SectionHeader title="Dicas da sua base" id="nm-dicas" />
      {/* Um erro aqui não derruba as regras, que já estão na tela. */}
      {state.status === 'error' ? <Button onClick={retry}>Não carregou. Tentar de novo</Button> : (
        <>
          {state.data.dicas.length === 0
            ? <p className="nm-rules-empty">{state.data.pausado ? 'A leitura está pausada.' : 'Toda sexta a Nami procura algo novo sobre dinheiro nas suas notas.'}</p>
            : (
              <div className="ds-list">
                {state.data.dicas.slice(0, all ? undefined : SHOWN).map((d) => (
                  <div key={d.id} className="ds-lrow nm-act">
                    <span className="ds-t">
                      <b className="nm-wrap">{d.texto}</b>
                      <span className="nm-wrap">{d.situacao && `${d.situacao} · `}da nota “{d.fonte}”</span>
                    </span>
                    <IconButton icon="delete" label={`Tirar dica: ${d.texto}`} disabled={busy} onClick={() => void run(async () => saved('Dica tirada', await tipsApi.remove(d.id)))} />
                  </div>
                ))}
              </div>
            )}
          {state.data.dicas.length > SHOWN && <Button variant="ghost" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Mostrar menos' : `Ver todas (${state.data.dicas.length})`}</Button>}
          <SettingRow title="Procurar dicas toda semana" help="Pausar não apaga as dicas que você já tem.">
            <Toggle label="Procurar dicas toda semana" checked={!state.data.pausado} disabled={busy} onChange={(on) => void run(async () => saved(on ? 'Leitura retomada' : 'Leitura pausada', await tipsApi.pause(!on)))} />
          </SettingRow>
        </>
      )}
    </section>
  )
}
