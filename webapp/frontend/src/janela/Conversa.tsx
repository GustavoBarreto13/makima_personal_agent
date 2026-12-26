// Conversa em janela pequena: o mesmo Chat do Hub, com as mesmas conversas.

import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Messenger } from '../pages/makima/screens/Messenger'
import '../pages/makima/makima.css'
import { useOpenOut } from './Janela'
import { keepPlace, lastPlace } from './lastPlace'

const HERE = '/#conversar'
const nothing = () => {}

export function Conversa({ id }: { id?: string }) {
  const navigate = useNavigate()
  const openOut = useOpenOut()
  // Ao abrir sem dizer qual, volta à última conversa. Depois disso, "sem id" é a principal, escolhida pela pessoa.
  const [last, setLast] = useState(() => (id ? null : lastPlace('conversa')))
  useEffect(() => {
    if (last) { setLast(null); navigate(`/janela/conversa/${last}`, { replace: true }) } else keepPlace('conversa', id)
  }, [id, last, navigate])
  // O Chat troca de conversa pelo endereço do Hub; aqui isso vira o endereço desta janela.
  const go = useCallback((href: string) => {
    if (href === HERE || href.startsWith(`${HERE}/`)) navigate(`/janela/conversa${href.slice(HERE.length)}`)
    else openOut(href)
  }, [navigate, openOut])
  return last ? null : <Messenger active threadId={id} go={go} context="" clearContext={nothing} />
}
