// Laboratório: as telas que já funcionam (A) ao lado de outras duas formas de fazer a mesma coisa. Dados inventados, nada é gravado.
// Specs 099 (receber e Guardados), 100 (código da Makima), 102 (sem internet) e 104 (rotinas).

import { useState } from 'react'
import { Button, Chip, Icon, SectionHeader, type IconName } from '../../../design'
import { CodePad } from '../../../native/CodePad'
import { Phone } from '../lab/Phone'

/** Uma linha: ícone, nome e o que se diz dela. */
function Row({ icon, name, about }: { icon: IconName; name: string; about?: string }) {
  return <div className="labm-row"><Icon name={icon} size={18} /><span><b>{name}</b>{about && <small>{about}</small>}</span></div>
}

const nothing = () => {}

function Receive() {
  return (
    <section>
      <SectionHeader title="Chegou de outro app" />
      <div className="labm">
        <Phone title="A · Uma sugestão" note="Um botão grande e o resto pequeno. É a que está no app.">
          <Row icon="link" name="Receita de pão de queijo" about="site-de-receitas.com" />
          <Button variant="primary" block icon="notebook">Criar nota</Button>
          <div className="labm-strip"><Button size="sm">Criar tarefa</Button><Button size="sm">Decidir depois</Button></div>
        </Phone>
        <Phone title="B · Guarda sozinha" note="Já guarda ao chegar. Você só mexe se quiser mudar.">
          <Row icon="check" name="Guardado" about="Receita de pão de queijo" />
          <div className="labm-strip"><Button size="sm">Virar nota</Button><Button size="sm">Virar tarefa</Button><Button size="sm" variant="ghost">Desfazer</Button></div>
        </Phone>
        <Phone title="C · Para quem?" note="Escolhe o agente primeiro, depois o que fazer.">
          <Row icon="link" name="Receita de pão de queijo" />
          <div className="labm-grid"><Button icon="notebook">Kurisu</Button><Button icon="task">Kaguya</Button><Button icon="food">Maomao</Button><Button icon="money">Nami</Button></div>
        </Phone>
      </div>
      <SectionHeader title="Guardados" />
      <div className="labm">
        <Phone title="A · Lista simples" note="Os mais novos primeiro, sem contagem. É a que está no app.">
          <Row icon="link" name="Receita de pão de queijo" about="hoje" />
          <Row icon="files" name="Manual da cafeteira" about="ontem" />
          <Row icon="camera" name="Foto do quadro" about="quinta" />
        </Phone>
        <Phone title="B · Um por vez" note="Mostra só um e pergunta para onde vai.">
          <Row icon="files" name="Manual da cafeteira" about="ontem" />
          <Button variant="primary" block icon="notebook">Criar nota</Button>
          <Button variant="ghost" block>Ver outro</Button>
        </Phone>
        <Phone title="C · Por tipo" note="Um filtro no alto: links, fotos ou arquivos.">
          <div className="labm-strip"><Chip on icon="link">Links</Chip><Chip icon="camera">Fotos</Chip><Chip icon="files">Arquivos</Chip></div>
          <Row icon="link" name="Receita de pão de queijo" about="hoje" />
          <Row icon="link" name="Curso de fotografia" about="segunda" />
        </Phone>
      </div>
    </section>
  )
}

const KINDS = [['pin', 'PIN'], ['pattern', 'Padrão'], ['password', 'Senha']] as const

