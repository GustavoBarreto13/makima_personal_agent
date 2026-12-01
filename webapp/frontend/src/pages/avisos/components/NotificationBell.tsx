// Sino de avisos na topbar de TODA página (entra pelo ShellExtrasProvider em App.tsx): contador de não lidas
// e atalho para a Central de Avisos.

import { useNavigate } from 'react-router-dom'
import { Badge, IconButton } from '../../../design'
import { useUnreadCount } from '../useUnreadCount'

export function NotificationBell() {
  const navigate = useNavigate()
  const { total } = useUnreadCount()
  const label = total > 0 ? `Avisos: ${total} não ${total === 1 ? 'lido' : 'lidos'}` : 'Avisos'
  return (
    <span className="av-bell">
      <IconButton icon="bell" label={label} onClick={() => navigate('/avisos')} />
      <Badge count={total} className="av-bell-badge" />
    </span>
  )
}
