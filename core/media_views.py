from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils.cache import get_conditional_response
from django.views.decorators.http import require_safe
from django.views.static import serve

from .media_storage import caminho_de_imagem
from .models import ImagemPersistente


@require_safe
def imagem_publica(request, path):
    # The URL also carries legacy filesystem files. Never expose private
    # backups after normalizing a request path.
    if any(part in {"", ".", ".."} for part in path.split("/")) or "\\" in path:
        raise Http404
    if path.split("/", 1)[0].casefold() == "backups_privados":
        raise Http404

    if not (settings.BELLETTI_MEDIA_PERSISTENTE and caminho_de_imagem(path)):
        return serve(request, path, document_root=settings.MEDIA_ROOT)
    queryset = ImagemPersistente.objects.filter(pk=path)
    meta = queryset.values("tipo", "sha256", "tamanho").first()
    if meta is None:
        return serve(request, path, document_root=settings.MEDIA_ROOT)

    etag = f'"{meta["sha256"]}"'
    response = get_conditional_response(request, etag=etag)
    if response is None:
        content = b""
        if request.method == "GET":
            value = queryset.filter(sha256=meta["sha256"]).values_list("conteudo", flat=True).first()
            if value is None:
                raise Http404
            content = bytes(value)
        response = HttpResponse(content, content_type=meta["tipo"])
        response["Content-Length"] = str(meta["tamanho"])
        if not meta["tipo"].startswith("image/"):
            response["Content-Disposition"] = "attachment"
    response["ETag"] = etag
    response["Cache-Control"] = "public, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response
