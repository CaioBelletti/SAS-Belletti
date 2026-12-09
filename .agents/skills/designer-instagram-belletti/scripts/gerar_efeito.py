#!/usr/bin/env python3
"""Gera efeitos originais para o acervo Belletti sem baixar ou usar mídia de terceiros."""
import argparse
import math
from pathlib import Path
import random
import shutil
from struct import pack
import subprocess
import wave

VIDEO = {
    "sweep-foil": (.60, "Reflexo diagonal localizado no centro da carta."),
    "risco-ciano": (.64, "Sublinhado desenhado para título."),
    "risco-dourado": (.64, "Sublinhado desenhado para CTA."),
    "cantos-foco": (.76, "Dois cantos desenhados para realçar um detalhe."),
    "placa-legenda": (1.70, "Placa translúcida para melhorar contraste."),
    "cartao-direct": (2.60, "Placa final com entrada suave e ícone de envio."),
    "anel-detalhe": (.80, "Anel de foco para um detalhe na imagem."),
    "seta-etapa": (.72, "Seta horizontal para uma ideia em sequência."),
    "estrelas-foil": (.55, "Duas cintilações localizadas perto do item."),
    "traços-whip": (.25, "Linhas de transição sem flash de tela cheia."),
}
SOUND = {
    "pop-seco": (.18, "Acento seco de entrada do título."),
    "toque-cta": (.28, "Som suave para chamada final."),
    "brilho-curto": (.35, "Duas alturas suaves para reflexo."),
    "revelacao-curta": (.43, "Sinal curto para mostrar o resultado."),
    "whoosh-direita": (.30, "Deslocamento estéreo da esquerda para a direita."),
    "whoosh-esquerda": (.30, "Deslocamento estéreo da direita para a esquerda."),
    "toque-mesa": (.20, "Acento sintético suave de apoio."),
    "papel-sintetico": (.25, "Textura de papel criada por síntese."),
}
W, H, FPS = 540, 960, 30
AQUA = (128, 231, 252)
GOLD = (255, 213, 116)


def clamp(value):
    return min(1.0, max(0.0, value))


def ease(value):
    return 1 - (1 - clamp(value)) ** 3


def frame(name, progress):
    from PIL import Image, ImageDraw

    canvas = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(canvas)
    fade = min(ease(progress / .25), ease((1 - progress) / .18))
    alpha = round(255 * fade)
    grow = ease(progress / .36)
    cx, cy = 252, 475

    if name == "sweep-foil":
        x = round(90 + progress * 260)
        for shift in range(-20, 21, 2):
            opacity = round(68 * fade * math.exp(-(shift / 10) ** 2))
            draw.line([(x + shift + 40, 393), (x + shift - 40, 570)], fill=(*AQUA, opacity), width=2)
    elif name in {"risco-ciano", "risco-dourado"}:
        color = AQUA if name == "risco-ciano" else GOLD
        draw.rounded_rectangle((164, 320, 164 + max(3, round(164 * grow)), 324), 2, fill=(*color, alpha))
    elif name == "cantos-foco":
        extent = round(32 * grow)
        for x, y, sx, sy in [(cx - 99, cy - 119, 1, 1), (cx + 99, cy + 119, -1, -1)]:
            draw.line([(x + sx * extent, y), (x, y), (x, y + sy * extent)], fill=(*AQUA, alpha), width=3)
    elif name == "placa-legenda":
        draw.rounded_rectangle((82, 562, 427, 626), 17, fill=(15, 20, 36, round(169 * fade)),
                               outline=(*AQUA, round(62 * fade)), width=1)
    elif name == "cartao-direct":
        half_width, half_height = round(189 * grow), round(88 * grow)
        if half_width >= 4:
            box = (cx - half_width, cy - half_height, cx + half_width, cy + half_height)
            draw.rounded_rectangle(box, 21, fill=(14, 27, 46, round(187 * fade)), outline=(*AQUA, alpha), width=2)
        if grow > .94:
            x, y = 393, cy
            draw.line([(x - 12, y - 7), (x + 19, y - 17), (x + 7, y + 14), (x + 1, y + 3), (x - 12, y - 7)],
                      fill=(*AQUA, alpha), width=2)
            draw.line([(x + 1, y + 3), (x + 19, y - 17)], fill=(*AQUA, alpha), width=2)
    elif name == "anel-detalhe":
        draw.arc((cx - 77, cy - 77, cx + 77, cy + 77), -95, -95 + round(355 * grow),
                 fill=(*AQUA, alpha), width=4)
    elif name == "seta-etapa":
        end = round(150 + 232 * grow)
        draw.line((150, cy, end, cy), fill=(*AQUA, alpha), width=4)
        draw.line([(end - 14, cy - 13), (end, cy), (end - 14, cy + 13)], fill=(*AQUA, alpha), width=4)
    elif name == "estrelas-foil":
        for x, y, size in [(302, 439, 15), (324, 458, 8)]:
            r = max(1, round(size * fade))
            draw.polygon([(x-r, y), (x-2, y-2), (x, y-r), (x+2, y-2),
                          (x+r, y), (x+2, y+2), (x, y+r), (x-2, y+2)], fill=(*GOLD, alpha))
    elif name == "traços-whip":
        for x, y, length in [(110, 422, 85), (274, 501, 110), (378, 571, 76)]:
            x += round(100 * progress)
            draw.line((x, y, x + length, y - 21), fill=(*AQUA, round(99 * fade)), width=3)
    return canvas.tobytes()


