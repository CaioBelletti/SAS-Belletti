import io
import shutil
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from catalogo.models import Categoria, Produto

from .importacao import ExtracaoNaoSuportadaError, _conferir_totais_documento, reconhecer_itens
from .models import Fornecedor, OrdemCompra
from .tabelas_compra import itens_da_tabela, totais_da_tabela


ITENS_PEDIDO = (
    ("37562", "Pokémon - Box Mega Rayquaza EX", 1, 6, "579,71", "579,71"),
    ("37542", "Pokémon - Deck Batalha de Liga Mega Greninja Ex", 1, 6, "450,88", "450,88"),
    ("37078", "Pokémon - Celebração de 30 Anos - Blister Triplo com Adesivo", 2, 12, "644,10", "1.288,20"),
    ("37076", "Pokémon - Celebração de 30 Anos - Combo de Booster", 3, 6, "644,13", "1.932,39"),
    ("37185", "Pokémon - Celebração de 30 Anos - Box Celebração de 30 Anos", 3, 2, "644,15", "1.932,45"),
    ("37142", "Pokémon - Celebração de 30 Anos - Minilata", 5, 10, "418,65", "2.093,25"),
)


def pdf_reconstruido():
    """Recria o layout e os números do recorte sem depender do arquivo do fornecedor."""
    arquivo = io.BytesIO()
    pdf = Canvas(arquivo, pagesize=(1189, 763))
    colunas = (0, 50, 174, 432, 498, 555, 656, 755, 854, 973, 1092, 1188)
    linhas = (0, 131, 259, 386, 506, 625, 762)
    pdf.setStrokeColor(HexColor("#999999"))
    for x in colunas:
        pdf.line(x, 0, x, 763)
    for y in linhas:
        pdf.line(0, 763 - y, 1189, 763 - y)
    pdf.setFont("Helvetica", 14)
    for i, (codigo, nome, quantidade, embalagem, unitario, total) in enumerate(ITENS_PEDIDO):
        y = 763 - (linhas[i] + linhas[i + 1]) / 2
        pdf.setFillColor(HexColor("#32a4b0" if i % 2 else "#618b50"))
        pdf.rect(65, y - 42, 98, 88, fill=1, stroke=0)
        pdf.setFillColor(HexColor("#272727"))
        pdf.drawString(2, y - 4, codigo)
        for j, texto in enumerate(simpleSplit(nome, "Helvetica", 14, 236)):
            pdf.drawString(184, y - 4 - j * 21, texto)
        pdf.drawCentredString(465, y - 4, str(quantidade))
        pdf.drawCentredString(527, y + 3, "1Cx")
        pdf.drawCentredString(527, y - 17, f"{embalagem}Unid")
        for x, valor in ((646, unitario), (963, unitario), (1082, unitario), (1178, total)):
            pdf.drawRightString(x, y - 4, f"R$ {valor}")
    pdf.save()
    return arquivo.getvalue()


