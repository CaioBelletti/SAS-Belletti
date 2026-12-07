"""Exercita o Cardápio publicado com dados descartáveis, só em homologação."""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from uuid import uuid4

import requests
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.db import transaction

from cozinha.models import (
    AdicionalPrato, ChamadoAtendente, Comanda, HistoricoStatusPedido,
    ItemPromocao, Mesa, PedidoCozinha, Prato, PromocaoCardapio, RequisicaoPedido,
)
from seguranca.models import Area, PerfilAcesso, SessaoAtiva, TentativaLogin

ORIGEM = "https://cardapio-homologacao-homologacao.up.railway.app"


@contextmanager
def dados_de_teste(chaves):
    if os.environ.get("BELLETTI_HOMOLOGACAO") != "1" or os.environ.get("RAILWAY_ENVIRONMENT_NAME") != "homologacao":
        raise RuntimeError("A validação publicada só pode rodar em homologação do Railway.")
    marcador = "QA Cardápio " + uuid4().hex[:10]
    senha = secrets.token_urlsafe(26)
    with transaction.atomic():
        area, area_criada = Area.objects.get_or_create(codigo="cozinha", defaults={"nome": "Cozinha"})
        grupo = Group.objects.create(name=marcador)
        perfil = PerfilAcesso.objects.create(grupo=grupo)
        perfil.areas.add(area)
        usuario = get_user_model().objects.create_user(
            username=marcador.replace(" ", "-").lower(), password=senha,
        )
        usuario.groups.add(grupo)
        mesa = Mesa.objects.create(numero=100000 + secrets.randbelow(10000000), nome=marcador)
        prato = Prato.objects.create(nome=f"{marcador} prato", preco=Decimal("12.75"))
        adicional = AdicionalPrato.objects.create(prato=prato, nome=f"{marcador} extra", preco_extra=Decimal("3.10"))
        promocao = PromocaoCardapio.objects.create(titulo=f"{marcador} combo", preco_promocional=Decimal("10.00"))
        ItemPromocao.objects.create(promocao=promocao, prato=prato, quantidade=3)
    try:
        yield mesa, prato, adicional, promocao, usuario, senha, marcador
    finally:
        with transaction.atomic():
            PedidoCozinha.objects.filter(mesa=mesa, nome_para_chamar=marcador).delete()
            RequisicaoPedido.objects.filter(chave__in=chaves).delete()
            ChamadoAtendente.objects.filter(mesa=mesa).delete()
            Comanda.objects.filter(mesa=mesa).delete()
            mesa.delete()
            promocao.delete()
            prato.delete()
            Session.objects.filter(session_key__in=SessaoAtiva.objects.filter(usuario=usuario).values("session_key")).delete()
            TentativaLogin.objects.filter(username=usuario.username).delete()
            usuario.delete()
            grupo.delete()
            if area_criada:
                Area.objects.filter(pk=area.pk, perfilacesso__isnull=True).delete()


def post(sessao, caminho, *, chave=None, **kwargs):
    headers = {"Origin": ORIGEM, "X-CSRFToken": sessao.cookies["csrftoken"]}
    if chave:
        headers["Idempotency-Key"] = str(chave)
    resposta = sessao.post(ORIGEM + caminho, headers=headers, timeout=18, **kwargs)
    resposta.raise_for_status()
    return resposta


