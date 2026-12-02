import hashlib
from io import BytesIO
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import IntegrityError, transaction
from PIL import Image, UnidentifiedImageError

PREFIXOS = frozenset({"pratos", "produtos", "promocoes"})


def caminho_de_imagem(nome):
    if not isinstance(nome, str) or len(nome) > 255 or "\\" in nome:
        return False
    partes = nome.split("/")
    return len(partes) > 1 and partes[0] in PREFIXOS and all(p not in {"", ".", ".."} for p in partes)


def dados_da_imagem(conteudo):
    try:
        with Image.open(BytesIO(conteudo)) as imagem:
            tipo = Image.MIME.get(imagem.format, "application/octet-stream")
            imagem.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, UnidentifiedImageError):
        tipo = "application/octet-stream"
    return {
        "conteudo": conteudo, "tipo": tipo,
        "sha256": hashlib.sha256(conteudo).hexdigest(), "tamanho": len(conteudo),
    }


class ArmazenamentoImagensPersistentes(FileSystemStorage):
    """Keep field names and URLs stable, including files created before PostgreSQL."""

    @staticmethod
    def _modelo():
        from .models import ImagemPersistente
        return ImagemPersistente

    def _save(self, name, content):
        if not caminho_de_imagem(name):
            return super()._save(name, content)
        values = dados_da_imagem(b"".join(content.chunks()))
        model = self._modelo()
        candidate = name
        while True:
            try:
                with transaction.atomic():
                    model.objects.create(caminho=candidate, **values)
                return candidate
            except IntegrityError:
                if not model.objects.filter(pk=candidate).exists():
                    raise
                candidate = self.get_available_name(name, max_length=len(name) if len(name) > 100 else 100)

    def _open(self, name, mode="rb"):
        if caminho_de_imagem(name):
            value = self._modelo().objects.filter(pk=name).values_list("conteudo", flat=True).first()
            if value is not None:
                return ContentFile(bytes(value), name=PurePosixPath(name).name)
        return super()._open(name, mode)

    def exists(self, name):
        return bool(caminho_de_imagem(name) and self._modelo().objects.filter(pk=name).exists()) or super().exists(name)

    def size(self, name):
        if caminho_de_imagem(name):
            size = self._modelo().objects.filter(pk=name).values_list("tamanho", flat=True).first()
            if size is not None:
                return size
        return super().size(name)

    def delete(self, name):
        if caminho_de_imagem(name):
            deleted, _ = self._modelo().objects.filter(pk=name).delete()
            if deleted:
                return
        super().delete(name)
