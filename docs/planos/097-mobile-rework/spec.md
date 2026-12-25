# Spec 097 — Mobile Rework da Makima no Android

**Proposta de produto** · [Base Android](../app_android/README.md) · [Makima Desktop](../093-makima-desktop/spec.md) · [Mapa de telas](../../../webapp/docs/FEATURE_MAP.md)

Quero sair do cinema, marcar o filme como assistido e guardar uma ideia antes de entrar no ônibus. Quero consultar o próximo compromisso, iniciar um foco ou avançar um episódio direto da tela inicial do celular. Quando precisar de detalhes, quero abrir o agente certo e voltar ao que estava fazendo.

A tarefa **Mobile Rework** na Kaguya, em Makima Project, guarda o andamento das entregas. Os números das etapas são referências do documento. As prioridades do backlog não entram automaticamente no Meu dia.

## Ponto de partida e limites

Aproveitar React e TypeScript no webapp, Capacitor no Android e Kotlin com Jetpack Glance para widgets. Preservar login Google, biometria, chat com Hermes, push com ações, links internos, captura e cache existentes. Evoluir o [Hub da spec 087](../../../specs/087-makima-hub/spec.md) e os widgets da spec 079. Hoje há receptores de tarefas, agenda, hábitos e hábito individual, compartilhamento de texto e atalhos para tarefa, gasto, diário, foco e não dito. Esses fluxos precisam continuar funcionando durante a migração.

O primeiro marco deve funcionar sem Windows, relógio, microfone, câmera, localização ou automações. O VPS permanece responsável pelos dados compartilhados. A captura curta é uma porta de entrada para os mesmos registros e regras dos agentes. Nenhuma cópia independente do domínio deve divergir do registro original.

## Sequência de entregas

| Entrega | Etapas | Resultado observável |
|---|---|---|
| Base mobile | 1–2 | Usar com uma mão e alternar entre agentes sem perder trabalho |
| Hoje | 3 | Escolher um primeiro passo ou retomar uma atividade |
| Quick e busca | 4–5 | Registrar e localizar informações sem conhecer a estrutura interna |
| Widgets | 6–7 | Personalizar e agir diretamente na tela inicial |
| Captura externa | 8–10 | Trazer conteúdo de outros aplicativos, câmera e voz |
| Integração Android | 11–12 | Usar avisos, controles e atalhos protegidos |
| Personalização | 13 | Adaptar o painel ao contexto escolhido |
| Offline | 14 | Manter registros recuperáveis até a confirmação do servidor |
| Continuidade | 15 | Retomar no Windows e voltar ao Android |
| Experimentos | 16 | Avaliar integrações avançadas separadamente |

Desenhar os widgets junto com os componentes do Hoje. Antes de ampliar o catálogo, validar a galeria com os quatro widgets atuais. Desde a primeira entrega distinguir falha de confirmação e registro salvo. Só prometer gravação offline durável depois de validar a fila persistente.

## Etapas e critérios de aceite

### 1. Padronizar a experiência mobile dos agentes

**Prioridade alta** · Completar operações frequentes com uma mão, inclusive em telas pequenas e com o teclado aberto.

Definir padrões compartilhados do Design System para ações inferiores, alvos de toque, áreas seguras, painéis expansíveis, listas e formulários curtos. Começar por tarefa, despesa e nota. Preservar posição, filtros, texto e foco após interrupções. Carregar imagens progressivamente e atualizar apenas o conteúdo afetado.

Distinguir carregamento, vazio, dados antigos, envio pendente, falha, confirmação e recuperação. Oferecer botões equivalentes aos gestos. Voltar fecha primeiro o teclado ou painel ativo e protege o rascunho. Manter Desfazer disponível após erro, conflito e recarga.

**Aceite.** Em tela estreita, com fonte ampliada e TalkBack, abrir um registro, alternar de app e voltar. Concluir sem botão encoberto, desfazer após recarregar e verificar que a lista mantém a posição.

### 2. Reorganizar a navegação e a biblioteca de agentes

**Prioridade alta** · Chegar a qualquer agente e voltar ao trabalho anterior sem perder o contexto.

Criar barra inferior com Hoje, Buscar, Registrar, Chat e Apps. O botão central abre a captura sobre a tela atual. Recolher a barra em leitura, edição e estudo imersivo. Integrar o chat existente do Hermes e os especialistas.

Organizar Apps por favoritos e categorias, com busca por nome ou ação, lista ou grade, retratos opcionais, ordem editável e atalhos por agente. Oferecer menu visível além do toque longo. Escolher página inicial e preservar a pilha de navegação de cada área.

**Aceite.** Abrir uma nota, consultar Nami e retornar ao mesmo trecho. Abrir Kaguya pela biblioteca, iniciar uma tarefa pelo menu e testar Voltar, link direto, reabertura e troca de tema.

### 3. Redesenhar o Hoje com ações e atividades em andamento

**Prioridade alta** · Entender o próximo passo sem percorrer uma lista inteira.

Evoluir o Hub com captura, Agora, atalhos, até três prioridades, próximos compromissos e Continuar. Sugerir um primeiro passo leve considerando energia informada, prazo, tempo disponível e sessão ativa. Oferecer começar por 15 minutos, dividir, trocar ou adiar.

