// Gravação pelo microfone. Cada navegador grava em um formato (o Chrome usa WebM, que o servidor não aceita);
// converter para WAV aqui deixa o áudio igual em todos, inclusive no Anki.
const SAMPLE_RATE = 24000 // suficiente para voz: 3 minutos ficam perto de 9 MB

/** Amostras de um canal (-1 a 1) → arquivo WAV de 16 bits. */
export function toWav(samples: Float32Array, rate: number) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2))
  const text = (at: number, value: string) => [...value].forEach((char, i) => view.setUint8(at + i, char.charCodeAt(0)))
  text(0, 'RIFF'); view.setUint32(4, 36 + samples.length * 2, true); text(8, 'WAVEfmt ')
  view.setUint32(16, 16, true) // tamanho do bloco de formato
  view.setUint16(20, 1, true) // PCM, sem compressão
  view.setUint16(22, 1, true) // um canal
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true) // bytes por segundo
  view.setUint16(32, 2, true) // bytes por amostra
  view.setUint16(34, 16, true) // bits por amostra
  text(36, 'data'); view.setUint32(40, samples.length * 2, true)
  samples.forEach((value, i) => {
    const level = Math.max(-1, Math.min(1, value))
    view.setInt16(44 + i * 2, level * (level < 0 ? 0x8000 : 0x7fff), true)
  })
  return view.buffer
}

async function convert(recorded: Blob) {
  // O contexto já devolve o áudio na taxa pedida.
  const audio = await new OfflineAudioContext(1, 1, SAMPLE_RATE).decodeAudioData(await recorded.arrayBuffer())
  const mono = new Float32Array(audio.length)
  for (let c = 0; c < audio.numberOfChannels; c++) audio.getChannelData(c).forEach((v, i) => { mono[i] += v / audio.numberOfChannels })
  return new File([toWav(mono, audio.sampleRate)], 'gravacao.wav', { type: 'audio/wav' })
}

/** Começa a gravar. `file` fica pronto depois de `stop()`, do limite de tempo ou de o microfone ser desligado. */
export async function startRecording(limitMs: number) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const release = () => stream.getTracks().forEach(track => track.stop())
  try {
    const recorder = new MediaRecorder(stream)
    const parts: Blob[] = []
    const stop = () => { if (recorder.state !== 'inactive') recorder.stop() }
    const timer = setTimeout(stop, limitMs)
    const file = new Promise<Blob>(resolve => {
      recorder.ondataavailable = e => { parts.push(e.data) }
      recorder.onstop = () => { clearTimeout(timer); release(); resolve(new Blob(parts, { type: recorder.mimeType })) }
    }).then(convert)
    recorder.start()
    return { stop, file }
  } catch (err) { release(); throw err }
}

/** Por que o microfone não abriu, e o que fazer. */
export function microphoneProblem(err: unknown) {
  const name = err instanceof DOMException ? err.name : ''
  if (name === 'NotAllowedError') return 'O microfone está bloqueado. Libere nas permissões do navegador e toque em Gravar de novo.'
  if (name === 'NotFoundError') return 'Nenhum microfone encontrado. Você também pode escolher um arquivo de áudio.'
  if (name === 'NotReadableError') return 'O microfone está em uso por outro programa. Feche-o e toque em Gravar de novo.'
  return 'Não dá para gravar por aqui. Você pode escolher um arquivo de áudio.'
}
