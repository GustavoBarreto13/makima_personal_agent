// "Meus valores" ao lado da meta: a área escolhida, a frase que a pessoa escreveu na Violet e, só se ela pedir, a
// comparação por IA. Aqui nada é gravado na avaliação. Na área de saúde não há IA: o texto não sai da Makima.

import { useEffect, useState } from 'react'
import { Button, Field, Select, Toggle, toast } from '../../../design'
import { kaguyaApi } from '../api'
import { reason } from '../lib/reason'
import { useLoad } from '../lib/useLoad'
import { HEALTH_AREA, VALUE_LABEL } from '../lib/valueAreas'
import type { ValueCompare } from '../types'

export function GoalValue({ title, area, onArea, aboutHealth, onAboutHealth }: {
  title: string
  area: string | null
  onArea: (area: string | null) => void
  aboutHealth: boolean
  onAboutHealth: (v: boolean) => void
}) {
  // O texto dos valores vem da Violet a cada abertura. Se ela falhar, sobra a lista com os nomes das áreas.
  const { state } = useLoad(() => kaguyaApi.goals.valueAreas(), [])
  const [result, setResult] = useState<ValueCompare | null>(null) // o que a IA respondeu
  const [asking, setAsking] = useState(false) // esperando a IA (trava o botão)
  const areas = state.status === 'ok' ? state.data.areas : []
  const text = areas.find((a) => a.key === area)?.text ?? ''
  const health = area === HEALTH_AREA || aboutHealth

  // Mudou a meta ou a área: a comparação antiga já não vale.
  useEffect(() => setResult(null), [title, area, aboutHealth])

  const compare = async () => {
    if (!area) return
    setAsking(true)
    try { setResult(await kaguyaApi.goals.compareValue({ title, value_area: area, about_health: aboutHealth || null })) }
    catch (e) { toast(reason(e, 'Não foi possível comparar agora.'), { tone: 'error' }) } finally { setAsking(false) }
  }

  return (
    <section className="kn-ge-box" aria-labelledby="kn-ge-val">
      <h3 id="kn-ge-val">Meus valores</h3>
      <Field label="Esta meta fala de qual parte da vida?">{(c) => (
        <Select {...c} value={area ?? ''} onChange={(e) => onArea(e.target.value || null)}>
          <option value="">Escolher depois</option>
          {Object.entries(VALUE_LABEL).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </Select>
      )}</Field>

      {area && text && <blockquote className="kn-ge-quote">{text}</blockquote>}
      {area && !text && state.status !== 'loading' && (
        <p className="kn-note">{state.status === 'ok' && state.data.available ? 'Você ainda não escreveu sobre esta área na Violet.' : 'Seus valores não abriram agora. Dá para salvar a meta mesmo assim.'}</p>
      )}
      {/* A pergunta vale em qualquer área, com ou sem IA: quem decide se combina é a pessoa. */}
      {area && text && <p className="kn-note">Lendo isso, a sua meta caminha nessa direção?</p>}

      {area && area !== HEALTH_AREA && (
        <div className="kn-ge-tgl"><Toggle checked={aboutHealth} onChange={onAboutHealth} label="Esta meta é sobre saúde" /><span>Esta meta é sobre saúde</span></div>
      )}
      {area && health && <p className="kn-note">O que é de saúde fica só na Makima. Por isso, aqui não tem IA.</p>}
      {area && text && !health && (
        <div className="kn-ge-ask">
          <Button icon="sparkles" disabled={asking || !title.trim()} onClick={() => void compare()}>{asking ? 'Comparando…' : 'Comparar com IA'}</Button>
          <span className="kn-note">Envia só a meta e o texto desta área.</span>
        </div>
      )}

      {result && (
        <div className="kn-ge-result" role="status">
          {result.status === 'unavailable' && <p>A IA não respondeu agora. Sua meta continua aqui, e dá para salvar sem isso.</p>}
          {result.status === 'health' && <p>O que é de saúde fica só na Makima. Nada foi enviado.</p>}
          {result.status === 'ok' && !result.matches?.length && !result.questions?.length && <p>A IA não achou nada de concreto para mostrar. Vale a sua leitura.</p>}
          {!!result.matches?.length && (
            <>
              <h4>Onde combina</h4>
              <ul>{result.matches.map((m) => <li key={m.goal + m.value}>“{m.goal}” e “{m.value}”. {m.why}</li>)}</ul>
            </>
          )}
          {!!result.questions?.length && (
            <>
              <h4>Para pensar</h4>
              <ul>{result.questions.map((q) => <li key={q}>{q}</li>)}</ul>
            </>
          )}
        </div>
      )}
    </section>
  )
}
