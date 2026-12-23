# Spec 090 • AJUSTES

Base 9e86c0d7 até cbd9492a. Quatro reproduções em Vitest com NoteSaver real, API simulada e, nos desenhos, useDrawings e DrawingEditor reais com canvas simulado. As observações são dos envios do frontend. Não se verificou persistência no servidor.

## 1. Crítica — reabrir desenho pode apagar traços salvos

Em desenho vazio, desenhar A, aguardar sucesso (h1), fechar a aba e reabrir. Mesmo passando o Markdown com A a show, initialData.elements veio vazio. Desenhar B enviou apenas B com base_hash h1. A gravação usa a base atual e perde A sem provocar conflito.

Em lib/useDrawings.tsx:24–36, hide mantém a entrada editada, o filtro desmonta o canvas e show ignora o Markdown atualizado porque o ID continua na lista.

## 2. Crítica — o conflito pode sobrescrever a versão remota

Desenhar A e disparar flush antes dos 800 ms (por exemplo, ocultar a página). Responder com conflito, cópia de A e original R com hash remote. Aplicar deck.replace como em components/NoteWorkspace.tsx:108,353. A desmontagem enviou A de novo ao ID original com base_hash remote, substituindo R.

O flush da página envia o texto diretamente ao saver. O timer continua pendente em components/DrawingEditor.tsx:102–110 e a limpeza o descarrega depois que o saver adotou o hash remoto.

## 3. Crítica — upload tardio apaga edição posterior

Colar uma imagem em desenho vazio, reter a resposta do upload, fechar a aba e reabrir. Desenhar B e salvar (h1). Liberar o upload anterior e esperar mais de 800 ms. O segundo envio continha só a imagem, com base_hash h1. B desapareceu do corpo enviado.

Em components/DrawingEditor.tsx:123–145 a promessa usa a cena da instância desmontada e agenda outra gravação. O fechamento aguarda o saver, que desconhece o upload.

## 4. Alta — cópia de conflito recebe YAML incompleto

Enviar o corpo “ok”. Enquanto aguarda, alterar o texto local para `---\ntags: [\n---\nok`. Responder com conflito e ID de cópia. validateFrontmatterSource rejeitou o novo texto no teste, mas a segunda chamada de save levou esse texto integral à cópia.

Em lib/saver.ts:174–176 a atualização da cópia usa latest diretamente, sem passar por hold. O teste comprova o envio indevido. A aceitação pelo backend depende da API.
