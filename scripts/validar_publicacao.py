"""Check release routes with the deployed settings, without saving a sale or order."""
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client, override_settings


def check_response(client, path, status, marker=None):
    response = client.get(path, secure=True)
    if response.status_code != status or marker is not None and marker not in response.content:
        raise RuntimeError(f"Validação de {path} falhou (HTTP {response.status_code}).")
    print(f"ROTA_VALIDADA {path} HTTP={status}", flush=True)
    return response


def run():
    staff = get_user_model().objects.filter(is_superuser=True, is_active=True, is_staff=True).first()
    if staff is None:
        raise RuntimeError("A validação exige uma conta administrativa ativa.")
    host = os.getenv("RAILWAY_PUBLIC_DOMAIN", "") or settings.ALLOWED_HOSTS[0]
    with transaction.atomic(), override_settings(SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies"):
        browser = Client(HTTP_HOST=host)
        check_response(browser, "/login/", 200)
        check_response(browser, "/cardapio/", 200)
        check_response(browser, "/estudio/", 302)
        check_response(browser, "/pdv/", 302)
        browser.force_login(staff)
        check_response(browser, "/estudio/", 200, b"Dica do Combeiro")
        check_response(browser, "/tcg-hunter/colecoes/", 200)
        check_response(browser, "/tcg-hunter/monitoramento/", 200)
        check_response(browser, "/pdv/", 200, b"Modo Feira")
        check_response(browser, "/pdv/?feira=1", 200)
        catalog = check_response(browser, "/pdv/api/produtos-offline/", 200)
        if not isinstance(catalog.json()["produtos"], list) or catalog["Cache-Control"] != "no-store":
            raise RuntimeError("A resposta do catálogo do Modo Feira é inválida.")
        check_response(browser, "/sw.js", 200, b"belletti-pdv-feira-v1")
        check_response(browser, "/cadastros/produtos/novo/", 200, b"id_margem_desejada")
        check_response(browser, "/suprimentos/importar/", 200)
        transaction.set_rollback(True)


run()
