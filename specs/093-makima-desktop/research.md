# Research: Makima Desktop

Fontes externas consultadas em 25/12/2026. O que não foi provado num Windows está marcado como **a provar**.

## R1. Base do programa

- **Decision**: Tauri 2 com WebView2.
- **Rationale**: usa o componente do próprio Windows e tem plugins para bandeja, atalho, instância única e atualização.
- **Alternatives**: Electron, que embute um navegador inteiro (reserva, se uma integração crítica falhar); PWA, que não alcança bandeja nem cofre.

## R2. Login

- **Decision**: navegador padrão, retorno em `127.0.0.1` com porta sorteada e PKCE. O Google continua falando só com o site (`/auth/callback`); o site entrega ao programa um código próprio, de uso único e 60 segundos.
- **Rationale**: o Google recusa login dentro de WebView e recomenda navegador do sistema com retorno local em programas de computador. Reaproveitar o callback do site dispensa outro cliente no Google Cloud.
- **PKCE**: o programa guarda um segredo e envia só o resumo dele. Quem interceptar o código não consegue usá-lo.
- **Alternatives**: link `makima://` (outro programa pode registrar o mesmo nome); digitar um código (mais passos).
- Fontes: [Google, apps de computador](https://developers.google.com/accounts/docs/OAuth2InstalledApp), [Google, bloqueio de WebView](https://developers.googleblog.com/2021/06/upcoming-security-changes-to-googles-oauth-2.0-authorization-endpoint.html), [RFC 8252](https://datatracker.ietf.org/doc/rfc8252/).

## R3. Sessão dentro da janela

- **Decision**: o token longo fica no Gerenciador de Credenciais. O Rust pede ao servidor um cookie de sessão ligado ao aparelho e o coloca no WebView com `set_cookie`, como `HttpOnly`.
- **Rationale**: o site continua usando cookie, sem mudança em `lib/api.ts`, e a página não lê credencial. `set_cookie` consta na [documentação do Tauri](https://docs.rs/tauri/latest/tauri/webview/struct.WebviewWindow.html).
- **Provado (T007, 26/12/2026)**: num Windows, o cookie foi gravado, ficou `HttpOnly` e `Secure` e continuou depois de fechar o programa. Precisa de data de validade. Ler cookies só fora da linha principal, ou o programa trava.
- **Alternative**: bilhete de uso único, 30 segundos, trocado por cookie numa rota do site.

## R4. Aparelhos

- **Decision**: reutilizar `mobile_devices`, com coluna `platform`, e as funções de `mobile_auth.py`.
- **Rationale**: criar, renovar, revogar e listar já existem. Hoje o cookie do site não conhece aparelho, então revogar não o derruba. O cookie do programa leva o id do aparelho e `require_user` confere se está ativo. O cache atual é de 60 segundos, o que atende "até 1 minuto".
- **Alternative**: tabela só do Desktop, que duplicaria regras de segurança.

## R5. Ponte entre site e Windows

- **Decision**: dois arquivos de permissão. `local.json` para as telas locais e `site.json` só para o endereço exato da Makima, com comandos listados em [bridge.md](contracts/bridge.md). Declarar os comandos com `AppManifest::commands` no `build.rs`.
- **Rationale**: por padrão o Tauri só atende código local, e o acesso remoto é aberto por endereço. Porém comandos próprios ficam liberados a todas as janelas se não forem declarados.
- Fonte: [Tauri, capabilities](https://v2.tauri.app/security/capabilities/).

## R6. Site publicado e atualização

- **Decision**: carregar por HTTPS e manter o aviso da PWA. Acrescentar versão do site no build e uma trava que adia a recarga quando há rascunho ou foco.
- **Observação**: `capacitor.config.ts` mostra que o Android embute o site no APK. Portanto a publicação do site chega sozinha ao Desktop, mas não ao Android. Fica fora desta spec.

## R7. Compilação

- **Decision**: GitHub Actions em `windows-latest`, instalador NSIS, só por acionamento manual no marco 1.
- **Rationale**: o VPS é Linux. O manual evita gasto a cada envio, na linha do CI de testes desligado.

## R8. Atualizador (US6)

- **Decision**: plugin oficial, que exige assinatura própria dos pacotes. O certificado do Windows é outra coisa, paga, e fica para decisão na US6.
- **Recuperação**: a comparação de versão pode ser configurada para aceitar uma anterior.
- Fonte: [Tauri, updater](https://v2.tauri.app/plugin/updater/).

## R9. Botões nos avisos (US7)

- **Decision**: a interface de avisos do próprio Windows (`ToastNotification`), pelo pacote `windows`, que o programa já usa no Windows Hello.
- **Rationale**: a documentação do plugin oficial não deixa claro o suporte a botões no Windows, e assim não entra dependência nova.
- **Limite**: clicar num aviso antigo, com o programa fechado, só o abre.
- **A conferir**: os botões e o Desfazer, num Windows. Até lá, T042 fica aberta.

## R11. Voz (US13)

- **Decision**: o reconhecedor do Windows (`SpeechRecognizer`, ditado em português), ligado só com o botão pressionado.
- **Rationale**: não entra dependência nem chave nova. O ditado exige o "Reconhecimento de fala online" ligado em Configurações, Privacidade, Fala; sem ele, o Windows devolve o erro `0x80045509`, e a tela explica o que ligar.
- **Privacidade**: o ditado é online, então a fala pode sair do computador para a Microsoft. A regra do projeto proíbe saúde em serviço externo: por isso vem desligado e com aviso.
- **Alternative**: reconhecimento no próprio computador (Whisper), sem saída de áudio, mas com centenas de MB de modelo. É o caminho se a voz virar hábito.
- **A conferir**: português, microfone negado e soltar rápido, num Windows.
- Fonte: [Microsoft, reconhecimento de fala](https://learn.microsoft.com/en-us/windows/uwp/ui-input/speech-recognition).

## R12. Arte da personagem (US13, T069: decisão do usuário)

| Formato | Consumo parado | Licença | Acessibilidade |
|---|---|---|---|
| **Imagem parada com reação ao passar o mouse** (em uso) | nenhum | a mesma do retrato que o site já usa | respeita movimento reduzido sem esforço |
| Animação curta (WebP ou Lottie) | baixo, se só tocar ao interagir | precisa de arte nova, própria ou encomendada | precisa de versão parada |
| Live2D | contínuo | o SDK dispensa pagamento de indivíduos e empresas pequenas, com regras próprias; o modelo é outra licença | precisa de versão parada |

O retrato é de uma personagem de obra de terceiros. Serve para uso pessoal; distribuir o programa a outras pessoas pediria arte própria. Fonte: [Live2D, licença do SDK](https://www.live2d.com/en/sdk/license/).

## R10. Desbloqueio

- **Decision**: Windows Hello, pelo pedido do próprio Windows (`UserConsentVerifier`). O navegador só entra quando o computador não tem Hello.
- **Rationale**: no navegador o Google costuma já estar conectado, então qualquer pessoa naquela conta do Windows passaria. Oferecer os dois rebaixaria a proteção de quem tem Hello.
- **Limite**: o bloqueio esconde a tela. Não substitui a senha do Windows nem protege de quem já controla a conta do Windows.
- **A conferir**: Hello real, suspender e minimizar, num Windows.