Permitir ordenar, ocultar, redimensionar, recolher e restaurar blocos. Continuar reúne leitura, anime, série, jogo, nota, foco e viagem com ações diretas. Tornar finanças opcionais e protegidas. Excluir dados clínicos do resumo. Manter blocos independentes quando uma fonte falhar.

**Aceite.** Validar dia vazio, agenda cheia, retorno após ausência e erro isolado. Retomar uma nota, atualizar um episódio e desfazer sem sair do Hoje. Restaurar a organização anterior sem perder dados.

### 4. Criar o Makima Quick para registros rápidos

**Prioridade alta** · Registrar uma informação frequente em até dois passos além da entrada dos dados.

Unificar botão central, widget, atalho e compartilhamento em um painel com texto, favoritos editáveis, recentes e catálogo por ação. Começar por tarefa, despesa e nota. Usar regras para entradas previsíveis e Hermes para pedidos livres permitidos. Vincular voz quando disponível.

Pré-preencher apenas sugestões editáveis. Pedir o dado ausente, preservar texto em falha e evitar reenvio duplicado. Exibir destino e resultado. Criar histórico protegido com edição, correção e Desfazer persistente. Ao fechar, retornar ao app de origem.

**Aceite.** Testar despesa com conta sugerida, tarefa sem projeto e nota curta. Simular toque duplo, pedido ambíguo, queda de rede e conflito. Confirmar um registro por intenção e desfazer pelo histórico após reabrir.

### 5. Unificar busca, ações e favoritos

**Prioridade alta** · Encontrar informações e comandos sem lembrar qual agente atende ao pedido.

Agrupar resultados por agente com filtros de período e tipo, recentes, favoritos e busca textual. Usar busca semântica onde já houver suporte. Misturar ações pertinentes aos resultados, como registrar despesa ou abrir orçamento.

Fixar projetos, listas, contas, cadernos, baralhos, obras, viagens, pessoas e formulários no Hoje ou em atalhos compatíveis. Respeitar bloqueio antes de pesquisar ou exibir títulos, sugestões, contagens e histórico. Permitir remover e restaurar favoritos.

**Aceite.** Pesquisar Japão em vários agentes e despesa entre comandos. Testar fonte indisponível, item removido e conta bloqueada. Fixar uma lista, abri-la e desfazer a remoção do favorito.

### 6. Redesenhar o sistema de widgets e criar a galeria

**Prioridade alta** · Escolher, visualizar e configurar widgets úteis em diferentes telas iniciais.

Evoluir os widgets nativos de tarefas, agenda, hábitos e hábito individual em Kotlin e Glance. Criar galeria com instalados, filtros, prévia fiel, edição e adição assistida ou instruções do launcher. Preservar configurações existentes na migração.

Configurar por instância tamanho, estilo, tema, transparência suportada, retrato, título, filtros e privacidade. Adaptar ao espaço real. Atualizar após ações locais e sincronizar mudanças remotas quando possível. Mostrar última atualização, falha, pendência e atualização manual.

**Aceite.** Instalar duas listas com filtros diferentes, redimensionar, mudar tema, reiniciar e sair da conta. Verificar isolamento, proteção dos dados, recuperação sem rede, Desfazer e consumo em repouso em dois launchers quando disponíveis.

### 7. Entregar a biblioteca de widgets dos agentes

**Prioridade alta** · Consultar e agir pela tela inicial sem navegar nas telas completas.

Priorizar Meu dia, Captura, Agora, Tarefas, Agenda e Hábitos. Depois incluir Foco, Nami, Continuar, Estudar e Nota adesiva. Completar a biblioteca com atalhos privados, contatos, e-mail, viagem, entretenimento, favoritos e personagem conforme o catálogo da spec.

Definir fonte de dados, ação principal, destino de toque, configuração, tamanhos, modo privado e comportamento sem rede por widget. Exibir só conteúdos autorizados. Confirmar operações com o domínio, atualizar instâncias relacionadas e permitir reverter sem perder mudanças concorrentes.

**Aceite.** Concluir tarefa, marcar hábito, avançar episódio e desfazer cada ação. Comparar sessão de foco com o servidor após suspensão. Conferir finanças ocultas, acesso protegido ao diário e ausência de conteúdo clínico.

### 8. Ampliar o compartilhamento e criar uma caixa de entrada

**Prioridade média** · Guardar conteúdo recebido de outros apps mesmo sem decidir o destino.

Expandir o recebimento atual de texto para links, PDFs e imagens. Identificar formatos e sugerir destino com prévia, outras opções e Guardar para depois. Avaliar integração com o menu de texto selecionado. Permitir nota, flashcard, tarefa, explicação ou tradução.

Na caixa de entrada, organizar, vincular a projeto, encaminhar ao agente, arquivar e desfazer. Validar tipo, tamanho e acesso temporário. Não capturar conversas inteiras, executar conteúdo recebido ou enviar arquivos antes da autorização.

**Aceite.** Compartilhar vídeo, localização, trecho selecionado e PDF. Cancelar sem transmitir, guardar e retomar após reinício. Testar arquivo inválido, link repetido, destino privado e permissão expirada.

