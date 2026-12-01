import csv
from datetime import timedelta
from dataclasses import replace
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .calculation import Inputs, calculate, money
from .forms import EvidenceForm, ImportForm, ItemForm, OPERATORS, RouteForm, SimulationForm
from .imports import CSV_COLUMNS, MAX_BYTES, parse_csv, quote_from_evidence, save_observations
from .models import Alert, FxRate, Item, Quote, Route, SyncState
from .ranking import FX_AGE, current_fx, refresh_alerts, results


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
    return {"hunter_visible": settings.TCG_HUNTER_ENABLED and request.user.has_perm("tcg_hunter.view_item")}


@access()
def dashboard(request):
    monitored = Item.objects.filter(active=True).select_related("route")
    evaluated = results(monitored)
    ranked = sorted((r for r in evaluated if r.eligible), key=lambda r: (-r.regular.profit, -r.regular.margin, r.item.name))
    ordered = ranked + [r for r in evaluated if not r.eligible]
    search = request.GET.get("q", "").strip()[:120]
    kind = request.GET.get("tipo", "")
    mode = request.GET.get("status", "")
    matching = [
        r for r in ordered
        if (not kind or r.item.kind == kind)
        and (mode != "ranking" or r.eligible)
        and (not search or search.casefold() in f"{r.item.name} {r.item.variant} {r.item.key}".casefold())
    ]
    now = timezone.now()
    fx = {}
    for row in FxRate.objects.filter(quoted_at__range=(now - FX_AGE, now)):
        fx.setdefault(row.currency, row)
    panel = Paginator(matching, 20).get_page(request.GET.get("page"))
    active_alerts = Alert.objects.filter(open=True).select_related("item")
    return render(request, "tcg_hunter/dashboard.html", {
        "panel": panel, "search": search, "kind": kind, "mode": mode,
        "watched": len(evaluated), "singles": sum(r.item.kind == Item.Kind.SINGLE for r in evaluated),
        "sealed": sum(r.item.kind == Item.Kind.SEALED for r in evaluated),
        "ranked": len(ranked), "best": ranked[0] if ranked else None, "fx": fx,
        "alerts": active_alerts[:5], "alert_count": active_alerts.count(),
        "states": SyncState.objects.order_by("source"),
        "liga_connected": bool(settings.TCG_HUNTER_LIGA_FEED_URL), "scheduler": settings.TCG_HUNTER_SCHEDULER,
    })


@access()
def alerts(request):
    events = Alert.objects.select_related("item", "buy", "sale")
    panel = Paginator(events, 30).get_page(request.GET.get("page"))
    return render(request, "tcg_hunter/alerts.html", {"panel": panel})


@access()
def item_detail(request, pk):
    item = get_object_or_404(Item.objects.select_related("route", "product"), pk=pk)
    records = item.quotes.all()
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
    })


def form_page(request, form, title, *, back="tcg_hunter:dashboard", item=None, description="",
              operators=None, extra=None):
    return render(request, "tcg_hunter/form.html", {
        "form": form, "title": title, "back": back, "item": item,
        "description": description, "operators": operators, "extra": extra,
    })


@require_http_methods(["GET", "POST"])
@access("add_item")
def add_item(request):
    form = ItemForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = form.save()
        messages.success(request, "Item adicionado à lista de monitoramento.")
        return redirect("tcg_hunter:item", pk=item.pk)
    return form_page(request, form, "Monitorar item", description="Cadastre uma variante exata e os identificadores das fontes que deseja consultar.")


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
    return save_route(request)


@require_http_methods(["GET", "POST"])
@access("change_route")
def edit_route(request, pk):
    return save_route(request, get_object_or_404(Route, pk=pk))


def save_route(request, route=None):
    form = RouteForm(request.POST or None, instance=route)
    if request.method == "POST" and form.is_valid():
        form.save()
        refresh_alerts()
        return redirect("tcg_hunter:routes")
    return form_page(request, form, "Perfil logístico", back="tcg_hunter:routes", operators=OPERATORS,
        description="Registre valores unitários e a validade do orçamento do redirecionador.")


@require_http_methods(["GET", "POST"])
@access("add_quote")
def add_quote(request, pk):
    item = get_object_or_404(Item, pk=pk)
    form = EvidenceForm(request.POST or None)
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
    response = HttpResponse(content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="tcg-hunter-cotacoes.csv"',
    })
    csv.writer(response).writerow(CSV_COLUMNS)
    return response


@require_http_methods(["GET", "POST"])
@access()
def simulator(request):
    item = None
    initial = None
    if (pk := request.GET.get("item", "")).isdigit() and len(pk) < 19:
        item = get_object_or_404(Item.objects.select_related("route"), pk=int(pk))
        evaluated = results([item])[0]
        initial = {
            "route": item.route, "target": item.target_margin, "min_profit": item.minimum_profit,
            "sale": evaluated.sale.value if evaluated.sale else None,
        }
        if buy := evaluated.buy:
            initial.update(currency=buy.currency, buy=buy.value, domestic=(
                item.route.cardkingdom_domestic if buy.source == Quote.Source.CARD_KINGDOM else buy.domestic_shipping
            ))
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
        SyncState.objects.filter(source__in=["PTAX", "LigaMagic", "Ofertas externas"]).update(
            last_attempt=timezone.now() - timedelta(days=1)
        )
        messages.info(request, "Câmbio e feeds autorizados serão verificados no próximo ciclo. As fontes de mercado seguem a cadência diária.")
    else:
        messages.info(request, "O agendador está desativado neste ambiente.")
    return redirect("tcg_hunter:dashboard")
