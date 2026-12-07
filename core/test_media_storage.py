import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.apps import apps
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from PIL import Image

from catalogo.models import Categoria, Produto
from cozinha.models import CategoriaPrato, Prato, PromocaoCardapio

from .media_migration import copiar_imagens
from .media_storage import ArmazenamentoImagensPersistentes
from .models import ImagemPersistente


@override_settings(
    BELLETTI_MEDIA_PERSISTENTE=True,
    STORAGES={
        "default": {"BACKEND": "core.media_storage.ArmazenamentoImagensPersistentes"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class ImagensPersistentesTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=Path(self.directory.name)))
        buffer = BytesIO()
        Image.new("RGB", (8, 8), "blue").save(buffer, "PNG")
        self.imagem = buffer.getvalue()

    def test_arquivos_de_produtos_pratos_e_promocoes_sao_servidos_com_disco_vazio(self):
        categoria = CategoriaPrato.objects.create(nome="Teste mídia")
        registros = [
            (Produto(nome="Teste mídia", sku="TESTE-ARMAZENAMENTO"), "imagem"),
            (Prato(nome="Teste mídia", categoria=categoria, preco=10), "foto"),
            (PromocaoCardapio(titulo="Teste mídia", preco_promocional=10), "imagem"),
        ]
        for registro, campo in registros:
            with self.subTest(campo=campo, modelo=type(registro).__name__):
                field = getattr(registro, campo)
                field.save("prova.png", ContentFile(self.imagem), save=False)
                self.assertFalse((Path(self.directory.name) / field.name).exists())
                image = ImagemPersistente.objects.get(pk=field.name)
                self.assertEqual(image.sha256, hashlib.sha256(self.imagem).hexdigest())
                with TemporaryDirectory() as novo:
                    reaberto = ArmazenamentoImagensPersistentes(location=novo)
                    with reaberto.open(field.name) as arquivo:
                        self.assertEqual(arquivo.read(), self.imagem)
                self.assertEqual(default_storage.size(field.name), len(self.imagem))
                resposta = self.client.get(field.url, secure=True)
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta.content, self.imagem)
                self.assertEqual(resposta["Content-Type"], "image/png")
                self.assertEqual(self.client.get(field.url, secure=True, headers={
                    "If-None-Match": resposta["ETag"],
                }).status_code, 304)
                self.assertEqual(self.client.head(field.url, secure=True)["Content-Length"], str(len(self.imagem)))

    def test_importacao_preserva_url_faz_retentativa_e_nao_duplica(self):
        nome = "produtos/antiga.png"
        nome_remoto = "pratos/foto-remota.png"
        Produto.objects.create(
            nome="Legado", sku="MEDIA-LEGADO", imagem=nome, preco_venda=10,
            categoria=Categoria.objects.create(nome="Legado"),
        )
        categoria = CategoriaPrato.objects.create(nome="Legado remoto")
        Prato.objects.create(nome="Remoto", categoria=categoria, preco=10, foto=nome_remoto)
        arquivo = Path(self.directory.name) / nome
        arquivo.parent.mkdir()
        arquivo.write_bytes(self.imagem)
        with patch("core.media_migration.requests.Session") as factory:
            response = factory.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.return_value = [self.imagem[:8], self.imagem[8:]]
            resumo = copiar_imagens(apps, "default", origem="https://homologacao.test")
            self.assertEqual(resumo["copiadas"], 2)
            self.assertEqual(resumo["ausentes"], 0)
            self.assertEqual(copiar_imagens(apps, "default", origem="https://homologacao.test")["existentes"], 2)
            self.assertEqual(factory.return_value.__enter__.return_value.get.call_count, 1)

    def test_colisao_nao_sobrescreve_e_backup_permanece_privado(self):
        nome = default_storage.save("produtos/arquivo.png", ContentFile(self.imagem))
        outro = default_storage.save(nome, ContentFile(self.imagem))
        self.assertNotEqual(nome, outro)
        privado = Path(self.directory.name) / "backups_privados" / "copia.json"
        privado.parent.mkdir()
        privado.write_text('{"privado":true}')
        self.assertEqual(self.client.get("/media/backups_privados/copia.json", secure=True).status_code, 404)
