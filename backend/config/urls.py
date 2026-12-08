from django.contrib import admin
from django.urls import path, include

admin.site.site_header = "Electronics POS"
admin.site.site_title = "Electronics POS"
admin.site.index_title = "Management Dashboard"

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('apps.accounts.urls')),
    path('api/products/', include('apps.products.urls')),
    path('api/inventory/', include('apps.inventory.urls')),
    path(
        "api/purchases/",
        include("apps.purchases.urls")
    ),
    path("api/sales/", include("apps.sales.urls")),
    path("api/gas/", include("apps.gas.urls")),
    path("api/reports/", include("apps.reports.urls")),
    path("api/support/", include("apps.support.urls")),
    path("api/ledger/", include("apps.ledger.urls")),
    path(
        "api/configuration/",
        include("apps.configuration.urls")
    ),
]