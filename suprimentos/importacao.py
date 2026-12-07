"""
Importação de estoque a partir de print, PDF ou .txt.

Fluxo: preserva as colunas dos pedidos em tabela e usa leitura
linear para listas simples. O resultado é sempre tratado como um
RASCUNHO — a pessoa confere e corrige na tela de preview antes de
qualquer coisa virar Ordem de compra de verdade.
"""
import io
import os
import re
from decimal import Decimal, InvalidOperation
from time import monotonic

from .tabelas_compra import itens_da_tabela, ler_tabela_imagem, preparar_imagem, totais_da_tabela

EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


class ExtracaoNaoSuportadaError(Exception):
    pass


def reconhecer_itens(arquivo_django):
    """Processa o arquivo enviado e devolve as linhas para revisão."""
    nome = arquivo_django.name.lower()
    if arquivo_django.size > 15 * 1024 * 1024:
        raise ExtracaoNaoSuportadaError("Envie um arquivo de até 15 MB.")
    conteudo = arquivo_django.read()
    limite_ocr = monotonic() + 20

    def ocr(imagem, *, modo, segundos=None, coordenadas=False, caracteres=None):
        import pytesseract

        caminho_customizado = os.environ.get("TESSERACT_CMD")
        if caminho_customizado:
            pytesseract.pytesseract.tesseract_cmd = caminho_customizado
        tempo = min(segundos or 20, limite_ocr - monotonic())
        if tempo <= 0:
            raise ExtracaoNaoSuportadaError("O OCR excedeu o tempo de leitura. Envie o PDF original ou uma imagem por página.")
        configuracao = f"--psm {modo}"
        if caracteres:
            configuracao += f" -c tessedit_char_whitelist={caracteres}"
        opcoes = {"lang": "por+eng", "config": configuracao, "timeout": tempo}
        try:
            if coordenadas:
                return pytesseract.image_to_data(imagem, output_type=pytesseract.Output.DICT, **opcoes)
            return pytesseract.image_to_string(imagem, **opcoes)
        except pytesseract.TesseractNotFoundError as exc:
            raise ExtracaoNaoSuportadaError("A leitura de imagem está indisponível. Envie um PDF com texto selecionável ou um arquivo .txt.") from exc
        except RuntimeError as exc:
            if "timeout" in str(exc).lower():
                raise ExtracaoNaoSuportadaError("O OCR excedeu o tempo de leitura. Envie o PDF original ou uma imagem por página.") from exc
            raise

    def ler_imagem(imagem):
        pronta = preparar_imagem(imagem)
        tabela = ler_tabela_imagem(pronta, ocr, segundos=15)
        if tabela is not None:
            return tabela
        return _interpretar_texto(ocr(pronta, modo=3))

    if nome.endswith(".txt"):
        try:
            texto = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = conteudo.decode("latin-1")
        return _interpretar_texto(texto)

    if nome.endswith(".pdf"):
        import pdfplumber

        itens = []
        totais_documento = []
        with pdfplumber.open(io.BytesIO(conteudo)) as pdf:
            for pagina in pdf.pages:
                tabelas = pagina.extract_tables()
                totais_documento.extend(totais_da_tabela(tabela) for tabela in tabelas)
                da_pagina = [
                    item for tabela in tabelas
                    for item in (itens_da_tabela(tabela) or [])
                ]
                if da_pagina:
                    itens.extend(da_pagina)
                    continue
                texto = pagina.extract_text() or ""
                if texto.strip() and not _parece_tabela_fornecedor(texto):
                    itens.extend(parse_linhas(texto))
                else:
                    itens.extend(ler_imagem(pagina.to_image(resolution=170).original))
        if any(item.get("codigo_fornecedor") for item in itens):
            _conferir_totais_documento(itens, totais_documento)
        return itens

    if any(nome.endswith(ext) for ext in EXTENSOES_IMAGEM):
        from PIL import Image

        with Image.open(io.BytesIO(conteudo)) as imagem:
            return ler_imagem(imagem)

    raise ExtracaoNaoSuportadaError(
        "Formato não suportado. Envie um arquivo .txt, .pdf, .png, .jpg ou .webp."
    )


def _conferir_totais_documento(itens, totais_documento):
    quantidades = [item["quantidade"] for item in itens]
    valores = [item["valor_total"] for item in itens]
    for qtd_documento, valor_documento in totais_documento:
        qtd_diverge = qtd_documento is not None and (None in quantidades or qtd_documento != sum(quantidades))
        valor_diverge = valor_documento is not None and (None in valores or valor_documento != sum(valores))
        if qtd_diverge or valor_diverge:
            raise ExtracaoNaoSuportadaError(
                "As quantidades ou os subtotais reconhecidos divergem do resumo do PDF. Confira se o arquivo inclui todas as páginas."
            )


# Valor com indício real de moeda: prefixo R$/$, ou formato decimal
# (vírgula/ponto + 2 casas). Um número solto como "1" ou "2" NUNCA
# conta como valor — isso quase sempre é a quantidade vazando pra
# dentro do valor.
_PADRAO_VALOR = re.compile(
    r"R?\$\s?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d+\.\d{2})|"
    r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{2})"
)
_PADRAO_VALOR_FINAL = re.compile(
    r"(?:R?\$\s?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d+\.\d{2})|"
    r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{2}))\s*$"
)
_PADRAO_VALOR_PURO = re.compile(
    r"^R?\$\s?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d+\.\d{2})$|"
    r"^(\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{2})$"
)
# Quantidade no final da linha: "x 1", "x1", "× 2" (o × costuma virar
# "x" depois do OCR), ou — como fallback — um número pequeno solto no
# final (o OCR às vezes engole o "x" e sobra só o número).
_PADRAO_QTD_FINAL = re.compile(r"[x×]\s*(\d{1,4})\s*$|(?:^|\s)(\d{1,2})\s*$", re.IGNORECASE)

