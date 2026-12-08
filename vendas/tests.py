import json
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalogo.models import Categoria, MovimentacaoEstoque, Produto, Reserva
from financeiro.models import ContaReceber, MovimentoCaixa

from .models import Cliente, CupomDesconto, ItemVenda, PagamentoVenda, Venda, VendaOfflinePendente
from .services import EstoqueInsuficienteError, fechar_venda


class FluxoVendaCompletoTest(TestCase):
    def setUp(self):
        self.categoria = Categoria.objects.create(nome="Pokémon")
        self.produto = Produto.objects.create(
            sku="PKM-001",
            nome="Charizard VMAX",
            categoria=self.categoria,
            preco_custo=Decimal("50.00"),
            preco_venda=Decimal("120.00"),
        )
        MovimentacaoEstoque.objects.create(
            produto=self.produto, tipo="entrada", quantidade=5, motivo="Estoque inicial"
        )
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque_atual, 5)

    def test_fechar_venda_a_vista_baixa_estoque_e_lanca_financeiro(self):
        venda = Venda.objects.create(forma_pagamento="pix")
        ItemVenda.objects.create(
            venda=venda, produto=self.produto, quantidade=2, preco_unitario=Decimal("120.00")
        )

        fechar_venda(venda)

        self.produto.refresh_from_db()
        venda.refresh_from_db()

        self.assertEqual(self.produto.estoque_atual, 3)
        self.assertEqual(venda.status, "fechada")

        conta = ContaReceber.objects.get(venda=venda)
        self.assertEqual(conta.status, "recebido")
        self.assertEqual(conta.valor, Decimal("240.00"))

        self.assertTrue(
            MovimentoCaixa.objects.filter(conta_receber=conta, tipo="entrada").exists()
        )

    def test_fechar_venda_parcelada_nao_baixa_caixa_ainda(self):
        venda = Venda.objects.create(forma_pagamento="credito_parcelado", parcelas=3)
        ItemVenda.objects.create(
            venda=venda, produto=self.produto, quantidade=1, preco_unitario=Decimal("120.00")
        )

        fechar_venda(venda)

        conta = ContaReceber.objects.get(venda=venda)
        self.assertEqual(conta.status, "pendente")
        self.assertFalse(MovimentoCaixa.objects.filter(conta_receber=conta).exists())

    def test_nao_permite_vender_mais_que_o_estoque(self):
        venda = Venda.objects.create(forma_pagamento="dinheiro")
        ItemVenda.objects.create(
            venda=venda, produto=self.produto, quantidade=99, preco_unitario=Decimal("120.00")
        )

        with self.assertRaises(EstoqueInsuficienteError):
            fechar_venda(venda)

        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque_atual, 5)  # nada foi descontado


