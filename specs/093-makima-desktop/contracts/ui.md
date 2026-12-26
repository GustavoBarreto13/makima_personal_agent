# Contrato de interface: Makima Desktop

Textos trazidos sem mudança de `docs/planos/093-makima-desktop/spec.md` (proposta de 24/12/2026).
Etapa N da proposta = história N da [spec](../spec.md).

## Janelas e navegação

| Gesto sugerido | Comportamento |
|---|---|
| Ctrl + K | Paleta local de busca, ações recentes, favoritos e agentes |
| Ctrl + N ou Ctrl + vírgula | Novo registro ou configurações |
| Ctrl + Z | Priorizar o editor ativo. Fora dele, desfazer a ação compatível identificada na interface |
| Alt + esquerda ou direita | Voltar ou avançar na janela atual |
| Ctrl + 1, 2 ou 3 | Hoje, Conversar ou Avisos |
| F11 e Esc | Alternar tela cheia e fechar a superfície atual sem perder rascunhos |
| Atalho global escolhido pelo usuário | Abrir Quick mesmo com outro programa em primeiro plano. Verificar conflito antes de substituir a combinação atual |

A paleta interna funciona sem registrar teclas globais. A janela principal traz navegação, busca, estado de conexão e foco. Abrir um agente em outra janela é uma escolha explícita. Menu Iniciar e bandeja restauram a janela existente. Uma segunda abertura do Quick traz a captura pendente à frente.

## Fluxos do Quick

| Entrada | Resultado esperado |
|---|---|
| “Gastei 32 reais no almoço” ou `/gasto 32 almoço` | Nami sugere categoria, conta e data editáveis. Salvar uma vez e oferecer Desfazer |
| “Comprar café amanhã” ou `/task Comprar café amanhã` | Kaguya resolve a data em São Paulo e confirma a tarefa |
| `/nota Ideia para o projeto` ou `/diario Hoje foi tranquilo` | Kurisu ou Violet recebe o registro. O conteúdo privado não aparece em recentes públicos |
| `/foco 15` | Iniciar um bloco ou trazer a sessão já ativa |
| “Li até a página 152” | Frieren pede o livro quando houver mais de uma leitura possível |
| “Joguei duas horas de Persona” ou “Quero assistir Interestelar” | Futaba registra a sessão ou Akane oferece adicionar o filme. Confirmar obra ambígua |
| “Ligar para minha mãe amanhã” | Resolver o contato pela Komi e confirmar o vínculo antes de gravar |
| `/buscar Japão`, `/abrir nami` ou “O que tenho hoje?” | Filtrar por agente, abrir a tela solicitada ou exibir um resumo curto sem gravar |

Comandos conhecidos podem seguir diretamente ao agente. Manter as mesmas regras de validação e reversão da interface completa. Separar pedidos compostos em resultados individuais. Exibir o que foi salvo, o que ficou pendente e como desfazer cada ação.

## Importação e links

| Conteúdo | Sugestão inicial |
|---|---|
| PDF, seleção ou Markdown | Kurisu para documento, nota ou flashcard |
| EPUB | Frieren para biblioteca ou Kurisu para estudo, conforme suporte |
| Planilha, extrato ou comprovante | Nami com prévia, validação e identificação de possíveis duplicatas |
| Receita | Maomao com processamento restrito à Makima |
| Documento de viagem | Yato com escolha da viagem |

**O que a janela Enviar faz hoje**: PDF, imagem, texto e Markdown viram nota nova ou entram no fim de uma nota da Kurisu; texto também vai ao Registrar; CSV e OFX vão à Nami, com a prévia dela. EPUB, planilha do Excel e o resto são recusados com explicação. Receita e exame seguem como nota privada: a leitura por foto da Maomao usa um serviço externo e por isso não é oferecida.

Confirmar o conteúdo e o destino antes de transmitir. Permitir cancelar sem upload. Quando não houver importador, informar a limitação e preservar o original. Links propostos como `makima://kaguya/hoje`, `makima://nami`, `makima://kurisu/caderno`, `makima://foco` e `makima://capturar` só abrem destinos permitidos. Uma gravação exige ação dentro do aplicativo.

## Preferências e comportamento inicial

| Seção | Controles |
|---|---|
| Geral | Início automático desligado, início minimizado, destino ao abrir, comportamento ao fechar e restauração de sessão |
| Aparência | Seguir sistema, escala, transparência, densidade e movimento reduzido |
| Atalhos | Paleta, Quick, foco, agentes e restauração das combinações anteriores |
| Notificações | Consentimento, canais por dispositivo e agente, silêncio temporário, agrupamento, privacidade e prioridade durante foco |
| Widgets | Galeria, instâncias, posição, monitor, ocultação e proteção de valores |
| Assistente | Desligada inicialmente. Arte autorizada, voz, movimento, silêncio e exibição durante apresentações |
| Integrações | Seleção explícita de arquivos, captura, aplicativos cadastrados, dispositivos e permissões revogáveis |
| Segurança | Bloqueio manual, ao suspender, ao minimizar ou após inatividade configurável, Windows Hello se disponível, sessões e dados locais |
| Sobre | Versões, atualização manual, histórico de mudanças, diagnóstico sem dados privados e recuperação |

Configurações de janela e periféricos pertencem ao dispositivo. Preferências da conta passam pelo servidor. Antes de sair com pendências offline, oferecer sincronização ou cancelamento da saída. Descartar conteúdo irrecuperável exige confirmação explícita.

## Exemplos de rotinas e recuperação

- **Trabalho** abre o projeto escolhido, mostra compromissos, inicia apenas programas autorizados e oferece foco.
- **Estudo** abre o caderno e o último material, oferece cinco cartões e permite iniciar o cronômetro.
- **Encerrar o dia** mostra atividades abertas, pergunta quais encerrar, oferece resumo e abre a Violet sob demanda.

Cada passo informa se foi aplicado, ignorado ou interrompido. Uma falha mantém disponíveis os resultados anteriores e suas reversões. Nunca encerrar automaticamente um programa com trabalho não salvo. Mudanças em massa exigem aprovação antes da execução.

## Versões candidatas do Desktop

A sequência é ilustrativa e independente do SemVer do webapp. O aceite do marco inicial inclui a navegação da segunda entrega.

| Versão | Escopo |
|---|---|
| v0.1 | Instalador de teste, login e webapp |
| v0.2 | Janelas, navegação e atalhos internos |
| v0.3 | Bandeja, início automático e atualizador |
| v0.4 | Notificações nativas |
| v0.5 | Quick e busca global |
| v0.6 | Mini janelas |
| v0.7 | Arquivos, texto e captura |
| v0.8 | Widgets |
| v0.9 | Continuidade com Android |
| v0.10 | Personagem e voz |
| v0.11 | Rotinas e operação offline |
