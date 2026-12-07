import csv
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from functools import wraps

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods, require_POST

from .calculation import Inputs, calculate, money
from .forms import EvidenceForm, ImportForm, ItemForm, OPERATORS, PrintingLookupForm, RouteForm, SimulationForm
from .imports import CSV_COLUMNS, MAX_BYTES, ROUTE_COLUMN, parse_csv, quote_from_evidence, save_observations
from .models import Alert, FxRate, Item, LIGA_URL, Quote, Route, SyncState
from .providers import ProviderError, lookup_printing
from .ranking import FX_AGE, current_fx, domestic_freight, refresh_alerts, results
from .reporting import csv_download, price_series, sheet_text
from .sync import MANUAL_REQUEST, WORKER_HEARTBEAT, request_refresh


def access(permission="view_item"):
    def decorate(view):
        @wraps(view)
        def protected(request, *args, **kwargs):
            if not settings.TCG_HUNTER_ENABLED:
                raise Http404
            return authenticated(request, *args, **kwargs)

        @login_required
        def authenticated(request, *args, **kwargs):
            if not request.user.has_perms(["tcg_hunter.view_item", f"tcg_hunter.{permission}"]):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return protected
    return decorate


def navigation(request):
    return {
        "hunter_visible": settings.TCG_HUNTER_ENABLED and request.user.has_perm("tcg_hunter.view_item"),
        "hunter_collections": settings.TCG_HUNTER_COLLECTIONS,
    }


@access()
def home(request):
    if settings.TCG_HUNTER_COLLECTIONS and not request.GET:
        return redirect("tcg_hunter:collection")
    return dashboard(request)


def qualified(rows):
    return sorted((row for row in rows if row.eligible),
                  key=lambda row: (-row.regular.profit, -row.regular.margin, row.item.name))


def dashboard_rows(request):
    mode = request.GET.get("status", "")
    paused = mode == "paused"
    items = Item.objects.filter(active=not paused).select_related("route")
    evaluated = results(items)
    ranked = qualified(evaluated)
    ordered = ranked + [row for row in evaluated if not row.eligible]
    search = request.GET.get("q", "").strip()[:120]
    kind = request.GET.get("tipo", "")
    matching = [
        row for row in ordered
        if (kind not in Item.Kind.values or row.item.kind == kind)
        and (mode != "ranking" or row.eligible)
        and (mode != "pending" or not row.ready)
        and (mode != "below" or row.ready and not row.eligible)
        and (not search or search.casefold() in f"{row.item.name} {row.item.variant} {row.item.key}".casefold())
    ]
    return evaluated, ranked, matching, search, kind, mode


@access()
def dashboard(request):
    evaluated, ranked, matching, search, kind, mode = dashboard_rows(request)
    active_items = [row.item for row in evaluated] if mode != "paused" else list(Item.objects.filter(active=True))
    now = timezone.now()
    fx = {}
    for row in FxRate.objects.filter(quoted_at__range=(now - FX_AGE, now)):
        fx.setdefault(row.currency, row)
    panel = Paginator(matching, 20).get_page(request.GET.get("page"))
    if mode == "paused":
        ranked = qualified(results(Item.objects.filter(active=True).select_related("route")))
    eligible_ids = [row.item.pk for row in ranked]
    heartbeat = SyncState.objects.filter(source=WORKER_HEARTBEAT).first()
    active_alerts = Alert.objects.filter(open=True, item_id__in=eligible_ids).select_related("item")
    return render(request, "tcg_hunter/dashboard.html", {
        "panel": panel, "search": search, "kind": kind, "mode": mode,
        "watched": len(active_items), "singles": sum(item.kind == Item.Kind.SINGLE for item in active_items),
        "sealed": sum(item.kind == Item.Kind.SEALED for item in active_items),
        "ranked": len(eligible_ids), "best": ranked[0] if ranked else None, "fx": fx,
        "alerts": active_alerts[:5], "alert_count": active_alerts.count(),
        "states": SyncState.objects.exclude(source__in=[MANUAL_REQUEST, WORKER_HEARTBEAT]).order_by("source"),
        "heartbeat": heartbeat,
        "heartbeat_stale": bool(heartbeat and heartbeat.last_attempt < now - timedelta(minutes=20)),
        "liga_connected": bool(settings.TCG_HUNTER_LIGA_FEED_URL), "scheduler": settings.TCG_HUNTER_SCHEDULER,
    })


