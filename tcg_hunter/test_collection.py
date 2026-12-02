from datetime import timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Categoria, Produto
from vendas.models import Devolucao, ItemDevolucao, ItemVenda, Venda

from .collection_analysis import summarize
from .collection_cards import card_key, pick_card
from .collection_input import parse_entries
from .deck_samples import parse_event
from .models import DeckSample, FxRate

CARD = {
    "id": "71357a3d-9a9f-4ec6-8e01-1966b220206c", "name": "Sol Ring", "set": "cmd",
    "set_name": "Commander", "collector_number": "261", "lang": "en", "finishes": ["nonfoil"],
    "scryfall_uri": "https://scryfall.com/card/cmd/261/sol-ring", "prices": {"usd": "1.79"}, "edhrec_rank": 1,
}
DEFAULTS = {"language": "en", "finish": "normal", "condition": "near_mint"}


class BulkInputTests(SimpleTestCase):
    def test_quantity_variants_and_csv_with_decimal_comma(self):
        entries = parse_entries(
            "quantidade;nome;edicao;numero;preco_brl;url\n3;Sol Ring;CMD;0261;19,99;https://example.com/carta", DEFAULTS,
        )
        self.assertEqual((entries[0].qty, entries[0].number, entries[0].price), (3, "261", D("19.99")))
        self.assertTrue(entries[0].variant_complete)
        self.assertEqual(parse_entries("2x Sol Ring (CMD) 261", DEFAULTS)[0].identifier, {"set": "cmd", "collector_number": "261"})
        self.assertFalse(parse_entries("Sol Ring", DEFAULTS)[0].variant_complete)

    def test_price_requires_https_price_evidence(self):
        with self.assertRaisesMessage(ValidationError, "associe".capitalize()):
            parse_entries("nome;preco_brl\nSol Ring;100", DEFAULTS)

    def test_card_match_requires_requested_set_and_collector_number(self):
        self.assertEqual(pick_card({"set": "cmd", "collector_number": "261"}, [CARD]), CARD)
        self.assertIsNone(pick_card({"set": "fdn", "collector_number": "261"}, [CARD]))

    def test_deck_count_deduplicates_main_and_sideboard(self):
        html = """<script>window.MTGO.decklists.data = {"description":"Challenge","decklists":[
          {"main_deck":[{"card_attributes":{"card_name":"Sol Ring"}}],"sideboard":[{"card_attributes":{"card_name":"Sol Ring"}}]},
          {"main_deck":[{"card_attributes":{"card_name":"Island"}}]}]};</script>"""
        result = parse_event(html, timezone.localdate(), "https://www.mtgo.com/decklist/qa")
        self.assertEqual(result["deck_count"], 2)
        self.assertEqual(result["usage"]["sol ring"], 1)


@override_settings(TCG_HUNTER_ENABLED=True, TCG_HUNTER_COLLECTIONS=True)
class CollectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("collection-qa", password="Collection-QA!141")
        category = Categoria.objects.create(nome="Magic QA coleção", jogo_tcg="magic")
        cls.product = Produto.objects.create(
            sku="colecao-qa-cmd-261", nome="Sol Ring", categoria=category, edicao="CMD",
            numero_colecao="261", idioma="en", estado_conservacao="near_mint", preco_venda=D("99"), estoque_atual=1,
        )
        now = timezone.now()
        for days in (10, 20, 30):
            sale = Venda.objects.create(status="fechada", fechada_em=now-timedelta(days=days), desconto=D("10"))
            ItemVenda.objects.create(venda=sale, produto=cls.product, preco_unitario=D("40"), quantidade=2)
        refund = Devolucao.objects.create(venda=sale, processada=True, processada_em=now-timedelta(days=2))
        ItemDevolucao.objects.create(devolucao=refund, produto=cls.product, quantidade=1, preco_unitario=D("40"))
        DeckSample.objects.create(
            format="duel-commander", event_name="Duel Commander fixture", event_date=timezone.localdate(),
            deck_count=8, usage={"sol ring": 2}, source_url="https://www.mtgo.com/decklist/qa",
        )
        FxRate.objects.create(currency="USD", rate=D("5"), quoted_at=now-timedelta(days=1))

    @patch("tcg_hunter.collection_analysis.resolve_cards")
    def test_lot_dedup_sales_returns_stock_and_cash(self, resolve):
        entries = parse_entries("1 Sol Ring (CMD) 261\n2 Sol Ring (CMD) 261", DEFAULTS)
        resolve.return_value = ({card_key(entries[0].identifier): CARD}, False)
        result = summarize(entries, asking=D("60"), target=D("20"), fee=D("10"), expenses=D("5"),
                           horizon=90, local_allowed=True)
        row, = result["rows"]
        self.assertEqual((row.qty, row.sales.units, row.sales.sale_days, row.sales.stock), (3, 5, 3, 1))
        self.assertEqual((row.price.value, row.days_avg, row.sale_days_last, row.projected_units), (D("35"),54,72,3))
        self.assertEqual((result["projected_net"], result["ceiling"], result["recovery"]), (D("94.50"),D("70.60"),72))
        self.assertEqual(row.decks[0][1:3], (2, 8))
        self.assertEqual(result["verdict"], "Compra compatível com os parâmetros")

    @patch("tcg_hunter.collection_analysis.resolve_cards")
    def test_popularity_or_usd_alone_never_supplies_brl_ceiling(self, resolve):
        entries = parse_entries("Sol Ring", DEFAULTS)
        resolve.return_value = ({card_key(entries[0].identifier): CARD}, False)
        result = summarize(entries, asking=D("1"), target=D("20"), fee=D(0), expenses=D(0),
                           horizon=90, local_allowed=True)
        row, = result["rows"]
        self.assertEqual(row.deck_rank, 1)
        self.assertEqual(row.reference, D("8.95"))
        self.assertIsNone(row.price)
        self.assertIsNone(result["ceiling"])

    @patch("tcg_hunter.collection_analysis.resolve_cards")
    def test_permission_and_authenticated_collection_post(self, resolve):
        url = reverse("tcg_hunter:collection")
        self.assertRedirects(self.client.get(url), f"/login/?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse("tcg_hunter:home")), url, fetch_redirect_response=False)
        self.assertContains(self.client.get(url), "Analisar lote")
        entries = parse_entries("2 Sol Ring (CMD) 261", DEFAULTS)
        resolve.return_value = ({card_key(entries[0].identifier): CARD}, False)
        response = self.client.post(url, {
            "raw": "2 Sol Ring (CMD) 261", "asking": "40", "target": "20", "fee": "0", "expenses": "0",
            "horizon": "90", **DEFAULTS,
        })
        self.assertContains(response, "Compra compatível com os parâmetros")
        self.assertContains(response, "Giro estimado")
        self.assertContains(self.client.get(reverse("tcg_hunter:dashboard")), "Belletti TCG Hunter")