function Lock() {
  const [kind, setKind] = useState<(typeof KINDS)[number][0]>('pin')
  // O teclado de verdade, para sentir o tamanho dos botões. O que se digita aqui não abre nem guarda nada.
  const pad = <CodePad key={kind} kind={kind} label="Código de exemplo" onSubmit={nothing} />
  return (
    <section>
      <SectionHeader title="Entrar com o código da Makima" />
      <div className="labm-strip">{KINDS.map(([id, name]) => <Chip key={id} on={id === kind} onClick={() => setKind(id)}>{name}</Chip>)}</div>
      <div className="labm">
        <Phone title="A · Código à vista" note="O teclado já aparece, com a digital num botão. É a que está no app." look="center">
          <h4>Digite o código da Makima</h4>{pad}<Button variant="ghost" icon="blocked">Usar a digital</Button>
        </Phone>
        <Phone title="B · Digital primeiro" note="Tela limpa. O teclado só abre se você pedir." look="center">
          <Icon name="blocked" size={48} /><h4>Encoste o dedo</h4><Button variant="ghost">Usar o código</Button>
        </Phone>
        <Phone title="C · Perto do polegar" note="Teclado no pé da tela e nada no alto." look="foot">
          <p>Makima</p>{pad}
        </Phone>
        <Phone title="Criar o código" note="Igual nas três: escolher, digitar e repetir.">
          <h4>Como você quer entrar?</h4>
          <Row icon="blocked" name="PIN" about="6 números ou mais" /><Row icon="graph" name="Padrão" about="5 pontos ou mais" /><Row icon="edit" name="Senha" about="8 letras ou mais" />
          <p>Use um diferente do código do celular.</p>
        </Phone>
      </div>
    </section>
  )
}

function Offline() {
  return (
    <section>
      <SectionHeader title="Sem internet" />
      <div className="labm">
        <Phone title="A · Faixa no pé da tela" note="Diz de quando é a cópia e o que espera envio. É a que está no app.">
          <Row icon="task" name="Comprar pilhas" /><Row icon="task" name="Responder o contador" />
          <p className="labm-toast">Sem conexão. Cópia de hoje às 14:20.</p>
          <p className="labm-toast">1 alteração aguarda a internet para ser enviada.</p>
        </Phone>
        <Phone title="B · Uma linha no alto" note="Mais discreta, e não cobre nada da tela.">
          <p className="labm-line"><Icon name="cloudOff" size={14} /> Sem internet · cópia de 14:20</p>
          <Row icon="task" name="Comprar pilhas" about="Vai subir depois" /><Row icon="task" name="Responder o contador" />
        </Phone>
        <Phone title="C · Marca em cada item" note="Cada item diz se já subiu. Mais claro e mais cheio.">
          <Row icon="waiting" name="Comprar pilhas" about="Espera internet" /><Row icon="check" name="Responder o contador" about="Salvo às 14:20" />
        </Phone>
        <Phone title="Primeira cópia" note="Igual nas três: dá para usar enquanto copia.">
          <h4>Preparando para usar sem internet</h4><div className="labm-bar"><i /></div><p>Copiando 32 de 80. Se fechar, continua depois.</p>
        </Phone>
        <Phone title="Precisa de internet" note="Igual nas três: diz o motivo e o que ainda dá para fazer.">
          <h4>A conversa precisa de internet</h4><p>O que você escrever fica guardado aqui.</p><Button block>Tentar de novo</Button>
        </Phone>
      </div>
    </section>
  )
}

const ROUTINES: [string, IconName, string, string[]][] = [
  ['Estudar', 'notebook', 'Avisos reduzidos até o fim, se você deixar.', ['Abrir o caderno', 'Cinco cards', 'Foco de 15 min']],
  ['Sair de casa', 'trip', 'O mapa só abre depois de você escolher para onde.', ['Ver o próximo compromisso', 'Escolher o destino', 'Abrir o mapa']],
  ['Encerrar o dia', 'moon', 'Nada é reagendado sem você aprovar.', ['Ver o que ficou aberto', 'Resumo do dia', 'Escrever na Violet, se quiser']],
]

function Routines() {
  const [done, setDone] = useState(0)
  return (
    <section>
      <SectionHeader title="Rotinas no celular (experimento, ainda não construído)" />
      <div className="labm">
        {ROUTINES.map(([name, icon, note, steps]) => (
          <Phone key={name} title={name} note={note}>
            <Icon name={icon} size={24} />
            {steps.map((s, i) => <Row key={s} icon={i < done ? 'check' : 'right'} name={s} />)}
            <Button variant="primary" block icon={done < 3 ? 'play' : 'check'} onClick={() => setDone((done + 1) % 4)}>{done === 0 ? 'Começar' : done < 3 ? 'Próximo passo' : 'Pronto'}</Button>
            {done > 0 && <Button variant="ghost" block onClick={() => setDone(0)}>Parar e desfazer</Button>}
          </Phone>
        ))}
      </div>
    </section>
  )
}

export function LabScreens() {
  return <><Receive /><Lock /><Offline /><Routines /></>
}
