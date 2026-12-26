# Quickstart: conferir o Makima Desktop

## Preparo

- Windows 11 x64 limpo (computador ou máquina virtual), de preferência com dois monitores para a história 4.
- Instalador baixado da execução manual de `desktop.yml`.
- Servidor com as rotas de [auth.md](contracts/auth.md) publicadas.

## Verificações automáticas

```bash
python -m pytest tests/test_auth_desktop.py tests/test_auth_mobile.py tests/test_auth_oauth_next.py
cd webapp/frontend && npx vitest run src/native      # Node 22
cd desktop/src-tauri && cargo test                    # roda no GitHub Actions
```

## Marco 1

**História 1**
1. Instalar e abrir pelo Iniciar, sem terminal. Anotar tempo de abertura e memória.
2. Desligar a rede e abrir: tela de recuperação. Religar e tentar de novo: segue sem reinstalar.

**História 2**
1. Entrar pelo navegador, reiniciar o Windows e abrir: já conectado.
2. Cancelar um login e abrir de novo o endereço de retorno: recusado.
3. Revogar o aparelho pelo site: em até 1 minuto o programa pede login.
4. Bloquear, sair e abrir de novo: nenhum dado anterior.
5. Procurar `token`, `code=` e o e-mail nos registros do programa: nada.

**História 3**
1. Publicar duas mudanças visíveis: as duas aparecem sem reinstalar.
2. Com uma nota aberta e foco ligado, adiar e depois atualizar: texto e foco preservados.
3. Conferir as duas versões em Ajuda.
4. Criar tarefa no programa, ver no Android e desfazer no programa.
5. Repetir login e criação de tarefa no navegador comum e no Android.

**História 4**
1. Abrir Kaguya e Kurisu lado a lado e percorrer os atalhos de [ui.md](contracts/ui.md) sem mouse.
2. Desconectar um monitor: as duas janelas continuam visíveis.
3. Ctrl + Z dentro e fora de um editor.
4. Abrir de novo pelo Iniciar: a mesma janela vem à frente.

## Lista de testes no Windows

Para fazer com calma, em qualquer ordem. Cada bloco leva poucos minutos. Os itens com 🌐 só funcionam depois de publicar o site.

**1. Bloqueio (marco 1)** 🌐
- [ ] Ligar em Preferências, clicar em Bloquear agora: pede o Windows Hello e volta à mesma tela.
- [ ] Suspender o computador e voltar: está bloqueada.
- [ ] Com "ao minimizar" ligado, minimizar: está bloqueada.
- [ ] Sair da conta: pede login de novo e não mostra nada anterior.
- [ ] Desconectar o computador por outro aparelho: em até 1 minuto pede login.

**2. Janelas (marco 1)**
- [ ] Abrir sem internet: aparece a explicação. Religar: segue sozinha.
- [ ] 🌐 Ctrl + K, "Abrir em outra janela": dois agentes lado a lado.
- [ ] Com dois monitores, desligar um: as janelas voltam para a tela que ficou.
- [ ] 🌐 Ctrl + Z dentro de uma nota desfaz o texto; fora, desfaz a última ação.

**3. Bandeja (US5)**
- [ ] Fechar a janela: pergunta o que fazer. Escolher "ficar ao lado do relógio" e abrir pelo ícone.
- [ ] Botão direito no ícone, Sair: some do Gerenciador de Tarefas.
- [ ] Reiniciar o Windows: não abre sozinha. 🌐 Ligar "Abrir com o Windows" e reiniciar: abre recolhida.
- [ ] Depois de 30 minutos aberta e parada, rodar `desktop/scripts/medir.ps1` e me mandar os três números.

**4. Avisos (US7)** 🌐
- [ ] Ligar em Preferências e esperar um lembrete: chega uma vez, com "Você tem um aviso".
- [ ] Ligar "Mostrar o conteúdo", tocar em Concluir e depois em Desfazer: a tarefa volta.
- [ ] Concluir a tarefa no celular antes de tocar no aviso: nada se repete.
- [ ] Com foco ligado, só lembretes chegam. Com o Não Perturbe do Windows, nada aparece.

**5. Registrar rápido (US8)** 🌐
- [ ] Escolher o atalho em Preferências. Em outro programa, usar o atalho: abre no monitor em uso.
- [ ] "32 almoço" e Enter: salva uma vez, com Desfazer. Esc: volta ao programa anterior.
- [ ] `/diario teste`, `/foco 15`, `/buscar` e `/abrir nami`.
- [ ] Escolher um atalho que outro programa já usa: avisa e mantém o anterior.

**6. Mini janelas (US9)** 🌐
- [ ] Ctrl + K, "Foco em janela pequena": pausar e ver a pausa no celular. Retomar.
- [ ] Fechar a mini janela: o foco continua.
- [ ] Nota e conversa: fechar, abrir de novo e cair no mesmo ponto.
- [ ] Bloquear com mini janelas abertas: todas somem.

