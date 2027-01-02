# Changelog

Formato [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem
[SemVer](https://semver.org/lang/pt-BR/) (0.x = ainda sem promessa de estabilidade).
O status detalhado das specs vive no [ROADMAP.md](ROADMAP.md).

- **MINOR** (`0.N.0`): só quando uma spec fica completa.
- **PATCH** (`0.N.x`): todo o resto (parte de spec, melhoria, correção).

As versões 0.1.0–0.61.0 foram marcadas retroativamente sobre o histórico da `master`.

## [Unreleased]

### Added
- **Metas que combinam com os seus valores (spec 113):** você escreve a meta do seu jeito, e a Kaguya só pergunta o que pode ficar mais claro e mostra ao lado o que você escreveu na Violet. Se quiser, toque para comparar com IA ou testar antes com um experimento pequeno. Cada meta pode ter um mínimo para a semana ruim, e o mínimo conta igual.
- **Ver como foi um experimento:** no fim, a Kaguya mostra quantas vezes você fez, como se sentiu e algo a observar. Você escolhe Continuar, Mudar ou Deixar ir, e escrever é opcional. Tudo tem Desfazer.
- **Salário no quinto dia útil (Nami):** no começo e em Recorrentes, escolha Dia fixo ou Dia útil. A data muda sozinha a cada mês, contando o sábado e pulando domingo e feriado nacional. Editar um recorrente agora tem Desfazer.
- **Importar fatura em Excel, PDF ou foto (Nami):** além de CSV e OFX. A Nami confere a soma com o total da fatura e, quando a leitura comum não basta, a IA lê. Parcelas das próximas faturas ficam de fora, e tudo continua passando por Pra conferir. Os pagamentos da fatura também entram: saem da conta e abatem o cartão, sem contar como gasto e sem repetir.
- **Widgets de todos os agentes (spec 098):** escreva, conclua e veja o dia direto na tela inicial. Captura rápida, tarefas, agenda e Maomao são os principais; cada widget guarda os próprios filtros e nunca mostra diário ou saúde.
- **Receber de outros apps (spec 099):** compartilhe um link, texto, foto ou PDF com a Makima e escolha para onde vai, com um destino sugerido. O que ficar para depois espera em Guardados.
- **Câmera e galeria:** leia recibo, código de livro e documento, e mande fotos da galeria para o diário, as notas, o Chat e a Maomao. Saúde nunca passa pelo leitor do Google.
- **Exportar:** salve na galeria, em arquivo ou PDF, ou compartilhe.
- **Código próprio da Makima (spec 100):** PIN, padrão ou senha diferente do celular, com digital se quiser, para o app todo ou só para alguns agentes. Esqueceu? Outro aparelho conectado libera um novo.
- **Avisos que se resolvem sozinhos:** concluir num aparelho tira o aviso dos outros. Cada aparelho escolhe o que recebe e pode ficar em silêncio por um tempo. Foco começa pelo próprio aviso, com cronômetro.
- **Modos do Hoje (spec 101):** Meu dia, Trabalho, Estudos, Lazer, Viagem e Baixa energia, e até três seus. Lazer sugere no máximo três opções, pelo tempo que você tem.
- **Tudo sem internet no app (spec 102):** leia, busque e registre em todos os agentes, inclusive diário e Maomao, com a cópia criptografada no celular. Se algo mudou em dois aparelhos, você escolhe qual fica.
- **Continuar de onde parou (spec 103):** a nota ou a conversa oferece voltar ao ponto do outro aparelho, sem mover a tela sozinha. Dá para mandar link, texto ou arquivo, e escolher avisar só no aparelho em uso.
- **Calendário em cartões (spec 109):** uma visão nova na Kaguya, ao lado de Dia, Semana e Mês, com letra maior e o título inteiro. Arraste para mudar de dia, crie e conclua ali mesmo, com Desfazer. Tem abas Sem data e Todas, um menu Propriedades e, no celular, o mês com a lista do dia.
- **Filtros ao lado da lista, em todos os agentes (spec 110):** o botão Filtros abre um painel à direita; no celular, uma folha. Cada opção diz quantos itens traria, o que está ligado aparece na linha com um x, e Limpar tem Desfazer. Vale para Kaguya, Nami, Violet, Komi, Kurisu, Akane, Marin, Mai, Frieren, Futaba, Yato, Maomao e Avisos.
- **Timer visual do foco (spec 111):** um disco de 60 minutos em arco-íris, em que a cor que sobra é o tempo que falta; a pausa é verde. No fim do foco e no fim da pausa toca o sinal de escola japonesa, no site, no computador e no celular. Dá para usar uma cor só, trocar pelo seu som ou desligar.
- **Relógio do foco na tela inteira:** toque no botão **Foco**, no alto do Hoje, ou no relógio do topo de qualquer tela, e o disco abre gigante, com o tempo em números enormes. Gire o disco com o dedo ou o mouse até o tempo que quiser (de 1 minuto a 3 horas), ou toque em 15, 25 ou 50 minutos, e comece ali mesmo. Ele abre no último tempo que você usou naquele aparelho. Com o foco correndo, girar muda quanto falta, com Desfazer. A tela não apaga enquanto o foco corre, e nas outras telas o topo mostra quanto falta.
- **Cronômetro (foco):** na tela do relógio, troque de Timer para Cronômetro e o tempo sobe, para você saber quanto leva nas coisas. Escreva o que vai fazer, se quiser: ao concluir, ele mostra quanto levou, e da próxima vez diz quanto você costuma levar. Sem som e sem hora para acabar; Descartar não conta nada. Aparece também no Hoje, no aviso e no widget do celular.
- **Travar o celular no foco (spec 112):** ao começar um foco no app Android, ligue "Travar o celular". A Makima fica fixa e acesa na tela, com o disco grande e a árvore crescendo. Se sair, você tem 15 segundos para voltar; depois disso o foco para, com Desfazer. Pausar, apagar a tela e atender ligação não custam nada, e no fim o celular se solta sozinho.
- **Salvar filtro (Kaguya):** o que você montou na Lista, no Quadro, na Matriz ou no Calendário vira um filtro da barra lateral.
- **Lugar para experimentos (spec 104):** em Preferências, um por vez e por 14 dias. Ainda sem nenhum ligado.
- **Ajuda para preencher os Valores (Violet):** cada uma das 12 áreas agora diz o que entra, o que não entra, uma pergunta fácil para começar e exemplos de frase. As notas explicam o que é 1 e o que é 10, e o que conta como ação. O diagnóstico, as frases de direção e as ações também ganharam dicas, com um exemplo para o dia difícil.
- **Atalhos nos cartões de Apps:** até dois botões em cada agente, para abrir direto o que você mais usa. Flashcards e Nota na Kurisu, Registro emocional e Não ditos na Violet, Tarefa e Hábitos na Kaguya. Em Frieren, Akane, Marin, Mai e Futaba são sempre Adicionar e Logar.
- **Apagar baralho (Flashcards):** a opção que faltava, no menu ⋯ de cada baralho. Antes de apagar, a Kurisu diz quantos cards e baralhos de dentro vão junto; o Desfazer traz tudo de volta.
- **Adicionar filme no Quero ver (Akane):** o botão que faltava. Busque o título, toque no filme e ele entra na lista, com Desfazer. Aparece também com a lista vazia e no Ctrl+K. Filme que você já guardou ou já viu não duplica: abre a ficha dele.

### Changed
- **Metas sem cobrança:** saíram "atrasada", "não atingida" e a porcentagem de aderência. Excluir uma meta agora tem Desfazer.
- **Foco:** quem chega ao fim do tempo já ganha a árvore, sem precisar tocar em Concluir. O hábito ligado ao foco também é marcado.
- **Formulários no celular (spec 105):** o essencial primeiro e o resto em "Mais detalhes", com salvar perto do polegar.
- **Hábito "Fechar o dia na Maomao" se marca sozinho:** conta quando há uma refeição registrada ("não comi" também vale) e você respondeu estresse ou cansaço. O lembrete de qualquer hábito automático não toca mais se ele já foi cumprido.
- **Mai refeita (spec 106):** "Vi T2 E4" com um toque, linha rápida, favoritas e Desfazer em tudo.
- **Yato refeito (spec 107):** em viagem, a próxima atividade aparece com o mapa e o gasto em uma linha. Lugares podem ficar sem dia, e encolher as datas pergunta antes.

### Removed
- **Nota diária do Caderno:** saiu do menu, do Início, da busca de comandos e dos bots. "Anota aí" agora cria uma nota comum. As notas diárias que já existiam continuam no lugar.

### Fixed
- **Saúde fica na Makima:** a área de saúde dos Valores não entra mais no texto que vai para a IA no Conselho do Dia, na Revisão da semana, no resumo da manhã e no chat.
- **Avaliação dos Valores (Violet):** a dica "isso parece um objetivo" não aparece mais por causa de palavras comuns como "conseguir". Fechar a página não faz mais voltar ao começo: ela abre onde você parou. No celular, os botões não cobrem mais o texto, e no monitor grande a tela usa o espaço todo.
- **Calendário cortado no topo da Violet:** ao escolher o dia, só aparecia uma fatia do calendário. Agora ele abre inteiro, e o menu da fonte também.
- **Compra internacional repetida (Nami):** o recibo do e-mail e a linha da fatura têm valores um pouco diferentes, e a mesma compra entrava duas vezes. Agora ela conta uma vez, com o valor que o banco cobrou. Sem a linha de IOF, a Nami pergunta.
- **Limite do cartão e parcelas da fatura (Nami):** uma compra "4 de 6" importada agora traz também a 5 e a 6, sem repetir na fatura seguinte. O limite disponível desconta as parcelas que ainda vão ser cobradas, como no banco.
- **Foco no celular:** pausado, o widget e o aviso somavam a pausa ao tempo que faltava. O aviso do fim do foco saía sem som.
- **Filtros da Kaguya:** as regras avançadas não se perdem ao fechar nem ao sair da tela; "Só no Meu Dia" traz só o de hoje; Quadro e Calendário dizem quais filtros estão ligados; as contagens não misturam subtarefas com tarefas; e o filtro de Lista não some mais ao voltar para a tela.
- **Avisos:** filtrar por agente não esconde mais o que está esperando você daquele agente.
- **Mudar a data leva o horário reservado junto** (Kaguya): no Mês do Calendário, nos atalhos das listas, no Eisenhower, em "Adiar", pelos bots e nos experimentos. Hora e duração ficam iguais. Antes só a data mudava e a tarefa ficava no dia antigo do calendário. Tirar a data também tira o horário, com Desfazer.
- **Lembrete da Kaguya:** "Amanhã" e "Adiar 1h" agora mudam também a data da tarefa, quando ela era do mesmo dia do horário.
- **Hermes volta a responder:** o modelo principal agora é o da OpenAI (`gpt-6.1-terra`), pela assinatura do ChatGPT. Os resumos automáticos também passam a usar ele.
- **Busca da Kurisu acha a entrada certa:** um trecho que só repetia as palavras, ou que era apenas mais novo, passava na frente do mais parecido. Agora todos são comparados pela mesma medida, e a data só desempata resultados quase iguais.
- **Futaba marca o dia certo:** o que você jogou à noite aparecia no dia seguinte, quando a sincronização rodava. Agora vale o dia em que a partida começou, na Steam e na Xbox.
- **Uma revisão da semana só:** a Violet manda apenas a nova, escrita pelo Hermes. A antiga parou de sair.
- **Akane conta igual ao Letterboxd:** o filme que você registrava na Akane entrava de novo quando a sincronização rodava. Agora mesmo filme no mesmo dia é uma sessão só, e o que você escreveu fica. Filme visto sai do Quero ver, "Revistos" segue a sua marca do Letterboxd, e corrigir a data lá muda a data aqui.
- **Filmes trocados na importação (Akane):** remakes e continuações de mesmo nome não se misturam mais ("Parte 2" virava "Parte 1"). A importação também traz os corações e a data em que cada filme entrou no Quero ver.
- **Início da Akane:** o cartão do ano mostra as sessões e, ao lado, os filmes novos (vistos pela primeira vez).
- **Meta de filmes (Akane):** ao passar da meta, o cartão do Início diz "batida" em vez de "faltam 0".
- **Desfazer em toda ação da Akane, Marin, Frieren e Futaba:** editar, dar nota, curtir, reler, mexer em listas e vitrine, excluir. O aviso devolve tudo exatamente como estava, e cancelar rewatch ou releitura não pergunta mais antes. Se algo mudou depois, ele avisa e não apaga a mudança nova. No chat, dá para pedir de volta um anime, livro ou jogo excluído.
- **Ordem dos rankings (Akane e Marin):** adicionar à lista um título que já estava nela apagava a posição dele. Agora ela fica.
- **Desfazer no Hoje:** "Episódio marcado" e "Leitura registrada" devolvem também a situação e as datas. Sem internet, desfazer uma leitura cancela o envio.
- **Texto desfeito não volta pelo Caderno (Akane, Marin, Mai, Frieren e Futaba):** ao desfazer uma sessão com texto, ele sai também da nota.
- **Desfazer na Akane volta tudo:** desfazer uma sessão devolve o filme ao Quero ver, com a nota e o coração de antes, e nunca apaga um filme que já era seu. Excluir uma sessão e desfazer traz a mesma, com as pessoas e a ordem do dia.
- **Letterboxd respeita o que você mudou (Akane):** a data que você corrigiu não volta atrás, e a sessão que você apagou não reaparece.
- **Registrar um filme visto há anos (Akane)** não troca mais o "visto por último" nem a nota atual.
- **Etiquetas da Akane:** as que você escreve ao registrar agora aparecem na tela Etiquetas, no filtro e na ficha do filme.
- **Minutos da Futaba:** os que você digita à mão não somem mais ao registrar, editar ou excluir uma sessão.
- **Editar jogo (Futaba):** salvar volta a funcionar depois de enviar a capa pelo aparelho. Se um campo escondido tem erro, a parte dele abre sozinha.
- **Lembrete de jogo pelo chat (Futaba)** volta a criar a tarefa na Kaguya. Excluir um link do Cofre agora tem Desfazer.
- **Anime ou série removidos podem voltar (Marin e Mai):** adicionar de novo dava erro. Agora voltam com o histórico, a nota e a situação que tinham.
- **Desfazer episódio de anime completo (Marin):** o anime volta a completo, em vez de ficar em "Reassistindo" com zero episódios. Desfazer a remoção devolve também as listas e o MyAnimeList.
- **Sincronização com o MyAnimeList (Marin):** se ele parar de responder no meio, a tela avisa e a próxima sincronização pega o que faltou.
- **Episódio que já estreou (Mai):** deixa de aparecer como "Ainda não saiu". As séries que você está vendo se atualizam sozinhas toda madrugada.
- **Temporada nova de série já reassistida (Mai):** registrar um episódio avança para o próximo, em vez de ficar preso no primeiro.
- **Progresso da Mai não conta em dobro** quando você marca a temporada e depois registra a sessão.
- **Leitura no livro certo (Frieren):** registrar em "Duna" podia gravar em "Duna: Messias". Agora vale sempre o livro que você abriu.
- **Registrar leitura em livro já lido (Frieren)** começa do início, em vez de gravar uma releitura inteira sem querer.
- **Marcar como lido (Frieren)** pede o dia em que terminou, e o livro passa a contar na meta. Mangá do MyAnimeList sem data de término não ganha mais uma inventada.
- **Desfazer na Frieren** devolve o livro como era: situação, datas, nota e releitura, também pelo Registrar.
- **"Li até a 80" durante uma releitura (Frieren, pelo chat)** continua a mesma releitura, em vez de abrir outra.

## [0.85.0] - 2026-12-26

### Added
- **Próxima ação sai do Backlog sozinha:** ao marcar uma tarefa como próxima ação, ela vai do Backlog para To Do, com Desfazer. Quem está em outra coluna não muda.
- **Makima Desktop, marco 3 (spec 093), ainda sem teste no Windows:** tudo o que muda o computador vem desligado.
- **Enviar para a Makima:** arquivo pelo menu do Windows, recorte da tela e links `makima://`, sempre com prévia antes de guardar.
- **Widgets na área de trabalho:** dia, agenda, foco e hábitos, em cartões que deixam ver o papel de parede (programa 0.3.1), com a transparência que você escolher. O Meu dia tem campo para adicionar tarefa, e a agenda mostra os próximos dias recolhidos. Cada tarefa traz lista, prioridade e etiquetas, e cada widget guarda os próprios filtros: data, lista, prioridade, etiqueta, trabalho ou pessoal e filtro salvo. Itens privados ficam escondidos até você pedir.
- **Continuar em outro aparelho:** mande a tela aberta para o celular ou o computador, que pergunta antes de abrir. Em Preferências, a lista de aparelhos conectados permite desconectar um deles.
- **Falar com a Makima e personagem na tela:** segure o botão para falar e revise o texto antes de enviar. Quem transcreve é o Windows, pelo serviço da Microsoft.
- **Rotinas:** Trabalho, Estudo e Encerrar o dia, ou as suas, com prévia, resultado de cada passo e Desfazer.
- **Envios guardados:** veja, cancele ou repita o que espera a internet. Se uma nota mudou em dois aparelhos, compare as versões. Sair da conta avisa antes de apagar.
- **Makima Desktop, marco 2 (spec 093), ainda sem teste no Windows:** ícone ao lado do relógio, início com o Windows, avisos com botões e Desfazer, atualização pelo próprio programa e volta à versão anterior. Tudo o que muda o computador vem desligado.
- **Registrar rápido no Windows:** um atalho abre o campo por cima de qualquer programa, e Esc devolve você para onde estava.
- **Mini janelas:** foco, nota e conversa em janelas pequenas que ficam por cima das outras.
- **Comandos no Registrar:** `/diario`, `/foco 15`, `/buscar`, `/abrir`, "li até a página 152", "joguei duas horas de…" e "quero assistir…", com Desfazer. Dois pedidos na mesma linha são salvos um de cada vez.
- **Pausar o foco:** pausa e retoma no site e no programa, com a mesma sessão. Concluir e desistir agora têm Desfazer: o foco volta de onde parou.
- **Janelas e atalhos no Makima Desktop:** cada agente pode abrir em janela própria, e a tela não recarrega enquanto houver texto por salvar ou foco em andamento.
- **Bloqueio no Makima Desktop (spec 093):** em Preferências, desligado por padrão. Ligado, esconde a Makima ao abrir, ao suspender, depois de 15 minutos parado ou pelo botão, e ao minimizar se você quiser. Abre de novo com o Windows Hello, sem perder o que estava na tela.
- **Makima Desktop, em teste (spec 093):** programa para Windows que abre a Makima numa janela própria. O login acontece no navegador, a sessão fica no cofre do Windows e sair desconecta o computador. Sem internet, ele explica o motivo e tenta de novo quando a conexão volta.
- **Registrar de qualquer tela (spec 097, Entrega 1):** na barra de baixo do celular e ao lado do sino no computador (Mai e Yato, só no celular por enquanto). Escreva "32 almoço", confira a prévia e salve; serve para gasto, receita, tarefa e nota, com o atalho do agente aberto em primeiro.
- **Recentes do Registrar:** os últimos 30 dias, com Editar, Desfazer e Refazer. Se o item mudou depois, a Makima mostra antes de mexer.
- **Rascunho e falta de internet:** o texto não se perde ao fechar, trocar de agente ou recarregar, e o que ainda não foi enviado pode ser cancelado.

- **Barra nova no celular (spec 097, Entrega 2):** Hoje, Buscar, Chat e Apps, iguais em todos os agentes, com o Registrar no canto do polegar. As seções de cada agente ficam numa faixa no topo.
- **Apps:** todos os agentes por grupo, em grade ou lista, com busca por nome, assunto ou ação ("despesa" acha Gasto). Tocar num agente volta para onde você parou.
- **Página inicial:** escolha em Preferências qual tela abre com o app.
- **Rascunho de tarefa e de lançamento:** o que ficou pela metade é oferecido de volta ao abrir o formulário.

- **Hoje mais curto (spec 097, Entrega 3):** uma linha do dia com um primeiro passo e no máximo três tarefas; o resto fica recolhido. Começar 15 min, Dividir, Trocar, Adiar e concluir na própria tela, com Desfazer.
- **Dia leve:** mostra só duas tarefas, começando pela mais fácil. Vale só para aquele dia e não muda nenhuma tarefa.
- **Quando quiser:** marca o próximo episódio ou a página do livro sem sair do Hoje, e inclui foco e viagem em curso.
- **Organizar o Hoje:** ordenar, recolher, ocultar e restaurar blocos.

- **Buscar em tudo (spec 097, Entrega 4):** na barra do celular, em qualquer tela, com o campo perto do polegar. Agora acha também notas, cadernos, viagens, listas, baralhos, contas e jogos, com filtro por agente, tipo e período. Diário e saúde ficam de fora.
- **Ações na busca:** "despesa" oferece Registrar gasto e Abrir Orçamentos, e qualquer texto pode virar tarefa.
- **Buscas recentes:** ficam só no aparelho; dá para limpar e desligar.
- **Fixados:** livro, viagem, pessoa, caderno, lista, conta e outros itens ficam à mão no Hoje e em Apps, com Desfazer.

### Changed
- **Hoje:** os retratos dos agentes ficam só em Apps, os números começam recolhidos, e a tela não conta mais tarefas atrasadas. Conta com cara de saúde aparece como "Uma conta".
- **Celular:** o botão "+" flutuante e o "Mais" da barra saíram. Em Avisos, "Marcar tudo como lido" foi para o topo.
- **Voltar:** a lista reaparece na mesma altura, e o Hoje mostra "Atualizado às" quando não consegue atualizar.
- **Registro rápido:** pergunta só o que falta, sugere a última conta usada e nunca oferece o Chat para assunto de saúde.
- **Kaguya e Komi no celular:** o seletor Tudo, Pessoal e Trabalho virou um botão, e o título deixa de ficar espremido.

### Fixed
- **Kaguya:** concluir um foco ligado a um hábito dava erro; agora conclui e marca o hábito.
- **Kaguya:** desfazer a conclusão em massa reabre também as subtarefas fechadas junto e devolve a tarefa à coluna de antes.
- **Violet:** o atalho para escrever um novo momento abre o campo já pronto para digitar.
- **Celular:** o aviso "Sem conexão" não cobre mais a barra de baixo nem o botão Salvar.

## [0.84.2] - 2026-12-25

### Added
- **Nami, Metas (spec 092, US 5):** juntar, comprar ou quitar uma dívida, com quanto separar por semana e se cabe. "Separei" não vira gasto, e "Usei o dinheiro da meta" lança a compra e tira da meta de uma vez. Dá para criar a meta a partir de uma viagem da Yato.
- **Nami, e-mail e boletos (spec 092, US 2 e 11):** gastos do e-mail entram no digest sem duplicar o que o banco já avisou; conta que chega muda só o valor do mês; boleto vira proposta de lembrete na Kaguya, com o PDF guardado. Boleto de saúde, ou em dúvida, não sai da Makima.
- **Nami, importar fatura e extrato (spec 092, US 9):** CSV e OFX do Nubank e do Itaú, com prévia e Desfazer do arquivo inteiro. O aviso do Itaú também é lido, ainda sem um texto real para confirmar.
- **Nami, Minhas regras (spec 092, US 12 a 14):** folga, ritmo, gastos protegidos e instruções de conversa valem no app, no Hermes e no claude.ai. O Hermes conduz o plano de dívidas, e a base de conhecimento traz dicas com fonte e no máximo uma sugestão por semana.
- **Nami, guia de uso (spec 092, US 8):** passeio curto na primeira vez, "Como funciona" em cada parte, palavras como "fatura" e "fechamento" explicadas num toque, e o guia escrito refeito.
- **Nami, celular (spec 092, US 1 e 7):** aviso da semana no horário escolhido, "Pagou a luz?" com Paguei e Ainda não, widget com o livre da semana e leitor de notificações do Nubank e do Itaú, que substitui o MacroDroid (pede a versão nova do app).

### Changed
- **Nami, "livre" com metas (spec 092):** o que está reservado para as metas da semana sai do livre da semana e do mês.
- **Avisos de conta (spec 092):** no máximo 2 por vencimento; "Ainda não" encerra.
- **Saúde fica na Makima:** o Hermes recebe só a contagem dos e-mails de saúde, que também não vão mais ao Gemini, e os avisos no celular e no Telegram saem sem o nome da farmácia, do convênio ou da clínica. No app, tudo continua visível.

### Fixed
- **Kaguya:** concluir de novo uma tarefa de pagamento já paga não lança o gasto em dobro.
- **Nami, Desfazer do plano de dívidas:** desfazer em qualquer ordem, com regras mudadas no meio, sempre volta ao valor certo.
- **Kurisu, busca:** o manual da Makima não passa mais na frente das aulas, e a indexação deixa de travar a busca por significado.
- **Celular:** o aviso de Desfazer não cobre mais o botão "+".

## [0.84.1] - 2026-12-25

### Added
- **Nami, "Minhas dívidas" (spec 092, US 10):** cartões, empréstimos e dívidas com pessoas numa tela só, com total, valor por mês e custo estimado do atraso; plano de quitação em 3 ritmos, "Este mês só o mínimo", comparação de renegociação e Desfazer em tudo. Parcelas e a parte do mês já saem do "livre".

### Changed
- **Nami sem bronca (spec 092, US 6):** mensagens em todos os canais dizem o fato e um passo pequeno, sem ironia nem cobrança.

### Fixed
- **Nami, extrato (spec 092):** apagar o pagamento de uma parcela, de um extra ou de uma dívida com pessoa devolve também o saldo da dívida.

## [0.84.0] - 2026-12-24

### Changed
- **Nami, "Livre esta semana" (spec 092):** o Início destaca quanto dá para gastar na semana e por dia, com opção de ver o mês; no mês estourado mostra quanto passou, sem prometer recuperação. Menu enxuto (Início, Lançamentos, Cartões e Mais); o card da Nami na tela da Makima mostra o mesmo número no lugar da nota de 0 a 100.

## [0.83.0] - 2026-12-24

### Added
- **Nami sem esforço, primeira parte (spec 092):** o aviso de compra do Nubank vira pendência em "Pra conferir" (nada é lançado sem "Tá certo"); começo em 3 passos; "Recomeçar de hoje"; Início com próximo vencimento e Desfazer por 10 min. `/api/hooks/banco` passa a ser lido pela própria Nami, sem passar pelo Hermes.
- **Nami, aviso de compra no celular (spec 092):** notificação com "Tá certo", "Ignorar" e "Desfazer" (pede a versão nova do app); a rota `banco` do Hermes saiu do repositório.

### Fixed
- **Nami, estorno (spec 092):** estorno confirmado no cartão volta para o "livre". Se for de uma compra parcelada, a Nami pergunta e, com "É essa", cancela as parcelas que faltam e devolve só o já cobrado, com Desfazer.
- **Nami, "Pra conferir" (spec 092):** qualquer categoria antes de confirmar; possível repetido pode ser corrigido; "Entrada" só oferece contas; aviso ignorado antes do "Paguei" não conta a despesa em dobro; nada aparece "Atrasada" por vencimento anterior ao começo.

## [0.82.0] - 2026-12-23

### Added
- **Desfazer na organização do Caderno (spec 090):** criar, renomear, mover, fixar, lixeira, pastas, ordem, espaço, linkar, aceitar IA, restaurar versão, ligar a item e editar propriedade continuam desfazíveis depois de recarregar (30 dias). Tabelas novas `kurisu_undo`/`kurisu_undo_texts` (schema v13, sem migração de dados).

### Changed
- **Caderno da Kurisu redesenhado (spec 090):** árvore única de pastas e arquivos (com Busca e Tags) no lugar da coluna de lista, várias notas em abas que guardam cursor, rolagem e histórico, superfície contínua de escrita com novo padrão de entrelinha 1,5 (preferências já gravadas são mantidas), propriedades editáveis acima do texto sem reescrever o YAML, e painel direito com Sumário, Conexões e Kurisu. Desenhos ganham nome editável e abrem também os compactados pelo plugin Excalidraw.

### Fixed
- **Caderno — link vazio:** abrir uma nota com `[[]]`, `[[Nota|]]` ou `[](endereço)` não derruba mais a tela, e o link só com espaço não some mais do texto.
- **Caderno — quebras de linha do Windows:** editar uma nota CRLF, ou com as duas quebras, muda só as linhas editadas; criar link em várias linhas e inserir modelo não falham mais nessas notas. No espelho com o Obsidian, o arquivo mantém as quebras dele (e o BOM): editar uma linha muda só ela no Git, e diferença só de quebra não gera commit nem conflito.
- **Caderno — espelho Git:** mover notas não cobre nem apaga mais arquivo do vault quando dois arquivos disputam o mesmo nome (ficam os dois, um com `(2)`), e a nota não vai mais para a lixeira por engano. Um arquivo que não é UTF-8 não para mais a sincronização. Nota restaurada da lixeira depois de uma sincronização interrompida não recebe mais o texto de outra (coluna nova `kurisu_git_state.pending`).
- **Caderno — Ctrl+Z nas propriedades:** criar a primeira propriedade de uma nota sem cabeçalho recém-aberta agora pode ser desfeito também pelo teclado.
- **Caderno — mover pasta:** a nota que citava várias notas da pasta pelo caminho agora tem todos os links atualizados (antes, só o primeiro); mover e desfazer pastas grandes ficou cerca de 10 vezes mais rápido. O grafo de uma tag inclui as subtags.
- **Caderno — integridade:** envio atrasado de texto ou desenho antigo vira cópia em vez de sobrescrever; imagem de desenho que não subiu não se perde; corrigidas falhas na edição de frontmatter.


## [0.81.0] - 2026-12-22

### Added
- **Flashcards — tela inicial clara e cards por baralho:** o topo diz quantos cards há para hoje, com um botão Revisar; nova lista de cards de cada baralho com interruptor Ativo, filtro, busca e ações em lote (Shift + clique, Ctrl+A, segurar no celular), tudo com um só Desfazer; ações do card explicadas em uma frase; o card volta a inclinar com o mouse sobre o texto.

### Changed
- **Flashcards — uma tela só de cards, no modelo do navegador do Anki:** "Cards" do baralho e "Buscar cards" viram a mesma tela, com filtros em árvore, tabela de colunas à escolha, card aberto ao lado em tela larga, termos `card:` e `note:` e **Mover → Novo subbaralho** com Desfazer. Reimportar com "Atualizar" recupera a data de criação original do Anki. Substitui a lista por baralho citada acima.
- **`makima-check affected`** é o gate novo de desenvolvimento: roda os guardrails e só os testes afetados pelo diff, e confere os tipos (`tsc -b`) quando há TypeScript alterado.


## [0.80.0] - 2026-12-22

### Added
- **Violet — carta para mim no futuro:** no compositor, "Pra mim no futuro" (1 mês, 6 meses, 1 ano ou outra data). Lacrada, o texto fica escondido até o dia; às 08:00 desse dia chega um aviso sem o texto, com link para a carta. Dá para abrir antes (com confirmação), desfazer o lacre por 10 minutos e desfazer o apagar de qualquer carta (tools `unseal_letter`/`restore_letter`).


## [0.79.0] - 2026-12-22

### Added
- **Flashcards da Kurisu (spec 089), no lugar do Anki:** tela `/kurisu/cards` com FSRS-6, importação de `.apkg`, áudio TTS, editor com imagem, áudio e oclusão, modelos e opções de baralho, baralhos filtrados e estudo personalizado, estatísticas, exportação, revisão offline, pontes com Caderno, Tutor, Kaguya e base de conhecimento, e melhoria de cards pela Kurisu só com aprovação.


## [0.78.0] - 2026-12-21

### Added
- **Login preserva o destino:** `GET /auth/login?next=/caminho` volta à tela pedida depois do OAuth; o `next` é sanitizado (só caminhos internos) contra open redirect.

### Changed
- **Rotas limpas por nome do agente:** `/nami`, `/kaguya`, `/frieren`, `/akane`, `/marin`, `/mai`, `/komi`, `/violet`, `/yato`, `/kurisu`, `/futaba`, `/maomao` e `/avisos`, sem `#hash`, via `useShellRoute`. Mai e Yato ganharam URLs reais; rotas e `#hash` antigos redirecionam sozinhos e `makima://` vira barra limpa.
- **Domínio `makima.gusstavo42-labs.com`:** passa a ser o endereço oficial (OAuth, `WEBAPP_PUBLIC_URL`, `.env.android`); o host anterior segue ativo só para APKs já instalados durante a migração.
- **WhatsApp:** ganhou acesso SSH à VPS, a Lucy saiu desse canal e o streaming foi desligado para o negrito sair sem asteriscos.
- **Maomao — telas refeitas:** planejador semanal, diário de 14 dias, freezer e padrões; tirar ou remover refeições, lanches, sintomas e peso agora pode ser desfeito com Ctrl+Z.
- **Futaba — tela Início** redesenhada, com destaque, estatísticas e painéis.


## [0.77.0] - 2026-12-20

### Added
- **Maomao — nutrição e cuidado alimentar (spec 084):** agente e tela novos em `/maomao`, pensados para Crohn e subalimentação, sem meta, sequência nem culpa: refeições (também por foto), sintomas, suplementos, hidratação e peso; receitas, freezer com baixa automática, Modo Cozinha e lista de compras enviada à Nami; experimentos semanais na Kaguya, apoio "tá difícil comer agora", padrões e relatório de consulta. Tabelas `maomao_*` (`python -m scripts.migrate_maomao`).
- **Kaguya** ganhou um formulário compartilhado para criar e editar tarefas, com descrição expansível, destino no Kanban, subtarefas editáveis, locais e vários lembretes. Aplique `agents/kaguya/schema_tasks_pg.sql` antes de atualizar os serviços.


## [0.76.0] - 2026-12-19

### Added
- **Futaba — metadados:** a busca no IGDB limpa ®, ™, etiquetas de plataforma e "EA SPORTS" do nome da loja e só aceita título idêntico ou muito parecido; `scripts/futaba_backfill_metadata.py` (dry-run por padrão) preencheu os jogos sem IGDB. O tempo para zerar agora vem do IGDB (`game_time_to_beats`), porque o HowLongToBeat passou a exigir um desafio anti-robô; o script também preenche esse tempo.
- **Futaba — ficha editável (pente fino):** status em 1 toque com Desfazer, nota por estrelas direto na ficha, resenha e anotações editáveis na própria página (Caderno da Kurisu), menu ⋯ com "Capa e fundo" (enviar foto reduzida no navegador, colar endereço ou remover), "Trocar jogo" (religa ao título certo do IGDB sem tocar em nota/sessões/texto) e datas de início/fim editáveis. Fotos ficam no Postgres (`game_images`) e saem por `/media/games/{id}/{cover|backdrop}` (rota pública só de imagem).
- **Futaba — jogos (spec 083), fechamento:** pessoas da Komi na captura (`+Nome` resolve 0/1/várias, com cadastro ou escolha) e nas sessões/indicações; `patch_game` transacional; paginação sem teto de 500; reordenação atômica de listas (`PUT /api/games/lists/{id}/order`); sortear e "Jogar agora" com filtro de plataforma; botão "Sincronizar agora" por loja; Stats/Rewind no contrato `StatsPayload` (notas, estúdios, franquias, parceiros de co-op, maratona, comparação por ano/mês); dry-run do CSV compara com o catálogo; Futaba no Hoje, no "Continue de onde parou", na busca global e nos links compartilhados da Steam; calendário com teto por categoria (sessões não escondem lançamentos/marcos). Testes integrados com PostgreSQL descartável (Komi, Caderno, Steam/Xbox simulados, CSV, API, hub). Xbox real e APK não verificados.
- **Futaba — agente de jogos (spec 083):** catálogo, sessões e listas em `/futaba`, com sincronização da Steam e do Xbox, importação por CSV, estatísticas e tools MCP.

### Changed
- **Chat — leitura no celular:** texto de 16px e, depois da resposta, os especialistas consultados voltam ao cabeçalho.


## [0.75.0] - 2026-12-18

### Added
- **Desenvolvimento pessoal consulta o RAG da Kurisu em todos os agentes do Hermes:** nova seção no `SOUL.md` (pergunta antes e usa `buscar_na_base`; em cron não busca) e nota na skill `violet-diario` (tom franco, mas sem culpa nem ironia).
- **Spec 088 entregue (digest organizador):** esforço (`effort` 1–3) e quem faz (`executor`) nas tarefas, com seletores no modal e no painel; contextos @casa/@escritório/@celular; classificação em lote com desfazer (`list_tasks_to_classify`/`classify_tasks`); motor de agenda, memória das sugestões e job `digest_outcomes`.
- **Spec 088 — fases restantes:** capacidade do Meu Dia por esforço (`capacity.minutos_estimados`; IA sozinha não ocupa o usuário), `direcao` (meta, experimentos, valores) e linha opcional de energia 1–5 no digest, skill `kaguya-tarefas` com `effort`/`executor`/delegar/classificar e skills do claude.ai (`kaguya-tarefas`, `violet-diario`) atualizadas.
- **Aviso do digest em seções fixas:** título do dia, 🗓 Agenda, 🎯 Prioridades (esforço e janela), 🕒 Janelas livres, 🤖 A IA pode adiantar, 🔁 Reorganizar?, 🎂 Aniversários — montadas pelo código; o Hermes escreve só a abertura.
- **Spec 088 fechada (digest organizador da Kaguya):** `spec.md` (histórias, requisitos e critérios), plano de implementação no topo do `plan.md` (modelo de dados, arquivos por fase, testes, reversão) e `entregue-sem-plano.md` (registro do que foi feito direto na sessão, com estado e como desfazer). Só documentação.
- **Experimentos antes de metas:** a skill `kaguya-tarefas` do Hermes, a memória dele, o `AGENTS.md` e a spec 088 registram o método (Tiny Experiments): oferecer experimento primeiro, meta só como direção leve, check-in sem julgamento e revisão no fim.
- **Hermes sabe usar o GTD e o esforço da Kaguya:** a skill `kaguya-tarefas` ganhou a seção "GTD, esforço e como organizamos o dia" (resumo de GTD, Data inicial × Data fim × Adiar até, esforço Rápida/Média/Alta energia, foco fora de cena, regras para dias de baixa energia) e a `MEMORY.md` do Hermes recebeu o resumo.
- **Botão do Conselho do Dia pede ao Hermes:** `POST /api/journal/counsel` chama o Hermes (`webapp/backend/counsel_via_hermes.py`) e só vale se o banco ficar com `model='hermes'`; senão cai no Gemini.
- **Pente fino nas skills do Hermes (TDAH e depressão):** `rotinas-makima` (regra de tom para todos os avisos, digest com no máximo 3 itens), `violet-diario` (honesto, não duro; força da escrita sem cobrança), `despejo-do-dia`, `tempo-livre`, `nami-financas`, `frieren-livros` e `kurisu-conhecimento` ganharam regras curtas de tom e de carga.
- **Lucy ganhou retrato e favicon:** `lucy.png` e `favicon-lucy.png` em `webapp/frontend/public/`, registrados em `design/agents.json` (o agente segue como "em breve" até existir a tela).
- **Acessibilidade cognitiva como requisito global:** nova convenção no `AGENTS.md` (usuário com TDAH e depressão: poucas prioridades, energia em vez de horário, passos mínimos, sem cobrança nem sequências) e o mesmo contexto no `USER.md` do Hermes, que os crons passam a ler. Plano do digest organizador da Kaguya em `specs/088-digest-organizador/plan.md` (só planejamento).

### Changed
- **Digest da Kaguya só do Hermes (spec 088):** a geração antiga via Gemini (`generate_suggestion`, `build_whatsapp_digest`), o script `send_kaguya_digest.py` e o job `kaguya_digest` do scheduler foram removidos; `kaguya_digest` é fixo em `hermes` (`MOTOR_KAGUYA_DIGEST` saiu do compose). A skill `digest-dia` foi reescrita para usar o plano já calculado (`agenda_engine`), o diário de ontem, o histórico das sugestões e o dia sem tarefa. Novo job `digest_outcomes` (03:50). Só no repositório: precisa de deploy e de copiar a skill para o Hermes.
- **Digest de e-mail da Lucy agora é só do Hermes:** o cron `digest-lucy` (8h15) virou o oficial depois de 8 dias em sombra: o aviso sai sem "(beta)" e, com mais contexto, agrupa alertas repetidos e oferece criar tarefa ou lançar gasto. O script das 8h segue classificando, etiquetando e gravando o histórico, mas não envia mais nada.
- **Conselho do dia da Violet mais gentil (para TDAH e depressão):** o `TOM_VIOLET` deixa de confrontar e exigir (honesta e gentil, sem cobrança, passo mínimo de 5 min); o conselho cai de ~800–1.200 para ~250–450 palavras com até 2 ações, e o chat de resposta termina com pergunta ou passo mínimo. A revisão semanal e a análise emocional herdam o tom (o veredito "tapa na cara" da revisão ainda precisa de revisão). Só código, sem deploy.

### Fixed
- **Crons do Hermes pulados após trocar o modelo:** o guarda de gasto do Hermes recusava jobs sem modelo fixo; os 7 crons foram fixados em `custom`/`gemini-4-hydrogen` (operação no volume; `hermes_crons.sh` passa a fixar ao recriar).

### Removed
- **Vertex AI RAG removido da Kurisu:** a busca (`buscar_na_base`/`buscar_na_wiki`) responde só pelo RAG local no Postgres. Saem o job `sync_kurisu` (04:00), `agents/kurisu/memory/store.py` e `sync.py`, os scripts `setup_kurisu_rag`, `sync_kurisu_wiki` e `sync_kurisu_memory`, a dependência `google-cloud-aiplatform` e as variáveis `VERTEX_RAG_CORPUS`, `VERTEX_RAG_CORPUS_OPERACIONAL` e `RAG_BACKEND` (o motor é sempre o local).
- **Digest antigo da Lucy (Python) removido:** saem `build_telegram_digest`, o envio em `scripts/send_lucy_digest.py` e a chave `MOTOR_LUCY_DIGEST` (o job fica fixo em `hermes`). Some o layout "Net Scan Matinal" com INTEL BRIEFING e custo em tokens.


## [0.74.0] - 2026-12-17

### Added
- **Caderno — grafo interativo:** notas e tags conectadas, com personalização e tela cheia.
- **Makima — Hub pessoal (spec 087):** a home vira **Hoje · Chat · Agentes**. O Hoje mostra seus quatro agentes favoritos, o que pede atenção agora (foco, compromisso da próxima hora ou o mais urgente), a agenda de hoje e dos próximos seis dias sem repetições, e o que você estava lendo/assistindo/escrevendo; dá para concluir, adiar e marcar hábitos ali mesmo, e o **modo discreto** esconde títulos e valores com um toque. O Chat ganha **sessões por assunto** (criar, renomear, arquivar, excluir, "Continuar em nova sessão"), mensagens anteriores e cartões que só confirmam o que realmente deu certo — um pagamento de conta mostra Kaguya e Nami num cartão só, e uma conexão que cai nunca reenvia sozinha. Agentes ganha busca, galeria com retratos grandes e favoritos reordenáveis. Cada personagem pode ter várias artes (basta copiar para `src/design/portraits/<agente>/`): a arte muda todo dia e é a mesma no computador e no celular.

### Changed
- Chat do app: quem responde agora aparece como **Makima** (não mais "Hermes"), com a foto dela e a dos especialistas consultados ao lado ("Makima · com Kaguya"), também em perguntas que só consultam dados.
- **Hermes usa Claude como modelo principal** (`claude-sonnet-5-5`), com Codex e Gemini de reserva.

### Fixed
- **Chat:** teclado e envio mais estáveis no celular.


## [0.73.0] - 2026-12-17

### Added
- Akane — sessões de cinema (spec 086): pergunte "quais sessões de Duna hoje depois das 18h?" e receba cinema, horário, sala, formato e link de compra dos seus cinemas favoritos de São Paulo (fonte: Ingresso.com). Também funciona pela API do app (`/api/movies/sessoes`) e pelo terminal (`scripts/akane_sessoes.py`); dá para favoritar cinemas pelo chat, ver o que da watchlist está em cartaz, agendar a sessão na Kaguya e receber um aviso diário (10h) quando um filme da watchlist entra em cartaz.

### Changed
- **Desenho do Caderno (Excalidraw):** o canvas ocupa a nota inteira, sem folha nem rolagem da mesa; ganhou "Tela cheia" que cobre a área do app (sem a tela cheia do sistema), menu enxuto e tema que acompanha o app ao vivo.
- **Modais do app se deixam mexer (Design System):** no celular a folha de baixo e o painel lateral fecham arrastando; a folha sobe acima do teclado e o corpo rola sem vazar para a página; abrir um modal não abre mais o teclado sozinho; o texto das notas só abre o teclado com um toque (rolar não abre); as Preferências em tela larga não travam a página; menu, calendário e cores nunca passam da tela. A Aparência do texto do Caderno vira uma folha de baixo no celular.
- O workflow `Testes` roda o pytest do backend com banco isolado, sem mais e-mail de "Run failed" a cada push.

### Fixed
- **Datas no fuso de São Paulo:** Mai (conclusão, próximos episódios e episódio já lançado), resumo do Hoje e ano de nascimento na Komi não saem mais um dia errados perto da meia-noite.
- **Akane:** a consulta de estatísticas voltou a funcionar.


## [0.72.0] - 2026-12-14

### Added
- RAG local da Kurisu (spec 085, fases 1–3 em código): índice próprio no Postgres (pgvector) com busca híbrida vetor + texto, motor `makima-embed` (FastEmbed), porta externa `/mcp/rag/` e `/api/rag/search`, CLI `scripts/qmd.py`, log de qualidade/desempenho e avisos `kurisu_rag_*`.
- **Caderno — pastas do vault configuráveis** por variável de ambiente (`vault_layout`), com script para mover para o layout novo; sem configurar, nada muda.
- 12 skills novas em `claude_ai/skills/` (Nami, Frieren, Akane, Marin, Mai, Komi, Lucy, Kurisu ×2, Violet, Yato e a visão geral `makima`) e `claude_ai/build_skills.py` para gerar os zips.
- Webhooks agênticos (spec 082, Fase 6): rota `github` (falha de CI na `master` vira aviso "CI · <workflow> falhou" na Central, autenticada pela assinatura HMAC do GitHub em `POST /api/hooks/github`) e filtros sem custo de IA para o Uptime Kuma (`infra_filtro.py`) e o GitHub (`github_filtro.py`). Ainda não ativados em produção.
- Conector único `/mcp/makima` no `makima-mcp`: as tools dos 11 agentes numa só URL para o claude.ai/Claude Duet, com prefixo por agente e anotações de leitura/destrutiva.

### Changed
- A skill `digest-lucy` junta as falhas do GitHub Actions numa linha só em vez de uma por e-mail.
- A skill `kaguya-tarefas` do claude.ai usa os nomes prefixados e o pagamento com a Nami passa a funcionar na mesma conversa.

### Fixed
- **Akane no Hermes:** a skill não manda mais apagar filme por uma tool que não existe.


## [0.71.0] - 2026-12-11

### Added
- **Claude Duet / claude.ai:** skill `kaguya-tarefas` para a conta Claude (`claude_ai/`) e passo a passo do conector personalizado (API key, `Authorization: Bearer`) na doc de autenticação MCP.

### Changed
- **Banco de dados com pool de conexões:** as conexões ao PostgreSQL passam a ser reaproveitadas (`DB_POOL_ENABLED`, `DB_POOL_MAX`), com descarte de conexão morta e limite de tempo para conectar e para cada comando.
- **Containers sem root:** `makima-mcp`, `makima-scheduler` e o webapp passam a rodar como usuário comum (uid 10000), reduzindo o estrago possível se alguma falha for explorada.

### Fixed
- **Kaguya no claude.ai e no Claude Duet:** o `makima-mcp` passa a responder em `/mcp/<domínio>` sem a barra final, em vez de redirecionar. O conector personalizado do claude.ai tira a barra e não segue redirecionamento, então mostrava "Couldn't reach … MCP" mesmo com o token certo. Novo `claude_ai/` com a skill `kaguya-tarefas` para subir na conta Claude, e passo a passo do conector em `docs/referencia/AUTENTICACAO_MCP_LLMS.md`.


## [0.70.0] - 2026-12-10

### Added
- **Caderno técnico — bloco de código "tipo editor":** os blocos ```` ```linguagem ```` ganham cor de sintaxe (SQL, Python, TypeScript, JSON, YAML, Bash e mais, carregadas sob demanda), cabeçalho com linguagem, título e Copiar/Recolher/Abrir como editor, número de linha e destaque de linhas (`{2,4-6}`), `title="arquivo.sql"` e `fold` na info-string (continua Markdown válido no Obsidian e legível pela IA). Dentro do bloco, Tab indenta, Enter mantém o recuo e Ctrl+/ comenta. "Abrir como editor" abre o código numa janela com busca (Ctrl+F), dobrar e fechar colchetes. `/codigo`, `/sql`, `/python`, `/ts`, `/bash`, `/json` e `/yaml` inserem o bloco; colar código fora de um bloco já o transforma em bloco (com Desfazer). A leitura (`MarkdownEditor`) usa o mesmo visual. Tokens novos `--ds-code-*` (claro/escuro, contraste AA conferido).
- **Caderno — diagramas, fórmulas e desenhos:** ```` ```mermaid ```` vira o diagrama desenhado (fluxo, sequência, ER; com erro, mostra o motivo e o código), `$…$` e `$$…$$` viram fórmulas (KaTeX; "R$5" não vira fórmula), ambos no editor e na leitura, e `/diagrama` e `/formula` inserem exemplos. **Nota de desenho** (Excalidraw): canvas na folha inteira, salvo no formato do plugin Excalidraw do Obsidian (JSON sem compressão, numa linha só; textos do desenho em texto puro para busca e IA; imagens coladas não são guardadas). Notas de código ganham "Abrir o código no editor" no menu.
- **Caderno — Novo desenho e Nota de código:** botões na Home do Caderno e comandos no `Ctrl+K` criam uma nota de desenho (Excalidraw) ou uma nota de código já prontas, sem passar pelos modelos.
- **Caderno — modelos técnicos:** Desenho, Nota de código, Decisão (ADR), Runbook, Snippet, Aprendi hoje (TIL), Doc de tabela SQL e Post-mortem, semeados uma única vez em `Modelos/` (inclusive para quem já tinha a pasta).


## [0.69.0] - 2026-12-10

### Added
- **Caderno da Kurisu mais gostoso de escrever:** letra de livro (serifa) por padrão, nota como folha sobre a mesa, cursor que desliza, Aparência ajustável (tamanho, entrelinha e largura do texto por barra deslizante), nota nova com o título selecionado, modo zen de verdade (some menu e topo; Esc sai) e animações suaves.
- **Caderno — formatar e navegar:** cor do texto e do fundo como no Notion (compatível com o Obsidian), menu ao selecionar texto, tipografia esperta (aspas curvas, —, …, →), grupo Blocos no "/", lista com modo "Só títulos", Início com "Continuar de onde parou", sumário na margem e contador de palavras com meta do dia (`GET /api/kurisu/today`, tabela `kurisu_word_log`).


## [0.68.0] - 2026-12-09

### Added
- **Webhooks agênticos (spec 082, Fase 6):** proxy público `POST /api/hooks/{rota}` (token por rota, falha fechada, limite de tamanho e taxa), rotas `infra-alerta`, `banco` e `leitura` no `scripts/hermes_webhooks.sh`, skills `alertas-infra`, `compra-detectada` e `leitura-artigo`, filtro `banco_filtro.py`.
- **Digest da Kaguya e revisão da Violet pelo Hermes (spec 082, Fase 5, sem duplicar):** tools `preparar_/salvar_digest_dia` e `preparar_/salvar_revisao_semanal`, crons `digest-dia` e `revisao-violet`, chaves `MOTOR_KAGUYA_DIGEST` e `MOTOR_VIOLET_WEEKLY_REVIEW`; `gravar_revisao` extraída de `gerar_revisao_semanal`.
- **Migração em modo sombra (spec 082, Fase 4):** crons `nami-orcamento` e `fechamento-mes` (Hermes); `send_budget_alert`, `send_monthly_report` e `send_weekly_review_reminder` respeitam `MOTOR_<JOB>`; `auditoria-domingo` absorve o lembrete da revisão semanal.
- **Digest de e-mail pelo Hermes (spec 082, Fase 5, sem deploy):** tool `preparar_digest_lucy` (lê `lucy_emails`), skill `digest-lucy`, cron `digest-lucy` (8h15) no `scripts/hermes_crons.sh` e a chave `MOTOR_LUCY_DIGEST` no `send_lucy_digest.py` (em `hermes` o script só não envia). Fase 3: crons `fechamento-sexta` e `auditoria-domingo` + skill `rotinas-makima`; `caca-pendencias` cancelado (o digest é o único aviso de e-mail).
- **Spec 082 · Hermes pensante, Fase 1 (base comum)**. Domínio MCP `avisos` com a tool `enviar_aviso` (única saída dos
  crons/webhooks do Hermes para a Central de Avisos); cinco tipos novos de aviso (`makima_semana`, `makima_pendencia`,
  `infra_alerta`, `nami_compra_detectada`, `kurisu_leitura`); chave de motor por job (`agents/motor.py`, `MOTOR_<JOB>` =
  `python`/`shadow`/`hermes`); `hermes/scripts/memoria_leitura.py` (memória só para leitura nos crons); **"Conversar sobre
  isso"** (botão no aviso → conversa dedicada, fork da sessão do Hermes que o escreveu; `thread_id` no chat do app; aviso
  anexável ao chat do dia pelo backend); `scripts/hermes_crons.sh` e `scripts/hermes_webhooks.sh`.


## [0.67.0] - 2026-12-09

### Added
- **Infra:** backup diário do volume do Hermes (`hermes_data`) para o GCS com ping de monitor; purge de históricos antigos; nova tentativa na leitura IMAP da Lucy; guia de autenticação Bearer para LLMs externos no `makima-mcp`.

### Changed
- **Makima no chat (Hermes) — bot afinado:** as skills de cada agente voltam a chegar ao bot (ficavam presas numa versão apagada do disco) e ganharam descrição de quando usar; respostas em Markdown que aparecem formatadas em todo canal (fim do `<b>` literal no Telegram); sem bolhas de "ferramenta rodando"; data/hora em cada mensagem (fim do "hoje" errado); busca na web, memória de longo prazo com fatos, aprendizado automático, voz em português (áudio recebido → resposta em áudio) e modelo reserva quando o principal falha.
- **Chat do app:** uma conversa nova por dia e outra depois de "limpar histórico"; pergunta que ficou sem resposta (Hermes fora do ar) sai do histórico.
- **Alerta de orçamento (Nami):** só avisa de novo quando a situação do mês muda (categoria nova acima de 90% ou uma que estourou), não mais todo dia.
- **Skills dos agentes no volume do Hermes:** as 12 skills passam a viver em `/opt/data/skills` para o Hermes poder atualizá-las sozinho (aprendizado/curadoria); `hermes/skills/` no git é só a semente.
- **Segurança:** porta 8080 fechada ao público e ferramentas de shell do Hermes desligadas.

### Fixed
- **Servidor das ferramentas (makima-mcp):** uma ferramenta lenta (ex.: Conselho do Dia) travava todas as outras; agora cada uma roda separada, com tempo máximo e aviso claro quando passa dele. Consultas ao banco também ganharam tempo máximo.
- **Komi e Violet pelo chat:** editar pessoa, completar registro emocional e editar carta não funcionavam pelo Hermes.
- **Avisos:** um canal que falha (ex.: WhatsApp deslogado) tenta de novo e, se continuar fora, gera um alerta no Telegram; antes falhava em silêncio quando outro canal entregava. O alerta de falha de job não some mais quando o erro tem crase ou `_`.
- **Digest da Kaguya:** gravado antes de enviar (a resposta "só a 1 e 3" sempre encontra a sugestão) e um por dia, mesmo rodando o job de novo.
- **Kaguya — calendário:** bloco de horário das ocorrências virtuais deslocado e pílulas do calendário corrigidos.
- **Caderno:** notas soltas na raiz do vault aparecem e filtram na barra lateral.


## [0.66.0] - 2026-12-07

### Added
- **Kaguya — Data fim (prazo):** a tarefa ganha `deadline`, separado da Data (quando pretendo fazer). Aparece no modal, na lista com selo "prazo em N dias", no filtro e conta para "atrasada" no Meu Dia. "Adiar até" pode passar da data, mas não do prazo.
- **Kaguya — A série termina:** séries recorrentes podem acabar numa data fixa ou depois de N vezes (antes só dava para repetir para sempre).
- **Kaguya — Promover subtarefa:** botão na lista de subtarefas e na faixa "Subtarefa de…" do modal, com Desfazer.
- **Kaguya — Check-in do experimento = ocorrência da tarefa:** ao criar um experimento, "Criar a tarefa do check-in" (ligado por padrão) gera uma tarefa recorrente com uma ocorrência por período ("acordar cedo por 5 dias" = 5 vezes). Concluir a ocorrência marca "fiz" no dia dela; o dia que passa sem concluir vira "não fiz" sozinho (job das 00:05) e aparece assim no Concluídas. O detalhe do experimento virou uma linha do tempo de check-ins editável, e o painel da tarefa mostra de qual experimento ela é o check-in (ou deixa usá-la como check-in de um).
- **Caderno da Kurisu — fechamento da fatia 7c (spec 080, T075):**
  - Marcações de livro agora carregam id oculto (`<!--q:ID-->`): editar o texto de uma marcação na nota atualiza a marcação existente na Frieren em vez de criar duplicata (citações antigas sem id continuam funcionando).
  - Títulos das sessões (`### data · rótulo`) agora incluem local e acompanhantes (Akane), episódio/temporada (Marin/Mai) e intervalo de páginas/capítulos (Frieren), preservando títulos editados pelo usuário. O rótulo faz parte da chave da sessão: dois registros no mesmo dia com rótulos diferentes (cinema e casa, ep. 1–2 e ep. 3) têm um bloco cada na nota e o que você escreve em cada um volta para o registro certo, em vez de ser juntado e bloqueado.
  - **Ligar a um item…** no menu da nota (`POST /api/kurisu/notes/{id}/entity`): vincula uma nota criada à mão a um livro, filme, anime, série ou pessoa sem gerar nota duplicada nem apagar o texto já escrito.
  - Painel **Citado em** (`GET /api/kurisu/items/{agent}/{type}/{id}/mentions`) nas páginas de livro, filme, anime e série, listando as notas do Caderno que mencionam o item (via `/ref` ou `[[link]]`).
  - Cartões gerados **Cofre** (Akane) e **Estantes** (Frieren) na nota do item (somente ida, atualizados automaticamente ao adicionar/remover itens no Cofre ou mudar estantes).

### Removed
- **Kaguya — Checkpoints de experimento:** sai o vínculo de várias tarefas e hábitos a um experimento (e o "Vincular checkpoint"); agora é uma tarefa por experimento. Migração: `scripts/migrate_kaguya_experiment_series.py`.


## [0.65.0] - 2026-12-06

Caderno da Kurisu: ordem manual e espaço Trabalho/Pessoal na barra lateral, cartões arrastáveis dos agentes e nota completa nas páginas dos itens.

### Added
- **Caderno da Kurisu — ordem e espaço na barra lateral (fatia 7a):** pastas e tags agora se reordenam arrastando (alça à esquerda; segurar no celular; ou o menu "…" com Subir/Descer na barra e **Mover para…**). Soltar uma pasta dentro de outra muda o caminho, com confirmação que diz quantas notas mudam. Cada pasta pode ser **Pessoal** ou **Trabalho** (as subpastas e notas herdam; sem escolha, é Pessoal) e um seletor **Tudo · Pessoal · Trabalho** no topo filtra Início, lista, árvore, busca, ⌘K, Estatísticas, Grafo e Perguntar às notas. Ordem e espaço ficam só no banco (schema 9: `kurisu_folder_prefs`, `kurisu_tag_prefs`) e não alteram o espelho Git nem o Hermes. Rotas `PUT /api/kurisu/tree/order` e `PUT /api/kurisu/folders/space`, e `?space=` nas leituras.
- **Caderno da Kurisu — cartões dos agentes:** marcações do livro, textos das sessões, anotações e contatos da Komi aparecem na nota como cartões que você arrasta para onde quiser (um por tipo), com botão Editar, ↑/↓ e modal de edição. A resenha continua texto livre dos dois lados.
- **Nota completa nas páginas dos itens:** livro, filme, anime, série e pessoa ganham um campo com a nota inteira do Caderno, para tudo o que for escrito lá ficar visível e editável também pela página do item.
- **Komi → Caderno:** os contatos registrados passam a aparecer no cartão "Interações" da nota da pessoa (só de ida, edições na nota não voltam).

### Fixed
- Sessão de livro editada pelo webapp, resenha pelo modal Editar livro e sessões da Mai à noite (fuso UTC-3) agora chegam certas à nota; `anotar_no_item` em pessoa passa a escrever em lista.

## [0.64.0] - 2026-12-05

Caderno da Kurisu (spec 080) completo: editor de Markdown com pastas, links e backlinks, pontes com Frieren/Akane/Marin/Mai/Komi, anexos, espelho Git com o Obsidian, IA nas notas, Estatísticas e Grafo.

### Changed
- **Caderno da Kurisu:** ao clicar numa pasta, a lista mostra só as notas que estão direto nela, sem as das subpastas (antes misturava tudo, o que ficava inviável com um vault grande). O número ao lado da pasta na barra lateral passa a contar o mesmo que a lista mostra.
- **Caderno da Kurisu:** uma barra lateral só. As pastas e tags passaram para o menu lateral do shell (no padrão do Design System, como as listas da Kaguya) e a coluna escura extra saiu; a tela de notas ficou com a lista e o editor. No celular as pastas ficam na gaveta, que agora fecha ao escolher uma pasta, tag ou lista (vale também para a Kaguya).
- **Central de Avisos:** Notificações e Newsletters agora são espaços separados, cada um com **Não lidas · Lidas** e o próprio contador; a aba "Todas" saiu e **Arquivadas** reúne os dois. O sino conta só notificações (as newsletters não lidas aparecem ao lado da aba Newsletters).
- **Caderno da Kurisu — ajustes da validação final:** a prévia das notas na lista não mostra mais Markdown cru (`- [x]`, tabelas, `> [!NOTE]`); notas já salvas são corrigidas sozinhas na primeira subida (schema 8, sem mexer na data de edição). O título padrão "Sem título" deixou de aparecer como "menção sem link" nas outras notas. No Início, **Perguntar às notas** virou a segunda ação em destaque. O Grafo passou a ocupar o quadro (um grafo pequeno não fica boiando no meio), colore as notas pela pasta de primeiro nível e ganhou legenda. No celular, a dica do diálogo de perguntas não fala mais de Ctrl+Enter e o botão `+` some enquanto o teclado está aberto no editor.

### Fixed
- **Caderno da Kurisu:** depois de uma edição feita sem internet ser enviada, o selo do editor continuava em "Salvo no aparelho"; agora muda para "Salvo" quando a fila é enviada.
- Kaguya no celular: nas listas de tarefas (Meu Dia, Todas, projetos) o título voltou a ocupar a largura toda; lista, estimativa e data descem para a segunda linha e o botão Puxar / Hoje-Amanhã-Depois para a terceira. A regra de celular era anulada pela ordem do CSS.
- Calendário da Kaguya no celular: a barra quebra em duas linhas (o seletor Dia/Semana/Mês não sai mais da tela), a semana mostra 3 dias por tela e desliza na horizontal para o resto (abre com ontem · hoje · amanhã, e as horas ficam coladas à esquerda) e o mês também rola em vez de espremer; sobra espaço no fim da grade para o botão "+" não cobrir a última hora.

### Added
- **Caderno da Kurisu — Estatísticas e Grafo (spec 080, fechamento):** a nova tela **Estatísticas** mostra o ano em notas — notas e palavras escritas (comparadas com o mesmo trecho do ano anterior), mapa de dias escrevendo, maior sequência, notas órfãs (sem nenhuma ligação), as mais linkadas, tags e pastas. O que veio do espelho com o Obsidian não conta como escrita, então importar o vault não infla os números. O **Grafo** desenha quem aponta para quem: todas as notas mais ligadas ou só o entorno de uma nota (1 a 3 saltos, também pelo menu da nota → *Ver no grafo*); clique numa nota para ver as ligações dela, abri-la ou ver em volta. Carrega só quando você abre a tela. Rotas `GET /api/kurisu/stats` e `GET /api/kurisu/graph`.
- **Caderno da Kurisu — IA nas notas (spec 080, fatia 6):** no Início, **Perguntar às notas**: a Kurisu responde só com o que você escreveu, com citações `[1]` que abrem a nota de origem, e diz "não encontrei" quando as notas não respondem (nunca inventa). No menu de cada nota, **IA: resumir, sugerir links, sugerir tags e extrair tarefas**: a IA só propõe; você marca o que quer e nada muda na nota até aceitar (resumo, links e tags entram no fim da nota, com origem `ai` no histórico; tarefas são criadas na Kaguya). Proposta velha (a nota mudou depois) não grava nada. As notas também entram na memória da Kurisu (exporter `caderno`). O Hermes ganhou `buscar_notas`, `ler_nota`, `criar_nota`, `anexar_na_nota` e `anexar_na_nota_do_dia` ("anota que preciso ligar pro contador" vai para a nota do dia), que só acrescentam, nunca substituem nem apagam. Modelo: `KURISU_GEMINI_MODEL`.
- **Caderno da Kurisu — conflitos da sincronização se resolvem sozinhos (spec 080, fatia 5c):** quando o Caderno e o Obsidian mudam as mesmas linhas de uma nota, a IA junta as duas versões em vez de criar a cópia `Nota (conflito …)`. O resultado passa por travas (não vazio, frontmatter intacto, nada que os dois lados mantinham some); se reprovar ou a IA falhar, cai na cópia de conflito. As duas versões originais ficam guardadas por 60 dias e o diálogo de sincronização lista as notas mescladas com **Versão do Caderno** / **Versão do Obsidian** para voltar. `NOTES_AI_MERGE=off` desliga; exige `GEMINI_API_KEY` no `makima-scheduler`.
- **Caderno da Kurisu — sincronização estilo Obsidian Git:** indicador sempre visível no topo (sincronizado há X, N pendentes, sincronizando, erro) e diálogo com as abas Pendentes, Prévia (mostra o que o ciclo faria, sem alterar nada, e aparece sozinha antes de conectar) e Atividade (últimos 20 ciclos); a lista de notas marca as que ainda não foram para o repositório. Dá para migrar o vault aos poucos, escolhendo as pastas do espelho (`NOTES_GIT_INCLUDE`, `NOTES_GIT_READONLY`); desenhos `*.excalidraw.md` não entram.
- **Caderno da Kurisu (spec 080, fatia 5 — Espelho com o Obsidian):** as notas viram arquivos `.md` num repositório do GitHub (mesma pasta e mesmo nome) e o que você edita no Obsidian volta para o Caderno, a cada 5 minutos ou em **Sincronizar agora** (Preferências → Obsidian (Git)). Se os dois lados mudaram trechos diferentes, as edições se combinam; se mexeram no mesmo trecho, a versão do repositório vira `Nota (conflito …)` e nada se perde. Renomear, mover e apagar valem nos dois lados (nota na lixeira apaga o arquivo; arquivo apagado manda a nota para a lixeira se ela não foi editada), `.obsidian/` é ignorada, imagens e PDFs de até 5 MB acompanham e uma imagem colada no Obsidian vira anexo. A tela mostra o estado, o último erro e os conflitos; falha do ciclo agendado alerta no Telegram. **Nada é enviado nem importado antes de conectar.** Para ligar: `docs/referencia/KURISU_OBSIDIAN_GIT.md` (repositório, token fine-grained, `NOTES_GIT_REPO`/`NOTES_GIT_TOKEN` no Dokploy).
- **Caderno da Kurisu (spec 080, fatia 4 — Anexos):** colar ou arrastar uma imagem (PNG, JPG, GIF, WebP, AVIF) ou um PDF de até 20 MB no editor guarda o arquivo e põe `![[anexos/nome.png]]` no texto; a imagem aparece na nota e o PDF vira um cartão com **Abrir**. O mesmo arquivo enviado duas vezes não ocupa espaço de novo, nomes repetidos ganham ` (2)`, e arquivo grande demais ou de tipo não aceito (SVG incluído) é recusado com aviso, sem mexer na nota. Os anexos só abrem para quem está logado. **Para ligar em produção:** criar um bucket do GCS só para os anexos (não o do backup, que apaga objetos com 30 dias) e definir `KURISU_ATTACHMENTS_BUCKET` no `makima-web`; sem isso o editor avisa que os anexos ainda não estão configurados.
- **Caderno da Kurisu (spec 080, fatia 3 — pendências):** o Hermes ganhou a tool `anotar_no_item` (domínio `kurisu`): "anota que gostei do episódio 12" acrescenta o texto ao fim da resenha, das anotações ou da sessão do dia na nota do livro, filme, anime, série ou pessoa — nunca substitui nem apaga, e o texto aparece também no campo do próprio agente. Os formulários de registrar sessão (Frieren, Akane, Marin e Mai) agora usam o editor do Caderno no lugar da caixa de texto simples, com `@` para pessoas e `/` para itens de outros agentes; Ctrl+Enter continua salvando. Clicar na área vazia de um campo do Caderno põe o cursor no fim do texto.
- **Caderno da Kurisu (spec 080, fatia 3c — Komi):** cada pessoa com anotações ganha uma nota `Pessoas/<Nome>.md`, com as anotações ativas em lista por tipo (Presentes, Gosta, Não gosta, Notas); o que é de outro espaço que o da pessoa leva `(trabalho)`/`(pessoal)`. Escrever na nota cria a anotação na Komi (item novo, ou reativa uma sugestão/descartada), mudar o item de bloco muda o tipo, e nada é apagado na Komi porque sumiu da nota. Apagar ou editar a anotação na Komi tira a linha antiga da nota; sugestões da IA só entram depois de aceitas; texto livre escrito na nota é preservado. A aba **Anotações** da pessoa ganhou **Abrir no Caderno**. Para levar as anotações que já existem: `scripts/migrate_kurisu_notes.py`.
- **Caderno da Kurisu (spec 080, fatia 3b — Akane, Marin e Mai):** filmes, animes e séries passam a ter nota no Caderno (`Filmes/`, `Animes/`, `Séries/`), no mesmo molde dos livros. O campo de texto da página do item (Anotações do filme; Resenha do anime e da série) é o editor do Caderno, grava sozinho e tem **Abrir no Caderno**; o texto de cada sessão vira `### data` na nota e o que se edita lá volta para o item, sem nunca apagar nada. O filme não tem resenha própria, então a nota dele nasce só com Anotações, e importar o Letterboxd sem review não cria nota. A Mai ganhou, pela primeira vez, um campo para editar as anotações da série. Para levar os textos que já existem: `scripts/migrate_kurisu_notes.py`. Falta a Komi (3c).
- **Caderno da Kurisu (spec 080, fatia 3 — Frieren):** a resenha do livro agora é uma nota do Caderno (`Livros/<Título>.md`): o campo "Resenha" da página do livro é o mesmo editor do Caderno (com `@` e `/`), grava sozinho e tem o botão **Abrir no Caderno**. As **sessões** viram `### data` e as **marcações** viram citações coloridas (`> [!QUOTE|rosa] Pág. 27`) na própria nota; o que a Frieren, o Hermes ou o Telegram gravam aparece na nota e o que se edita na nota volta para o livro. Nada é apagado do livro porque sumiu da nota. Dentro da nota, uma faixa mostra o livro de origem, abre a página dele e avisa se a última sincronização falhou. Se o texto muda em dois lugares ao mesmo tempo, o que foi digitado vai para uma cópia de conflito. Para levar os textos que já existem: `scripts/migrate_kurisu_notes.py` (simula por padrão; `--apply` grava). Akane, Marin, Mai e Komi seguem o mesmo molde na próxima fatia.
- **Caderno da Kurisu (spec 080, fatia 2):** `[[links]]` pelo nome do arquivo (com `#título` e `|apelido`; link para nota que não existe aparece tracejado e, ao clicar, cria a nota), painel **Conexões** no fim de cada nota (quem cita a nota, com a linha em volta; trechos citados sem link, com **Linkar** e **Linkar todas**; pessoas e itens citados), `@` para citar pessoas da Komi (a nota passa a aparecer na Memória delas) e `/` para citar itens da Kaguya, Akane, Frieren, Marin, Mai e Yato. Mudar o `# Título` renomeia o arquivo sozinho e atualiza os links das outras notas; mover nota ou pasta também. Modelos (pasta `Modelos/`, com `{{title}}`, `{{date}}` e `{{time}}`; já vem com Reunião, Estudo e Nota do dia) e **Nota de hoje** (`Notas do dia/AAAA-MM-DD.md`, separada do diário da Violet).
- **Caderno da Kurisu (spec 080, fatia 1):** a Kurisu ganhou página (`/kurisu`) com um caderno de notas em Markdown no estilo Obsidian/Bear — pastas como navegação principal e `#tags` aninhadas como secundária, editor com a sintaxe que some fora do cursor (títulos, negrito, marca-texto, checklist, callouts, código, tabelas), gravação automática, versões, lixeira com Desfazer, busca sem acento e seletor rápido (Ctrl+O). Editar a mesma nota em dois lugares nunca sobrescreve: o texto vira uma cópia de conflito. O editor também entrou no Design System (`NoteEditor`).
- **Widgets Android (spec 079):** Tarefas (qualquer visão, lista, filtro ou tag), Agenda e Hábitos (grade, anel e semana) na tela inicial, com Jetpack Glance, tela de configuração, modo discreto por widget, atualização a cada 30 min e "Desfazer" ao concluir/marcar. Token próprio dos widgets (`/api/widgets/*`), que não abre o resto da API.
- Aba **Widgets** no `/design`: mockups dos widgets da tela inicial do Android no tamanho real — lista de tarefas e agenda configuráveis (qualquer visão, lista, filtro ou tag, com tela de configuração e prévia), hábitos (grade, anel, semana), chat da Makima, leitura da Frieren (+10 páginas / +1 capítulo com Desfazer) e sugestões (foco, livre pra gastar, filme de hoje sorteado da watchlist, assistindo, diário, pessoas) — com estados (vazio, carregando, sem login, desatualizado) e modo discreto por widget (cada um com o seu; o hábito do anel e da semana é escolhido na configuração). Só desenho para aprovação; o widget nativo vem depois (plano em `docs/planos/app_android/etapa-5-widgets.md`).

## [0.63.0] - 2026-12-01

### Fixed
- Restaurar várias tarefas de uma vez pela lixeira (`POST /api/tasks/trash/restore`) respondia erro 422, porque a rota de restaurar uma tarefa (`/{task_id}/restore`) interceptava o caminho. A rota agora só aceita número no id.

### Added
- **Central de Avisos** (spec 078): uma tela (`/avisos`) para ler tudo o que os agentes enviam — digests, lembretes, alertas e newsletters — com retrato do agente, lida/não lida, arquivar/desarquivar (com Desfazer), filtro por agente e atalhos (j/k, e, u). Leitura no papel, com escolha de fonte (limpa, serifada, máquina, à mão), tamanho, largura e papel pautado. Sino com contador em todas as páginas e badge na barra inferior do celular. Duas colunas no desktop; no celular a lista e a leitura em tela cheia.
- Tela **Canais**: para cada tipo de aviso, onde mais ele deve chegar (push, WhatsApp, Discord, Telegram); a central está sempre ligada, então dá para desligar os digests do WhatsApp/Discord sem perder nada. Texto longo no push abre o aviso inteiro (`makima://avisos/<id>`).
- **Newsletters** (Lucy): e-mails de Knowledge detectados como newsletter ganham a sub-tag `Knowledge/Newsletter` no Gmail, entram na central com o texto na íntegra (HTML sanitizado; imagens só sob demanda) e um resumo de 2–3 frases, com **Ocultar** e **Descadastrar** (one-click por `List-Unsubscribe`, ou abre o link). O digest da Lucy passa a só contar quantas vieram. Piloto: `scripts/lucy_newsletter_backfill.py` (últimos 7 dias, dry-run por padrão).
- Testes: smoke de **todos** os endpoints do webapp (um caso por rota: existe, não é interceptada por outra, responde sem erro de servidor e exige login), com uma trava que falha se algum endpoint ficar de fora (`tests/routers`).
- Testes de integração com PostgreSQL real da API (tarefas e finanças) e dos módulos que ainda não tinham teste: Mai (séries), MyAnimeList da Marin, memória da Kurisu, foco/revisão/templates/contextos da Kaguya, lista de compras e empréstimos da Nami, scripts agendados (cobranças, alertas, relatório, backup), agendador, servidor MCP do Calendar e histórico do chat.
- Testes de contrato dos `toolset.py` de todos os agentes e dos provedores de calendário, Memória da Komi, hábitos e metas.
- Frontend: testes de `pages/mai` e `pages/yato` (datas, passos do protocolo, componentes) e de contrato dos wrappers `maiApi` e `yatoApi`.

### Changed
- Design System v3, "Vidro Líquido": visual novo no espírito da Apple com Liquid Glass em intensidade máxima (barra lateral, topo, cartões, listas agrupadas, banner com o personagem em pé, controles em cápsula, menus e janelas). Paleta neutra fria, fonte do sistema (Inter de reserva), cantos e sombras novos, fundo com manchas da cor do agente. Nenhuma função mudou.
- Os 8 estilos de arte dos agentes (Kaguya, Violet, Akane, Frieren, Marin, Komi, Nami e o exemplo) viraram só a voz tipográfica (fonte do título e do banner); o material é o mesmo em todos.

### Added
- Design System v2, movimento: escala única de tempos, curvas, distâncias e desfoques; modais e painéis agora **saem** com animação (mais rápida que a entrada); abas e seletores ganham indicador que desliza; novos `Collapse`, `Swap` e `TextReveal` (título que entra palavra por palavra). Tudo para com "Reduzir animações".
- `/design` ganha a aba **Laboratório** para comparar 3 direções lado a lado antes de construir, e a prévia `/design-preview.html` abre a referência sem login em desenvolvimento.
- Ferramentas de design no repo (Transitions.dev, Taste Skill, Stageshow, React Bits) com a regra de quando usar cada uma na skill `makima-design-system`.

### Changed
- O lint do Design System reprova duração ou curva escrita à mão (`no-literal-motion`); Kaguya, Komi, Makima e `/design` passaram a usar os tokens.

## [0.62.0] - 2026-11-28

### Added
- Página inicial **Hoje**: a home da Makima vira um painel do dia — o que está acontecendo agora (foco ativo e próximo compromisso), o que pede ação (tarefas vencidas, contas a pagar, aniversários) e "Seus números" que você escolhe, oculta e reordena. A aba **Agentes** traz a grade de agentes com um número vivo e a ação rápida de cada um. Barra inferior no celular.
- Home: **captura universal** — uma linha ("gastei 32 no ifood", "ligar pro contador amanhã", "comprar presente @Bia") vira gasto, receita ou tarefa, sempre mostrando o que foi entendido antes de salvar e com Desfazer.
- Home: **busca em tudo** no `Ctrl+K` — acha tarefas, pessoas, livros, filmes, animes, séries e lançamentos de todos os agentes (o diário fica de fora).
- Home: aba **Conversar** — chat com a Makima (Hermes) com resposta em tempo real e cartões do que os agentes fizeram. Fica desligado até o servidor do chat ser ativado (`hermes/CLAUDE.md`).
- Home, polida de UX: a **captura** agora mostra uma prévia que dá para **corrigir** (tipo, descrição, valor, categoria, data), foca no Salvar, cancela com Esc e **guarda no aparelho quando falta internet**; o **chat** mostra a resposta formatada (negrito e listas), descreve em português o que a Makima fez, tem botão **Parar**, caixa que cresce e, no celular, Enter quebra a linha; a tela **Hoje** tem um título só, atualiza sozinha (a contagem do foco anda) e deixa editar os números ali mesmo; aba **Agentes** mais limpa e botões com alvo de toque de 44 px.
- Kaguya (Meu Dia): nova seção **Atrasadas** — tarefas que venceram antes de hoje e nunca entraram no Meu Dia, com o botão *Puxar* para trazer a que você quiser (mostra 5 e abre o resto em *Ver todas*). Não aparece o que está em Homolog/Blocked/Backlog nem o que está aguardando/algum dia.
- Violet: **Não ditos** — um lugar para registrar o que você queria dizer a alguém e não pode, não quer ou não consegue. Escolha a pessoa (Komi), escreva, diga o porquê com um toque e depois marque *acabei falando* ou *deixei ir*. O texto fica borrado até tocar; na Komi aparece só "Algo não dito", sem o conteúdo; a Violet usa como contexto sem citar. Funciona no site e no app (inclusive sem internet e por atalho do ícone).
- App Android: botões *Concluir · Adiar 1h · Amanhã* direto na notificação do lembrete de tarefa.
- App Android: criar tarefa, concluir tarefa, lançar gasto, marcar hábito e escrever um momento no diário **sem internet** — ficam no aparelho (com aviso "N aguardam a internet") e são enviados quando a conexão volta, sem duplicar.
- App Android: APK assinado com a chave definitiva, gerado sozinho no GitHub a cada mudança de tela (dá para baixar sem PC), e `npm run android:install` para gerar e instalar pelo terminal, sem abrir o Android Studio. A versão do app passa a seguir a do Makima.
- App Android: atalhos ao segurar o ícone (nova tarefa, novo gasto, diário, iniciar foco), *Compartilhar → Makima* (links do Letterboxd, TMDB, MyAnimeList, AniList e Google Livros) e microfone na captura rápida.

### Fixed
- Chat: ao terminar uma resposta, a tela voltava ao histórico antigo e apagava as mensagens novas.
- Chat: ferramentas só de consulta (como checar orçamento) apareciam como "algo que a Makima fez"; verbos como remover, arquivar e escrever no diário agora contam.
- Tela Hoje: o aviso de conta dizia "Pagar" mas só abria a Nami; agora diz "Ver".
- Kaguya (Meu Dia): os **eventos criados na Kaguya** (tarefas do tipo evento) agora aparecem na Agenda e na linha do dia, abrem ao clicar e contam como compromisso no tempo livre. Antes sumiam, porque o Meu Dia só lia o Google.
- Kaguya: eventos de dias passados **se fecham sozinhos** (job diário 00:10, `close_past_events`) — as listas não acumulam evento aberto e, nos recorrentes, a próxima ocorrência nasce. Não contam como "tarefa feita" nas estatísticas nem nas Concluídas, e o evento no Google não ganha "✓".
- Kaguya (listas e Kanban): evento que já passou aparece **neutro** (sem vermelho) e agrupa em "Passados", não em "Atrasadas".
- Kaguya (digest da manhã e Telegram): os **eventos da Kaguya entram na Agenda do digest** e no cálculo de tempo livre (antes apareciam como tarefa e podiam ser sugeridos); o resumo do Meu Dia diz quantas atrasadas há para puxar e quantos compromissos tem hoje.
- Kaguya: **evento nunca fica atrasado** — não aparece em Atrasadas, nas Pendências de ontem, no resumo da manhã, no alarme de "venceu" nem em "Hoje + Vencidas" depois do dia. O aviso do evento continua sendo o lembrete antes do início.
- App Android: o **topo das telas não fica mais cortado** pela barra de status/câmera (Design System, Hub, Mai e Yato reservam a área segura em cima e embaixo; rodapé de modais, avisos e barra de gestos também).
- App Android (menus): lupa no topo abre busca e comandos (antes sumiam no celular); "Mais" marca a seção atual; a gaveta prende o foco e leva "Voltar à Makima/Trocar de agente" para o topo; menus "…" não saem mais pela direita; captura rápida ganhou *Salvar* e *Formulário completo*; Voltar, abas e remover filtro com alvo de toque de 44px; barra de baixo e botão flutuante saem da frente quando o teclado abre.
- App Android (Kaguya): arrastar cartão do Kanban só começa após segurar o dedo; botões da lista de calendários sempre visíveis no toque; Espaço no topo só com ícones.
- Mai e Yato no celular: "Voltar à Makima" na Mai, barra de abas na Mai, ícones com rótulo no Yato; Hub com atalhos da Kaguya direto na ação e contagem de agentes correta.
- App Android: tocar numa notificação ou link com o app já aberto na mesma tela agora abre o destino.

## [0.61.0] - 2026-10-29

### Added
- Frieren acompanha capítulos e volumes (mangá e audiobook), com troca de unidade mesmo com sessões e capítulo/volume inicial para numeração contínua.
- Sincronização de mangás com o MyAnimeList (pull e push).

## [0.60.0] - 2026-10-20

### Added
- Status do Kanban e do GTD lidos pelo que significam (Homolog, Blocked, Backlog, aguardando, algum dia).
- Gerenciar e reordenar por arrasto as colunas de cada lista.
- Duração e horário sincronizados, com relógio 24h no lugar do TimePicker.

## [0.59.0] - 2026-10-19

### Added
- Conversa no Conselho do Dia: responder e a Violet responde.
- Backfill retroativo das @menções do diário para a Komi.

### Fixed
- Editar um momento mostra só o nome dos chips e respeita a fonte do dia.

## [0.58.1] - 2026-10-19

### Fixed
- Tipo de `komiApi.search` restaurado (quebrava o build do front).

## [0.58.0] - 2026-10-18

### Added
- Komi no Design System (spec 077): três nomes, espaço Pessoal/Trabalho, aniversário como evento com lembrete (sem tarefa), interações, anotações com IA, mesclar, relações e grupos.
- Contrato de integração `agents/komi/integration.py` para qualquer agente se ligar às pessoas.
- Frieren: quadrinhos não somam páginas nas estatísticas, mas contam dias lidos.

## [0.57.1] - 2026-10-14

### Added
- Fluxo Impeccable obrigatório sobre o Design System.

### Fixed
- Botão Adicionar livro sempre visível em Início, Biblioteca, Quero ler e Wishlist.

## [0.57.0] - 2026-10-12

### Added
- Violet no Design System (spec 076): escrever no celular, @Komi, `/referências`, fontes de escrita, Cartas, Emoções, Refletir, força da escrita e Insights.
- Heatmap de favoritos e escrever direto no bullet.

### Fixed
- Cliente do Gemini da IA da Violet mantido vivo.

## [0.56.0] - 2026-10-12

### Added
- Matriz de Eisenhower como visão de lista e de grupo, com busca, filtros e ordenação.
- Modal único de Filtros (Tipo, "todas menos estas" e regras avançadas) na Lista, no Quadro, nas Matrizes e no Calendário.

## [0.55.1] - 2026-10-12

### Fixed
- Cards da Matriz de Eisenhower voltam a ter estilo e o calendário ocupa a largura toda no espaço Trabalho.

## [0.55.0] - 2026-10-11

### Added
- Kaguya no Design System (spec 075): shell novo com Meu Dia, listas e visões, Kanban, Eisenhower, Calendário, Hábitos, Foco, Metas, Experimentos, Inbox e revisão semanal.
- Espaços Trabalho e Pessoal em todas as consultas, agenda de trabalho, dois tempos livres, dependências entre tarefas, edição em massa com desfazer, logbook, lixeira completa e templates.
- Estatísticas de tarefas e planejamento; paridade no Telegram/Hermes; arte "Shuchiin".

### Changed
- "Hoje" sempre em America/Sao_Paulo (`agents/kaguya/tz.py`); excluir lista deixa de ser arquivar.

### Fixed
- Cascata em todos os níveis, recorrência sem perda de dados e espelho do Google Calendar sem eventos órfãos.

### Removed
- Shell legado da Kaguya.

## [0.54.0] - 2026-10-08

### Added
- Marin no Design System (spec 074): coração, favoritos, data de abandono e estatísticas no `StatsPayload`.
- Arte "Neon kawaii" e ícones de anime; telas de Início, Catálogo, Quero assistir, Diário, Lançamentos, detalhe, listas e etiquetas.

## [0.53.0] - 2026-10-07

### Added
- Frieren no Design System (spec 073): troca do shell, arte élfica e remoção do legado.

### Fixed
- Estrelas douradas alinhadas às vazias e meia estrela exata.

## [0.52.1] - 2026-10-04

### Fixed
- Cadastro de cinema/streaming ao logar e na página do filme.
- Concluir subtarefa pelo modal usa complete/reopen.

## [0.52.0] - 2026-10-04

### Added
- Akane no Design System (spec 072): estatísticas no contrato `StatsPayload`, arte "Cinema noir", novo shell com Início, Logar, Filmes, Quero ver, Diário, detalhe, listas e etiquetas.

### Removed
- Shell legado da Akane.

## [0.51.0] - 2026-10-02

### Added
- Nami no Design System (specs 070 e 071): plano do mês, faturas derivadas, renda recorrente, captura financeira, arte "Carta náutica", cartões, recorrentes e resumo.

### Changed
- Transferências com sinal e fatura tratada como transferência, com saldos reais.

### Removed
- Telas antigas da Nami (rotas redirecionadas).

## [0.50.1] - 2026-10-02

### Fixed
- `tokens:check` ignora CRLF (o git converte fim de linha no Windows).

## [0.50.0] - 2026-10-02

### Added
- Fundação do Design System Makima: tokens `--ds-*`, componentes e página de referência `/design`.

## [0.49.0] - 2026-10-02

### Added
- `makima-mcp` publicado no loopback do host (túnel SSH) e `/mcp/kaguya` exposto publicamente com token externo escopado.

## [0.48.0] - 2026-09-07

### Added
- Compromissos pedidos ao Hermes passam a ser criados na Kaguya; o Google Calendar vira só leitura.
- Visão de Lista reformada, com o mesmo visual e capacidades em toda lista.
- TaskModal como modal único de tarefa, com título com parser, horários, Pessoas e GTD na criação.

### Fixed
- A data "hoje" congelava na criação da sessão do Hermes.

## [0.47.1] - 2026-09-05

### Fixed
- Adicionar livro sempre usava a 1ª edição da busca.

## [0.47.0] - 2026-09-02

### Added
- Calendar Hub espelhado em calendários dedicados do Google Calendar (spec 069), com a seção "Kaguya - Hábitos" na sidebar.

## [0.46.0] - 2026-08-28

### Added
- Alertas de hábito no Google Calendar e seleção de hábitos para o Meu Dia (spec 067).
- Título e favicon próprios por agente na aba do navegador.
- Nami: CRUD completo e confirmação de exclusão padronizada em todas as telas.

## [0.45.0] - 2026-08-22

### Added
- Yato, agente de viagens (spec 066): roteiro dia a dia, dossiê de mobilidade, checklist e orçamento, com backend e webapp.
- Excluir viagem, item de roteiro, checklist e gasto.

### Changed
- Documentação centralizada no CLAUDE.md (removido o AGENTS.md global).

## [0.44.0] - 2026-08-15

### Added
- Digest matinal da Kaguya (tarefas e agenda) via WhatsApp, com rodapé de modelo, tokens e custo.
- Modo férias, que oculta o contexto Trabalho no Meu Dia e no digest.

### Fixed
- Lucy não arquiva mais a inbox ao gerar o digest; wiki sempre representada no RAG da Kurisu, com retry de quota.

## [0.43.1] - 2026-08-14

### Fixed
- Fuso horário do Hermes passou de UTC para America/Sao_Paulo.

## [0.43.0] - 2026-08-14

### Added
- Voz e imagem funcionando no Hermes (E5).
- Notificações multicanal por webhooks do Hermes e SKILL.md para os 7 domínios que faltavam.
- Lembretes de tarefa como alarme pontual de 5 minutos, no lugar do resumo a cada 4h.

### Fixed
- Pareamento do WhatsApp em modo bot e reforço do SOUL.md contra vazamento de tool calls.

## [0.42.0] - 2026-08-09

### Added
- Hermes Agent em produção (spec 064): host MCP HTTP `makima-mcp` com um servidor por domínio e ponte legada para o ADK.
- Telegram migrado para o Hermes (allowlist, dashboard, modelo Gemini 3.6 flash) e Etapa E6, que levou os 7 domínios restantes para MCP nativo e ativou a Violet.
- Preparação da Etapa E4 (WhatsApp e Discord).

### Fixed
- Proteção anti-DNS-rebinding desligada no `makima-mcp` e vários ajustes de deploy e allowlist.

## [0.41.1] - 2026-08-05

### Changed
- Akane: seletores de contexto redesenhados no idioma visual do shell.

### Fixed
- Sessões legadas, contrato da watchlist, ordenação do diário e quebras de linha em anotações e reviews.

## [0.41.0] - 2026-08-05

### Added
- Kurisu: sync incremental do corpus da wiki no Vertex AI RAG.
- Akane: contexto por sessão (acompanhantes e local).

### Fixed
- Nami: vincular assinatura/conta fixa a conta ou cartão.

## [0.40.0] - 2026-07-30

### Added
- Marin: correção de bugs, sync bidirecional com o MyAnimeList e gaps de UI (052–054); botão "Atualizar Dados".
- Kaguya: foco gameficado, com floresta, hábitos e overview de falhas (spec 062).
- Botão "+ Adicionar tarefa" no board de grupo.

## [0.39.0] - 2026-07-28

### Added
- Nami: Parcelamentos (041), Dashboard com health score e pagamento de fatura (042), QoL com edição, exportação e filtros (043), Contas Fixas (044), Lista de Compras (045) e dívidas unificadas, cross-agent e jobs agendados (046–048).
- Akane: reforma hi-fi do front seguindo o design handoff.

### Fixed
- Usos de `date.today()` (UTC) no router de finanças; telas brancas e estrelas da Akane; classes CSS prefixadas com `ak-`.

## [0.38.0] - 2026-07-27

### Added
- Akane: carga histórica do Letterboxd (050), funcionalidades do backend expostas na UI (051), caixa de pesquisa contextual e busca em "Escolher favoritos".

### Fixed
- Dez bugs de backend, sync e webapp (049); diário vem só do `diary.csv`, `reviews.csv` passa a ser importado.

## [0.37.0] - 2026-07-27

### Added
- Revisão semanal guiada (035), Metas e Hábitos cross-agent (036), Foco/Pomodoro (037), Meu Dia com contexto Trabalho/Pessoal (038) e arquivar listas com localização nos eventos (039).

## [0.36.0] - 2026-07-26

### Added
- GTD core na Kaguya: status reais, contextos e views de mercado (spec 034).
- Violet: Conselho do Dia, com persona Kurisu, RAG e Gemini (spec 061), contagem de tokens e toggle de expandir.

### Fixed
- Fuso ao empurrar tarefas para o Google Calendar e dois erros que quebravam o build/migração.

## [0.35.1] - 2026-07-07

### Fixed
- Nami: fuso de São Paulo, `GROUP BY` seguro e assinaturas com `account_id`/`card_id` (spec 040).
- Kaguya: permitir limpar a descrição de uma tarefa.

## [0.35.0] - 2026-07-06

### Added
- Frieren: página do livro editável com marcações coloridas, gestão de estantes, Biblioteca unificada por status e editor de resenha inline (spec 033).

### Fixed
- Heatmap com meses em linha única e ano completo (Frieren e Violet).

## [0.34.0] - 2026-07-06

### Added
- Scheduler de jobs recorrentes (container `makima-scheduler`), spec 032.
- Lucy, agente de email (Gmail), somente leitura.
- Favicon da Makima nas abas do navegador.

## [0.33.1] - 2026-07-03

### Fixed
- Editar um bullet já analisado não reverte a análise; novo botão de re-analisar.

## [0.33.0] - 2026-07-03

### Added
- Tutor de Idiomas na Violet, com análise de escrita via Gemini (spec 031).
- Kaguya lembra, por lista, a ordenação, o filtro de prioridade, "mostrar concluídas" e a visão (Lista × Kanban).
- Indicador de nota na lista e editor Markdown redimensionável e colapsável.

## [0.32.0] - 2026-07-01

### Added
- Tiny Experiments na Kaguya (spec 029): schema, motor puro de aderência, lógica, REST e UI.
- Metas na Kaguya (spec 030): áreas, marcos, vínculos e progresso, com vínculo de experimentos a metas.

## [0.31.0] - 2026-06-30

### Added
- Memória unificada da Kurisu (spec 028): busca multi-corpus com ponderação por recência, exporters de diário e tarefas, sync incremental por hash e serviço `kurisu-sync`.
- Subtarefas com data aparecem no calendário e no Meu Dia.

## [0.30.1] - 2026-06-28

### Fixed
- HTML do Telegram: tags `ul`/`li` não suportadas viram bullets.
- Ingester completa os arquivos que faltaram depois de truncar o import.

## [0.30.0] - 2026-06-28

### Added
- Kurisu: base de conhecimento ativa no Vertex AI RAG (modo Serverless).

## [0.29.1] - 2026-06-28

### Fixed
- Backup do PostgreSQL, que nunca tinha funcionado.
- Busca de pessoa nas Cartas da Violet.

## [0.29.0] - 2026-06-27

### Added
- Sidebar com listas e grupos reordenáveis por arrasto e grupos recolhíveis.
- Violet: seção de Cartas na tela Escrever.

### Fixed
- Limpar a data de uma tarefa agora persiste.

## [0.28.1] - 2026-06-26

### Fixed
- Mover e redimensionar tarefas no calendário (drag, fantasma, atualização sem piscar).
- Ordenar e mostrar concluídas em tarefas e subtarefas.

## [0.28.0] - 2026-06-26

### Added
- Eventos do Google Calendar na timeline do Meu Dia, integrados à capacidade do dia.
- Campo de duração com alça de resize na timeline e no calendário; arrastar em espaço vazio abre o modal de nova tarefa.

### Changed
- `gcal_sync` em fire-and-forget e `list_events` em paralelo.

### Fixed
- Tarefas 3h adiantadas no calendário (UTC vs UTC-3) e offset duplicado no drag.

## [0.27.1] - 2026-06-23

### Fixed
- Datas aceitam MM-DD, fim do loop de sync Komi↔Kaguya, erro de data inválida no cadastro e `updated_at` duplicado em `update_person`.

## [0.27.0] - 2026-06-23

### Added
- Sync bidirecional de aniversários entre Komi e Kaguya (spec 026).
- Skills do Spec Kit adicionadas ao repo.

## [0.26.1] - 2026-06-22

### Fixed
- Textarea do bullet da Violet cresce com o conteúdo, sem barra de rolagem.
- Plano da spec 026 (sync de aniversários) registrado.

## [0.26.0] - 2026-06-22

### Added
- Pickers de data e hora próprios do tema.
- Editor de notas Markdown nas tarefas, com @menções e `[[tarefas]]`.
- Kanban de Grupo (board agregado por status), visão de Lista do grupo e cópia de colunas entre boards.
- Marin, Mai e Komi como fontes do Calendar Hub.

### Changed
- Cache do Google Calendar (TTL de 60s/300s).

## [0.25.1] - 2026-06-20

### Fixed
- Crash do `AssigneePicker` e HTTP 400 ao criar subtarefa inline na árvore.

## [0.25.0] - 2026-06-19

### Added
- Eisenhower, Lista e Meu Dia migrados para `@dnd-kit` (spec 025).
- Árvore hierárquica de tarefas com N níveis e pessoas atribuídas.

### Fixed
- Violação de Rules of Hooks no `TodayScreen` e flash do spinner ao soltar cards.

## [0.24.0] - 2026-06-18

### Added
- Kanban reescrito com `@dnd-kit` (drag fluido, atualização otimista, reordenação) e reskin "vidro" (spec 024).
- Views de Kanban configuráveis, com seletor, filtros, edição e exclusão de colunas e seletor de lista.

### Fixed
- Editar tarefa não joga mais o card para a primeira coluna; HTTP 500 no Meu Dia.

## [0.23.1] - 2026-06-17

### Fixed
- Bullets escritos depois das 21h caíam no dia seguinte (UTC vs UTC-3).

## [0.23.0] - 2026-06-17

### Added
- Makima Hub: tela inicial em `/` sem sidebar, alimentada pelo endpoint agregador `/api/hub/summary` (spec 023).

## [0.22.1] - 2026-06-16

### Fixed
- CSS da Frieren isolado em `.frieren-shell`, evitando colisão entre shells.

## [0.22.0] - 2026-06-15

### Added
- Komi (pessoas e contatos): shell com 7 telas, `PersonPicker` reutilizável e entrada na sidebar global.
- Calendar Hub reescrito no tema "ágora" e com calendários do Google separados por conta.
- Violet: botão de calendário para abrir qualquer data.

### Fixed
- Datetimes do Google Calendar normalizados para UTC-3.

## [0.21.0] - 2026-06-15

### Added
- Marin: reescrita pixel-perfect do frontend, 7 telas fiéis ao design handoff.
- Mai: paridade de design (Início e Estatísticas), checkbox de episódios com marcação cumulativa e por temporada, sincronização automática de temporadas e episódios.

### Changed
- TMDB passa de Bearer v4 para api_key v3 (Akane, Marin e Mai).

## [0.20.1] - 2026-06-14

### Added
- Retratos da Mai e da Marin no hero e na sidebar; script de enriquecimento em lote pós-sync do MAL.

### Fixed
- Classes CSS da Mai e CSS completo do shell de animes, que estava quebrado.

## [0.20.0] - 2026-06-13

### Added
- Akane (filmes, estilo Letterboxd), spec 015.
- Marin (animes), spec 021, agente + webapp.
- Mai Sakurajima (séries de TV), spec 022.

## [0.19.0] - 2026-06-13

### Added
- Calendar Hub: agregador de calendários com day/week/month, sidebar de calendários e seletor de variante.
- Espelho de tarefas no Google Calendar (`gcal_sync`), com agenda pessoal e aviso quando o token é revogado.
- Providers do Calendar Hub para Nami, Frieren e Diário.
- Command Palette ⌘K, atalhos e recorrência no quick-add (fatia 018).

### Fixed
- Migração idempotente de `google_event_id`, cores OKLCH dos eventos e nomes na sidebar.

## [0.18.0] - 2026-06-13

### Added
- Meu Dia com time-blocking (capacidade do dia) e Matriz de Eisenhower (fatias 016 e 017).
- Documentação completa do PostgreSQL.

## [0.17.1] - 2026-06-12

### Changed
- Score do hábito reescrito no modelo "caixa d'água", com 3 dimensões.

## [0.17.0] - 2026-06-12

### Added
- Hábitos na Kaguya: check-ins, "força" do hábito e UI no webapp (fatia 014).

## [0.16.0] - 2026-06-12

### Added
- Tags nas tarefas, com seletor de cor no modal.
- Smart-lists (filtros salvos) e calendário de tarefas, incluindo built-ins GTD.

## [0.15.0] - 2026-06-11

### Added
- Datas e recorrência (RRULE) nas tarefas, no webapp e no agente.
- Criação e gestão de grupos de lista no webapp.

### Fixed
- Tarefas apareciam e podiam ser criadas direto no Kanban.

## [0.14.0] - 2026-06-11

### Added
- Kaguya própria sobre PostgreSQL (Tasks MVP): schema, lógica de tarefas, rotas `/api/tasks/*`, shell React no webapp e agente reescrito.
- Pagamento atômico: completar a tarefa e lançar a despesa na mesma transação.

### Removed
- Dependência do TickTick.

## [0.13.0] - 2026-06-10

### Added
- Violet: registro emocional TCC (spec 006), heatmap que pinta os dias com favorito (008) e abre o dia ao clicar (009).
- Frieren: carrossel rolável e busca no registro de leitura, editar e apagar logs.

## [0.12.1] - 2026-06-10

### Fixed
- Imagens das personagens servidas da raiz do `dist`.
- Heatmap da Frieren com grade contínua.

## [0.12.0] - 2026-06-09

### Added
- Violet: diário em formato bullet journal (spec 003).
- Nami: SPA de finanças refeita com fidelidade ao design de referência (spec 002).
- Kaguya: spec e planejamento da seção de tarefas no webapp.

### Fixed
- Heatmap da Violet por mês no estilo GitHub, HTTP 400 ao lançar na Nami e Dashboard travado em junho.

## [0.11.0] - 2026-06-09

### Added
- Novo shell da Frieren com 9 telas (Início, Catálogo, Detalhe, Quero ler, Wishlist, Estantes, Atividade, Resenhas, Estatísticas).
- Modal de adicionar livro com busca no Google Books, exclusão com confirmação inline e seletor de data ao registrar leitura.

## [0.10.0] - 2026-06-08

### Added
- Tema escuro com sidebar de personagens para todo o webapp.
- Redesign do Diário (literary noir, depois layout "Journalistic" com sidebar à direita).
- CRUD completo: exclusão em todas as entidades do webapp e edição/remoção pelo Telegram.
- Novos status de livro (estante/wishlist), com preço e link de loja.

## [0.9.1] - 2026-06-07

### Fixed
- `books.py` migrado para PostgreSQL; conversão de `Decimal` para `float` e schema de `transactions`.

## [0.9.0] - 2026-06-07

### Changed
- Banco migrado do BigQuery para PostgreSQL: módulo de conexão compartilhado, schemas da Nami e da Frieren, script de migração e tools reescritas.

### Added
- Edição de metadados do livro (PATCH `/api/books/{id}/metadata`), abas Estante e Lista de Desejos.
- Adminer e serviço de backup do PostgreSQL.

## [0.8.1] - 2026-06-06

### Fixed
- Heatmap do diário com 52 semanas, como especificado.
- Memory leak, closure velha e busca no frontend do diário.
- Fuso horário de `todayISO`/`calcStreak` e validação do formato de data na API.

## [0.8.0] - 2026-06-06

### Added
- Webapp de Livros (Frieren), Fatia 3.
- Diário pessoal (Violet), Fatia 4: backend e frontend.

### Fixed
- Sete problemas de robustez apontados em revisão de código do diário.

## [0.7.1] - 2026-06-06

### Fixed
- Campos trocados entre API e telas de Dashboard, Cartões, Orçamentos e Contas.
- `vite-env.d.ts` para o import de CSS compilar no TypeScript.

## [0.7.0] - 2026-06-06

### Added
- Primeira versão do webapp: interface web de finanças (Fatias 0, 1 e 2).

## [0.6.0] - 2026-06-05

### Added
- Nami expandida: parcelas, cartões de crédito, empréstimos (PRICE/SAC, simulações, avalanche), orçamento por envelope e score de saúde financeira de 0 a 100.
- Contas dinâmicas (tabela `accounts`) no lugar da lista fixa; cartões vinculados a contas correntes.
- Wizards `/criar_conta` e `/criar_cartao` com botões inline.

### Changed
- `transactions` passa a ser a única fonte da verdade do saldo dos cartões.

## [0.5.0] - 2026-06-04

### Added
- Menu interativo de livros no Telegram com botões inline e capa via `send_photo`.
- Busca por ISBN-10/13, filtro por editora e `finish_book` com datas retroativas.
- Sessões por domínio no coordinator, mais os comandos `/tokens` e `/limpar`.

### Fixed
- Busca normaliza acentos e pontuação e tenta o título por segmentos quando o subtítulo atrapalha.

## [0.4.1] - 2026-06-04

### Changed
- Sessões migradas para o PostgreSQL gerenciado pelo Dokploy (driver asyncpg, rede `dokploy-network`).
- Modelo atualizado para `gemini-2.5-flash`.

### Added
- Tool `update_book_pages` para corrigir o total de páginas.

### Fixed
- Texto de eventos não finais dos sub-agentes agora é capturado; recuperação automática de `SessionNotFoundError`.

## [0.4.0] - 2026-06-04

### Added
- Frieren, agente de livros: catálogo e logs de leitura (BigQuery), busca na Google Books API, `add_book`, `log_reading` com cálculo de delta, `finish_book`, estatísticas.
- Frieren registrada como sub-agente da Makima.

## [0.3.1] - 2026-06-02

### Fixed
- `VertexAiRagRetrieval` atualizado para a nova API do ADK.
- Containers renomeados para não conflitar com instâncias anteriores.

## [0.3.0] - 2026-06-02

### Added
- Kurisu, agente de base de conhecimento (Vertex AI RAG), ligada ao coordinator.
- Persistência de sessão em PostgreSQL.
- Script de status do TickTick para o hook de início de sessão.

## [0.2.0] - 2026-05-31

### Added
- Kaguya (tarefas) integrada ao TickTick por um servidor MCP próprio com 14 tools genéricas.
- Tools cruzadas Kaguya + Nami: `complete_payment_task` e `create_expense_reminder`.
- Servidor MCP do Google Calendar (lê todos os calendários, escreve só no principal) e script de autorização OAuth.

### Changed
- Kaguya passou a consumir as tools via `McpToolset`, com o coordinator inicializando o MCP de forma assíncrona.

### Fixed
- Token mascarado nos logs, expiração de credencial e fuso no Calendar MCP.

## [0.1.0] - 2026-05-30

### Added
- Coordinator Makima em Google ADK, atendendo pelo Telegram, com a personalidade inspirada em Chainsaw Man e o prefixo **Makima:** nas respostas.
- Nami (finanças) com tools de lançamento, consulta, resumo de gastos, tendência e assinaturas, usando BigQuery.
- Testes unitários das tools de consulta e de assinaturas.

### Fixed
- A Makima voltou a usar `sub_agents` (o `AgentTool` quebrava a resposta final).
- Nami salva na hora, sem pedir confirmação; credenciais GCP passam a vir de `GCP_CREDENTIALS_JSON`.

[Unreleased]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.85.0...HEAD
[0.85.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.84.2...v0.85.0
[0.84.2]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.84.1...v0.84.2
[0.84.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.84.0...v0.84.1
[0.84.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.83.0...v0.84.0
[0.83.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.82.0...v0.83.0
[0.82.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.81.0...v0.82.0
[0.81.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.80.0...v0.81.0
[0.80.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.79.0...v0.80.0
[0.79.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.78.0...v0.79.0
[0.78.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.77.0...v0.78.0
[0.77.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.76.0...v0.77.0
[0.76.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.75.0...v0.76.0
[0.75.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.74.0...v0.75.0
[0.74.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.73.0...v0.74.0
[0.73.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.72.0...v0.73.0
[0.72.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.71.0...v0.72.0
[0.71.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.70.0...v0.71.0
[0.70.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.69.0...v0.70.0
[0.69.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.68.0...v0.69.0
[0.68.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.67.0...v0.68.0
[0.67.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.66.0...v0.67.0
[0.66.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.65.0...v0.66.0
[0.65.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.64.0...v0.65.0
[0.64.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.63.0...v0.64.0
[0.63.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.62.0...v0.63.0
[0.62.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.61.0...v0.62.0
[0.61.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.60.0...v0.61.0
[0.60.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.59.0...v0.60.0
[0.59.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.58.1...v0.59.0
[0.58.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.58.0...v0.58.1
[0.58.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.57.1...v0.58.0
[0.57.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.57.0...v0.57.1
[0.57.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.56.0...v0.57.0
[0.56.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.55.1...v0.56.0
[0.55.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.55.0...v0.55.1
[0.55.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.54.0...v0.55.0
[0.54.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.53.0...v0.54.0
[0.53.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.52.1...v0.53.0
[0.52.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.52.0...v0.52.1
[0.52.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.51.0...v0.52.0
[0.51.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.50.1...v0.51.0
[0.50.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.50.0...v0.50.1
[0.50.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.49.0...v0.50.0
[0.49.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.48.0...v0.49.0
[0.48.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.47.1...v0.48.0
[0.47.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.47.0...v0.47.1
[0.47.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.46.0...v0.47.0
[0.46.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.45.0...v0.46.0
[0.45.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.44.0...v0.45.0
[0.44.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.43.1...v0.44.0
[0.43.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.43.0...v0.43.1
[0.43.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.42.0...v0.43.0
[0.42.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.41.1...v0.42.0
[0.41.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.41.0...v0.41.1
[0.41.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.40.0...v0.41.0
[0.40.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.39.0...v0.40.0
[0.39.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.38.0...v0.39.0
[0.38.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.37.0...v0.38.0
[0.37.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.36.0...v0.37.0
[0.36.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.35.1...v0.36.0
[0.35.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.35.0...v0.35.1
[0.35.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.34.0...v0.35.0
[0.34.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.33.1...v0.34.0
[0.33.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.33.0...v0.33.1
[0.33.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.32.0...v0.33.0
[0.32.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.31.0...v0.32.0
[0.31.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.30.1...v0.31.0
[0.30.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.30.0...v0.30.1
[0.30.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.29.1...v0.30.0
[0.29.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.29.0...v0.29.1
[0.29.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.28.1...v0.29.0
[0.28.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.28.0...v0.28.1
[0.28.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.27.1...v0.28.0
[0.27.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.27.0...v0.27.1
[0.27.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.26.1...v0.27.0
[0.26.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.26.0...v0.26.1
[0.26.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.25.1...v0.26.0
[0.25.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.25.0...v0.25.1
[0.25.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.23.1...v0.24.0
[0.23.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.23.0...v0.23.1
[0.23.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.22.1...v0.23.0
[0.22.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.22.0...v0.22.1
[0.22.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.20.1...v0.21.0
[0.20.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.20.0...v0.20.1
[0.20.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.17.1...v0.18.0
[0.17.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.12.1...v0.13.0
[0.12.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.9.1...v0.10.0
[0.9.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/GustavoBarreto13/makima_personal_agent/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/GustavoBarreto13/makima_personal_agent/releases/tag/v0.1.0