### 9. Integrar câmera, leitura de códigos e digitalização

**Prioridade média** · Transformar fotos em registros revisáveis sem redigitar todo o conteúdo.

Abrir câmera ou galeria pelo Quick. Começar por ISBN e capa com consulta e detecção de livro existente, depois comprovantes com estabelecimento, valor, data, conta e categoria. Incluir bordas, perspectiva, múltiplas páginas, extração de texto e PDF para caderno ou viagem.

Oferecer correção antes de salvar, verificação de duplicata, entrada manual e descarte dos temporários. Avaliar quadro, ingresso, cartaz e receita. Para refeições e saúde, só habilitar processamento dentro da Makima. Pedir permissão no momento do uso.

**Aceite.** Testar permissão negada, foto desfocada, ISBN repetido, valor incorreto e documento com várias páginas. Cancelar sem registro, corrigir e confirmar uma vez. Conferir exclusão dos temporários e Desfazer.

### 10. Integrar voz, ditado e conversa com o Hermes

**Prioridade média** · Capturar ideias e pedidos compostos com revisão antes de executar.

Disponibilizar pressionar para falar no Hoje, Quick, chat, widget e atalhos compatíveis. Mostrar gravação ativa, interromper ao soltar ou cancelar e apresentar transcrição editável. Separar intenções, agente, campos e seleção de cada ação.

Permitir ditado na Kurisu com pontuação, listas e tarefas vinculadas. Oferecer leitura de resposta opcional e interrompível, escolha de especialista e histórico compartilhado. Confirmar operações em massa e restringir conteúdo sensível a processamento autorizado dentro da Makima.

**Aceite.** Ditar despesa, tarefa e lembrete juntos. Corrigir um valor, excluir uma ação e confirmar as demais. Simular falha parcial e reverter individualmente. Testar microfone negado, cancelamento, bloqueio e ausência de captura em repouso.

### 11. Melhorar notificações e controlar atividades em andamento

**Prioridade média** · Resolver avisos e acompanhar sessões sem abrir o agente inteiro.

Ampliar ações existentes da Central para concluir, focar, adiar, revisar cartões, ver conta e abrir contato. Agrupar por assunto com filtros, histórico, arquivamento reversível e destaque para decisões. Controlar canais por agente, tipo e dispositivo.

Exibir atividade em andamento quando suportado para foco, leitura, estudo, jogo, revisão, viagem e gravação. Respeitar silêncio, foco, privacidade e permissões. Validar a sessão e o estado atual antes da ação. Usar destino autenticado quando o botão não estiver disponível.

**Aceite.** Testar aviso repetido, item já concluído, aparelho bloqueado, canal desativado e retorno após suspensão. Pausar e retomar uma sessão sem duplicar. Desfazer conclusão e arquivamento.

### 12. Integrar painel rápido, atalhos e proteção por agente

**Prioridade média** · Chegar ao destino certo pelo Android sem contornar a privacidade.

Adicionar blocos ao painel rápido para captura, despesa, nota, foco, voz e silêncio conforme suporte. Evoluir atalhos ao segurar o ícone e permitir fixar listas, projetos, contas, cadernos, baralhos, obras, viagens e formulários.

Padronizar links internos com Desktop, validando destino e conta. Estender a biometria ao aplicativo ou a áreas escolhidas, com recuperação por autenticação. Proteger recentes, busca, widgets, histórico, notificações, compartilhamento e atalhos antes de revelar dados.

**Aceite.** Abrir lista fixada e captura pelo painel. Testar recurso indisponível e link inválido. Tentar entrar em área protegida por cada superfície, cancelar biometria e trocar de conta. Nenhum atalho executa gravação silenciosa.

### 13. Personalizar modos de uso e baixa energia

**Prioridade baixa** · Adaptar o painel ao contexto escolhido sem reconfigurar tudo.

Oferecer Meu dia, Trabalho, Estudos, Lazer, Viagem, Baixa energia e modo personalizado. Seleção manual, prévia, escolha de blocos e atalhos e adesão opcional de widgets e canais de aviso.

Em baixa energia, mostrar uma ação pequena, alternativa e captura essencial, sem cobranças ou contadores de atraso. Em lazer, oferecer poucas opções conforme tempo e energia. Preservar sessão e rascunhos ao alternar. Restaurar preferências anteriores com Desfazer.

**Aceite.** Alternar entre trabalho, lazer e baixa energia durante um rascunho. Conferir que tarefas e prazos não mudam, widgets não vinculados ficam iguais e avisos só mudam mediante autorização.

### 14. Tornar a consulta e o registro offline confiáveis

**Prioridade baixa** · Registrar sem conexão e saber exatamente o que chegou ao servidor.

Ampliar a base offline com downloads selecionados, identificação de dados antigos, armazenamento protegido por conta e fila persistente. Começar por tarefas, notas e despesas. Exibir salvo no dispositivo até a confirmação do servidor.

Criar central para revisar, editar, cancelar, reenviar e resolver conflitos. Evitar duplicatas quando a resposta se perder. Comparar versões, escolher uma ou salvar cópia. Permitir cancelar a saída ou sincronizar antes de descartar pendências. Confirmar perda irreversível.

