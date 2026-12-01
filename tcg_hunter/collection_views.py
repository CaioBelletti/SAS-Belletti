import csv

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .collection_analysis import summarize
from .collection_input import CONDITION_LABELS, COLUMNS, FINISH_LABELS, LANGUAGES, MAX_BYTES, parse_entries
from .forms import amount
from .reporting import csv_download
from .views import access


class CollectionForm(forms.Form):
    raw = forms.CharField(
        label="Lista de cartas", required=False, max_length=MAX_BYTES,
        widget=forms.Textarea(attrs={"rows": 8, "placeholder": "2 Sol Ring (CMD) 261\n4 Hinterland Sanctifier (J25) 5"}),
    )
    upload = forms.FileField(label="Ou selecione um arquivo CSV", required=False,
                             widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}))
    asking = amount("Preço pedido pelo vendedor (R$)", positive=True)
    horizon = forms.TypedChoiceField(label="Prazo para giro", choices=[(30, "30 dias"), (60, "60 dias"), (90, "90 dias")],
                                     coerce=int, initial=90)
    target = amount("Margem mínima sobre a receita líquida (%)", initial=20, pct=True)
    fee = amount("Taxas e tributos de revenda (%)", initial=0, pct=True)
    expenses = amount("Despesas fixas do lote (R$)", initial=0)
    language = forms.ChoiceField(label="Idioma padrão", required=False, choices=[("", "Na lista"), *LANGUAGES.items()])
    finish = forms.ChoiceField(label="Acabamento padrão", required=False, choices=[("", "Na lista"), *FINISH_LABELS.items()])
    condition = forms.ChoiceField(label="Condição padrão", required=False, choices=[("", "Na lista"), *CONDITION_LABELS.items()])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asking"].required = False

    def clean(self):
        data = super().clean()
        raw = data.get("raw", "")
        upload = data.get("upload")
        if raw and upload:
            raise ValidationError("Escolha a lista colada ou o arquivo CSV.")
        if upload:
            try:
                raw = upload.read(MAX_BYTES + 1).decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValidationError("Salve o arquivo CSV como UTF-8.") from exc
        try:
            data["entries"] = parse_entries(raw, data)
        except csv.Error as exc:
            raise ValidationError("Confira as aspas e os separadores do CSV.") from exc
        return data


def enabled():
    if not settings.TCG_HUNTER_COLLECTIONS:
        raise Http404


@require_http_methods(["GET", "POST"])
@access()
def collection(request):
    enabled()
    form = CollectionForm(request.POST if request.method == "POST" else None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        local_allowed = request.user.has_perms(["catalogo.view_produto", "vendas.view_venda"])
        result = summarize(
            data["entries"], asking=data["asking"], target=data["target"], fee=data["fee"], expenses=data["expenses"],
            horizon=data["horizon"], local_allowed=local_allowed,
        )
    return render(request, "tcg_hunter/collection.html", {"form": form, "result": result})


@access()
def collection_template(request):
    enabled()
    response, writer = csv_download("belletti-colecao-modelo.csv")
    writer.writerow(COLUMNS)
    return response
