import csv
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from io import BytesIO, StringIO
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .calculation import Inputs, calculate
from .imports import CSV_COLUMNS, ROUTE_COLUMN, parse_csv, quote_from_evidence, save_observations
from .models import Alert, Currency, FxRate, Item, Quote, Route, SyncState
from .providers import card_kingdom, ptax, scryfall
from .ranking import refresh_alerts, results
from .sync import WORKER_HEARTBEAT, request_refresh, sync


class CalculationTests(SimpleTestCase):
    def test_cost_margin_and_teto_with_rounded_taxes(self):
        inputs = Inputs(D("10"), D("5"), D("300"), D("10"), D("15"), D("5"), D("8"), D("2"), D("3"), D("60"),
                        D("17"), D("12"), D("7"), D("20"), D("50"))
        result = calculate(inputs)
        self.assertEqual((result.customs, result.duty, result.icms), (D("80"), D("48"), D("26.22")))
        self.assertEqual((result.payment, result.landed, result.net_sale, result.profit),
                         (D("2.64"), D("166.86"), D("257"), D("90.14")))
        self.assertGreater(calculate(replace(inputs, duty_pct=D(0), icms_pct=D(0))).profit, result.profit)
        self.assertGreaterEqual(calculate(replace(inputs, price=result.max_price)).profit, D("60"))
        self.assertLess(calculate(replace(inputs, price=result.max_price + D("0.01"))).profit, D("60"))

    def test_no_acquisition_budget_when_fixed_expenses_exceed_target(self):
        inputs = Inputs(D("1"), D("5"), D("10"), D("0"), D("15"), D("0"), D("0"), D("0"), D("0"), D("0"),
                        D("0"), D("0"), D("0"), D("0"))
        self.assertIsNone(calculate(inputs).max_price)