class FluxoPDVTest(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(username="pdv_test"))
        self.produto = Produto.objects.create(
            nome="Produto de teste", sku="PDV-1", ean="7891234567895",
            categoria=Categoria.objects.create(nome="Teste do caixa"), preco_venda=Decimal("179.90"),
        )
        MovimentacaoEstoque.objects.create(produto=self.produto, tipo="entrada", quantidade=5)
        self.payload = {
            "uuid_offline": str(uuid4()),
            "itens": [{"produto_id": self.produto.pk, "quantidade": 1, "preco_unitario": "179.90"}],
            "pagamentos": [{"forma_pagamento": "pix", "valor": "179.90"}],
        }

    def postar(self, url, dados):
        return self.client.post(reverse("vendas:" + url), json.dumps(dados), content_type="application/json", secure=True)

    def test_busca_ean_usa_apenas_estoque_disponivel_e_nao_escolhe_codigo_ambiguo(self):
        Reserva.objects.create(produto=self.produto, quantidade=2)
        dados = self.client.get(reverse("vendas:api_buscar_produtos"), {"q": self.produto.ean}, secure=True).json()
        self.assertTrue(dados["match_exato"])
        self.assertEqual(dados["produtos"][0]["estoque_disponivel"], 3)
        Produto.objects.create(
            nome="Outro produto", sku="PDV-2", codigo_barras=self.produto.ean,
            categoria=self.produto.categoria, preco_venda=Decimal("10.00"),
        )
        ambiguo = self.client.get(reverse("vendas:api_buscar_produtos"), {"q": self.produto.ean}, secure=True).json()
        self.assertFalse(ambiguo["match_exato"])
        self.assertEqual(len(ambiguo["produtos"]), 2)

    def test_reenvio_online_e_offline_nao_duplica_baixa_ou_receita(self):
        primeira = self.postar("api_finalizar_venda", self.payload)
        self.assertEqual(primeira.status_code, 200, primeira.json())
        novamente = self.postar("api_finalizar_venda", self.payload)
        self.assertEqual(primeira.json(), novamente.json())
        verificar_envio = {**self.payload, "somente_confirmar_envio": True}
        sincronizacao = self.postar("api_sincronizar_offline", {"vendas": [verificar_envio]}).json()
        self.assertTrue(sincronizacao["resultados"][0]["ja_processada"])
        self.assertEqual(sincronizacao["resultados"][0]["venda_id"], primeira.json()["venda_id"])
        self.assertEqual(Venda.objects.count(), 1)
        self.assertEqual(ContaReceber.objects.count(), 1)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque_atual, 4)

    def test_produto_repetido_na_venda_respeita_as_unidades_reservadas(self):
        Reserva.objects.create(produto=self.produto, quantidade=2)
        self.payload["itens"] = [{**self.payload["itens"][0], "quantidade": 2}] * 2
        self.payload["pagamentos"][0]["valor"] = "719.60"
        resposta = self.postar("api_finalizar_venda", self.payload)
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("disponível: 3", resposta.json()["erro"])
        self.assertFalse(Venda.objects.exists())
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque_atual, 5)

    def test_orcamento_preserva_ajustes_sem_gerar_lancamentos(self):
        self.payload.update(desconto="2.00", acrescimo="3.00", canal="online")
        self.payload["itens"][0]["desconto"] = "10.00"
        resposta = self.postar("api_salvar_orcamento", self.payload)
        self.assertEqual(resposta.status_code, 200, resposta.json())
        orcamento = Venda.objects.get()
        self.assertEqual(orcamento.status, "orcamento")
        self.assertEqual(orcamento.canal, "online")
        self.assertEqual(orcamento.total, Decimal("170.90"))
        self.assertFalse(ContaReceber.objects.exists())

    def test_pagamento_misto_e_cupom_sobre_itens_com_desconto(self):
        cupom = CupomDesconto.objects.create(codigo="CAIXA10", tipo="percentual", valor=10)
        self.payload["cupom_id"] = cupom.pk
        self.payload["itens"][0]["desconto"] = "9.90"
        self.payload["pagamentos"] = [
            {"forma_pagamento": "dinheiro", "valor": "50.00"},
            {"forma_pagamento": "credito_parcelado", "valor": "103.00", "parcelas": 2},
        ]
        resposta = self.postar("api_finalizar_venda", self.payload)
        self.assertEqual(resposta.status_code, 200, resposta.json())
        self.assertEqual(Venda.objects.get().total, Decimal("153.00"))
        self.assertEqual(PagamentoVenda.objects.get(forma_pagamento="credito_parcelado").parcelas, 2)
        self.assertEqual(set(ContaReceber.objects.values_list("status", flat=True)), {"pendente", "recebido"})

    def test_pagina_preparada_nao_expõe_dados_de_clientes_no_aparelho(self):
        Cliente.objects.create(nome="Cliente de teste do catálogo conectado")
        url = reverse("vendas:pdv")
        self.assertContains(self.client.get(url, secure=True), "Cliente de teste do catálogo conectado")
        resposta = self.client.get(url, {"feira": "1"}, secure=True)
        self.assertContains(resposta, 'data-pagina-feira="1"')
        self.assertContains(resposta, "Preparar para a feira")
        self.assertNotContains(resposta, "Cliente de teste do catálogo conectado")

    def test_recusa_sincronizacao_por_outro_operador(self):
        self.payload["operador_offline"] = 999999
        resposta = self.postar("api_sincronizar_offline", {"vendas": [self.payload]}).json()["resultados"][0]
        self.assertFalse(resposta["ok"])
        self.assertIn("conta que registrou", resposta["erro"])
        self.assertFalse(Venda.objects.exists())

    def test_envio_incerto_sem_registro_vai_para_revisao_sem_criar_venda(self):
        self.payload["somente_confirmar_envio"] = True
        dados = {"vendas": [self.payload]}
        primeira = self.postar("api_sincronizar_offline", dados).json()["resultados"][0]
        self.assertTrue(primeira["pendente_revisao"])
        repetida = self.postar("api_sincronizar_offline", dados).json()["resultados"][0]
        self.assertEqual(primeira, repetida)
        self.assertEqual(VendaOfflinePendente.objects.count(), 1)
        self.assertFalse(Venda.objects.exists())
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque_atual, 5)
