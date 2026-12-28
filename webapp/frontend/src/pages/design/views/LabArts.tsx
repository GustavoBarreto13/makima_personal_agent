// Laboratório: três propostas de arte para a Mai (spec 106) e três para o Yato (spec 107). As duas telas funcionam hoje com o
// visual padrão; a arte escolhida vai para `design/art/<estilo>.css` e para `agents.json`. Dados inventados.

import { Button, Icon, SectionHeader } from '../../../design'
import { Phone } from '../lab/Phone'

function Mai() {
  const see = <Button variant="primary" block icon="check">Vi T2 E4</Button>
  return (
    <section>
      <SectionHeader title="Arte da Mai" />
      <div className="labm">
        <Phone agent="mai" look="guide" title="A · Guia de TV" note="A grade da programação impressa: hora, canal e linhas finas.">
          <h4>Programação de hoje</h4>
          <dl><dt>20:00</dt><dd><b>Ruptura</b> T2 E4</dd><dt>21:00</dt><dd><b>O Urso</b> T3 E1</dd><dt>sáb</dt><dd><b>Slow Horses</b> estreia</dd></dl>
          {see}
        </Phone>
        <Phone agent="mai" look="title" title="B · Cartão de abertura" note="A tela escura com o nome do episódio, antes de começar.">
          <small>Ruptura</small><h4>Capítulo quatro</h4><small>Segunda temporada</small>
          {see}
        </Phone>
        <Phone agent="mai" look="tapes" title="C · Videolocadora" note="As séries como fitas na prateleira, com etiqueta escrita à mão.">
          <h4>Continue de onde parou</h4>
          <div className="labm-tapes"><b>Ruptura</b><b>O Urso</b><b>Slow Horses</b><b>Dark</b></div>
          {see}
        </Phone>
      </div>
    </section>
  )
}

function Yato() {
  const map = <Button variant="primary" block icon="trip">Abrir no mapa</Button>
  return (
    <section>
      <SectionHeader title="Arte do Yato" />
      <div className="labm">
        <Phone agent="yato" look="log" title="A · Caderno de bordo" note="Papel pautado, letra à mão e um carimbo por cidade.">
          <span className="labm-stamp">Tiradentes</span>
          <h4>Dia 2, de manhã</h4><p>Matriz de Santo Antônio</p><p>Café na praça</p>
          {map}
        </Phone>
        <Phone agent="yato" look="pass" title="B · Cartão de embarque" note="Cada passeio é um bilhete, com o destaque picotado.">
          <div className="labm-from"><b>SJK</b><Icon name="right" size={18} /><b>TDT</b></div>
          <dl><dt>Dia</dt><dd>2 de 4</dd><dt>Saída</dt><dd>09:30</dd><dt>Agora</dt><dd>Matriz</dd></dl>
          <hr />{map}
        </Phone>
        <Phone agent="yato" look="board" title="C · Painel de partidas" note="O quadro da rodoviária: letras largas, hora na frente.">
          <dl><dt>09:30</dt><dd>MATRIZ</dd><dt>11:00</dt><dd>CAFÉ NA PRAÇA</dd><dt>14:15</dt><dd>MARIA-FUMAÇA</dd></dl>
          {map}
        </Phone>
      </div>
    </section>
  )
}

export function LabArts() {
  return <><Mai /><Yato /></>
}