**Aceite.** Criar itens em modo avião, reiniciar, editar um e cancelar outro. Reconectar duas vezes e confirmar envio único. Editar uma nota também no Desktop e verificar recuperação de ambas as versões sem exposição após logout.

### 15. Retomar atividades e enviar conteúdo entre Android e Windows

**Prioridade baixa** · Continuar em outro dispositivo com os mesmos dados e progresso.

Alinhar à etapa de continuidade da spec 093. Compartilhar notas, PDFs, foco, chat, flashcards, leitura, jogos e viagens. Permitir escolher o dispositivo, aceitar, recusar ou guardar o conteúdo recebido nos dois sentidos.

Centralizar nome, última conexão, sessão, permissões, destino, notificações e revogação por dispositivo. Presença opcional e limitada à priorização de avisos. Evitar duplicatas, manter alternativa se o destino estiver offline e resolver conflitos por versão.

**Aceite.** Começar foco no celular, pausar no computador e retomar no Android. Enviar artigo, recusar outro e revogar um dispositivo. Testar concorrência, aviso único e indisponibilidade do Windows sem bloquear o celular.

### 16. Avaliar rotinas, automações e novas formas de acesso

**Prioridade baixa** · Experimentar integrações opcionais com controle explícito sobre permissões e bateria.

Avaliar separadamente rotinas de saída, estudo e encerramento do dia, etiquetas NFC, localização opcional, bolhas de conversa, assistente padrão, Wear OS e Tasker. Documentar suporte por versão e fabricante, benefício, risco e alternativa manual antes de implementar cada integração.

Manter recursos desligados até adesão. Autorizar apenas operações específicas, mostrar prévia e resultado por etapa, permitir interromper e desfazer. Não expor acesso irrestrito, executar comandos de etiquetas externas ou monitorar localização sem consentimento.

**Aceite.** Prototipar uma rotina de estudo, interromper no meio e recuperar ações concluídas. Negar e revogar permissões, testar aparelho incompatível e medir consumo em repouso. Desabilitar cada recurso sem prejudicar a experiência básica.

## Experiência compartilhada

### Uso com uma mão

Manter título e contexto no topo, conteúdo no centro e ações frequentes ao alcance do polegar. Usar o Design System da Makima, tokens compartilhados, áreas de toque confortáveis, rótulos acessíveis e contraste em ambos os temas. Respeitar recortes, barra de gestos, teclado, tamanho de fonte e movimento reduzido. Ações principais precisam permanecer visíveis com o formulário aberto.

| Interação | Resultado |
|---|---|
| Toque | Abrir ou selecionar com resposta visual e acessível |
| Pressão longa | Mostrar ações adicionais disponíveis também em menu visível |
| Deslize lateral | Revelar ações, sem apagar ou confirmar silenciosamente |
| Arrastar painel para baixo | Fechar preservando rascunho. Oferecer botão equivalente |
| Puxar para atualizar | Manter conteúdo anterior durante sincronização |
| Voltar do Android | Fechar teclado, painel ou detalhe conforme a camada ativa. Restaurar tela, posição e filtros |

Painéis inferiores começam com os campos essenciais. Expandir para detalhes e permitir continuar no editor completo com os mesmos dados. Aplicar a tarefa, despesa, hábito, data, leitura, episódio, nota, diário, seleção de projeto e filtros. Não abrir teclado durante mera consulta. Carregar primeiro o essencial, depois as capas. Se a tela for interrompida, recuperar apenas o rascunho da conta autenticada.

### Navegação e Hoje

A barra representa **Hoje · Buscar · Registrar · Chat · Apps**. Registrar usa o símbolo de adição com rótulo acessível e deixa a origem por baixo. Chat preserva a conversa e o especialista ativo. Apps reúne organização, conhecimento, entretenimento e vida pessoal. Exibir nome, função e favorito. Último item acessado apenas com autorização, inclusive em atalhos.

Ordem inicial do Hoje proposta para a primeira abertura:

- Saudação breve, data local e acesso aos avisos. Após ausência, oferecer retomada sem contagem de dias.
- Entrada universal, cartão Agora e atalhos editáveis para despesa, tarefa, nota e foco. Se já houver sessão ativa, oferecer retomá-la.
- Meu dia com até três prioridades distintas contando a ação em destaque. Abrir o restante sob demanda. Mostrar próximos compromissos separadamente.
- Continuar com capa, progresso e ação de retomar, registrar, abrir ou ocultar. Uma obra fixada não deve trocar de posição após atualização automática.
- Hábitos, finanças, estudos, aniversários e viagem são opcionais. Não exibir dados clínicos no resumo ou nos diagnósticos. Um bloco em erro não impede captura nem revisão curta de cartões.

Para “organizar documentação”, oferecer “abrir o documento e ler a primeira seção”. Para “estudar inglês”, oferecer cinco cartões. Diferenciar urgência, prazo, esforço administrativo e criativo. Tratar trabalho e almoço como limites, sem preencher automaticamente o dia. Nunca reagendar uma lista inteira sem aprovação.

### Entrada compacta por agente

