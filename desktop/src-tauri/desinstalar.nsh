; Passos extras do instalador e do desinstalador do Windows (NSIS).
; O texto da caixa de mensagem precisa ser curto.

!macro NSIS_HOOK_POSTINSTALL
  ; "Enviar para > Makima", no botão direito dos arquivos
  CreateShortcut "$SENDTO\Makima.lnk" "$INSTDIR\${MAINBINARYNAME}.exe" "--enviar"
  ; Links makima:// abrem o programa. O programa confere cada link antes de usar.
  WriteRegStr HKCU "Software\Classes\makima" "" "URL:Makima"
  WriteRegStr HKCU "Software\Classes\makima" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\makima\shell\open\command" "" '"$INSTDIR\${MAINBINARYNAME}.exe" "%1"'
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ; Uma atualização também desinstala a versão antiga. Nela, nada pode ser apagado.
  ${If} $UpdateMode <> 1
    ; Início com o Windows
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Makima"
    ; "Enviar para" e links makima://
    Delete "$SENDTO\Makima.lnk"
    DeleteRegKey HKCU "Software\Classes\makima"
    ; Credencial deste computador no cofre do Windows
    nsExec::Exec 'cmdkey "/delete:sessao.Makima Desktop"'
    Pop $0
    IfSilent +2
    MessageBox MB_OK|MB_ICONINFORMATION "A Makima foi removida e este computador não entra mais sozinho na conta.$\n$\nO que já estava salvo continua na Makima. O que ainda esperava internet só neste computador fica guardado, a menos que você tenha marcado para apagar os dados.$\n$\nPara tirar este computador da lista, abra a Makima em outro aparelho e veja Aparelhos conectados."
  ${EndIf}
!macroend
