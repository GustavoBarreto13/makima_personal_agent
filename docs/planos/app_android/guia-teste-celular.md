# Guia: testar o app novo no celular

São 8 rodadas curtas, de 5 a 10 minutos. Faça uma por vez, em qualquer dia. Só a primeira precisa vir antes das outras.

Em cada rodada, responda só uma coisa: **"ok"** ou **"estranho: …"** com o que aconteceu. Um print ajuda. Se algo falhar, pode parar ali mesmo.

Use textos de exemplo, como "teste 1". Tudo tem Desfazer.

## 1. Instalar (libera todas as outras)

1. No GitHub, abra o repositório da Makima → **Actions** → **APK Android**.
2. Toque na execução verde mais recente. No fim da página, em **Artifacts**, baixe o arquivo.
3. Abra o `.zip` e instale o app que está dentro. Se o Android pedir permissão para instalar, aceite.
4. Abra a Makima e aceite as notificações.

**Deu certo se:** o app abre já com a sua conta. Ele entra por cima do antigo; não desinstale nada.

## 2. Compras do banco (Nami)

1. Abra **Nami → Mais → Avisos**.
2. Em **Compras do banco**, toque em **Ligar**.
3. Na lista do Android, ligue **Makima**.
4. Siga a vida. Na próxima compra no Nubank ou no Itaú, abra **Pra conferir**.

**Deu certo se:** aparece **Lendo**, e a compra chega com valor e loja certos.
**Opção cinza?** Configurações → Apps → Makima → menu ⋮ → **Permitir configurações restritas**.

Esta rodada continua sozinha: são 7 dias de uso normal.

## 3. Widgets

1. Segure o dedo num espaço vazio da tela inicial → **Widgets** → **Makima**.
2. Coloque **Captura rápida** e **Tarefas**. Se quiser, também **Agenda** e **Maomao**.
3. Na Captura rápida, escreva "teste 1" como tarefa.
4. No widget de Tarefas, conclua "teste 1" e desfaça.

**Deu certo se:** o toque responde na hora, nada pisca e a lista não pula.

## 4. Mandar coisas de outros apps

1. No navegador ou no YouTube, toque em **Compartilhar → Makima** e escolha para onde vai.
2. Faça o mesmo com uma foto da galeria e com um PDF.
3. Leia um recibo com a câmera.
4. Desfaça um dos três.

**Deu certo se:** cada item vai para onde você escolheu e nada é gravado antes do seu toque.

## 5. Sem internet

1. Com internet, deixe o app aberto alguns minutos para ele fazer a cópia.
2. Ligue o **modo avião**.
3. Abra Kaguya, Nami, Violet e Maomao.
4. Crie a tarefa "teste avião" e escreva uma linha no diário.
5. Desligue o modo avião e confira no computador.

**Deu certo se:** tudo abriu, e cada registro aparece no computador **uma vez só**.

## 6. Código e avisos

1. Em **Preferências → Segurança → Código da Makima**, crie um PIN. Guarde o PIN antes de seguir.
2. Feche o app, abra de novo e entre com o código. Depois, tente com a digital.
3. Quando chegar um aviso de tarefa no celular, conclua a tarefa pelo computador.

**Deu certo se:** o app pede o código, e o aviso some do celular sozinho.
**Esqueceu o código?** Toque em **Esqueci o código** e libere pelo computador. Por isso, deixe a Makima aberta nele antes de começar.

## 7. Continuar de onde parou

1. No computador, abra uma nota longa da Kurisu e pare no meio.
2. Abra a mesma nota no celular.
3. Mande um link do celular para o computador.

**Deu certo se:** o celular **oferece** voltar ao ponto, sem pular sozinho, e o link chega.

## 8. Mai, Yato e formulários

1. Na **Mai**, marque um episódio com um toque e desfaça.
2. No **Yato**, abra uma viagem e veja o roteiro.
3. Comece a preencher um gasto na **Nami**, feche o app e volte.

**Deu certo se:** dá para fazer tudo com uma mão, e o gasto pela metade continua lá.

## Depois, se quiser: escolher visuais

Não trava nada: sem resposta, fica como está. As opções estão em `/design`, aba Laboratório, e a tabela está em [conferir-098-a-107.md](conferir-098-a-107.md).

O roteiro completo de cada parte fica no `quickstart.md` das specs 098 a 103 e 105.