| Agente | O que aparece primeiro | Registro ou ação principal | Outras ações rápidas |
|---|---|---|---|
| Kaguya | Hoje e próximo passo | Tarefa | Compromisso, hábito, foco e agenda |
| Nami | Resumo protegido | Despesa | Receita e transferência |
| Kurisu | Recentes e material em andamento | Nota | Flashcard, link e revisão |
| Violet | Entrada privada | Pensamento | Bullet, carta e não dito |
| Maomao | Dia protegido | Refeição | Sintoma, preparo e freezer |
| Komi | Pessoas e aniversários autorizados | Interação | Contato e aniversário |
| Frieren | Leituras atuais | Atualizar página | Livro e capítulo |
| Akane | Filmes recentes e sessões | Marcar assistido | Cinema e lista |
| Mai | Séries em andamento | Avançar episódio | Temporada |
| Marin | Animes em andamento | Avançar episódio | Adicionar anime |
| Futaba | Jogando agora | Registrar sessão | Jogo e progresso |
| Yato | Próxima atividade | Adicionar lugar | Gasto e atividade de viagem |
| Lucy | Mensagens importantes | Abrir mensagem | Consultar resumo e filtros |

Cada tela mantém uma ação principal visível, filtros em painel inferior, opções avançadas recolhidas e acesso à experiência completa. Validar a migração agente por agente. Preservar a leitura da Lucy sem introduzir ações de escrita por este projeto.

### Quick, busca e histórico

O painel inicial oferece entrada livre, microfone quando disponível, até seis atalhos configuráveis, recentes e Todas as ações. No primeiro uso, sugerir tarefa, despesa, nota, foco, assistir e diário. Os atalhos privados abrem a autenticação antes de mostrar conteúdo. A digitação não deve disparar gravação.

| Entrada de exemplo | Resultado esperado |
|---|---|
| “32 almoço Nubank” | Mostrar valor, descrição, conta e categoria sugeridos. Permitir editar dados, forma de pagamento e data. Parcelamento fica nos detalhes |
| “Comprar arroz amanhã” | Resolver data em America/Sao_Paulo e usar Inbox se nenhum projeto foi escolhido. Oferecer Hoje, Amanhã e Escolher |
| “Ler artigo sobre React” | Perguntar se é tarefa ou conteúdo para estudar quando a intenção for incerta |
| “Assisti Frieren 18” | Identificar o anime e o episódio, verificar progresso atual antes de atualizar |
| “Li até a página 210” | Usar a obra do contexto ou perguntar qual livro quando houver várias possibilidades |
| “Joguei Persona por duas horas” | Identificar o jogo e confirmar duração. Evitar sobreposição com sessão aberta |
| “Cinema sábado às 19h” | Mostrar data local resolvida e preparar compromisso |
| “Ideia para o projeto” | Criar rascunho de nota quando o destino escolhido for Kurisu |

Despesa usa teclado numérico, sugestões de contas, estabelecimentos recentes e registros frequentes. Tarefa não exige prioridade, duração, contexto ou projeto. Em uma ação vinculada a pessoa, resolver o contato com a Komi e confirmar o vínculo. Manter as regras atuais de pagamento integrado da Kaguya e Nami.

A busca por “Japão” pode reunir viagem, vocabulário, tarefa e livro. A busca por “despesa” oferece registro, transações, categorias e orçamento. Filtrar antes de apresentar resultados ou contagens. Favoritos apontam para entidades existentes. Quando o destino for removido, permitir retirar o atalho sem afetar outros favoritos.

O histórico de registros mostra horário local, agente, resumo permitido, situação e ações de editar ou desfazer. Usar uma referência estável para o resultado de cada operação. Se a confirmação se perder, consultar a operação antes de reenviar. Erro posterior, conflito 409 ou recarga não removem a reversão anterior. Se outra pessoa ou dispositivo editou o registro, oferecer revisão antes de sobrescrever. Se for realmente impossível desfazer, indicar a irreversibilidade e pedir confirmação antes de executar.

## Galeria e biblioteca de widgets

### Escolher, configurar e instalar

A galeria começa por Seus widgets e Explorar. Filtrar por organização, lazer ou agente. Cada ficha oferece finalidade, tamanhos, prévia com dados fictícios, recursos compatíveis e Personalizar e adicionar. Se o launcher não aceitar instalação assistida, exibir instruções para escolher o widget pelo menu da tela inicial. Cancelar a inclusão não deve deixar uma instância fantasma.

| Tamanho de referência | Conteúdo que deve caber |
|---|---|
| 1×1 | Abrir uma ação |
| 2×1 | Indicador curto ou controle compacto |
| 2×2 | Uma prioridade ou resumo individual |
| 4×1 | Barra de captura ou atalhos |
| 4×2 | Resumo com ações |
| 4×3 | Lista curta |
| 4×4 | Painel com múltiplos blocos |

As células são referências. Medir o espaço oferecido pelo launcher e priorizar ação principal e texto antes de imagens. Ao reduzir o tamanho, esconder elementos secundários e oferecer abertura do restante. Nunca reduzir os alvos de toque para acomodar mais itens.

