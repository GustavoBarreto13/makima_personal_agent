; Passos extras do desinstalador do Windows (NSIS). O texto precisa ser curto: é uma caixa de mensagem.

!macro NSIS_HOOK_POSTUNINSTALL
  ; Uma atualização também desinstala a versão antiga. Nela, nada pode ser apagado.
  ${If} $UpdateMode <> 1
    ; Início com o Windows
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Makima"
    ; Credencial deste computador no cofre do Windows
    nsExec::Exec 'cmdkey "/delete:sessao.Makima Desktop"'
    Pop $0
    IfSilent +2
    MessageBox MB_OK|MB_ICONINFORMATION "A Makima foi removida e este computador não entra mais sozinho na conta.$\n$\nO que já estava salvo continua na Makima. O que ainda esperava internet só neste computador fica guardado, a menos que você tenha marcado para apagar os dados.$\n$\nPara tirar este computador da lista, abra a Makima em outro aparelho e veja Aparelhos conectados."
  ${EndIf}
!macroend
