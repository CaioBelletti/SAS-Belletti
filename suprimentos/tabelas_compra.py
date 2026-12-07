"""Leitura das colunas do pedido de fornecedor com código, foto e embalagem."""
import re
from bisect import bisect_right
from decimal import Decimal
from itertools import pairwise

from PIL import Image, ImageOps

COLUNAS = (0, 2, 3, 4, 5, 10)
CODIGO = re.compile(r"\d{4,12}")
QUANTIDADE = re.compile(r"[1-9]\d{0,5}")
EMBALAGEM = re.compile(r"(?P<caixas>[1-9]\d*)\s*cx\s*(?P<unidades>[1-9]\d*)\s*unid\.?", re.I)
VALOR = re.compile(r"(?:R[\$S5]\s*)?((?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}|\d+\.\d{2})", re.I)


def _moeda(celula):
    correspondencia = VALOR.fullmatch(celula)
    if not correspondencia:
        return None
    numero = correspondencia[1]
    if "," in numero:
        numero = numero.replace(".", "").replace(",", ".")
    return Decimal(numero)


def itens_da_tabela(linhas):
    """Retorna itens do layout tabular ou None quando é outro tipo de tabela."""
    linhas = [[" ".join((celula or "").split()) for celula in linha] for linha in linhas if len(linha) == 11]
    candidatos = [linha for linha in linhas if CODIGO.fullmatch(linha[0]) or EMBALAGEM.fullmatch(linha[4])]
    if not candidatos or not any(
        EMBALAGEM.fullmatch(linha[4])
        or (CODIGO.fullmatch(linha[0]) and _moeda(linha[5]) and _moeda(linha[10]))
        for linha in candidatos
    ):
        return None

    itens = []
    for linha in linhas:
        codigo, nome, qtd, embalagem, unitario, total = (linha[i] for i in COLUNAS)
        if not (CODIGO.fullmatch(codigo) or EMBALAGEM.fullmatch(embalagem) or (
            QUANTIDADE.fullmatch(qtd) and nome and (_moeda(unitario) or _moeda(total))
        )):
            continue
        quantidade = int(qtd) if QUANTIDADE.fullmatch(qtd) else None
        preco_unitario, valor_total = _moeda(unitario), _moeda(total)
        conferir_total = preco_unitario is None or quantidade is None or preco_unitario * quantidade != valor_total
        linha_incompleta = not (CODIGO.fullmatch(codigo) and nome and quantidade and valor_total and EMBALAGEM.fullmatch(embalagem))
        itens.append({
            "codigo_fornecedor": codigo if CODIGO.fullmatch(codigo) else "",
            "nome": nome,
            "quantidade": quantidade,
            "embalagem": embalagem,
            "valor_total": valor_total,
            "revisar": linha_incompleta or conferir_total,
        })
    return itens


def _limites(mascara, *, verticais):
    largura, altura = mascara.size
    pixels = mascara.tobytes()
    reducao = (1, altura) if verticais else (largura, 1)
    posicoes = []
    for pos, intensidade in enumerate(mascara.reduce(reducao).tobytes()):
        if intensidade < 143:
            continue
        pixels_linha = pixels[pos::largura] if verticais else pixels[pos * largura:(pos + 1) * largura]
        faixa_continua = max(map(len, re.split(rb"\x00{3,}", pixels_linha)), default=0)
        if faixa_continua >= len(pixels_linha) * .45:
            posicoes.append(pos)
    faixas = []
    for pos in posicoes:
        if faixas and pos - faixas[-1][-1] <= 2:
            faixas[-1].append(pos)
        else:
            faixas.append([pos])
    return [round((faixa[0] + faixa[-1]) / 2) for faixa in faixas]


def ler_tabela_imagem(imagem, ocr, segundos):
    """Preserva as coordenadas da grade e omite as fotos antes do OCR."""
    cinza = imagem.convert("L")
    largura, altura = cinza.size
    if largura < 400 or altura < 45:
        return None
    mascara = cinza.point(lambda tom: 255 if tom < 215 else 0)
    colunas = _limites(mascara, verticais=True)
    linhas = _limites(mascara, verticais=False)
    # Capturas recortadas na grade podem preservar apenas as divisórias internas.
    if 10 <= len(colunas) < 12:
        if colunas[0] >= 20:
            colunas.insert(0, 0)
        if len(colunas) < 12 and largura - colunas[-1] >= 20:
            colunas.append(largura)
    if linhas and linhas[0] >= 18:
        linhas.insert(0, 0)
    if linhas and altura - linhas[-1] >= 18:
        linhas.append(altura)
    if len(colunas) != 12 or len(linhas) < 2:
        return None
    if min(b - a for a, b in pairwise(colunas)) < 20 or min(b - a for a, b in pairwise(linhas)) < 18:
        return None

    recorte = Image.new("L", cinza.size, "white")
    for acima, abaixo in pairwise(linhas):
        for coluna in COLUNAS:
            esquerda, direita = colunas[coluna:coluna + 2]
            caixa = (esquerda + 2, acima + 2, direita - 2, abaixo - 2)
            recorte.paste(cinza.crop(caixa), caixa[:2])
    escala = 2 if largura < 1600 and max(cinza.size) <= 2200 else 1
    celulas = [[[] for _ in range(11)] for _ in pairwise(linhas)]

    def preencher(palavras, coluna_fixa=None):
        for i, texto in enumerate(palavras["text"]):
            if not texto.strip():
                continue
            x = (palavras["left"][i] + palavras["width"][i] / 2) / escala
            y = (palavras["top"][i] + palavras["height"][i] / 2) / escala
            linha = bisect_right(linhas, y) - 1
            coluna = bisect_right(colunas, x) - 1 if coluna_fixa is None else coluna_fixa
            if 0 <= linha < len(celulas) and coluna in COLUNAS:
                celulas[linha][coluna].append(texto)

    # No modo de texto esparso, dígitos isolados costumam ser descartados.
    # Ler essas duas colunas separadamente preserva a quantidade e a embalagem.
    texto = recorte.copy()
    texto.paste(255, (colunas[3], 0, colunas[5], altura))
    if escala == 2:
        texto = texto.resize((largura * escala, altura * escala), Image.Resampling.LANCZOS)
    preencher(ocr(texto, modo=11, segundos=segundos, coordenadas=True))
    for coluna, caracteres in ((3, "0123456789"), (4, "0123456789CxUnid")):
        imagem_coluna = recorte.crop((colunas[coluna], 0, colunas[coluna + 1], altura))
        if escala == 2:
            imagem_coluna = imagem_coluna.resize(
                (imagem_coluna.width * escala, altura * escala), Image.Resampling.NEAREST
            )
        preencher(ocr(imagem_coluna, modo=6, segundos=segundos, coordenadas=True, caracteres=caracteres), coluna)
    return itens_da_tabela([[" ".join(celula) for celula in linha] for linha in celulas])


def preparar_imagem(imagem):
    imagem = ImageOps.exif_transpose(imagem)
    imagem.thumbnail((2500, 3200))
    if "A" in imagem.getbands():
        fundo = Image.new("RGB", imagem.size, "white")
        fundo.paste(imagem, mask=imagem.getchannel("A"))
        return fundo
    return imagem.convert("RGB")
