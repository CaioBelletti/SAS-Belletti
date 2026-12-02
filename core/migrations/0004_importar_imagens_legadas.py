from django.conf import settings
from django.db import migrations


def importar(apps, schema_editor):
    if settings.BELLETTI_MEDIA_PERSISTENTE:
        from core.media_migration import copiar_imagens

        resumo = copiar_imagens(
            apps, schema_editor.connection.alias, origem=settings.BELLETTI_MEDIA_ORIGEM_LEGADA,
        )
        print("MEDIA_PERSISTENTE " + " ".join(f"{chave}={valor}" for chave, valor in resumo.items()), flush=True)


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("core", "0003_imagempersistente"),
        ("catalogo", "0012_produto_preco_maximo_historicopreco"),
        ("cozinha", "0007_requisicaopedido"),
    ]
    operations = [migrations.RunPython(importar, migrations.RunPython.noop)]