# Linhas que são só ruído de cabeçalho/rodapé/navegador — não são item.
_LINHAS_IGNORADAS = {
    "produto", "total", "produto total", "detalhes do pedido",
    "atualizações do pedido", "painel", "pedidos", "endereços",
    "detalhes da conta", "sair",
}


def _normalizar_valor(bruto: str) -> Decimal:
    bruto = bruto.strip().replace("R$", "").replace("$", "").strip()
    if "," in bruto and "." in bruto:
        bruto = bruto.replace(".", "").replace(",", ".")
    elif "," in bruto:
        bruto = bruto.replace(",", ".")
    try:
        return Decimal(bruto)
    except InvalidOperation:
        return Decimal("0")


def _tem_qtd_final(linha):
    return _PADRAO_QTD_FINAL.search(linha) is not None


def _tem_valor(linha):
    return _PADRAO_VALOR_FINAL.search(linha) is not None


def _eh_valor_puro(linha):
    return _PADRAO_VALOR_PURO.match(linha) is not None


def _extrair_qtd_do_final(texto):
    match = _PADRAO_QTD_FINAL.search(texto)
    if not match:
        return texto.strip(), 1
    grupo = match.group(1) or match.group(2)
    try:
        quantidade = max(int(grupo), 1)
    except (ValueError, TypeError):
        quantidade = 1
    return texto[: match.start()].strip(), quantidade


def _limpar_nome(texto):
    return re.sub(r"\s{2,}", " ", texto).strip(" -–—:")


def _parece_tabela_fornecedor(texto):
    embalagem = re.search(r"\d+\s*(?:cx|unid)\b", texto, re.IGNORECASE)
    codigos = re.findall(r"(?<![\d.,])\d{5,10}(?![\d.,])", texto)
    return bool(embalagem and codigos) or any(
        len(_PADRAO_VALOR.findall(linha)) >= 3 and len(re.findall(r"\b\d{5}\b", linha)) >= 2
        for linha in texto.splitlines()
    )


def _interpretar_texto(texto):
    if _parece_tabela_fornecedor(texto):
        raise ExtracaoNaoSuportadaError(
            "As colunas do pedido ficaram misturadas. Envie o PDF original ou um print nítido "
            "com a grade completa, do código do produto até o total da linha."
        )
    return parse_linhas(texto)


def parse_linhas(texto: str):
    """
    Devolve uma lista de dicts {nome, quantidade, valor_total}.

    Passo 1 — junta fragmentos: nomes de produto que o OCR quebrou em
    2+ linhas (comum quando o nome é longo) são unidos até encontrar
    uma linha "de fechamento" (com quantidade e/ou valor).

    Passo 2 — cobre dois formatos de print:
    a) nome + quantidade + valor tudo na mesma linha visual final;
    b) nome/quantidade de um lado e uma lista de valores separada
       (acontece quando o print é recortado só na tabela) — nesse
       caso só pareia se a quantidade de blocos bater exatamente com
       a quantidade de valores soltos, pra nunca arriscar casar errado.
    """
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    linhas = [l for l in linhas if l.lower() not in _LINHAS_IGNORADAS and len(l) >= 2]

    # --- Passo 1: junta fragmentos quebrados em várias linhas -------------------
    entradas = []  # lista de ("linha", texto_mesclado) ou ("valor_puro", Decimal)
    buffer = []
    for linha in linhas:
        if _eh_valor_puro(linha):
            valor = _normalizar_valor(linha)
            if valor > 0:
                entradas.append(("valor_puro", valor))
            continue

        if _tem_valor(linha) or _tem_qtd_final(linha):
            texto_mesclado = " ".join(buffer + [linha]).strip()
            buffer = []
            entradas.append(("linha", texto_mesclado))
        else:
            buffer.append(linha)
            buffer = buffer[-2:]  # nomes reais não quebram em mais de 2 linhas
    # fragmento que nunca fechou (sobrou no buffer) — descarta, não dá pra saber

    # --- Passo 2a: linhas completas (nome + quantidade + valor) -----------------
    itens = []
    blocos_sem_valor = []

    for tipo, conteudo in entradas:
        if tipo == "valor_puro":
            continue

        match_valor = _PADRAO_VALOR_FINAL.search(conteudo)
        if match_valor:
            valor_bruto = match_valor.group(1) or match_valor.group(2)
            valor = _normalizar_valor(valor_bruto)
            resto = conteudo[: match_valor.start()].strip()
            nome, quantidade = _extrair_qtd_do_final(resto)
            nome = _limpar_nome(nome)
            if nome and valor > 0:
                itens.append({"nome": nome, "quantidade": quantidade, "valor_total": valor})
        else:
            nome, quantidade = _extrair_qtd_do_final(conteudo)
            nome = _limpar_nome(nome)
            if nome:
                blocos_sem_valor.append({"nome": nome, "quantidade": quantidade})

    # --- Passo 2b: pareia blocos sem valor com valores soltos, só se a
    # contagem bater certinho (senão não arrisca casar errado) ------------------
    valores_soltos = [valor for tipo, valor in entradas if tipo == "valor_puro"]
    if blocos_sem_valor and len(blocos_sem_valor) == len(valores_soltos):
        for bloco, valor in zip(blocos_sem_valor, valores_soltos):
            itens.append({
                "nome": bloco["nome"],
                "quantidade": bloco["quantidade"],
                "valor_total": valor,
            })

    return itens