class ReconhecerPedidoTests(SimpleTestCase):
    def conferir_pedido(self, itens):
        self.assertEqual([i["codigo_fornecedor"] for i in itens], [r[0] for r in ITENS_PEDIDO])
        self.assertEqual([i["quantidade"] for i in itens], [r[2] for r in ITENS_PEDIDO])
        self.assertEqual([i["valor_total"] for i in itens], [
            Decimal(r[-1].replace(".", "").replace(",", ".")) for r in ITENS_PEDIDO
        ])
        self.assertEqual(sum(i["valor_total"] for i in itens), Decimal("8276.88"))
        self.assertTrue(all(not i["revisar"] for i in itens), itens)

    def test_pdf_tabular_preserva_linhas_e_colunas(self):
        itens = reconhecer_itens(SimpleUploadedFile("pedido.pdf", pdf_reconstruido()))
        self.conferir_pedido(itens)
        self.assertEqual([i["nome"] for i in itens], [r[1] for r in ITENS_PEDIDO])
        self.assertEqual(itens[2]["embalagem"], "1Cx 12Unid")

    def test_print_com_grade_recortada_e_fotos(self):
        if not shutil.which("tesseract"):
            self.skipTest("Tesseract ausente")
        import pdfplumber
        import pytesseract

        if "por" not in pytesseract.get_languages():
            self.skipTest("Dados de OCR em português ausentes")

        with pdfplumber.open(io.BytesIO(pdf_reconstruido())) as pdf:
            imagem = pdf.pages[0].to_image(resolution=72).original
        arquivo = io.BytesIO()
        imagem.crop((1, 0, 1188, 762)).save(arquivo, format="PNG")
        itens = reconhecer_itens(SimpleUploadedFile("pedido.png", arquivo.getvalue()))
        self.conferir_pedido(itens)
        self.assertIn("Rayquaza EX", itens[0]["nome"])
        self.assertIn("Combo de Booster", itens[3]["nome"])

    def test_linha_incompleta_fica_para_conferencia(self):
        itens = itens_da_tabela([
            ["37562", "", "Nome do produto", "2", "1Cx 6Unid", "R$ 4,00", "", "", "", "", ""],
        ])
        self.assertTrue(itens[0]["revisar"])
        self.assertIsNone(itens[0]["valor_total"])

    def test_pdf_com_numeracao_e_rodape_mesclado_preserva_ultimos_itens_e_preco_liquido(self):
        tabela = [
            ["6", "12345", "Produto com desconto", "1", "1Cx\n12Unid", "R$ 30,00",
             "-----", "-----", None, "R$ 25,00", "R$ 25,00", None, "R$ 25,00"],
            ["7", "23456", "Último produto", "5", "1Cx\n10Unid", "R$ 20,00",
             "-----", "-----", None, "R$ 20,00", "R$ 20,00", None, "R$ 100,00"],
            ["Qtde. Total:", *([None] * 10), "6", None],
            ["Valor total:", *([None] * 10), "R$ 125,00", None],
        ]
        itens = itens_da_tabela(tabela)
        self.assertEqual([i["codigo_fornecedor"] for i in itens], ["12345", "23456"])
        self.assertEqual([i["unidades_por_caixa"] for i in itens], [12, 10])
        self.assertEqual([i["unidades_total"] for i in itens], [12, 50])
        self.assertEqual(itens[0]["preco_caixa"], Decimal("25.00"))
        self.assertTrue(all(not item["revisar"] for item in itens))
        totais = [totais_da_tabela(tabela)]
        _conferir_totais_documento(itens, totais)
        with self.assertRaisesRegex(ExtracaoNaoSuportadaError, "divergem"):
            _conferir_totais_documento(itens[:1], totais)

    def test_lista_simples_mantem_nome_terminado_em_ex(self):
        itens = reconhecer_itens(SimpleUploadedFile("lista.txt", "Pokémon Mega Rayquaza EX x 2 R$ 12,30".encode()))
        self.assertEqual(itens, [{"nome": "Pokémon Mega Rayquaza EX", "quantidade": 2, "valor_total": Decimal("12.30")}])

    def test_bloqueia_texto_achatado_com_dois_codigos_na_mesma_linha(self):
        texto = "37562 Produto A R$ 579,71 R$ 579,71 37542 Produto B R$ 450,88"
        with self.assertRaisesRegex(ExtracaoNaoSuportadaError, "colunas"):
            reconhecer_itens(SimpleUploadedFile("lista.txt", texto.encode()))


class FluxoImportacaoTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(username="teste-importacao"))
        self.fornecedor = Fornecedor.objects.create(nome="Fornecedor da simulação")
        self.categoria = Categoria.objects.create(nome="Categoria da simulação")

    def test_pdf_revisao_e_confirmacao_mantem_embalagens_e_total(self):
        dados = {
            "fornecedor": self.fornecedor.pk,
            "categoria": self.categoria.pk,
            "arquivo": SimpleUploadedFile("pedido.pdf", pdf_reconstruido(), "application/pdf"),
        }
        revisao = self.client.post(reverse("suprimentos:importar_upload"), dados, secure=True)
        self.assertContains(revisao, "Cód. 37562")
        self.assertContains(revisao, "1Cx 12Unid")
        self.assertContains(revisao, "12 unid. por caixa · 24 unid. no pedido")
        self.assertContains(revisao, 'value="1288.20"')
        self.assertEqual(len(revisao.context["itens"]), 6)
        self.assertFalse(OrdemCompra.objects.exists())
        self.assertFalse(Produto.objects.exists())
        itens = revisao.context["itens"]
        confirmacao = self.client.post(reverse("suprimentos:importar_confirmar"), {
            "fornecedor_id": self.fornecedor.pk,
            "categoria_id": self.categoria.pk,
            "nome": [item["nome"] for item in itens],
            "quantidade": [item["quantidade"] for item in itens],
            "valor_total": [str(item["valor_total"]) for item in itens],
        }, secure=True)
        self.assertEqual(confirmacao.status_code, 302)
        ordem = OrdemCompra.objects.get()
        self.assertEqual(ordem.valor_total, Decimal("8276.88"))
        self.assertEqual(ordem.itens.count(), 6)
        self.assertEqual(sum(ordem.itens.values_list("quantidade", flat=True)), 15)
        self.assertEqual(set(Produto.objects.values_list("estoque_atual", flat=True)), {0})

    def test_confirmacao_invalida_nao_grava_oc_parcial(self):
        resposta = self.client.post(reverse("suprimentos:importar_confirmar"), {
            "fornecedor_id": self.fornecedor.pk,
            "categoria_id": self.categoria.pk,
            "nome": ["Item completo", "Item com quantidade ilegível"],
            "quantidade": ["2", ""],
            "valor_total": ["17.00", "20.00"],
        }, secure=True)
        self.assertRedirects(resposta, reverse("suprimentos:importar_upload"), fetch_redirect_response=False)
        self.assertFalse(OrdemCompra.objects.exists())
        self.assertFalse(Produto.objects.exists())
