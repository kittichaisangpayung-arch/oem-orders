import pytest
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from apps.core.models import Customer, Product, Store
from apps.dashboard.models import DeliveryNote
from apps.ingestion.models import POLineItem, PurchaseOrder, PurchaseOrderBatch


def _make_po_line(customer, store, product, qty2, unit_amount, batch, line_no=1):
    po = PurchaseOrder.objects.create(
        batch=batch,
        customer=customer,
        store=store,
        store_code_raw=store.store_code,
        store_name_raw=store.name,
        source_filename="test.pdf",
    )
    POLineItem.objects.create(
        purchase_order=po,
        product=product,
        barcode_raw=product.barcode,
        description_raw=product.description,
        qty=qty2,
        qty2=qty2,
        unit_amount=unit_amount,
        line_total=qty2 * unit_amount,
        line_no=line_no,
    )
    return po


@pytest.mark.django_db
def test_staff_adds_missing_line_and_it_reaches_matrix_and_dn():
    """A line the parser missed can be added on the adjust page and lands on
    the store matrix and in the delivery note like a normal PO line."""
    staff = User.objects.create_user(username="staff-add", password="testpass123", is_staff=True)
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    store = Store.objects.create(customer=customer, store_code="S1", name="Store One")
    ordered = Product.objects.create(barcode="3000000000001", description="Ordered", sort_rank=1)
    missing = Product.objects.create(barcode="3000000000002", description="Missing", sort_rank=2)

    batch = PurchaseOrderBatch.objects.create(customer=customer)
    po = _make_po_line(customer, store, ordered, qty2=5, unit_amount=10, batch=batch)

    client = Client()
    client.force_login(staff)

    response = client.post(reverse("dashboard:add_po_line"), {
        "batch": batch.pk,
        "store": store.pk,
        "product": missing.pk,
        "qty2": 7,
        "unit_amount": "4.50",
    })
    assert response.status_code == 302

    line = POLineItem.objects.get(product=missing)
    assert line.purchase_order_id == po.pk
    assert line.line_no == 2
    assert line.qty2 == 7
    assert line.barcode_raw == "3000000000002"
    assert line.unit_amount == Decimal("4.50")
    assert line.line_total == Decimal("31.50")

    response = client.get(reverse("dashboard:store_matrix"), {"batch": batch.pk})
    table_rows = {row["product"]["barcode"]: row for row in response.context["table_rows"]}
    assert "3000000000002" in table_rows
    cell = table_rows["3000000000002"]["cells"][0]
    assert cell["qty"] == 7
    assert response.context["grand_adjusted_amount"] == Decimal("81.5")

    client.post(reverse("dashboard:create_delivery_notes", args=[batch.pk]))
    dn = DeliveryNote.objects.get(batch=batch, store=store)
    items = {item.product.description: item for item in dn.items.all()}
    assert items["Missing"].quantity == 7
    assert items["Missing"].unit_price == Decimal("4.50")
    assert items["Ordered"].quantity == 5


@pytest.mark.django_db
def test_add_line_creates_manual_po_for_store_without_one_in_batch():
    staff = User.objects.create_user(username="staff-add2", password="testpass123", is_staff=True)
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    store_a = Store.objects.create(customer=customer, store_code="S1", name="Store A")
    store_b = Store.objects.create(customer=customer, store_code="S2", name="Store B")
    product_a = Product.objects.create(barcode="3100000000001", description="Only A")
    product_b = Product.objects.create(barcode="3100000000002", description="Only B")

    batch = PurchaseOrderBatch.objects.create(customer=customer)
    _make_po_line(customer, store_a, product_a, qty2=4, unit_amount=1, batch=batch)

    client = Client()
    client.force_login(staff)
    response = client.post(reverse("dashboard:add_po_line"), {
        "batch": batch.pk,
        "store": store_b.pk,
        "product": product_b.pk,
        "qty2": 3,
        "unit_amount": "2",
    })
    assert response.status_code == 302

    po = PurchaseOrder.objects.get(batch=batch, store=store_b)
    assert po.entry_mode == PurchaseOrder.EntryMode.MANUAL
    assert po.store_code_raw == "S2"
    line = po.line_items.get()
    assert line.product_id == product_b.pk
    assert line.qty2 == 3
    assert line.line_no == 1

    response = client.get(reverse("dashboard:store_matrix"), {"batch": batch.pk})
    assert "Store B" in response.context["store_names"]

    client.post(reverse("dashboard:create_delivery_notes", args=[batch.pk]))
    dn_b = DeliveryNote.objects.get(batch=batch, store=store_b)
    assert [(i.product.description, i.quantity) for i in dn_b.items.all()] == [("Only B", 3)]