@override_settings(TCG_HUNTER_ENABLED=True, TCG_HUNTER_COLLECTIONS=False)
class HunterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("hunter-test-admin", password="Test-Hunter-Pass!64")
        cls.viewer = get_user_model().objects.create_user("hunter-test-viewer")
        cls.route = Route.objects.create(
            name="Rota exclusiva de teste", provider=Route.Provider.US_CLOSER, currency="USD",
            international_shipping=D("5"), service_fee=D("1"), cardkingdom_domestic=D("0"),
            icms=D("17"), sale_fee=D("10"), evidence_url="https://www.uscloser.com/pt/terms-and-policies",
            valid_until=timezone.localdate() + timedelta(days=2),
        )
        cls.item = Item.objects.create(
            key="fixture-hunter-sealed", name="Lacrado de teste", kind=Item.Kind.SEALED, edition="TST",
            language="en", condition="Lacrado", route=cls.route, cardkingdom_sealed_id=1234,
        )
        FxRate.objects.create(currency="USD", quoted_at=timezone.now() - timedelta(days=1), rate=D("5"))

    def evidence(self, source, *, value=None, basis=Quote.Basis.OFFER, at=None, available=True):
        liga = source == Quote.Source.LIGA
        return quote_from_evidence(
            self.item, source=source, basis=basis, currency="BRL" if liga else "USD",
            value=value or (D("200") if liga else D("4")), domestic_shipping=None if liga else D("0"),
            url="https://www.ligamagic.com.br/?view=oferta-teste" if liga else "https://example.com/offer",
            observed_at=at or timezone.now() - timedelta(minutes=1), available=available,
            route=None if liga else self.route,
        )

    def test_access_flag_and_django_permissions(self):
        url = reverse("tcg_hunter:dashboard")
        self.assertRedirects(self.client.get(url), f"/login/?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.viewer.user_permissions.add(Permission.objects.get(content_type__app_label="tcg_hunter", codename="view_item"))
        self.assertContains(self.client.get(url), "Belletti TCG Hunter")
        self.assertEqual(self.client.get(reverse("tcg_hunter:add_item")).status_code, 403)
        with override_settings(TCG_HUNTER_ENABLED=False):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_sas_login_redirects_to_dashboard_and_surfaces_benchmark(self):
        q = Quote(item=self.item, source=Quote.Source.TCGCSV, basis=Quote.Basis.REFERENCE, reference="catalog",
            currency="USD", value=D("4.25"), url="https://www.tcgplayer.com/product/1234", observed_at=timezone.now())
        save_observations([q])
        url = reverse("tcg_hunter:dashboard")
        login = self.client.post(reverse("login"), {
            "username": self.admin.username, "password": "Test-Hunter-Pass!64", "next": url,
        })
        self.assertRedirects(login, url, fetch_redirect_response=False)
        page = self.client.get(url)
        self.assertContains(page, "Lacrado de teste")
        self.assertContains(page, "TCGplayer via TCGCSV")
        self.assertContains(page, "Oferta equivalente na LigaMagic pendente")
        self.assertContains(self.client.get(reverse("tcg_hunter:item", args=[self.item.pk])), "Histórico de preços")
        self.assertContains(self.client.get(f"{url}?tipo=single"), "Nenhum item corresponde")

    def test_alert_is_opened_once_closed_on_withdrawal_and_reopened(self):
        when = timezone.now()
        sale = self.evidence(Quote.Source.LIGA, at=when - timedelta(minutes=9))
        buy = self.evidence(Quote.Source.INTERNATIONAL, at=when - timedelta(minutes=10))
        self.assertEqual(save_observations([sale, buy]), 2)
        self.assertEqual(save_observations([sale, buy]), 0)
        self.assertEqual(refresh_alerts(), 1)
        self.assertEqual(refresh_alerts(), 0)
        row = results([self.item])[0]
        self.assertTrue(row.eligible)
        self.assertGreater(row.immunity.profit, row.regular.profit)
        removed = self.evidence(Quote.Source.INTERNATIONAL, at=when - timedelta(minutes=5), available=False)
        save_observations([removed])
        self.assertEqual(refresh_alerts(), 0)
        self.assertFalse(Alert.objects.get().open)
        save_observations([self.evidence(Quote.Source.INTERNATIONAL, at=when - timedelta(minutes=2))])
        self.assertEqual(refresh_alerts(), 1)
        self.assertEqual(Alert.objects.count(), 2)

    def test_stale_offer_and_reference_do_not_rank(self):
        old = self.evidence(Quote.Source.INTERNATIONAL, at=timezone.now() - timedelta(hours=60))
        liga = self.evidence(Quote.Source.LIGA, basis=Quote.Basis.REFERENCE)
        save_observations([old, liga])
        row = results([self.item])[0]
        self.assertFalse(row.eligible)
        self.assertEqual(row.sale.basis, Quote.Basis.REFERENCE)
        self.assertIsNone(row.regular)
        save_observations([self.evidence(Quote.Source.LIGA, at=timezone.now() - timedelta(seconds=15))])
        self.assertIn("frete confirmado", results([self.item])[0].reason)

    def test_ranking_uses_cheapest_comparable_sale_and_best_landed_offer(self):
        now = timezone.now() - timedelta(minutes=2)
        liga = self.evidence(Quote.Source.LIGA, at=now)
        cheaper = self.evidence(Quote.Source.LIGA, value=D("180"), at=now)
        cheaper.url += "&loja=2"
        cheaper.reference = "another-shop"
        buy = self.evidence(Quote.Source.INTERNATIONAL, value=D("3"), at=now)
        buy.domestic_shipping = D("20")
        better = self.evidence(Quote.Source.INTERNATIONAL, value=D("6"), at=now)
        better.url += "?free=true"
        better.reference = "other"
        save_observations([liga, cheaper, buy, better])
        row = results([self.item])[0]
        self.assertEqual(row.sale.reference, cheaper.reference)
        self.assertEqual(row.buy.reference, better.reference)

    def test_expired_logistics_and_ptax_block_ranking(self):
        save_observations([self.evidence(Quote.Source.LIGA), self.evidence(Quote.Source.INTERNATIONAL)])
        FxRate.objects.update(quoted_at=timezone.now() - timedelta(days=10))
        self.assertIn("PTAX", results([self.item])[0].reason)
        self.item.route.valid_until = timezone.localdate() - timedelta(days=1)
        self.assertIn("orçamento válido", results([self.item])[0].reason)

    def test_csrf_required_for_writes(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse("tcg_hunter:sync")).status_code, 403)
        self.assertEqual(client.get(reverse("tcg_hunter:sync")).status_code, 405)

    def test_csv_variant_validation_and_upload(self):
        row = [self.item.key, self.item.variant, "142.00", "BRL", "", "https://www.ligamagic.com.br/?view=teste",
               (timezone.now() - timedelta(hours=1)).isoformat(), "offer", "1"]
        stream = StringIO()
        writer = csv.writer(stream)
        writer.writerow(CSV_COLUMNS)
        writer.writerow(row)
        payload = stream.getvalue().encode()
        with self.assertRaisesMessage(ValidationError, "variante diverge"):
            parse_csv(payload.replace(b"TST", b"OTHER"), Quote.Source.LIGA)
        self.client.force_login(self.admin)
        posted = self.client.post(reverse("tcg_hunter:import_quotes"), {
            "source": Quote.Source.LIGA, "confirmed": "1", "payload": SimpleUploadedFile("cotacoes.csv", payload),
        })
        self.assertEqual(posted.status_code, 302)
        self.assertEqual(self.item.quotes.get().value, D("142"))

    def test_bad_liga_host_and_future_observation_rejected(self):
        quote = self.evidence(Quote.Source.LIGA)
        quote.url = "https://www.ligamagic.com.br.example.org/offer"
        with self.assertRaises(ValidationError):
            save_observations([quote])
        with self.assertRaises(ValidationError):
            self.evidence(Quote.Source.LIGA, at=timezone.now() + timedelta(days=1))

    def test_conflicting_duplicate_rolls_back_batch(self):
        stamp = timezone.now() - timedelta(minutes=2)
        actual = self.evidence(Quote.Source.LIGA, at=stamp)
        save_observations([actual])
        with self.assertRaises(ValidationError):
            save_observations([
                self.evidence(Quote.Source.INTERNATIONAL),
                self.evidence(Quote.Source.LIGA, value=D("1"), at=stamp),
            ])
        self.assertEqual(Quote.objects.count(), 1)

    def test_route_forms_and_simulation_for_us_and_japan(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("tcg_hunter:routes")), "USCloser")
        self.assertContains(self.client.get(reverse("tcg_hunter:add_route")), "ZenMarket")
        url = reverse("tcg_hunter:simulator")
        response = self.client.post(url, {"route": self.route.pk, "currency": "USD", "buy": "10", "domestic": "1",
                                        "sale": "220", "target": "15", "min_profit": "20"})
        self.assertContains(response, "Com imunidade hipotética", count=1)
        self.assertContains(response, "Preço máximo do item", count=2)
        self.route.provider = Route.Provider.ZENMARKET
        self.route.currency = Currency.JPY
        self.route.save()
        FxRate.objects.create(currency="JPY", quoted_at=timezone.now() - timedelta(days=1), rate=D(".035"))
        response = self.client.post(url, {"route": self.route.pk, "currency": "JPY", "buy": "2200", "domestic": "100",
                                        "sale": "230", "target": "15", "min_profit": "20"})
        self.assertContains(response, "Preço máximo do item", count=2)
        self.assertContains(response, "JPY")

    @patch("tcg_hunter.providers.get_json")
    def test_bcb_requests_closing_and_preserves_jpy_units(self, fetch):
        now = timezone.localtime() - timedelta(hours=2)
        fetch.return_value = {"value": [{"cotacaoVenda": D(".0349"), "dataHoraCotacao": now.replace(tzinfo=None).isoformat(),
                                       "tipoBoletim": "Fechamento"}]}
        quotes, errors = ptax(Mock())
        self.assertEqual(errors, [])
        self.assertEqual(quotes[2], ("JPY", now, D(".0349")))
        self.assertIn("tipoBoletim%20eq%20%27Fechamento%27", fetch.call_args.args[1])

    @patch("tcg_hunter.providers.get_json")
    def test_scryfall_does_not_accept_unmatched_print(self, fetch):
        item = Item(key="print", kind=Item.Kind.SINGLE, name="Teste", edition="tst", language="en", collector_number="77",
                    scryfall_id="71357a3d-9a9f-4ec6-8e01-1966b220206c")
        fetch.return_value = {"id": item.scryfall_id, "lang": "en", "set": "tst", "collector_number": "88",
                              "name": "Teste", "finishes": ["nonfoil"], "games": ["paper"],
                              "prices": {"usd": "10"}, "scryfall_uri": "https://scryfall.com/card/tst/88"}
        self.assertEqual(scryfall(Mock(), [item], timezone.now()), ([], ["print"]))
        fetch.return_value["collector_number"] = "77"
        rows, errors = scryfall(Mock(), [item], timezone.now())
        self.assertEqual(errors, [])
        self.assertEqual(rows[0].basis, Quote.Basis.REFERENCE)

    @patch("tcg_hunter.providers.response")
    def test_card_kingdom_stream_records_stock_and_withdrawal(self, fetch):
        def feed(stamp, qty):
            response = Mock()
            response.raw = BytesIO(
                ('{"meta":{"created_at":"' + stamp + '"},"data":[{"id":1234,"name":"Lacrado de teste",'
                 '"price_retail":"6.00","qty_retail":' + str(qty) + ',"url":"mtg-sealed/test"}]}').encode()
            )
            fetch.return_value.__enter__.return_value = response
        feed("2026-01-03 06:05:15", 4)
        rows, errors = card_kingdom(Mock(), [self.item], Item.Kind.SEALED)
        self.assertEqual(errors, [])
        self.assertTrue(rows[0].available)
        save_observations(rows)
        feed("2026-01-04 06:05:15", 0)
        rows, errors = card_kingdom(Mock(), [self.item], Item.Kind.SEALED)
        self.assertEqual(errors, [])
        self.assertFalse(rows[0].available)
        save_observations(rows)
        self.assertEqual(self.item.quotes.count(), 2)

    @patch("tcg_hunter.providers.card_kingdom", return_value=([], []))
    @patch("tcg_hunter.providers.ptax")
    def test_sync_cadence_persistence_and_partial_failure(self, fetch, card_kingdom_fetch):
        stamp = timezone.now() - timedelta(days=2)
        fetch.return_value = ([("EUR", stamp, D("6.12"))], [])
        self.assertIn("PTAX", sync())
        self.assertNotIn("PTAX", sync())
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(card_kingdom_fetch.call_count, 1)
        fetch.return_value = ([], ["EUR"])
        sync(force=True)
        self.assertTrue(SyncState.objects.get(source="PTAX").failed)
        self.assertEqual(FxRate.objects.filter(currency="EUR").count(), 1)

    def test_legacy_or_another_route_cannot_supply_freight_to_the_ranking(self):
        sale = self.evidence(Quote.Source.LIGA)
        buy = self.evidence(Quote.Source.INTERNATIONAL)
        buy.route = None
        save_observations([sale, buy])
        self.assertIn("frete confirmado", results([self.item])[0].reason)
        save_observations([self.evidence(Quote.Source.INTERNATIONAL, at=timezone.now() - timedelta(seconds=30))])
        self.assertTrue(results([self.item])[0].eligible)
        another_route = Route.objects.create(
            name="Rota alternativa de teste", provider=Route.Provider.ZENMARKET, currency="JPY",
            international_shipping=D("1"), service_fee=D("1"), sale_fee=D("10"), icms=D("17"),
            evidence_url="https://zenmarket.jp/pt/fees.aspx", valid_until=timezone.localdate(),
        )
        self.item.route = another_route
        result = results([self.item])[0]
        self.assertFalse(result.eligible)
        self.assertEqual(result.foreign_brl, D("20"))
        self.assertEqual(result.gross_difference, D("180"))
        self.assertEqual([check.key for check in result.checks if not check.passed], ["buy", "fx"])

    def test_csv_route_is_exact_and_old_columns_remain_supported(self):
        first = [self.item.key, self.item.variant, "4.10", "USD", "1.20", "https://example.com/product",
                 (timezone.now() - timedelta(minutes=1)).isoformat(), "offer", "1"]
        stream = StringIO()
        writer = csv.writer(stream)
        writer.writerow((*CSV_COLUMNS, ROUTE_COLUMN))
        writer.writerow([*first, self.route.name])
        quotes = parse_csv(stream.getvalue().encode(), Quote.Source.INTERNATIONAL)
        self.assertEqual(quotes[0].route_id, self.route.pk)
        with self.assertRaisesMessage(ValidationError, "perfil logístico diverge"):
            parse_csv(stream.getvalue().replace(self.route.name, "rota desconhecida").encode(), Quote.Source.INTERNATIONAL)

    def test_dashboard_export_filters_paused_and_quotes_spreadsheet_formulas(self):
        self.item.name = "=1+1"
        self.item.active = False
        self.item.save(update_fields=["name", "active"])
        self.client.force_login(self.admin)
        export_url = reverse("tcg_hunter:export")
        active = list(csv.reader(StringIO(self.client.get(export_url).content.decode("utf-8-sig"))))
        self.assertEqual(len(active), 1)
        paused = list(csv.reader(StringIO(self.client.get(f"{export_url}?status=paused").content.decode("utf-8-sig"))))
        self.assertEqual(paused[1][1], "'=1+1")
        self.assertContains(self.client.get(reverse("tcg_hunter:dashboard"), {"status": "paused"}), "Monitoramento pausado")

    def test_quote_renewal_links_and_series_show_only_comparable_prices(self):
        at = timezone.now() - timedelta(hours=1)
        sale = self.evidence(Quote.Source.LIGA, at=at)
        save_observations([sale, self.evidence(Quote.Source.LIGA, value=D("180"), at=at - timedelta(minutes=3)),
                           self.evidence(Quote.Source.INTERNATIONAL, at=at - timedelta(minutes=1))])
        self.client.force_login(self.admin)
        detail = self.client.get(reverse("tcg_hunter:item", args=[self.item.pk]), {"fonte": "liga", "moeda": "BRL"})
        self.assertContains(detail, "Menor preço observado por dia")
        self.assertEqual(detail.context["series"]["rows"][-1]["value"], D("180"))
        self.assertContains(detail, "Diferença bruta")
        renewed = self.client.get(reverse("tcg_hunter:add_quote", args=[self.item.pk]), {"observacao": sale.pk or self.item.quotes.first().pk})
        self.assertContains(renewed, "Registrar cotação")
        self.assertEqual(renewed.context["form"].initial["source"], Quote.Source.LIGA)

    @patch("tcg_hunter.views.lookup_printing")
    def test_exact_printing_lookup_populates_item_without_adding_inventory(self, lookup):
        lookup.return_value = {
            "name": "Sol Ring", "set": "cmd", "set_name": "Commander",
            "collector_number": "261", "lang": "en", "finishes": ["nonfoil"],
            "id": "71357a3d-9a9f-4ec6-8e01-1966b220206c",
        }
        self.client.force_login(self.admin)
        page = self.client.get(reverse("tcg_hunter:add_item"),
                               {"buscar_impressao": "1", "edicao": "CMD", "numero": "261", "idioma": "en"})
        self.assertContains(page, "Consultar impressão")
        self.assertEqual(page.context["form"].initial["name"], "Sol Ring")
        self.assertEqual(page.context["form"].initial["scryfall_id"], lookup.return_value["id"])
        self.assertNotIn("condition", page.context["form"].initial)
        self.assertEqual(Item.objects.count(), 1)

    @override_settings(TCG_HUNTER_SCHEDULER=True, TCG_HUNTER_COLLECTIONS=False)
    @patch("tcg_hunter.providers.card_kingdom", return_value=([], []))
    @patch("tcg_hunter.providers.ptax", return_value=([], []))
    def test_manual_refresh_preserves_source_audit_and_worker_updates_heartbeat(self, ptax_fetch, ck_fetch):
        previous = timezone.now() - timedelta(minutes=20)
        SyncState.objects.create(source="PTAX", last_attempt=previous, last_success=previous)
        self.assertTrue(request_refresh())
        self.assertFalse(request_refresh())
        self.assertEqual(SyncState.objects.get(source="PTAX").last_attempt, previous)
        sync(scheduled=True)
        self.assertEqual(ptax_fetch.call_count, 1)
        self.assertGreater(SyncState.objects.get(source=WORKER_HEARTBEAT).last_success, previous)
        sync(scheduled=True)
        self.assertEqual(ptax_fetch.call_count, 1)

    def test_configure_logistics_from_item_assigns_route(self):
        self.client.force_login(self.admin)
        add_url = reverse("tcg_hunter:add_route")
        response = self.client.post(f"{add_url}?item={self.item.pk}", {
            "name": "Frete unitário do teste", "provider": "uscloser", "currency": "USD",
            "cardkingdom_domestic": "0", "international_shipping": "3", "insurance": "0",
            "service_fee": "1", "other_cost_brl": "0", "fx_fee": "0", "sale_fee": "10",
            "sale_expenses_brl": "0", "duty": "60", "icms": "17", "immunity_icms": "0",
            "evidence_url": "https://www.uscloser.com/pt/terms-and-policies",
            "valid_until": timezone.localdate().isoformat(),
        })
        self.assertRedirects(response, reverse("tcg_hunter:item", args=[self.item.pk]), fetch_redirect_response=False)
        self.item.refresh_from_db()
        self.assertEqual(self.item.route.name, "Frete unitário do teste")

    def test_csv_template_for_item_and_brazilian_spreadsheet_input(self):
        self.client.force_login(self.admin)
        url = reverse("tcg_hunter:csv_template")
        response = self.client.get(url, {"item": self.item.pk})
        decoded = response.content.decode("utf-8-sig")
        header, fields = list(csv.reader(StringIO(decoded)))
        self.assertEqual(header[-1], ROUTE_COLUMN)
        self.assertEqual(fields[:3], [self.item.key, self.item.variant, ""])
        fields[2] = "1.420,55"
        fields[5] = "https://www.ligamagic.com.br/?view=teste"
        fields[6] = (timezone.now() - timedelta(minutes=1)).isoformat()
        stream = StringIO()
        csv.writer(stream, delimiter=";").writerows([header, fields])
        quote, = parse_csv(stream.getvalue().encode(), Quote.Source.LIGA)
        self.assertEqual(quote.value, D("1420.55"))