O editor permite alternar entre estilo minimalista, com personalidade ou informativo. Usar tema automático, claro ou escuro, identidade Makima, agente ou neutra, transparência quando suportada, título e retrato opcionais. Em modo privado, esconder títulos, nomes, capas ou valores, inclusive em prévias de configuração. Alterar cores compartilhadas com o calendário exige indicar o alcance antes de salvar. Manter configurações locais independentes por instância, incluindo filtro, ordenação e destino.

### Catálogo funcional

| Widget | Dados e filtros | Ação principal e destino |
|---|---|---|
| Meu dia | Agenda, prioridades, hábitos e indicadores autorizados, em 4×2 ou 4×4 | Concluir, registrar ou iniciar foco. Abrir Hoje |
| Captura rápida | Barra 4×1 com texto e voz ou botões configuráveis | Abrir Quick já na ação escolhida |
| Agora | Uma tarefa em 2×2 ou 4×2 com próximo passo | Iniciar 15 minutos, concluir ou trocar sugestão |
| Tarefas | Projeto, lista, período, vencidas opcionais, subtarefas e ordem manual ou por prioridade | Criar no contexto, concluir e desfazer |
| Agenda | Período, fontes selecionadas, cores, próximo compromisso e modo compacto | Abrir evento ou preparar compromisso |
| Hábitos | Hábitos do dia ou um hábito fixo, sem cobrança de sequência | Marcar ou reverter check-in de hoje |
| Foco | Sessão real da Kaguya, tarefa e tempo restante | Pausar, retomar, concluir e abrir sessão |
| Livre para gastar | Conta ou orçamento, próxima conta e gasto do período. Valores ocultos inicialmente | Abrir Nami protegida, despesa ou receita |
| Continuar | Capas autorizadas, progresso, agentes incluídos e obra fixada | Avançar episódio ou capítulo, informar página ou iniciar sessão |
| Estudar | Baralho escolhido ou última revisão da Kurisu | Revisar cinco cartões ou abrir caderno |
| Nota adesiva | Nota ou checklist explicitamente escolhido para exibição | Abrir edição ou adicionar linha |
| Violet e Maomao | Atalhos separados e neutros, sem conteúdo privado | Autenticar e abrir registro no domínio escolhido |
| Komi | Aniversários próximos ou pessoas favoritas autorizadas | Abrir contato ou registrar interação |
| Lucy | Indicador de e-mails importantes sem prévia privada | Abrir mensagem após validar sessão |
| Yato | Contagem para próxima viagem ou próxima atividade | Abrir roteiro, endereço ou mapa permitido |
| Akane | Próxima sessão de cinema | Ver sessão |
| Marin e Mai | Lançamentos de anime ou próximo episódio de série | Abrir obra ou marcar assistido |
| Frieren | Leitura fixada ou atual | Atualizar página ou capítulo |
| Futaba | Jogo atual | Iniciar ou registrar sessão |
| Favoritos | Destinos escolhidos pelo usuário | Abrir ação ou item específico |
| Personagem | Arte autorizada e agente selecionado | Abrir agente ou conversa |

### Consistência e recuperação

- Ao tocar, mostrar operação em andamento e bloquear repetição acidental. Aplicar confirmação do domínio ao cache e atualizar todas as instâncias afetadas. Distinguir erro, pendência e dado confirmado.
- Oferecer Desfazer na superfície compatível e manter a operação no histórico. Se o espaço não permitir a ação completa, abrir diretamente a revisão correspondente.
- Reconciliar após edição no app, retorno de rede, reinício, mudança de dia em São Paulo e atualização remota disponível. Reaproveitar sincronização agendada, sem prometer frequência fixa. Exibir horário da última atualização e comando manual quando os dados estiverem antigos.
- Usar referência temporal da sessão para foco e recalcular após suspensão. Não consultar o servidor a cada segundo. Se o launcher não atualizar o cronômetro, mostrar estado e horário de término.
- No logout, invalidar cache e ações antigas antes de exibir outra conta. Sem sessão ou diante de fonte indisponível, oferecer entrada segura e manter os demais widgets funcionais.

## Captura fora do aplicativo

### Compartilhar ou guardar para depois

| Conteúdo recebido | Destinos sugeridos |
|---|---|
| YouTube, artigo ou link de rede social | Material da Kurisu, assistir depois, tarefa ou link guardado |
| Amazon ou ISBN | Biblioteca da Frieren, verificando duplicidade |
| IMDb ou Letterboxd | Filme na Akane |
| MyAnimeList | Anime na Marin ou mangá na Frieren |
| Steam | Jogo na Futaba |
| Google Maps | Lugar ou roteiro da Yato |
| Texto de mensagem enviado pelo usuário | Tarefa, nota ou lembrete com texto revisável |
| PDF, documento ou imagem | Importar, extrair texto ou preparar nota |
| Receita ou comprovante | Abrir fluxo protegido da Maomao ou preparar despesa na Nami |

Mostrar origem, prévia, sugestão, alternativas e botão de confirmação. A caixa de entrada conserva o mínimo necessário para retomar a captura. Se o Android não permitir manter acesso ao arquivo, pedir importação protegida ou nova seleção. Um link sem metadados continua salvável. Não presumir acesso a conteúdo privado ou protegido de outro aplicativo.

### Câmera e voz

