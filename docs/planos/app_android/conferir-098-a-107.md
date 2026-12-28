# O que falta das specs 098 a 107

Feito em 27/12/2026. O código está pronto; aqui está só o que depende do Gustavo. Pode ser em partes, na ordem que quiser.

## 1. Publicar (precisa do seu ok)

1. Guardar o trabalho no Git e enviar para a `master`.
2. Preparar o banco **antes** de publicar: `scripts/migrate_mai_ds.py` e `scripts/migrate_yato_ds.py`. O ensaio dos dois rodou em 27/12 sem gravar nada: a Mai não tem série para preencher, e o Yato só ganha colunas. O código novo deles não funciona sem isso. As outras tabelas se criam sozinhas.
3. Publicar o site e instalar o app novo no celular.

## 2. Escolher (só olhar e responder)

Tudo está desenhado na página `/design`, aba Laboratório. Dizer a letra basta; sem resposta, fica como está.

| O quê | Opções | Hoje no app |
|---|---|---|
| Arte da Mai | A Guia de TV · B Cartão de abertura · C Videolocadora | Visual padrão |
| Arte do Yato | A Caderno de bordo · B Cartão de embarque · C Painel de partidas | Visual padrão |
| Trocar de modo no Hoje | A Nome no topo · B Faixa · C No pé da tela | A |
| Chegou de outro app | A Uma sugestão · B Guarda sozinha · C Para quem? | A |
| Guardados | A Lista simples · B Um por vez · C Por tipo | A |
| Entrar com o código | A Código à vista · B Digital primeiro · C Perto do polegar | A |
| Sem internet | A Faixa no pé · B Uma linha no alto · C Marca em cada item | A |

**Experimentos (104):** as rotinas estão desenhadas, mas nenhum experimento foi construído. A spec pede um "sim" para cada um: rotinas, etiquetas NFC, bolha e assistente, relógio, chegar em um lugar e Tasker.

## 3. Testar no celular

- **Widgets (098):** colocar Captura rápida, Tarefas, Agenda e Maomao; escrever, concluir e desfazer; medir de novo a velocidade.
- **Receber (099):** compartilhar um link, uma foto e um PDF; ler um recibo e o código de um livro; exportar para a galeria.
- **Trava (100):** criar um PIN ou padrão, entrar com a digital, reiniciar o celular e tentar "Esqueci o código".
- **Avisos (100):** concluir uma tarefa no computador e ver o aviso sumir do celular; começar um foco pelo aviso.
- **Sem internet (102):** esperar a primeira cópia, ligar o modo avião, abrir cada agente, escrever no diário e registrar uma refeição. Voltar a internet e conferir. Depois, com o celular quase cheio e após reiniciar.
- **Continuar (103):** parar no meio de uma nota no computador e abrir no celular; mandar um link de um para o outro.
- **Formulários (105), Mai (106) e Yato (107):** usar com uma mão só.

O passo a passo de cada uma está no `quickstart.md` da spec.

## 4. Depois de publicar

- Na Kaguya, mover as tarefas para concluídas. O andamento já foi atualizado em 27/12.
- Atualizar o manual no Obsidian.
- Lançar as versões, quando cada spec for aprovada.

## Limites conhecidos

- A Makima não tem leitor de PDF próprio, então não lembra a página.
- Conta paga pelo site ainda não retira sozinha o aviso "Pagou?" do celular.
- Rascunhos de formulário no app ficam na área privada do Android, sem a criptografia do resto da cópia.