@access()
def export_dashboard(request):
    _, _, matching, _, _, _ = dashboard_rows(request)
    response, writer = csv_download("tcg-hunter-monitoramento.csv")
    writer.writerow([
        "codigo", "item", "variante", "status", "perfil_logistico", "preco_internacional", "moeda",
        "link_internacional", "observacao_internacional", "liga_brl", "link_liga", "observacao_liga",
        "custo_brl", "lucro_brl", "margem_pct", "teto_na_moeda_da_compra",
    ])
    for row in matching:
        foreign, sale, standard = row.foreign, row.sale, row.regular
        writer.writerow([
            sheet_text(row.item.key), sheet_text(row.item.name), sheet_text(row.item.variant),
            row.reason or "Na meta", sheet_text(row.item.route.name) if row.item.route else "",
            foreign.value if foreign else "", foreign.currency if foreign else "", foreign.url if foreign else "",
            foreign.observed_at.isoformat() if foreign else "", sale.value if sale else "",
            sale.url if sale else "", sale.observed_at.isoformat() if sale else "",
            standard.landed if standard else "", standard.profit if standard else "",
            money(standard.margin) if standard else "", standard.max_price if standard else "",
        ])
    return response


@access()
def alerts(request):
    events = Alert.objects.select_related("item", "buy", "sale")
    state = request.GET.get("estado", "")
    if state in ("ativos", "encerrados"):
        events = events.filter(open=state == "ativos")
    panel = Paginator(events, 30).get_page(request.GET.get("page"))
    return render(request, "tcg_hunter/alerts.html", {"panel": panel, "state": state})


@access()
def item_detail(request, pk):
    item = get_object_or_404(Item.objects.select_related("route", "product"), pk=pk)
    records = item.quotes.select_related("route").all()
    source = request.GET.get("fonte", "")
    currency = request.GET.get("moeda", "")
    if source in Quote.Source.values:
        records = records.filter(source=source)
    if currency in ("BRL", "USD", "EUR", "JPY"):
        records = records.filter(currency=currency)
    panel = Paginator(records, 30).get_page(request.GET.get("page"))
    return render(request, "tcg_hunter/item.html", {
        "item": item, "result": results([item])[0], "panel": panel,
        "source": source, "currency": currency, "sources": Quote.Source.choices,
        "series": price_series(records), "liga_url": LIGA_URL,
    })


def form_page(request, form, title, *, back="tcg_hunter:dashboard", item=None, description="",
              operators=None, extra=None, lookup=None, printing=None):
    return render(request, "tcg_hunter/form.html", {
        "form": form, "title": title, "back": back, "item": item,
        "description": description, "operators": operators, "extra": extra, "lookup": lookup,
        "printing": printing,
    })


@require_http_methods(["GET", "POST"])
@access("add_item")
def add_item(request):
    lookup = PrintingLookupForm(request.GET if request.GET.get("buscar_impressao") else None)
    printing = None
    initial = {}
    if request.method == "GET" and lookup.is_bound and lookup.is_valid():
        data = lookup.cleaned_data
        try:
            printing = lookup_printing(data["edicao"], data["numero"], data["idioma"])
            finishes = {"nonfoil": Item.Finish.NORMAL, "foil": Item.Finish.FOIL, "etched": Item.Finish.ETCHED}
            finish = next((finishes[value] for value in printing["finishes"] if value in finishes), Item.Finish.NORMAL)
            initial = {
                "kind": Item.Kind.SINGLE, "name": printing["name"], "edition": printing["set"].upper(),
                "collector_number": printing["collector_number"], "language": printing["lang"],
                "scryfall_id": printing["id"], "finish": finish,
                "key": slugify(f'mtg-{printing["set"]}-{printing["collector_number"]}-{printing["lang"]}')[:50],
            }
        except ProviderError as exc:
            lookup.add_error(None, str(exc))
        except (requests.RequestException, KeyError, ValueError, TypeError):
            printing = None
            lookup.add_error(None, "A consulta à Scryfall está indisponível. Você pode cadastrar a variante manualmente.")
    form = ItemForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        item = form.save()
        messages.success(request, "Item adicionado à lista de monitoramento.")
        return redirect("tcg_hunter:item", pk=item.pk)
    return form_page(request, form, "Monitorar item", lookup=lookup, printing=printing,
        description="Busque a impressão de Magic ou preencha os dados do item e das fontes.")