O seletor oferece Documento, Livro e Recibo, com alternativa pela galeria. Ler o código antes de tentar identificar a capa. Confirmar título, autor, edição e biblioteca. Para documentos, ordenar páginas, refazer uma captura e conferir o PDF antes de guardar. Valores reconhecidos nunca autorizam por si só um lançamento. Permitir revisão por campo e entrada manual.

Ao ouvir “Gastei 45 reais de Uber, comprar café amanhã e pesquisar um livro”, apresentar uma despesa e duas tarefas selecionáveis. Mostrar destino e data, permitir retirar uma ação e executar somente as confirmadas. Em falha parcial, repetir apenas as pendentes. O microfone fica desligado fora da gravação explícita. Se a transcrição privada não puder ser garantida, manter o fluxo por texto. Não encaminhar informações de saúde a serviços externos, inclusive reconhecimento, diagnóstico ou telemetria.

## Android, avisos e acesso

| Superfície | Comportamento previsto |
|---|---|
| Notificação Kaguya | Concluir, focar ou adiar. Oferecer dividir no detalhe |
| Notificação Kurisu | Abrir revisão curta ou lembrar depois |
| Notificação Nami | Aviso genérico, ver conta protegida ou adiar |
| Notificação Komi | Abrir contato ou lembrar depois sem expor nomes no bloqueio |
| Atividade em andamento | Estado e controles essenciais. Encerrar atualização quando a sessão terminar |
| Painel rápido | Captura, despesa, nota, foco, voz e silêncio conforme escolha e suporte |
| Segurar ícone | Atalhos adaptáveis aos limites do launcher. Preservar destinos atuais |
| Ícones fixados | Agente, projeto, lista de compras, caderno, baralho, leitura, viagem ou formulário |
| Links internos | Validar esquema, rota, parâmetros, conta e acesso antes de abrir |

Preservar links já distribuídos. Exemplos de destinos existentes ou propostos incluem `makima://kaguya/hoje`, `makima://nami/novo-gasto`, `makima://kurisu/caderno`, `makima://capturar` e `makima://foco`. Um destino desconhecido deve oferecer navegação segura. Nunca gravar só por receber um link.

Respeitar permissões do sistema e preferências da Central. Não compensar um canal silenciado com outro sem autorização. Deduplicar por evento e dispositivo. Se houver ação em outro dispositivo, atualizar ou retirar o aviso antigo. Uma sessão bloqueada só apresenta conteúdo neutro. Ao retornar da autenticação, validar novamente o item.

## Modos e preferências

| Modo | Em destaque |
|---|---|
| Meu dia | Prioridades, agenda e hábitos |
| Trabalho | Projeto escolhido, foco, notas e compromissos |
| Estudos | Caderno, revisão curta, material recente, artigos, timer e captura de dúvida |
| Lazer | Continuar, lançamentos e escolha entre assistir, jogar ou ler. Sugerir até três opções do catálogo |
| Viagem | Próxima atividade, endereço, mapa, gasto, orçamento permitido e documentos protegidos disponíveis |
| Baixa energia | “Vamos com calma hoje.” Uma ação pequena, outra sugestão e registro essencial. Ocultar atrasos e reduzir avisos apenas com autorização |
| Personalizado | Blocos, atalhos e widgets escolhidos pelo usuário |

Guardar preferências visuais e de permissões por aparelho. Sincronizar favoritos e referências de conteúdo quando vinculados à conta. Trocar o modo não altera registros nem infere estado de saúde.

| Seção de configurações | Controles |
|---|---|
| Aparência | Tema, fonte, densidade, retratos e movimento |
| Tela inicial | Página inicial, blocos, ordem, favoritos e restauração |
| Captura | Ações, destinos padrão, sugestões e registros recentes |
| Widgets | Galeria, instalados, edição por instância, privacidade |
| Modos | Perfis, prévia, personalização e restauração |
| Avisos | Canais, agentes, silêncio e atividades |
| Android | Atalhos, painel rápido, compartilhamento, câmera e voz |
| Segurança | Biometria, áreas protegidas, prévias, permissões e dispositivos |
| Armazenamento | Downloads, espaço, pendências, conflitos e limpeza segura |
| Sobre | Versões do APK e webapp, atualização e diagnóstico sanitizado |

## Dados locais e continuidade

### Consulta e registro sem rede

Permitir escolher tarefas de hoje e listas, período de agenda, hábitos do dia, notas favoritas, leituras, catálogo recente, roteiros e baralhos baixados. Resumo financeiro somente com autorização e proteção local. Indicar a data dos dados e o espaço usado. A limpeza de cache não apaga pendências.

| Estado | O que o usuário vê e pode fazer |
|---|---|
| Rascunho | Continuar, editar ou descartar com proteção contra perda |
| Salvo no aparelho | Editar ou cancelar antes da sincronização |
| Enviando | Consultar andamento sem criar uma segunda operação |
| Confirmação incerta | Verificar no servidor antes de repetir |
| Sincronizado | Abrir o registro e desfazer pelo domínio |
| Falha | Ler causa compreensível, corrigir e tentar novamente |
| Conflito | Comparar versões, manter local ou remota, ou salvar cópia quando apropriado |

