from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
from django.conf import settings

from .media_storage import PREFIXOS, caminho_de_imagem, dados_da_imagem

CAMPOS = (
    ("catalogo", "Produto", "imagem"),
    ("cozinha", "Prato", "foto"),
    ("cozinha", "PromocaoCardapio", "imagem"),
)
MAX_LEGADO = 50 * 1024 * 1024


def _origem_segura(origem):
    if not origem:
        return ""
    partes = urlsplit(origem)
    if (
        partes.scheme != "https" or not partes.hostname or partes.username or partes.password
        or partes.path not in {"", "/"} or partes.query or partes.fragment
    ):
        raise ValueError("BELLETTI_MEDIA_ORIGEM_LEGADA deve ser uma origem HTTPS.")
    return origem.rstrip("/")


def _buscar_legado(nome, raiz, origem, cliente):
    arquivo = (raiz / nome).resolve()
    if arquivo.is_relative_to(raiz) and arquivo.is_file():
        return arquivo.read_bytes()
    if not origem:
        return None
    with cliente.get(
        f"{origem}/media/{quote(nome, safe='/')}", timeout=(4, 12), stream=True, allow_redirects=False,
    ) as resposta:
        if resposta.status_code in {404, 410}:
            return None
        if resposta.status_code != 200:
            raise RuntimeError(f"Resposta HTTP inesperada na cópia de mídia legada ({resposta.status_code}).")
        conteudo = bytearray()
        for bloco in resposta.iter_content(chunk_size=65536):
            conteudo.extend(bloco)
            if len(conteudo) > MAX_LEGADO:
                raise RuntimeError("Arquivo de mídia legada maior que 50 MiB.")
        return bytes(conteudo)


def copiar_imagens(apps, banco, *, origem):
    origem = _origem_segura(origem)
    raiz = Path(settings.MEDIA_ROOT).resolve()
    arquivos = set()
    for app_label, modelo, campo in CAMPOS:
        colecao = apps.get_model(app_label, modelo)._default_manager.using(banco)
        arquivos.update(nome for nome in colecao.exclude(**{f"{campo}__isnull": True})
                        .exclude(**{campo: ""}).values_list(campo, flat=True).iterator() if nome)
    imagens = apps.get_model("core", "ImagemPersistente")._default_manager.using(banco)
    referencias = len(arquivos)
    for prefixo in PREFIXOS:
        arquivos.update(arquivo.relative_to(raiz).as_posix() for arquivo in (raiz / prefixo).rglob("*")
                        if arquivo.is_file() and arquivo.resolve().is_relative_to(raiz))
    resultado = {
        "referencias": referencias, "locais_sem_referencia": len(arquivos) - referencias,
        "copiadas": 0, "existentes": 0, "ausentes": 0, "fora_dos_prefixos": 0,
    }
    with requests.Session() as cliente:
        for nome in sorted(arquivos):
            if not caminho_de_imagem(nome):
                resultado["fora_dos_prefixos"] += 1
                continue
            if imagens.filter(pk=nome).exists():
                resultado["existentes"] += 1
                continue
            conteudo = _buscar_legado(nome, raiz, origem, cliente)
            if conteudo is None:
                resultado["ausentes"] += 1
                continue
            valores = dados_da_imagem(conteudo)
            if not valores["tipo"].startswith("image/"):
                raise RuntimeError("O arquivo legado encontrado não contém uma imagem válida.")
            _, criado = imagens.get_or_create(caminho=nome, defaults=valores)
            resultado["copiadas" if criado else "existentes"] += 1
    return resultado