def video(name, path):
    duration = VIDEO[name][0]
    count = round(duration * FPS)
    command = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "rgba",
               "-video_size", f"{W}x{H}", "-framerate", str(FPS), "-i", "pipe:0",
               "-an", "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
               "-threads", "2", "-n", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            for i in range(count):
                process.stdin.write(frame(name, i / max(1, count - 1)))
        except BrokenPipeError:
            pass
        error = process.communicate()[1].decode()
        if process.returncode:
            raise RuntimeError(error.strip() or "Falha ao codificar efeito.")


def sound(name, path):
    duration = SOUND[name][0]
    sample_rate = 48000
    source = random.Random(12)
    raw = bytearray()
    smooth = 0
    for i in range(round(duration * sample_rate)):
        t = i / sample_rate
        p = t / duration
        attack = min(t * 140, 1)
        release = clamp((1 - p) * 7)
        noise = source.uniform(-1, 1)
        smooth = .89 * smooth + .11 * noise
        pan = 0.0
        if name.startswith("whoosh"):
            pan = (p - .5) * (.76 if name.endswith("direita") else -.76)
            signal = .35 * smooth * math.sin(math.pi * p) ** 2
        elif name == "papel-sintetico":
            signal = .16 * (noise - smooth) * (.45 + .55 * math.sin(2 * math.pi * 38 * t) ** 2) * math.exp(-8 * t)
        else:
            frequencies = {
                "pop-seco": (275, 0, 35), "toque-cta": (620, 930, 19),
                "brilho-curto": (980, 1510, 20), "revelacao-curta": (440, 674, 13),
                "toque-mesa": (92, 163, 36),
            }
            fundamental, overtone, decay = frequencies[name]
            signal = (.22 * math.sin(2 * math.pi * fundamental * t)
                      + .065 * math.sin(2 * math.pi * overtone * t)) * math.exp(-decay * t)
        value = signal * attack * release
        raw.extend(pack("<hh", round(32766 * value * (1 - pan)), round(32766 * value * (1 + pan))))
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, sample_rate, 0, "NONE", "not compressed"))
        output.writeframes(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("efeito", choices=("listar", *VIDEO, *SOUND))
    parser.add_argument("--saida", type=Path)
    args = parser.parse_args()
    if args.efeito == "listar":
        for library, media in [(VIDEO, "mov com transparência"), (SOUND, "wav estéreo")]:
            for name, (seconds, info) in library.items():
                print(f"{name} · {seconds:g} s · {media} · {info}")
        return
    is_video = args.efeito in VIDEO
    if is_video and not shutil.which("ffmpeg"):
        parser.error("A renderização de vídeo precisa de FFmpeg.")
    extension = ".mov" if is_video else ".wav"
    path = (args.saida or Path(args.efeito + extension)).resolve()
    if path.suffix.lower() != extension:
        parser.error(f"Use a extensão {extension}.")
    if path.exists():
        parser.error("O arquivo de saída já existe. Escolha outro caminho.")
    try:
        (video if is_video else sound)(args.efeito, path)
    except (OSError, RuntimeError, ImportError) as error:
        parser.exit(1, f"{error}\n")
    print(path)


if __name__ == "__main__":
    main()