Cada envio conserva identificador estável entre tentativas, conta e versão de origem. Ao cancelar durante transmissão, verificar se o servidor já aplicou a ação e oferecer a reversão adequada. Não duplicar lançamentos financeiros como forma de resolver conflito. O usuário deve conseguir interromper uma saída de conta para tratar pendências.

### Continuidade com o Desktop

Compartilhar identificadores de sessão e retomar pela versão confirmada. Oferecer envio para aparelho autorizado com nome, disponibilidade e escolha de abrir, guardar ou ignorar. Revogar acesso invalida solicitações pendentes. Não depender da presença do Desktop para sincronizar com o VPS. Usar a mesma definição de sessão, aviso e resolução de conflito da [spec 093](../093-makima-desktop/spec.md).

### Experimentos posteriores

| Experimento | Primeiro cenário | Proteção e alternativa |
|---|---|---|
| Sair de casa | Ver compromissos, compras, mapa e captura de gastos | Escolher o destino antes de abrir o mapa |
| Estudar | Abrir material, oferecer revisão, iniciar foco e reduzir avisos | Restaurar preferências ao encerrar |
| Encerrar o dia | Ver pendências, consultar amanhã e oferecer registro privado | Sem reagendamento coletivo automático |
| NFC | Mesa de trabalho, livro, estudo, cozinha ou cabeceira | Etiqueta abre destino cadastrado, sem credencial ou gravação embutida |
| Localização | Oferecer compras no mercado, ingresso no cinema ou lugar na viagem | Adesão explícita, revogação imediata e alternativa manual |
| Bolha e assistente | Chamar Hermes enquanto usa outro app | Preferir conversas nativas. Se incompatível, abrir Quick ou chat |
| Wear OS | Próxima tarefa, agenda, foco, hábitos, voz e avisos | Controles curtos com sessão validada e alternativa no telefone |
| Tasker | Preparar tarefa, abrir agente, oferecer hábito, foco ou modo | Permissão limitada por ação, sem acesso genérico aos dados |

Cada experimento precisa de decisão independente após medir benefício, bateria, risco, suporte por aparelho e comportamento da revogação. Manter desativado quando a alternativa segura não estiver disponível.

## Publicação e compatibilidade

| Alteração | Entrega esperada |
|---|---|
| Hoje, navegação, captura, busca, favoritos, modos e telas dos agentes | Deploy do webapp e API quando necessário, se os recursos locais existentes bastarem |
| Galeria dentro do app e modelos compartilhados | Deploy web. Uma nova operação na ponte também exige APK |
| Novo widget, layout Glance ou configuração nativa | APK, com API compatível se o formato dos dados mudar |
| Formatos de compartilhamento, painel rápido, atalhos nativos, NFC e assistente | APK e validação por versão do Android |
| Câmera, voz, biometria e avisos | Web quando a capacidade já existir. APK para plugin, canal, permissão ou operação nativa nova |
| Armazenamento protegido, fila nativa e sincronização | APK, web e servidor coordenados |
| Continuidade | Contratos comuns de API, com releases nativas apenas para capacidades novas em cada plataforma |

Detectar suporte por recurso e manter alternativa no APK anterior. Introduzir API compatível antes de exigir um cliente novo. Preservar configurações de widget, rotas, rascunhos e pendências durante atualização. Em regressão, permitir desativar a função nova sem tornar registros locais inacessíveis. Validar versão instalada e atualização sobre uma instalação existente.

## Critérios de sucesso e homologação

| Cenário | Resultado verificável |
|---|---|
| Despesa, tarefa ou ideia a partir do Quick | Abrir e confirmar em até dois passos além da entrada para pedidos claros com campos essenciais disponíveis |
| Tarefa, hábito, episódio ou foco já configurado | Uma ação no widget com retorno visível. Autenticação e confirmação prevalecem quando exigidas |
| Link externo | Compartilhar, escolher destino ou guardar. Sem exigir classificação imediata |
| Retomar nota ou encontrar informação | Um toque em Continuar ou uma busca entre agentes |
| Dia cheio ou retorno após ausência | Até três prioridades, demais recolhidas, linguagem acolhedora e primeiro passo leve |
| Alteração seguida de erro, recarga ou conflito | Desfazer anterior continua acessível e não sobrescreve mudança concorrente |
| Bloqueio ou troca de conta | Nenhum conteúdo privado anterior em resultados, recentes, atalhos, avisos ou widgets |
| Modo avião e duas reconexões | Um registro confirmado por intenção, nenhum envio cancelado reaparece |
| Windows indisponível | Android permanece utilizável, sem perda de progresso nem envio ao dispositivo errado |

Para cada entrega, registrar cenário, aparelho, versão do Android, launcher, APK, webapp, resultado e falhas conhecidas na Kaguya. Conferir tema claro e escuro, largura abaixo de 640 px, teclado, fonte ampliada, TalkBack, gesto Voltar, retomada após encerramento pelo sistema e aparelho com recursos limitados. Para mudanças compartilhadas, conferir também navegador e Desktop quando disponível. Para widgets, comparar atualização, bateria e consumo de rede com a versão anterior nas mesmas condições.

Os cenários acima são critérios para a implementação futura. A documentação não comprova suporte dos aparelhos nem execução dos testes.
