import re

from django.db.models import Q


GAS_LPG_CATEGORY_QUERY = Q(category__name__iregex=r".*(gas|lpg).*")
GAS_LPG_TYPE_QUERY = Q(product_type__name__iregex=r".*(gas|lpg).*")
GAS_LPG_PRODUCT_QUERY = GAS_LPG_CATEGORY_QUERY | GAS_LPG_TYPE_QUERY

GAS_LPG_CASHIER_PRODUCT_QUERY = (
    GAS_LPG_CATEGORY_QUERY
    | (
        GAS_LPG_TYPE_QUERY
        & ~Q(name__icontains="padlock")
        & ~Q(category__name__icontains="padlock")
    )
)


def is_gas_lpg_or_padlock_product(product):
    category_name = product.category.name
    product_type_name = (
        product.product_type.name if product.product_type_id else ""
    )
    has_gas_category = re.search(
        r"gas|lpg",
        category_name,
        re.IGNORECASE,
    )
    has_gas_type = re.search(
        r"gas|lpg",
        product_type_name,
        re.IGNORECASE,
    )
    is_padlock = re.search(
        r"padlock",
        f"{product.name} {category_name}",
        re.IGNORECASE,
    )
    return bool(has_gas_category or (has_gas_type and not is_padlock))
