#!/usr/bin/env python3
"""Triagem técnica de um Reel com FFmpeg e FFprobe locais."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


def call(command, timeout=90):
    return subprocess.run(command, capture_output=True, check=True, timeout=timeout)


def numbers(data):
    histogram = Counter(data)
    selected = []
    for percentile in (.05, .50, .99):
        stop = round(percentile * (len(data) - 1))
        cumulative = 0
        for level in range(256):
            cumulative += histogram[level]
            if cumulative > stop:
                selected.append(level)
                break
    return {
        "p05": selected[0], "p50": selected[1], "p99": selected[2],
        "fracao_abaixo_de_8": round(sum(histogram[x] for x in range(8)) / len(data), 4),
        "fracao_acima_de_247": round(sum(histogram[x] for x in range(248, 256)) / len(data), 4),
    }


def sample(path, seconds):
    frame = call([
        "ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{seconds:.3f}", "-i", str(path),
        "-map", "0:v:0", "-filter_threads", "1", "-vf", "scale=160:-2",
        "-frames:v", "1", "-c:v", "rawvideo", "-threads", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ]).stdout
    return {"segundos": round(seconds, 3), **numbers(frame)} if frame else {"segundos": seconds, "indisponivel": True}


def levels(path):
    output = call(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-vn",
                   "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr.decode(errors="replace")
    integrated = re.search(r"Integrated loudness:\s+I:\s+(-?[\d.]+) LUFS", output)
    peak = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+) dBFS", output)
    return {"lufs_integrado": float(integrated[1]) if integrated else None,
            "pico_verdadeiro_dbfs": float(peak[1]) if peak else None}


def inspect(path, decode):
    metadata = json.loads(call(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]).stdout)
    video = next((track for track in metadata["streams"] if track["codec_type"] == "video"), None)
    if not video:
        raise ValueError("O arquivo não tem vídeo.")
    try:
        duration = float(video.get("duration") or metadata["format"]["duration"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Duração indisponível no arquivo.") from error
    if duration <= 0:
        raise ValueError("A duração do arquivo deve ser positiva.")
    rotation = next((entry["rotation"] for entry in video.get("side_data_list", []) if "rotation" in entry), 0)
    width, height = video["width"], video["height"]
    if rotation % 180:
        width, height = height, width
    first_audio = next((track for track in metadata["streams"] if track["codec_type"] == "audio"), None)
    stamp = [duration * ratio for ratio in (.06, .18, .33, .50, .67, .82, .94)]
    report = {
        "arquivo": path.name, "duracao_segundos": round(duration, 3),
        "imagem": {"codec": video["codec_name"], "largura_exibida": width, "altura_exibida": height,
                   "taxa_quadros": video.get("avg_frame_rate"), "transferencia": video.get("color_transfer"),
                   "primarias": video.get("color_primaries"), "faixa": video.get("color_range"),
                   "vertical_9_16": abs(width * 16 / (height * 9) - 1) < .01},
        "amostras_tons_0_255": [sample(path, seconds) for seconds in stamp],
        "aviso_amostragem": "Compare trechos com assunto semelhante. As medidas de luminância não diagnosticam exposição ou clipping por si só.",
        "audio": {"codec": first_audio["codec_name"], **levels(path)} if first_audio else None,
    }
    if decode:
        call(["ffmpeg", "-v", "error", "-xerror", "-threads", "2", "-i", str(path),
              "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-"], timeout=1200)
        report["decodificacao_completa"] = "ok"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arquivo", type=Path)
    parser.add_argument("--decodificar", action="store_true", help="Reproduz todas as faixas para verificar integridade.")
    args = parser.parse_args()
    if not args.arquivo.is_file():
        parser.error("Informe um arquivo local existente.")
    if any(not shutil.which(x) for x in ("ffmpeg", "ffprobe")):
        parser.error("O diagnóstico precisa de ffmpeg e ffprobe no PATH.")
    try:
        data = inspect(args.arquivo.resolve(), args.decodificar)
    except subprocess.CalledProcessError as error:
        print(error.stderr.decode(errors="replace").strip(), file=sys.stderr)
        raise SystemExit(1) from error
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
