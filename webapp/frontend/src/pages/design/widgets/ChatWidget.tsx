// Widget da Makima: o chat geral (Hermes), que também serve de captura rápida — "anota…", "gastei…", "li 20 páginas"
// vão para o agente certo. Toque abre `makima://makima/conversar`; o microfone abre já ouvindo.

import { Icon } from '../../../design'
import { Frame, Stale, stateBody, type CommonProps } from './shared'
import { CHAT } from './widgetData'

// Bolinha com a inicial da Makima (decorativa; o leitor de tela lê o nome no cabeçalho).
function Avatar() {
  return <span className="wg-av" aria-hidden="true">M</span>
}

// Campo falso de conversa (é um botão: no widget real, tocar abre o app). Sem login, pede para entrar.
function Input({ locked }: { locked: boolean }) {
  return (
    <button type="button" className="wg-cap-in" aria-label="Falar com a Makima">
      <span>{locked ? 'Entre no app para conversar' : 'Fale com a Makima…'}</span>
      <span className="wg-cap-mic" role="img" aria-label="Por voz"><Icon name="mic" size={18} /></span>
    </button>
  )
}

// Widget de chat em 3 tamanhos: 1 linha (só o campo), estreito (resposta + botão Falar) e largo (conversa + atalhos).
export function ChatWidget({ cols, rows, state, discreet, time }: CommonProps & { cols: number; rows: number }) {
  // `login` = usuário deslogado; `body` = tela de estado (carregando/erro/…) que substitui o conteúdo normal.
  const locked = state === 'login'
  const body = state === 'normal' || state === 'stale' || state === 'empty' ? null : stateBody(state, { icon: 'journal', text: 'Sem conversas' }, rows === 1)
  const reply = state === 'empty' ? 'Oi! Me conte o que você precisa: tarefa, gasto, leitura…' : discreet ? 'Nova resposta da Makima.' : CHAT.reply

  // Escolhe o layout pelo espaço disponível (linhas e colunas da grade da tela inicial do Android).
  let content
  if (body) content = body
  else if (rows === 1) {
    content = <div className="wg-cap"><Avatar /><Input locked={locked} /></div>
  } else if (cols <= 2) {
    content = (
      <>
        <p className="wg-reply" data-lines="4">{reply}</p>
        <button type="button" className="wg-cap-new"><Icon name="mic" size={18} />Falar</button>
      </>
    )
  } else {
    content = (
      <>
        <div className="wg-chat">
          {!discreet && state !== 'empty' && <div className="wg-bub wg-me">{CHAT.you}</div>}
          <div className="wg-bub wg-bot">{reply}</div>
        </div>
        <div className="wg-chips" aria-label="Atalhos">{CHAT.chips.map((c) => <button key={c} type="button" className="wg-sug">{c}</button>)}</div>
        <Input locked={locked} />
      </>
    )
  }

  return (
    <Frame cols={cols} rows={rows} name={`Makima · chat`} agent="makima">
      {rows > 1 && !body && (
        <header className="wg-h">
          <Avatar />
          <span className="wg-h-t">Makima</span>
          {state !== 'empty' && <span className="wg-h-n">{CHAT.time}</span>}
        </header>
      )}
      {content}
      <Stale state={state} time={time} />
    </Frame>
  )
}