**7. Atualizar e remover (US6)**, depois de guardar a chave no GitHub
- [ ] Publicar uma versão maior: aparece o aviso com as novidades. "Depois" só volta no dia seguinte.
- [ ] Com uma nota sem salvar, atualizar: pergunta antes de reiniciar.
- [ ] Desligar a internet no meio do download: a versão atual continua.
- [ ] Em Preferências, "Voltar à versão anterior".
- [ ] Desinstalar: explica o que fica guardado, e o programa sai do início do Windows.

## Marco 3

**8. Enviar (US10)** 🌐
- [ ] Botão direito num PDF, Enviar para, Makima: mostra a prévia. Cancelar: nada aparece no Caderno.
- [ ] De novo, criar a nota e tocar em Desfazer: a nota vai para a lixeira.
- [ ] Arrastar uma imagem para a janela e colar um texto com Ctrl + V.
- [ ] "Recortar a tela", recortar e colar com Ctrl + V.
- [ ] Marcar "É assunto de saúde": a nota fica na pasta Privado e não aparece na busca geral.
- [ ] Extrato CSV: mostra a prévia da Nami, e o Desfazer retira tudo.
- [ ] Um `.exe` renomeado para `.txt` e um EPUB: são recusados, e o arquivo continua no lugar.
- [ ] Windows + R, `makima://kaguya/hoje`: abre a tela. `makima://qualquer`: só mostra a Makima.
- [ ] Bloqueada, enviar um arquivo: pede identificação e só depois mostra a prévia.
- [ ] Arrastar uma tarefa no quadro da Kaguya continua funcionando.

**9. Widgets (US11)** 🌐
- [ ] Preferências, Widgets: adicionar "Meu dia" e "Hábitos". Arrastar pelo título e mudar o tamanho.
- [ ] Reiniciar o programa: os dois voltam no mesmo lugar, sem roubar o teclado.
- [ ] Levar um para o segundo monitor e desligar o monitor: ele volta para a tela que sobrou.
- [ ] Concluir uma tarefa pelo widget e desfazer.
- [ ] Um hábito ou compromisso de saúde aparece como "Item privado" até tocar no olho.
- [ ] Desligar a internet: o widget diz de que horas são os dados.
- [ ] Bandeja, Esconder widgets. Bloquear: somem todos.
- [ ] Com dois widgets parados por 10 minutos, rodar `desktop/scripts/medir.ps1` e me mandar os números.

**10. Continuar em outro aparelho (US12)** 🌐
- [ ] No computador, abrir uma nota, Ctrl+K, "Continuar em outro aparelho", escolher o celular. No celular aparece "Continuar aqui?" e abre a mesma nota.
- [ ] O inverso, do celular para o computador.
- [ ] Recusar no destino: quem enviou é avisado, e nada muda.
- [ ] Enviar com o celular desligado: o aviso diz que ele recebe ao abrir. Desfazer cancela.
- [ ] Preferências, Aparelhos conectados: desconectar um aparelho de teste. Ele volta para a tela de login em até 1 minuto.
- [ ] Mesma nota aberta nos dois, escrever nos dois: aparece o aviso com o botão para a cópia.

**11. Voz e personagem (US13)** 🌐
- [ ] Instalação nova: nenhuma das duas aparece.
- [ ] Preferências, "Falar com a Makima". No Chat, segurar o microfone, falar e soltar: o texto cai no campo e nada é enviado.
- [ ] Durante a fala, o Windows mostra o microfone em uso perto do relógio. Ao soltar, ele some.
- [ ] Negar o microfone no Windows: aparece uma explicação.
- [ ] Preferências, "Personagem na tela". Clicar abre a conversa; arrastar muda de lugar; o X esconde.
- [ ] Vídeo em tela cheia ou apresentação: ela some e volta depois. Bloquear: some.
- [ ] Olhar a personagem e me dizer se a arte fica (T069).

**12. Rotinas e sem conexão (US14)** 🌐
- [ ] Ctrl+K, "Rotinas". Em Trabalho, cadastrar um programa pela janela do Windows e colocá-lo num passo.
- [ ] Começar: a prévia aparece antes; cada passo mostra o resultado. Parar no meio e desfazer: o foco some e a tela volta. O programa continua aberto.
- [ ] Apagar uma rotina e um programa, e desfazer os dois.
- [ ] Sem internet, criar duas tarefas, fechar e abrir o programa. Em "Ver", cancelar uma. Religar a internet duas vezes: só a outra chega, uma vez.
- [ ] Sem internet, mudar uma nota no computador e a mesma linha no celular. Religar: "Comparar" mostra as duas versões.
- [ ] Sem internet, criar algo e pedir para sair: a Makima avisa antes de apagar.

