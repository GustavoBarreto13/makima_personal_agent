"""Montar o sinal de escola japonesa do timer de foco com gravações reais de sinos (spec 111).

A melodia é a de Westminster, em domínio público, na ordem usada nas escolas japonesas. Os sinos são os tubulares da
Versilian Community Sample Library (https://github.com/sgossner/VCSL, licença CC0): `F4_v2_2.wav`, `A4_v2_1.wav`,
`G4_v2_1.wav` e `C4_v2_1.wav`. Só é preciso rodar isto para mudar o som: os arquivos prontos já estão no repositório.

Usage:
    pip install numpy miniaudio lameenc
    python scripts/sons/sinal_escola.py <pasta com os 4 .wav> <pasta de saída>
"""

import sys
from pathlib import Path

import lameenc
import miniaudio
import numpy as np

# Quantas medidas de som por segundo (o padrão de CD) e quanto dura cada batida, em segundos.
SR = 44100
BEAT = 0.68
# As quatro frases da melodia. Cada letra é uma nota (F = fá, A = lá, G = sol, C = dó).
PHRASES = ["FAGC", "FGAF", "AFGC", "CGAF"]
# Para cada nota: a gravação, a afinação medida nela e a afinação exata. A diferença é corrigida na hora de carregar.
TUNE = {"F": ("F4_v2_2", 701, 698.46), "A": ("A4_v2_1", 882, 880.0), "G": ("G4_v2_1", 786, 783.99), "C": ("C4_v2_1", 525, 523.25)}
# O fim do foco toca a primeira metade; o fim da pausa, a segunda.
OUTPUT = {"sinal-foco": [0, 1], "sinal-pausa": [2, 3]}


def load_bell(folder: Path, note: str) -> np.ndarray:
    """Carregar um sino, afinado e no mesmo volume dos outros

    Args:
        folder: Pasta com as gravações.
        note: Letra da nota, uma das chaves de `TUNE`.

    Returns:
        O som em uma lista de números entre -1 e 1, aproximadamente.
    """
    name, measured, exact = TUNE[note]
    data = miniaudio.decode_file(str(folder / f"{name}.wav"), nchannels=1, sample_rate=SR)
    x = np.array(data.samples, dtype=float) / 32768
    # Tira o silêncio antes da batida.
    x = x[max(0, int(np.argmax(np.abs(x) > 0.08 * np.abs(x).max())) - 100):]
    # Tocar um pouco mais devagar ou mais rápido corrige a afinação.
    x = np.interp(np.arange(0, len(x) - 1, exact / measured), np.arange(len(x)), x)
    # Guarda 4,5 segundos e apaga o último aos poucos, para não cortar de repente.
    x = x[: int(4.5 * SR)]
    x[-SR:] *= np.linspace(1, 0, SR) ** 2
    return x / np.sqrt((x[:SR] ** 2).mean())


def band(x: np.ndarray, low: float, high: float) -> np.ndarray:
    """Tirar os graves e os agudos, como faz a caixa de som do pátio"""
    spectrum = np.fft.rfft(x)
    freq = np.fft.rfftfreq(len(x), 1 / SR) + 1e-9
    return np.fft.irfft(spectrum / np.sqrt(1 + (low / freq) ** 4) / np.sqrt(1 + (freq / high) ** 4), len(x))


def reverb(x: np.ndarray, room: np.ndarray) -> np.ndarray:
    """Fazer o som `x` ecoar na sala descrita por `room`"""
    n = 1 << int(np.ceil(np.log2(len(x) + len(room))))
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(room, n), n)[: len(x)]


def song(bells: dict[str, np.ndarray], phrases: list[int]) -> np.ndarray:
    """Tocar as frases pedidas, com o eco de um prédio de escola

    Args:
        bells: O som de cada nota.
        phrases: Posições em `PHRASES`.

    Returns:
        O som pronto, com uma coluna para cada ouvido.
    """
    y = np.zeros(int((len(phrases) * 6 * BEAT + 4.0) * SR))
    # Cada frase tem 4 notas e 2 batidas de silêncio. Um sino continua soando por baixo do seguinte.
    for p, phrase in enumerate(phrases):
        for j, note in enumerate(PHRASES[phrase]):
            start = int((0.05 + (p * 6 + j) * BEAT) * SR)
            end = min(len(y), start + len(bells[note]))
            y[start:end] += bells[note][: end - start]
    y = band(y, 260, 3400)
    y = np.tanh(y / np.abs(y).max() * 1.3)

    # Sorteio com número fixo: rodar de novo dá sempre o mesmo som.
    rng = np.random.default_rng(7)
    t = np.arange(int(2.2 * SR)) / SR
    sides = []
    for side in (0, 1):
        # A reverberação do corredor e um rebote na parede, um pouco diferentes em cada ouvido.
        room = band(rng.standard_normal(len(t)) * np.exp(-t * 3.2), 300, 3000)
        room /= np.sqrt((room**2).sum())
        delay = int((0.17 + 0.02 * side) * SR)
        echo = np.concatenate([np.zeros(delay), y[:-delay]])
        sides.append(y + 0.42 * reverb(y, room) + 0.20 * echo)
    out = np.stack(sides, 1)
    fade = 2 * SR
    out[-fade:] *= (np.linspace(1, 0, fade) ** 1.5)[:, None]
    return out / np.abs(out).max() * 0.89


def to_mp3(sound: np.ndarray) -> bytes:
    """Converter o som para MP3 de 160 kbps"""
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(160)
    encoder.set_in_sample_rate(SR)
    encoder.set_channels(2)
    encoder.set_quality(2)
    encoder.silence()
    return bytes(encoder.encode((sound * 32767).astype(np.int16).tobytes()) + encoder.flush())


def main() -> None:
    """Gravar os dois toques na pasta de saída"""
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    bells = {note: load_bell(source, note) for note in TUNE}
    for name, phrases in OUTPUT.items():
        (target / f"{name}.mp3").write_bytes(to_mp3(song(bells, phrases)))


if __name__ == "__main__":
    main()