def validar():
    chaves = [uuid4(), uuid4()]
    with dados_de_teste(chaves) as fixture, requests.Session() as cliente, requests.Session() as equipe:
        mesa, prato, adicional, promocao, usuario, senha, marcador = fixture
        entrada = f"/cardapio/m/{mesa.token_publico}/"
        confirmacao = cliente.get(ORIGEM + entrada, timeout=15)
        confirmacao.raise_for_status()
        assert entrada + "cardapio/" in confirmacao.text
        menu = cliente.get(ORIGEM + entrada + "cardapio/", timeout=15)
        menu.raise_for_status()
        assert prato.nome in menu.text and promocao.titulo in menu.text

        login_url = ORIGEM + "/login/?next=/cozinha/painel/"
        equipe.get(login_url, timeout=15).raise_for_status()
        login = equipe.post(login_url, headers={"Origin": ORIGEM}, timeout=15, data={
            "username": usuario.username, "password": senha, "csrfmiddlewaretoken": equipe.cookies["csrftoken"],
        })
        login.raise_for_status()
        assert login.url == ORIGEM + "/cozinha/painel/"
        qr = equipe.get(f"{ORIGEM}/cozinha/qrcode/mesa/{mesa.pk}/", timeout=15)
        qr.raise_for_status()
        assert qr.headers["Content-Type"] == "image/png" and qr.content.startswith(b"\x89PNG\r\n\x1a\n")

        payload = {
            "nome": marcador, "mesa_token": str(mesa.token_publico), "dispositivo_token": str(uuid4()),
            "mesa_ou_local": "Nome antigo", "observacoes": "Entregar juntos", "itens": [
                {"prato_id": prato.pk, "quantidade": 2, "adicionais": [adicional.pk], "observacao": "Sem cebola"},
                {"prato_id": prato.pk, "quantidade": 1, "observacao": "Sem molho"},
            ],
        }

        def enviar():
            with requests.Session() as tentativa:
                tentativa.cookies.update(cliente.cookies)
                return post(tentativa, "/cardapio/pedido/", chave=chaves[0], json=payload).json()

        with ThreadPoolExecutor(max_workers=2) as concorrentes:
            primeiro = concorrentes.submit(enviar)
            segundo = concorrentes.submit(enviar)
            recibo = primeiro.result()
            assert segundo.result()["pedido_id"] == recibo["pedido_id"]
        assert enviar()["pedido_id"] == recibo["pedido_id"]
        assert PedidoCozinha.objects.filter(mesa=mesa, nome_para_chamar=marcador).count() == 1
        pedido = PedidoCozinha.objects.get(pk=recibo["pedido_id"], mesa=mesa)
        assert pedido.valor_total == Decimal("44.45") and pedido.mesa_ou_local == str(mesa)
        painel = equipe.get(ORIGEM + "/cozinha/painel/", timeout=15)
        painel.raise_for_status()
        assert f'data-pedido-id="{pedido.pk}"' in painel.text
        assert all(texto in painel.text for texto in (adicional.nome, "Sem cebola", "Sem molho", "Entregar juntos"))
        avancar = f"/cozinha/painel/{pedido.pk}/avancar/"
        status = ["em_preparo", "pronto", "em_entrega", "entregue"]
        for esperado in status:
            assert post(equipe, avancar).json()["novo_status"] == esperado
        assert list(HistoricoStatusPedido.objects.filter(pedido=pedido).order_by("pk").values_list("status_novo", flat=True)) == status
        entrega = cliente.get(ORIGEM + recibo["redirect_url"], timeout=15)
        entrega.raise_for_status()
        assert "Pedido entregue." in entrega.text

        chamado = post(cliente, entrada + "chamar/", data={"tipo": "atendente"}).json()["chamado_id"]
        garcom = equipe.get(ORIGEM + "/cozinha/garcom/dados/", timeout=15)
        garcom.raise_for_status()
        assert chamado in {item["id"] for item in garcom.json()["chamados"]}
        post(equipe, f"/cozinha/painel/chamado/{chamado}/atender/")
        assert ChamadoAtendente.objects.get(pk=chamado, mesa=mesa).atendido

        payload["dispositivo_token"] = str(uuid4())
        payload["participante_token"] = recibo["participante_token"]
        payload["itens"] = [{"promocao_id": promocao.pk, "quantidade": 1}]
        compra = post(cliente, "/cardapio/pedido/", chave=chaves[1], json=payload).json()
        assert PedidoCozinha.objects.get(pk=compra["pedido_id"], mesa=mesa).valor_total == Decimal("10.00")
    print("CARDAPIO_QA OK qr pedido_unico variantes total_combo preparo entrega chamado limpeza", flush=True)


validar()
