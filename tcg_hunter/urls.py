from django.urls import path

from . import collection_views, views

app_name = "tcg_hunter"

urlpatterns = [
    path("", views.home, name="home"),
    path("colecoes/", collection_views.collection, name="collection"),
    path("colecoes/modelo.csv", collection_views.collection_template, name="collection_template"),
    path("monitoramento/", views.dashboard, name="dashboard"),
    path("monitoramento.csv", views.export_dashboard, name="export"),
    path("alertas/", views.alerts, name="alerts"),
    path("itens/novo/", views.add_item, name="add_item"),
    path("itens/<int:pk>/", views.item_detail, name="item"),
    path("itens/<int:pk>/editar/", views.edit_item, name="edit_item"),
    path("itens/<int:pk>/cotacao/", views.add_quote, name="add_quote"),
    path("logistica/", views.routes, name="routes"),
    path("logistica/novo/", views.add_route, name="add_route"),
    path("logistica/<int:pk>/", views.edit_route, name="edit_route"),
    path("cotacoes/importar/", views.import_quotes, name="import_quotes"),
    path("cotacoes/modelo.csv", views.csv_template, name="csv_template"),
    path("simulador/", views.simulator, name="simulator"),
    path("atualizar/", views.sync_now, name="sync"),
]
