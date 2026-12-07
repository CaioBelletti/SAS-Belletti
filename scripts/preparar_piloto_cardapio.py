"""Prepara e valida as duas mesas do piloto do cardápio em homologação.

Execute com `python manage.py shell < scripts/preparar_piloto_cardapio.py`.
As mesas e o item de demonstração ficam disponíveis para a equipe. Os pedidos,
chamados e a conta temporária da simulação automática são removidos ao final.
"""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import requests
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.db import transaction

from cozinha.models import (
    AdicionalPrato, CategoriaPrato, ChamadoAtendente, Comanda, Mesa,
    ParticipanteMesa, PedidoCozinha, Prato, RequisicaoPedido,
)
from seguranca.models import Area, PerfilAcesso, SessaoAtiva, TentativaLogin

if os.environ.get("BELLETTI_HOMOLOGACAO") != "1" or os.environ.get("RAILWAY_ENVIRONMENT_NAME") != "homologacao":
    raise RuntimeError("Permitido somente na homologação do Railway.")

ORIGEM = "https://cardapio-homologacao-homologacao.up.railway.app"
PILOTO = [
    (9901, "Mesa A · Piloto", "d7bf528d-ef37-4127-a0bb-81002c150efc", "Molho extra", "2.00", "Sem cebola"),
    (9902, "Mesa B · Piloto", "7e8c3b67-c6d6-47eb-9dce-6075fcfad0b7", "Queijo extra", "3.00", "Cortar ao meio"),
]
MARCADOR = f"Ensaio automático {uuid4().hex[:12]}"
senha = secrets.token_urlsafe(26)
chaves = [uuid4(), uuid4()]
mesa_ids = []
chamado_id = None

def get(sessao, rota):
    resposta = sessao.get(ORIGEM + rota, timeout=20)
    resposta.raise_for_status()
    return resposta

def post(sessao, rota, chave=None, **kwargs):
    headers = {"Origin": ORIGEM, "X-CSRFToken": sessao.cookies["csrftoken"]}
    if chave:
        headers["Idempotency-Key"] = str(chave)
    resposta = sessao.post(ORIGEM + rota, headers=headers, timeout=20, **kwargs)
    resposta.raise_for_status()
    return resposta.json()

with transaction.atomic():
    mesas = []
    for numero, nome, token, *_ in PILOTO:
        mesa, _ = Mesa.objects.get_or_create(numero=numero, defaults={"nome": nome, "token_publico": UUID(token)})
        assert mesa.nome == nome and str(mesa.token_publico) == token and mesa.ativa, "Mesa ocupada ou desativada"
        mesas.append(mesa)
        mesa_ids.append(mesa.pk)
    categoria, _ = CategoriaPrato.objects.get_or_create(nome="Teste do piloto", defaults={"ordem_exibicao": 0})
    prato, _ = Prato.objects.get_or_create(categoria=categoria, nome="Lanche de teste", defaults={
        "descricao": "Item de demonstração exclusivo do ensaio interno.",
        "preco": Decimal("10.00"), "ordem_exibicao": 0,
    })
    assert prato.preco == Decimal("10.00") and prato.disponivel
    extras = []
    for _, _, _, nome, valor, _ in PILOTO:
        extra, _ = AdicionalPrato.objects.get_or_create(prato=prato, nome=nome, defaults={"preco_extra": Decimal(valor)})
        assert extra.preco_extra == Decimal(valor) and extra.disponivel
        extras.append(extra)
    area, area_criada = Area.objects.get_or_create(codigo="cozinha", defaults={"nome": "Cozinha"})
    grupo = Group.objects.create(name=MARCADOR)
    perfil = PerfilAcesso.objects.create(grupo=grupo)
    perfil.areas.add(area)
    usuario = get_user_model().objects.create_user(username=f"piloto-{uuid4().hex}", password=senha)
    usuario.groups.add(grupo)

