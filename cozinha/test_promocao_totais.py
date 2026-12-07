from decimal import Decimal
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import ItemPromocao, PedidoCozinha, Prato, PromocaoCardapio


class PromocaoTotaisTests(TestCase):
    def setUp(self):
        self.prato = Prato.objects.create(nome="Suco", preco=Decimal("4.75"))
        self.combo = PromocaoCardapio.objects.create(
            titulo="Trio de sucos", preco_promocional=Decimal("10.00"),
        )
        ItemPromocao.objects.create(promocao=self.combo, prato=self.prato, quantidade=3)

    def comprar(self, quantos):
        return self.client.post(reverse("fazer_pedido"), {
            "nome": "Teste", "dispositivo_token": str(uuid4()),
            "itens": [{"promocao_id": self.combo.pk, "quantidade": quantos}],
        }, content_type="application/json", headers={"Idempotency-Key": str(uuid4())}, secure=True)

    def test_duas_promocoes_preservam_o_preco_anunciado_e_a_quantidade(self):
        resposta = self.comprar(2)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        pedido = PedidoCozinha.objects.get(pk=resposta.json()["pedido_id"])
        self.assertEqual(pedido.itens.get().quantidade, 6)
        self.assertEqual(pedido.valor_total, Decimal("20.00"))

    def test_rateio_de_varios_pratos_nao_perde_centavos(self):
        prato = Prato.objects.create(nome="Lanche", preco=Decimal("7.99"))
        ItemPromocao.objects.create(promocao=self.combo, prato=prato, quantidade=2)
        resposta = self.comprar(3)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        pedido = PedidoCozinha.objects.get(pk=resposta.json()["pedido_id"])
        self.assertEqual(pedido.valor_total, Decimal("30.00"))
        self.assertEqual(sorted(item.quantidade for item in pedido.itens.all()), [6, 9])

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_promo_esgotada_some_do_cardapio_e_e_rejeitada_no_carrinho_antigo(self):
        self.assertContains(self.client.get(reverse("cardapio_publico"), secure=True), self.combo.titulo)
        self.prato.disponivel = False
        self.prato.save(update_fields=["disponivel"])
        self.assertNotContains(self.client.get(reverse("cardapio_publico"), secure=True), self.combo.titulo)
        resposta = self.comprar(1)
        self.assertEqual(resposta.status_code, 400)
        self.assertTrue(resposta.json()["pedido_nao_criado"])
        self.assertFalse(PedidoCozinha.objects.exists())