@require_http_methods(["GET", "POST"])
@access("change_item")
def edit_item(request, pk):
    item = get_object_or_404(Item, pk=pk)
    form = ItemForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        # Recorded evidence stays attached to the original product identity.
        identity = {"name", "kind", "game", "edition", "collector_number", "language", "finish", "condition",
                    "scryfall_id", "tcg_category", "tcg_group", "tcg_product", "tcg_name", "cardkingdom_sealed_id"}
        with transaction.atomic():
            Item.objects.select_for_update().get(pk=pk)
            if identity.intersection(form.changed_data) and Quote.objects.filter(item_id=pk).exists():
                form.add_error(None, "Crie outro monitoramento para uma variante ou mapeamento diferente.")
            else:
                form.save()
                transaction.on_commit(refresh_alerts)
                return redirect("tcg_hunter:item", pk=pk)
    return form_page(request, form, "Editar monitoramento", item=item)


@access()
def routes(request):
    return render(request, "tcg_hunter/routes.html", {"routes": Route.objects.all(), "today": timezone.localdate()})


@require_http_methods(["GET", "POST"])
@access("add_route")
def add_route(request):
    pk = request.GET.get("item", "")
    item = None
    if pk.isascii() and pk.isdigit() and len(pk) < 19:
        if not request.user.has_perm("tcg_hunter.change_item"):
            raise PermissionDenied
        item = get_object_or_404(Item, pk=pk)
    return save_route(request, item=item)


@require_http_methods(["GET", "POST"])
@access("change_route")
def edit_route(request, pk):
    return save_route(request, get_object_or_404(Route, pk=pk))


def save_route(request, route=None, item=None):
    form = RouteForm(request.POST if request.method == "POST" else None, instance=route)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save()
            if item:
                Item.objects.filter(pk=item.pk).update(route=saved)
            transaction.on_commit(refresh_alerts)
        if item:
            messages.success(request, "Perfil logístico cadastrado e vinculado ao item.")
            return redirect("tcg_hunter:item", pk=item.pk)
        return redirect("tcg_hunter:routes")
    return form_page(request, form, "Perfil logístico", back="tcg_hunter:routes", item=item, operators=OPERATORS,
        description=f"Orçamento unitário para {item.name}." if item else
        "Registre valores unitários e a validade do orçamento do redirecionador.")


@require_http_methods(["GET", "POST"])
@access("add_quote")
def add_quote(request, pk):
    item = get_object_or_404(Item, pk=pk)
    initial = {"source": Quote.Source.LIGA, "currency": "BRL"}
    if request.GET.get("fonte") == Quote.Source.INTERNATIONAL:
        initial = {"source": Quote.Source.INTERNATIONAL, "currency": "USD", "route": item.route_id}
    pk_quote = request.GET.get("observacao", "")
    if pk_quote.isascii() and pk_quote.isdigit() and len(pk_quote) < 19:
        previous = get_object_or_404(item.quotes, pk=int(pk_quote), source__in=[Quote.Source.LIGA, Quote.Source.INTERNATIONAL])
        initial = {field: getattr(previous, field) for field in (
            "source", "basis", "currency", "value", "domestic_shipping", "url", "available", "route_id",
        )}
        initial["route"] = initial.pop("route_id")
    form = EvidenceForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        fields = form.cleaned_data.copy()
        fields.pop("confirmed")
        try:
            save_observations([quote_from_evidence(item, **fields, entered_by=request.user)])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            refresh_alerts()
            messages.success(request, "Cotação registrada no histórico.")
            return redirect("tcg_hunter:item", pk=pk)
    return form_page(request, form, "Registrar cotação", item=item, description=item.variant)


