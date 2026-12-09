#!/usr/bin/env python3
"""Busca local nos catálogos do Designer de Instagram da Belletti."""
import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "referencias": ("id", "tema", "tipo", "tags", "titulo", "url", "aplicar", "acesso"),
    "efeitos": ("id", "familia", "efeito", "rota", "tags", "usar", "executar", "cuidado"),
    "fontes": ("id", "familia", "funcao", "combinar", "usar", "cuidado", "licenca", "url", "metadados", "cobertura"),
}
STOP = {"a", "as", "com", "da", "das", "de", "do", "dos", "e", "em", "na", "no", "o", "os", "para", "um", "uma"}
ROTAS = {"estudio", "combeiro", "preparo", "captacao"}
MOTIONS = {"none", "pop", "slide", "fade"}
STYLES = {"impact", "editorial", "karaoke", "plain"}


def normalized(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c))))


def load(name):
    if name == "presets":
        data = json.loads((ROOT / "presets/texto-estudio.json").read_text())
        return data["presets"]
    with (ROOT / "catalogos" / f"{name}.tsv").open(newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        if tuple(reader.fieldnames or ()) != FILES[name]:
            raise ValueError(f"Cabeçalho inesperado em {name}.")
        return list(reader)


def checked(condition, message):
    if not condition:
        raise ValueError(message)


def verify():
    counts = {}
    for name in (*FILES, "presets"):
        rows = load(name)
        ids = set()
        urls = set()
        for row in rows:
            label = row.get("id")
            checked(label and label not in ids, f"ID ausente ou repetido em {name}: {label}")
            ids.add(label)
            checked(None not in row and all(row.values()), f"Linha incompleta em {name}: {label}")
            for field in ("url", "metadados"):
                if field in row:
                    url = row[field]
                    parsed = urlsplit(url)
                    checked(parsed.scheme == "https" and parsed.netloc and not parsed.username,
                            f"URL inválida em {name}: {label}")
                    checked(url not in urls, f"URL repetida em {name}: {label}")
                    urls.add(url)
            if name == "efeitos":
                checked(row["rota"] in ROTAS, f"Rota desconhecida em {label}.")
            if name == "referencias":
                checked(row["acesso"] in {"http-ok", "indexado", "plataforma-restrita"},
                        f"Verificação de acesso inválida em {label}.")
            if name == "fontes":
                checked(row["cobertura"] in {"latim", "latim-ampliado"}, f"Cobertura não verificada em {label}.")
            if name == "presets":
                layer = row["camada"]
                checked(layer["kind"] in {"title", "caption"} and layer["motion"] in MOTIONS
                        and layer["style"] in STYLES, f"Controle de texto inválido em {label}.")
                checked(all(.05 <= layer[k] <= .95 for k in ("x", "y")) and .02 <= layer["size"] <= .17,
                        f"Posição ou tamanho fora dos controles em {label}.")
                checked(all(re.fullmatch(r"#[0-9a-f]{6}", layer[k], re.I) for k in ("color", "accent")),
                        f"Cor inválida em {label}.")
        counts[name] = len(rows)
    names = {f["familia"] for f in load("fontes")}
    for font in load("fontes"):
        checked(font["combinar"] in names, f"Par tipográfico fora do catálogo: {font['combinar']}.")
    return counts


def rank(rows, query, tag):
    terms = set(normalized(query).split()) - STOP
    group = normalized(tag)
    results = []
    for row in rows:
        hay = normalized(" ".join(str(value) for key, value in row.items() if key not in {"url", "metadados"}))
        if group and group not in hay:
            continue
        main = normalized(" ".join(row.get(key, "") for key in ("tema", "familia", "funcao", "nome", "titulo", "tags", "efeito")))
        vocabulary = set(hay.split())
        featured = set(main.split())
        found = terms & vocabulary
        if not terms or found:
            score = len(found) * 4 + len(terms & featured) * 2
            results.append((score, row))
    return [row for _, row in sorted(results, key=lambda result: -result[0])]


def display(name, entry):
    if name == "referencias":
        return f"[{entry['titulo']}]({entry['url']}) — {entry['aplicar']} ({entry['acesso']})"
    if name == "efeitos":
        return f"{entry['efeito']} ({entry['rota']}) — {entry['executar']} Cuidados. {entry['cuidado']}"
    if name == "fontes":
        return (f"[{entry['familia']}]({entry['url']}) com {entry['combinar']} — {entry['usar']} "
                f"Licença {entry['licenca']}.")
    layer = entry["camada"]
    controls = f"{layer['style']} / {layer['motion']}, X {layer['x']*100:g}%, Y {layer['y']*100:g}%, tamanho {layer['size']*100:g}%"
    return f"{entry['nome']} — {controls}. {entry['uso']}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogo", choices=(*FILES, "presets", "validar"))
    parser.add_argument("termos", nargs="*")
    parser.add_argument("--tema", default="", help="Filtre por tema, família, rota ou palavra-chave.")
    parser.add_argument("--limite", type=int, default=10)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.limite < 1:
        parser.error("--limite deve ser positivo.")
    try:
        if args.catalogo == "validar":
            print(json.dumps(verify(), ensure_ascii=False))
            return
        rows = rank(load(args.catalogo), " ".join(args.termos), args.tema)[:args.limite]
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    elif rows:
        print("\n".join(f"- {display(args.catalogo, entry)}" for entry in rows))
    else:
        print("Nenhum item para esta combinação de termos e tema.")


if __name__ == "__main__":
    main()