comandas_anteriores = set(Comanda.objects.filter(mesa_id__in=mesa_ids).values_list("pk", flat=True))
try:
    with requests.Session() as equipe, requests.Session() as cliente_a, requests.Session() as cliente_b:
        rotas = [f"/cardapio/m/{mesa.token_publico}/" for mesa in mesas]
        clientes = [cliente_a, cliente_b]
        for mesa, rota, cliente in zip(mesas, rotas, clientes):
            assert str(mesa) in get(cliente, rota).text
            cardapio = get(cliente, rota + "cardapio/").text
            assert prato.nome in cardapio and all(extra.nome in cardapio for extra in extras)
        login_path = "/login/?next=/cozinha/painel/"
        get(equipe, login_path)
        login = equipe.post(ORIGEM + login_path, headers={"Origin": ORIGEM}, timeout=20, data={
            "username": usuario.username, "password": senha, "csrfmiddlewaretoken": equipe.cookies["csrftoken"],
        })
        login.raise_for_status()
        assert login.url == ORIGEM + "/cozinha/painel/"

        payloads = [{
            "nome": MARCADOR, "mesa_token": str(mesa.token_publico), "dispositivo_token": str(uuid4()),
            "observacoes": f"Simulação automática {i + 1}",
            "itens": [{"prato_id": prato.pk, "quantidade": i + 1, "adicionais": [extras[i].pk], "observacao": PILOTO[i][5]}],
        } for i, mesa in enumerate(mesas)]
        partida = Barrier(3, timeout=10)

        def enviar(i):
            with requests.Session() as tentativa:
                tentativa.cookies.update(clientes[i].cookies)
                partida.wait()
                return post(tentativa, "/cardapio/pedido/", chave=chaves[i], json=payloads[i])

        with ThreadPoolExecutor(max_workers=3) as pool:
            a, b, repeticao = [pool.submit(enviar, i) for i in (0, 1, 0)]
            resultados = [a.result(), b.result(), repeticao.result()]
        assert all(resp["ok"] for resp in resultados)
        assert resultados[0]["pedido_id"] == resultados[2]["pedido_id"]
        assert resultados[0]["pedido_id"] != resultados[1]["pedido_id"]
        painel = get(equipe, "/cozinha/painel/").text
        for i, (resultado, mesa, cliente) in enumerate(zip(resultados[:2], mesas, clientes)):
            pedidos = PedidoCozinha.objects.filter(mesa=mesa, nome_para_chamar=MARCADOR)
            pedido = pedidos.get()
            assert pedido.pk == resultado["pedido_id"] and pedido.mesa_ou_local == str(mesa)
            assert pedido.valor_total == (Decimal("12.00"), Decimal("26.00"))[i]
            item = pedido.itens.get()
            assert item.quantidade == i + 1 and item.observacao == PILOTO[i][5]
            assert item.adicionais_escolhidos.get().adicional_id == extras[i].pk
            assert f'data-pedido-id="{pedido.pk}"' in painel and item.observacao in painel and extras[i].nome in painel
            avanco = f"/cozinha/painel/{pedido.pk}/avancar/"
            for etapa in ("em_preparo", "pronto", "em_entrega", "entregue"):
                assert post(equipe, avanco)["novo_status"] == etapa
            assert "Pedido entregue." in get(cliente, resultado["redirect_url"]).text

        chamado_id = post(cliente_b, rotas[1] + "chamar/", data={"tipo": "atendente"})["chamado_id"]
        chamados = get(equipe, "/cozinha/garcom/dados/").json()["chamados"]
        assert chamado_id in {chamado["id"] for chamado in chamados}
        post(equipe, f"/cozinha/painel/chamado/{chamado_id}/atender/")
        assert ChamadoAtendente.objects.get(pk=chamado_id, mesa=mesas[1]).atendido
finally:
    with transaction.atomic():
        pedidos = PedidoCozinha.objects.filter(mesa_id__in=mesa_ids, nome_para_chamar=MARCADOR)
        comandas_teste = set(pedidos.values_list("comanda_id", flat=True)) - comandas_anteriores
        pedidos.delete()
        ParticipanteMesa.objects.filter(comanda__mesa_id__in=mesa_ids, nome=MARCADOR).delete()
        Comanda.objects.filter(pk__in=comandas_teste, pedidos__isnull=True, participantes__isnull=True, venda__isnull=True).delete()
        RequisicaoPedido.objects.filter(chave__in=chaves).delete()
        if chamado_id is not None:
            ChamadoAtendente.objects.filter(pk=chamado_id, mesa_id__in=mesa_ids).delete()
        Session.objects.filter(session_key__in=SessaoAtiva.objects.filter(usuario=usuario).values("session_key")).delete()
        TentativaLogin.objects.filter(username=usuario.username).delete()
        usuario.delete()
        grupo.delete()
        if area_criada:
            Area.objects.filter(pk=area.pk, perfilacesso__isnull=True).delete()
print("PILOTO_CARDAPIO_OK duas_mesas pedidos_simultaneos extra_e_total_corretos reenvio_unico entrega chamado limpeza", flush=True)