@require_http_methods(["GET", "POST"])
@access("add_quote")
def import_quotes(request):
    form = ImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            data = form.cleaned_data
            count = save_observations(parse_csv(data["payload"].read(MAX_BYTES + 1), data["source"], request.user))
        except ValidationError as exc:
            form.add_error(None, exc)
        except (UnicodeError, csv.Error):
            form.add_error("payload", "Use um CSV UTF-8 com os campos do modelo.")
        else:
            refresh_alerts()
            messages.success(request, f"{count} novas observações gravadas.")
            return redirect("tcg_hunter:dashboard")
    return form_page(request, form, "Importar cotações", extra="csv")


@access("add_quote")
def csv_template(request):
    response, writer = csv_download("tcg-hunter-cotacoes.csv")
    writer.writerow((*CSV_COLUMNS, ROUTE_COLUMN))
    pk = request.GET.get("item", "")
    if pk.isascii() and pk.isdigit() and len(pk) < 19:
        item = get_object_or_404(Item, pk=pk)
        writer.writerow([item.key, sheet_text(item.variant), "", "BRL", "", "", "", "offer", "1", ""])
    return response


@require_http_methods(["GET", "POST"])
@access()
def simulator(request):
    item = None
    initial = None
    pk = request.GET.get("item", "")
    if pk.isascii() and pk.isdigit() and len(pk) < 19:
        item = get_object_or_404(Item.objects.select_related("route"), pk=int(pk))
        evaluated = results([item])[0]
        initial = {
            "route": item.route, "target": item.target_margin, "min_profit": item.minimum_profit,
            "sale": evaluated.sale.value if evaluated.sale else None,
        }
        if buy := evaluated.buy or evaluated.foreign:
            initial.update(currency=buy.currency, buy=buy.value)
            initial["domestic"] = domestic_freight(buy, item.route) if item.route else None
    form = SimulationForm(request.POST or None, initial=initial)
    outcomes = None
    if request.method == "POST" and form.is_valid():
        fields = form.cleaned_data
        route = fields["route"]
        currencies = current_fx()
        buy_rate = currencies.get(fields["currency"])
        rate = currencies.get(route.currency)
        if buy_rate is None or rate is None:
            form.add_error(None, "Falta PTAX recente para a moeda da compra ou do perfil.")
        else:
            values = Inputs(fields["buy"], buy_rate, fields["sale"], money(fields["domestic"] * buy_rate),
                money(route.international_shipping * rate), money(route.insurance * rate),
                money(route.service_fee * rate), route.other_cost_brl, route.fx_fee, route.duty, route.icms,
                route.sale_fee, route.sale_expenses_brl, fields["target"], fields["min_profit"])
            outcomes = [
                ("Com tributação", calculate(values)),
                ("Com imunidade hipotética", calculate(replace(values, duty_pct=Decimal(0), icms_pct=route.immunity_icms))),
            ]
    return render(request, "tcg_hunter/simulator.html", {"form": form, "outcomes": outcomes, "item": item})


@require_POST
@access("run_sync")
def sync_now(request):
    # The request only reschedules. The background process handles remote IO.
    if settings.TCG_HUNTER_SCHEDULER:
        if request_refresh():
            messages.info(request, "Câmbio e feeds autorizados serão verificados no próximo ciclo. As fontes de mercado seguem a cadência diária.")
        else:
            messages.info(request, "Uma atualização já foi solicitada nos últimos dez minutos.")
    else:
        messages.info(request, "O agendador está desativado neste ambiente.")
    return redirect("tcg_hunter:dashboard")
