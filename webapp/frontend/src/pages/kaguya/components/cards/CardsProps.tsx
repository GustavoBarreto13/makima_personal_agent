// Menu Propriedades da visão Cartões: os cinco ajustes, num lugar só. Cada mudança vale na hora, e no computador o mês continua
// visível e clicável ao lado. Os ajustes ficam guardados neste aparelho e não mexem em Dia, Semana e Mês.

import { Button, Chip, SegmentedControl, SettingRow, Sheet, Toggle, toast } from '../../../../design'
import { DEFAULT_CARD_PREFS, type CardField, type CardPrefs } from '../../lib/cards'

// Nome de cada campo que pode aparecer embaixo do título.
const FIELD_NAMES: [CardField, string][] = [['time', 'Horário'], ['list', 'Lista'], ['person', 'Pessoa'], ['tag', 'Etiqueta']]

interface Props {
  prefs: CardPrefs
  onChange: (patch: Partial<CardPrefs>) => void
  /** Celular: o painel sobe do pé da tela. */
  phone: boolean
  onClose: () => void
}

export function CardsProps({ prefs, onChange, phone, onClose }: Props) {
  // Liga ou desliga um campo, mantendo sempre a mesma ordem.
  const toggleField = (f: CardField) => onChange({ fields: FIELD_NAMES.map(([id]) => id).filter((id) => (id === f ? !prefs.fields.includes(id) : prefs.fields.includes(id))) })
  // Já está tudo no padrão? Então não há o que voltar.
  const isDefault = JSON.stringify(prefs) === JSON.stringify(DEFAULT_CARD_PREFS)
  const reset = () => {
    const before = prefs
    onChange(DEFAULT_CARD_PREFS)
    toast('Propriedades de volta ao padrão.', { tone: 'success', undo: () => onChange(before) })
  }
  return (
    <Sheet title="Propriedades" modal={phone} onClose={onClose} footer={<Button disabled={isDefault} onClick={reset}>Voltar ao padrão</Button>}>
      <div className="kc-props">
        <div className="kc-props-f" role="group" aria-labelledby="kc-props-f">
          <span id="kc-props-f">Campos no cartão</span>
          <div className="ds-chips">
            {FIELD_NAMES.map(([id, name]) => <Chip key={id} on={prefs.fields.includes(id)} onClick={() => toggleField(id)}>{name}</Chip>)}
          </div>
        </div>
        <SettingRow title="Mostrar concluídas"><Toggle label="Mostrar concluídas" checked={prefs.showDone} onChange={(showDone) => onChange({ showDone })} /></SettingRow>
        <SettingRow title="Mostrar fins de semana"><Toggle label="Mostrar fins de semana" checked={prefs.showWeekends} onChange={(showWeekends) => onChange({ showWeekends })} /></SettingRow>
        <SettingRow title="Cartões por dia" help={phone ? 'Vale no computador. No celular, o dia mostra tudo.' : undefined}>
          <SegmentedControl
            label="Cartões por dia" value={String(prefs.perDay)} options={[{ value: '3', label: '3' }, { value: '5', label: '5' }, { value: 'all', label: 'Todos' }]}
            onChange={(v) => onChange({ perDay: v === 'all' ? 'all' : v === '5' ? 5 : 3 })}
          />
        </SettingRow>
        <SettingRow title="Cor do cartão">
          <SegmentedControl
            label="Cor do cartão" value={prefs.color} options={[{ value: 'origin', label: 'Origem' }, { value: 'list', label: 'Lista' }, { value: 'none', label: 'Sem cor' }]}
            onChange={(color) => onChange({ color })}
          />
        </SettingRow>
      </div>
    </Sheet>
  )
}
