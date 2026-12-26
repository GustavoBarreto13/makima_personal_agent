# Pesquisa e decisões: Captura de fora do app

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Tela única `/receber`, extraída da janela Enviar do Windows (`src/janela/Enviar.tsx`, `incoming.ts`) | Prévia, saúde e destinos já existem e foram testados | Uma tela só do Android |
| D2 | Copiar o arquivo recebido para a pasta particular do app na hora | A permissão do outro app vale pouco tempo | Guardar só o endereço do arquivo |
| D3 | Caixa de entrada na tabela `inbox_items`, no webapp | É de vários agentes, como `quick_captures`. O item final é criado pelo agente dono | Tarefa na Inbox da Kaguya (mistura coisas) ou nota (indexaria tudo) |
| D4 | Arquivo da caixa usa `kurisu_attachments`, com `private` quando é saúde | Já valida tipo, tamanho e repetição | Outro lugar de arquivos |
| D5 | Sem internet: arquivo na pasta do app e pedido na fila atual, com a mesma chave de envio | Fila e proteção contra repetição já existem | Guardar arquivo no `localStorage` (limite pequeno) |
| D6 | Código de barras pelo leitor do Google (Google code scanner) | Lê no aparelho e não pede permissão de câmera | Biblioteca de câmera própria |
| D7 | Documento pelo digitalizador do ML Kit | Bordas, perspectiva, várias páginas e PDF prontos. Exige 1,7 GB de memória | Fazer o recorte na web |
| D8 | Texto pelo ML Kit, versão embutida no app | Funciona sem internet e sem baixar nada | Gemini, que mandaria a foto para fora |
| D9 | Regras em `receipt_parse.py` tiram loja, valor e data | Previsível e testável | IA para ler recibo |
| D10 | Voz por `SpeechRecognizer`, pedindo o modo sem internet e conferindo o português antes | A função específica "só no aparelho" está marcada como em desuso. O Android recomenda a comum com essa preferência | Janela de voz do sistema, que não diz por onde a fala passa |
| D11 | A preferência "sem internet" não é garantia. Só tratamos como local se o Android confirmar o idioma instalado (Android 13 ou mais novo). Nos demais, vale o aviso do FR-019 | Prometer privacidade sem confirmação seria falso | Supor que é local |
| D12 | Vários pedidos separados por regras, ampliando `_split_first` | Mesma prévia do Registrar. Na dúvida, não separa | Hermes separar, com custo e demora |
| D13 | Leitura em voz alta pela voz do Android, num plugin pequeno | A do navegador não é confiável dentro do app | Serviço de voz pago |
| D14 | Galeria pelo seletor de fotos do Android (`PickMultipleVisualMedia`) | Não pede permissão, e o app só vê o que foi escolhido | Pedir acesso a todas as fotos |
| D15 | Diminuir para 2560 px, converter para JPEG e tirar o local no celular, antes do envio | Menos dados e nada de endereço de casa na foto | Limpar no servidor |
| D16 | Exportar num plugin próprio e pequeno: galeria pelo `MediaStore`, arquivo pela janela "Salvar como" e compartilhar pelo `FileProvider`, que o app já tem | O link de download da web não é garantido dentro do app | Dois plugins prontos do Capacitor, que ainda não cobrem a galeria |
| D17 | PDF pela impressão do próprio Android, a partir da tela de leitura | Sem biblioteca, com a mesma aparência | Gerar no servidor, que não funciona offline |
| D18 | Foto no Chat só se a API do Hermes aceitar imagem | A conferir em T002. Se não aceitar, essa parte espera, e o resto entrega | Descrever a foto com outra IA |

**Fontes**: [seletor de fotos](https://developer.android.com/training/data-storage/shared/photo-picker), [salvar mídia](https://developer.android.com/training/data-storage/shared/media), [digitalizador](https://developers.google.com/ml-kit/vision/doc-scanner/android), [leitor de código](https://developers.google.com/ml-kit/vision/barcode-scanning/code-scanner), [leitura de texto](https://developers.google.com/ml-kit/vision/text-recognition/v2/android), [SpeechRecognizer](https://developer.android.com/reference/android/speech/SpeechRecognizer).

**A conferir em T002**: quais dados de uso o ML Kit envia ao Google. O esperado é que sejam métricas do aparelho, sem a imagem nem o texto. Se for diferente, as histórias 3 a 5 param e voltam para decisão. Por causa dessas métricas, item de saúde nunca passa pelo ML Kit: usa a câmera comum do Android.
