from django.urls import path

from . import views

urlpatterns = [
    path("", views.stock_overview, name="stock_overview"),
    path("supplies/<int:pk>/", views.supply_detail, name="supply_detail"),
    path("transactions/", views.transactions, name="transactions"),
    path("alerts/", views.alerts_page, name="alerts"),
    path("map/", views.stock_map, name="stock_map"),
    path("export/stock.csv", views.export_stock, name="export_stock"),
    path("export/transactions.csv", views.export_transactions, name="export_transactions"),
    path("receive/", views.receive_stock, name="receive_stock"),
    path("dispatch/", views.dispatch_stock, name="dispatch_stock"),
    path("transfer/", views.transfer_stock, name="transfer_stock"),
    path("adjust/", views.adjust_stock, name="adjust_stock"),
    path("write-off/", views.write_off_stock, name="write_off_stock"),
]