@pytest.mark.django_db
def test_non_staff_cannot_add_line():
    user = User.objects.create_user(username="regular-add", password="testpass123")
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    store = Store.objects.create(customer=customer, store_code="S1", name="Store One")
    product = Product.objects.create(barcode="3200000000001", description="P")
    batch = PurchaseOrderBatch.objects.create(customer=customer)

    client = Client()
    client.force_login(user)
    response = client.post(reverse("dashboard:add_po_line"), {
        "batch": batch.pk,
        "store": store.pk,
        "product": product.pk,
        "qty2": 5,
        "unit_amount": "1",
    })
    assert response.status_code == 403
    assert not POLineItem.objects.filter(product=product).exists()
    assert not PurchaseOrder.objects.filter(batch=batch, store=store).exists()


@pytest.mark.django_db
def test_add_line_rejects_bad_quantity_and_price():
    staff = User.objects.create_user(username="staff-add3", password="testpass123", is_staff=True)
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    store = Store.objects.create(customer=customer, store_code="S1", name="Store One")
    product = Product.objects.create(barcode="3300000000001", description="P")
    batch = PurchaseOrderBatch.objects.create(customer=customer)

    client = Client()
    client.force_login(staff)

    for qty, price in [("0", "1"), ("-3", "1"), ("abc", "1"), ("5", "abc"), ("5", "-1")]:
        client.post(reverse("dashboard:add_po_line"), {
            "batch": batch.pk,
            "store": store.pk,
            "product": product.pk,
            "qty2": qty,
            "unit_amount": price,
        })
    assert not POLineItem.objects.filter(product=product).exists()


@pytest.mark.django_db
def test_add_line_rejects_store_of_another_customer():
    staff = User.objects.create_user(username="staff-add4", password="testpass123", is_staff=True)
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    other = Customer.objects.create(name="Lopia", code="LOPIA", parser_key="lopia_v1")
    foreign_store = Store.objects.create(customer=other, store_code="X1", name="Foreign Store")
    product = Product.objects.create(barcode="3400000000001", description="P")
    batch = PurchaseOrderBatch.objects.create(customer=customer)

    client = Client()
    client.force_login(staff)
    response = client.post(reverse("dashboard:add_po_line"), {
        "batch": batch.pk,
        "store": foreign_store.pk,
        "product": product.pk,
        "qty2": 5,
        "unit_amount": "1",
    })
    assert response.status_code == 403
    assert not POLineItem.objects.filter(product=product).exists()


@pytest.mark.django_db
def test_add_form_context_only_for_staff_with_single_batch():
    staff = User.objects.create_user(username="staff-add5", password="testpass123", is_staff=True)
    regular = User.objects.create_user(username="regular-add5", password="testpass123")
    customer = Customer.objects.create(name="Donki", code="DONKI", parser_key="donki_v1")
    store = Store.objects.create(customer=customer, store_code="S1", name="Store One")
    product = Product.objects.create(barcode="3500000000001", description="P")
    batch = PurchaseOrderBatch.objects.create(customer=customer)
    _make_po_line(customer, store, product, qty2=1, unit_amount=1, batch=batch)

    client = Client()
    client.force_login(staff)

    response = client.get(reverse("dashboard:store_matrix"), {"batch": batch.pk})
    assert response.context["can_add_line"] is True
    assert list(response.context["add_stores"]) == [store]
    assert "3500000000001" in [p.barcode for p in response.context["add_products"]]
    assert 'name="qty2"' in response.content.decode()

    response = client.get(reverse("dashboard:store_matrix"))
    assert response.context["can_add_line"] is False

    client.force_login(regular)
    response = client.get(reverse("dashboard:store_matrix"), {"batch": batch.pk})
    assert response.context["can_add_line"] is False
