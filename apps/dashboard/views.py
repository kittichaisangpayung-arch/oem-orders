from collections import defaultdict
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count, Q, Max
from django.http import HttpResponse
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse

from apps.claims.models import Claim, Compensation
from apps.core.access import staff_required
from apps.core.models import Customer, Factory, Product, Store
from apps.ingestion.models import POLineItem, PurchaseOrder, PurchaseOrderBatch

from .models import StoreProductOverride, DeliveryNote, DeliveryNoteItem, Invoice, InvoiceLineItem


@login_required
def executive_dashboard(request):
    """Executive dashboard with key metrics and insights"""
    from django.utils import timezone
    from datetime import date

    # Date range filter
    days = int(request.GET.get('days', 30))
    end_date = timezone.now()
    start_date = end_date - timedelta(days=days)

    # Delivery Notes Summary
    dn_stats = DeliveryNote.objects.aggregate(
        total=Count('id'),
        draft=Count('id', filter=Q(status='DRAFT')),
        confirmed=Count('id', filter=Q(status='CONFIRMED')),
        delivered=Count('id', filter=Q(status='DELIVERED')),
        total_value=Sum('grand_total')
    )

    # Invoice Summary
    invoice_stats = Invoice.objects.aggregate(
        total=Count('id'),
        draft=Count('id', filter=Q(status='DRAFT')),
        confirmed=Count('id', filter=Q(status='CONFIRMED')),
        total_value=Sum('grand_total')
    )

    # Recent Delivery Notes (last 30 days)
    recent_dns = DeliveryNote.objects.filter(
        created_at__gte=start_date
    ).aggregate(
        count=Count('id'),
        value=Sum('grand_total')
    )

    # Recent Invoices (last 30 days)
    recent_invoices = Invoice.objects.filter(
        created_at__gte=start_date
    ).aggregate(
        count=Count('id'),
        value=Sum('grand_total')
    )

    # Top Customers by Delivery Note Value
    top_customers = (
        DeliveryNote.objects
        .values('store__customer__name')
        .annotate(
            total_value=Sum('grand_total'),
            dn_count=Count('id')
        )
        .order_by('-total_value')[:10]
    )

    # Monthly Sales Trend (last 6 months)
    monthly_data = []
    for i in range(5, -1, -1):
        month_date = date.today().replace(day=1) - timedelta(days=i*30)
        month_start = month_date.replace(day=1)
        if month_date.month == 12:
            month_end = month_date.replace(year=month_date.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            month_end = month_date.replace(month=month_date.month + 1, day=1) - timedelta(days=1)

        month_dns = DeliveryNote.objects.filter(
            created_at__date__gte=month_start,
            created_at__date__lte=month_end
        ).aggregate(
            count=Count('id'),
            value=Sum('grand_total')
        )

        monthly_data.append({
            'month': month_date.strftime('%b %Y'),
            'dn_count': month_dns['count'] or 0,
            'dn_value': month_dns['value'] or 0,
        })

    # Top Products by Quantity (from Delivery Notes)
    top_products = (
        DeliveryNoteItem.objects
        .values('product__description', 'product__barcode')
        .annotate(
            total_qty=Sum('quantity'),
            total_value=Sum('amount')
        )
        .order_by('-total_qty')[:10]
    )

    # Active Batches
    active_batches = PurchaseOrderBatch.objects.order_by('-uploaded_at')[:5]

    # Recent Activity
    recent_dns_list = DeliveryNote.objects.select_related('store', 'store__customer').order_by('-created_at')[:10]
    recent_invoices_list = Invoice.objects.select_related('customer').order_by('-created_at')[:10]

    context = {
        'days': days,
        'dn_stats': dn_stats,
        'invoice_stats': invoice_stats,
        'recent_dns': recent_dns,
        'recent_invoices': recent_invoices,
        'top_customers': top_customers,
        'monthly_data': monthly_data,
        'top_products': top_products,
        'active_batches': active_batches,
        'recent_dns_list': recent_dns_list,
        'recent_invoices_list': recent_invoices_list,
    }

    return render(request, 'dashboard/executive_dashboard.html', context)


def _filter_line_items(request):
    qs = POLineItem.objects.select_related("product", "purchase_order", "purchase_order__store")

    batch_id = request.GET.get("batch")
    customer_id = request.GET.get("customer")
    store_id = request.GET.get("store")
    date_from = request.GET.get("date_from")
    date_to = request.GET.get("date_to")

    if batch_id:
        qs = qs.filter(purchase_order__batch_id=batch_id)
    if customer_id:
        qs = qs.filter(purchase_order__customer_id=customer_id)
    if store_id:
        qs = qs.filter(purchase_order__store_id=store_id)
    if date_from:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__lte=date_to)

    return qs


def _filter_claims(request):
    qs = Claim.objects.filter(purchase_order__isnull=False)

    batch_id = request.GET.get("batch")
    customer_id = request.GET.get("customer")
    store_id = request.GET.get("store")
    date_from = request.GET.get("date_from")
    date_to = request.GET.get("date_to")

    if batch_id:
        qs = qs.filter(purchase_order__batch_id=batch_id)
    if customer_id:
        qs = qs.filter(purchase_order__customer_id=customer_id)
    if store_id:
        qs = qs.filter(purchase_order__store_id=store_id)
    if date_from:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__lte=date_to)

    return qs


def _filter_compensations(request):
    qs = Compensation.objects.filter(purchase_order__isnull=False)

    batch_id = request.GET.get("batch")
    customer_id = request.GET.get("customer")
    store_id = request.GET.get("store")
    date_from = request.GET.get("date_from")
    date_to = request.GET.get("date_to")

    if batch_id:
        qs = qs.filter(purchase_order__batch_id=batch_id)
    if customer_id:
        qs = qs.filter(purchase_order__customer_id=customer_id)
    if store_id:
        qs = qs.filter(purchase_order__store_id=store_id)
    if date_from:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(purchase_order__batch__uploaded_at__date__lte=date_to)

    return qs


def _claimed_totals(request):
    """Returns (by_product, by_product_store) claimed-qty maps for the same
    filter params as _filter_line_items, so claims can be netted against
    production totals before they're sent to the factory."""
    qs = _filter_claims(request)

    by_product = defaultdict(int)
    for row in qs.values("product_id").annotate(total=Sum("qty")):
        by_product[row["product_id"]] += row["total"] or 0

    by_product_store = defaultdict(int)
    for row in qs.values("product_id", "store_id").annotate(total=Sum("qty")):
        by_product_store[(row["product_id"], row["store_id"])] += row["total"] or 0

    return by_product, by_product_store


def _compensation_totals(request):
    """Returns (by_product, by_product_store) compensation-qty maps for the same
    filter params as _filter_line_items, so compensations can be added to
    production totals."""
    qs = _filter_compensations(request)

    by_product = defaultdict(int)
    for row in qs.values("product_id").annotate(total=Sum("qty")):
        by_product[row["product_id"]] += row["total"] or 0

    by_product_store = defaultdict(int)
    for row in qs.values("product_id", "store_id").annotate(total=Sum("qty")):
        by_product_store[(row["product_id"], row["store_id"])] += row["total"] or 0

    return by_product, by_product_store


@login_required
def production_summary(request):
    qs = _filter_line_items(request)

    # Get customer_id from filter
    customer_id = request.GET.get("customer")
    batch_id = request.GET.get("batch")

    # If batch is selected, get customer from batch
    selected_customer = None
    if batch_id:
        batch = PurchaseOrderBatch.objects.filter(pk=batch_id).first()
        if batch:
            selected_customer = batch.customer
    elif customer_id:
        selected_customer = Customer.objects.filter(pk=customer_id).first()

    # Get customer-specific barcodes if customer is selected
    customer_barcodes = {}
    if selected_customer:
        from apps.core.models import CustomerProduct
        cp_list = CustomerProduct.objects.filter(
            customer=selected_customer
        ).select_related('product')
        for cp in cp_list:
            if cp.barcode_override:
                customer_barcodes[cp.product_id] = cp.barcode_override

    # Build matrix like store_matrix to calculate adjusted quantities per store
    rows = qs.values(
        "product__id", "product__barcode", "product__description",
        "product__sort_rank", "product__min_order_qty", "product__image",
        "purchase_order__store__id",
    ).annotate(total_qty2=Sum("qty2"))

    products = {}
    matrix = defaultdict(dict)
    stores = set()

    for row in rows:
        store_id = row["purchase_order__store__id"]
        product_id = row["product__id"]
        stores.add(store_id)

        if product_id not in products:
            # Use customer-specific barcode if available
            effective_barcode = customer_barcodes.get(product_id) or row["product__barcode"] or "(unmapped)"

            products[product_id] = {
                "id": product_id,
                "barcode": effective_barcode,
                "description": row["product__description"] or "",
                "sort_rank": row["product__sort_rank"],
                "min_order_qty": row["product__min_order_qty"] or 0,
                "image": row["product__image"],
            }

        matrix[product_id][store_id] = row["total_qty2"]

    claimed_by_product, claimed_by_product_store = _claimed_totals(request)

    # Check for claims that create new product/store pairs
    for pid, sid in claimed_by_product_store:
        stores.add(sid)
        if pid is not None and pid not in products:
            product = Product.objects.filter(pk=pid).first()
            if product:
                # Use customer-specific barcode if available
                effective_barcode = customer_barcodes.get(pid) or product.barcode

                products[pid] = {
                    "id": pid,
                    "barcode": effective_barcode,
                    "description": product.description,
                    "sort_rank": product.sort_rank,
                    "min_order_qty": product.min_order_qty or 0,
                    "image": product.image.url if product.image else None,
                }

    single_batch_id = request.GET.get("batch") or None
    overrides = {}
    if single_batch_id:
        for o in StoreProductOverride.objects.filter(purchase_order_batch_id=single_batch_id):
            overrides[(o.product_id, o.store_id)] = o.override_qty

    compensated_by_product, compensated_by_product_store = _compensation_totals(request)

    # Check for compensations that create new product/store pairs
    for pid, sid in compensated_by_product_store:
        stores.add(sid)
        if pid is not None and pid not in products:
            product = Product.objects.filter(pk=pid).first()
            if product:
                # Use customer-specific barcode if available
                effective_barcode = customer_barcodes.get(pid) or product.barcode

                products[pid] = {
                    "id": pid,
                    "barcode": effective_barcode,
                    "description": product.description,
                    "sort_rank": product.sort_rank,
                    "min_order_qty": product.min_order_qty or 0,
                    "image": product.image.url if product.image else None,
                }

    # Calculate totals per product, applying min qty and overrides per store
    totals = []
    for pid, p in products.items():
        original_total = 0
        adjusted_total = 0
        claimed_total = claimed_by_product.get(pid, 0)
        compensated_total = compensated_by_product.get(pid, 0)
        has_override = False
        has_adjustment = False

        for sid in stores:
            qty = matrix[pid].get(sid, 0)
            claimed = claimed_by_product_store.get((pid, sid), 0)
            compensated = compensated_by_product_store.get((pid, sid), 0)
            net_qty = qty + claimed + compensated
            minimum = p["min_order_qty"]

            original_total += qty

            # Apply override or minimum adjustment per store
            if (pid, sid) in overrides:
                final_qty = overrides[(pid, sid)] + claimed + compensated
                adjusted_total += final_qty
                has_override = True
            elif qty > 0 and net_qty > 0 and minimum > 0 and net_qty < minimum:
                # Only apply minimum if store actually ordered (qty > 0)
                adjusted_total += minimum
                has_adjustment = True
            else:
                adjusted_total += net_qty

        totals.append({
            "product__id": pid,
            "product__barcode": p["barcode"],
            "product__description": p["description"],
            "product__sort_rank": p["sort_rank"],
            "product__image": p["image"],
            "original_qty": original_total,
            "claimed_qty": claimed_total,
            "compensated_qty": compensated_total,
            "net_qty2": adjusted_total,
            "overridden": has_override,
            "adjusted": has_adjustment,
        })

    # Sort by rank and barcode
    totals.sort(key=lambda x: (x["product__sort_rank"] is None, x["product__sort_rank"] or 0, x["product__barcode"]))

    unmapped_total = qs.filter(product__isnull=True).aggregate(total=Sum("qty2"))["total"] or 0

    context = {
        "totals": totals,
        "unmapped_total": unmapped_total,
        "batches": PurchaseOrderBatch.objects.order_by("-uploaded_at")[:30],
        "customers": Customer.objects.filter(is_active=True),
        "stores": Store.objects.filter(is_active=True),
    }
    return render(request, "dashboard/production.html", context)


@login_required
def store_matrix(request):
    qs = _filter_line_items(request)

    # Get customer_id from filter
    customer_id = request.GET.get("customer")
    batch_id = request.GET.get("batch")

    # If batch is selected, get customer from batch
    selected_customer = None
    if batch_id:
        batch = PurchaseOrderBatch.objects.filter(pk=batch_id).first()
        if batch:
            selected_customer = batch.customer
    elif customer_id:
        selected_customer = Customer.objects.filter(pk=customer_id).first()

    rows = qs.values(
        "product__id", "product__barcode", "product__description",
        "product__sort_rank", "product__min_order_qty", "product__image",
        "purchase_order__store__id", "purchase_order__store__name",
        "purchase_order__batch_id",
    ).annotate(total_qty2=Sum("qty2"), total_line_amount=Sum("line_total"))

    money_rows = qs.values(
        "purchase_order__store__id", "purchase_order__store__name",
    ).annotate(total_amount=Sum("line_total"))

    stores = {}
    products = {}
    # matrix[product][store][batch] = [qty, amount]. Minimum order qty and
    # overrides apply per batch, the same way delivery notes are created.
    matrix = defaultdict(lambda: defaultdict(dict))

    # Get customer-specific barcodes if customer is selected
    customer_barcodes = {}
    if selected_customer:
        from apps.core.models import CustomerProduct
        cp_list = CustomerProduct.objects.filter(
            customer=selected_customer
        ).select_related('product')
        for cp in cp_list:
            if cp.barcode_override:
                customer_barcodes[cp.product_id] = cp.barcode_override

    for row in rows:
        store_id = row["purchase_order__store__id"]
        store_name = row["purchase_order__store__name"] or "(Unmapped store)"
        product_id = row["product__id"]

        if store_id not in stores:
            stores[store_id] = store_name

        if product_id not in products:
            # Use customer-specific barcode if available
            effective_barcode = customer_barcodes.get(product_id) or row["product__barcode"] or "(unmapped)"

            products[product_id] = {
                "id": product_id,
                "barcode": effective_barcode,
                "description": row["product__description"] or "",
                "sort_rank": row["product__sort_rank"],
                "min_order_qty": row["product__min_order_qty"] or 0,
                "image": row["product__image"],
            }

        per_batch = matrix[product_id][store_id].setdefault(row["purchase_order__batch_id"], [0, Decimal("0")])
        per_batch[0] += row["total_qty2"]
        per_batch[1] += row["total_line_amount"] or Decimal("0")

    store_money = {}
    for row in money_rows:
        store_id = row["purchase_order__store__id"]
        store_name = row["purchase_order__store__name"] or "(Unmapped store)"
        if store_id not in stores:
            stores[store_id] = store_name
        store_money[store_id] = row["total_amount"] or 0

    _, claimed_by_product_store = _claimed_totals(request)
    _, compensation_by_product_store = _compensation_totals(request)

    # A claim can turn a never-ordered product/store pair into a real qty --
    # make sure such pairs still surface as a row/column even if no
    # POLineItem exists for them.
    for pid, sid in claimed_by_product_store:
        if sid is not None and sid not in stores:
            store = Store.objects.filter(pk=sid).first()
            stores[sid] = store.name if store else "(Unmapped store)"
        if pid is not None and pid not in products:
            product = Product.objects.filter(pk=pid).first()
            if product:
                # Use customer-specific barcode if available
                effective_barcode = customer_barcodes.get(pid) or product.barcode

                products[pid] = {
                    "id": pid,
                    "barcode": effective_barcode,
                    "description": product.description,
                    "sort_rank": product.sort_rank,
                    "min_order_qty": product.min_order_qty or 0,
                    "image": product.image.url if product.image else None,
                }

    sorted_store_ids = sorted(stores, key=lambda sid: stores[sid])
    sorted_product_ids = sorted(
        products, key=lambda pid: (products[pid]["sort_rank"] is None, products[pid]["sort_rank"] or 0, products[pid]["barcode"])
    )

    single_batch_id = request.GET.get("batch") or None
    overrides = {}
    override_filter = {"purchase_order_batch_id": single_batch_id} if single_batch_id else {}
    for o in StoreProductOverride.objects.filter(**override_filter):
        overrides[(o.product_id, o.store_id, o.purchase_order_batch_id)] = o.override_qty

    # Calculate adjusted totals per store
    store_adjusted_totals = defaultdict(int)
    store_adjusted_amounts = defaultdict(Decimal)

    table_rows = []
    for pid in sorted_product_ids:
        p = products[pid]
        cells = []
        for sid in sorted_store_ids:
            batches = matrix[pid].get(sid, {})
            qty = sum(q for q, _ in batches.values())
            claimed = claimed_by_product_store.get((pid, sid), 0)
            compensated = compensation_by_product_store.get((pid, sid), 0)
            minimum = p["min_order_qty"]

            # Each batch is adjusted on its own, matching how its delivery note
            # was built: an override wins, otherwise an order below the minimum
            # is raised to it. A batch the store never ordered stays out.
            display_qty = 0
            adjusted_amount = Decimal("0")
            adjusted = False
            overridden = False
            for batch_id, (batch_qty, batch_amount) in batches.items():
                unit_price = batch_amount / batch_qty if batch_qty > 0 else Decimal("0")
                override_key = (pid, sid, batch_id)
                if override_key in overrides:
                    batch_display = overrides[override_key]
                    overridden = True
                elif batch_qty > 0 and minimum > 0 and batch_qty < minimum:
                    batch_display = minimum
                    adjusted = True
                else:
                    batch_display = batch_qty
                display_qty += batch_display
                adjusted_amount += Decimal(batch_display) * unit_price

            store_adjusted_totals[sid] += display_qty
            store_adjusted_amounts[sid] += adjusted_amount

            cells.append({
                "qty": display_qty,
                "original_qty": qty,
                "claimed_qty": claimed,
                "compensated_qty": compensated,
                "adjusted": adjusted,
                "overridden": overridden,
                "product_id": pid,
                "store_id": sid,
            })
        table_rows.append({"product": p, "cells": cells})

    store_totals = [
        {
            "name": stores[sid],
            "total_amount": store_money.get(sid, 0),
            "adjusted_total": store_adjusted_totals.get(sid, 0),
            "adjusted_amount": store_adjusted_amounts.get(sid, 0)
        }
        for sid in sorted_store_ids
    ]
    grand_total = sum(store_money.values())
    grand_adjusted_total = sum(store_adjusted_totals.values())
    grand_adjusted_amount = sum(store_adjusted_amounts.values())

    # Prepare store list with id and name for claim form
    store_list = [{"id": sid, "name": stores[sid]} for sid in sorted_store_ids]

    context = {
        "store_names": [stores[sid] for sid in sorted_store_ids],
        "store_ids": sorted_store_ids,
        "store_list": store_list,
        "table_rows": table_rows,
        "store_totals": store_totals,
        "grand_total": grand_total,
        "grand_adjusted_total": grand_adjusted_total,
        "grand_adjusted_amount": grand_adjusted_amount,
        "batches": PurchaseOrderBatch.objects.order_by("-uploaded_at")[:30],
        "customers": Customer.objects.filter(is_active=True),
        "stores": Store.objects.filter(is_active=True),
        "single_batch_id": single_batch_id,
        "can_override": bool(single_batch_id) and staff_required(request.user),
    }

    # "Add missing PO line" form: same rule as inline edits (staff + one batch).
    context["can_add_line"] = context["can_override"]
    if context["can_add_line"] and selected_customer:
        context["add_stores"] = Store.objects.filter(
            customer=selected_customer, is_active=True
        ).order_by("name")
        context["add_products"] = Product.objects.filter(is_active=True)

    return render(request, "dashboard/store_matrix.html", context)


@login_required
def set_override(request):
    if request.method != "POST" or not staff_required(request.user):
        return render(request, "claims/forbidden.html", status=403)

    batch_id = request.POST.get("batch")
    product_id = request.POST.get("product_id")
    store_id = request.POST.get("store_id")
    override_qty = request.POST.get("override_qty")

    if batch_id and product_id and store_id and override_qty is not None:
        StoreProductOverride.objects.update_or_create(
            purchase_order_batch_id=batch_id,
            product_id=product_id,
            store_id=store_id,
            defaults={"override_qty": override_qty, "updated_by": request.user},
        )

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch_id}")


@login_required
def add_po_line_inline(request):
    """Add a PO line the parser missed for one batch + store, so it shows up
    on the store matrix and flows into that store's delivery note like any
    ordered line."""
    if request.method != "POST" or not staff_required(request.user):
        return render(request, "claims/forbidden.html", status=403)

    batch = get_object_or_404(PurchaseOrderBatch, pk=request.POST.get("batch"))
    store = get_object_or_404(Store, pk=request.POST.get("store"))
    product = get_object_or_404(Product, pk=request.POST.get("product"))

    if store.customer_id != batch.customer_id:
        return render(request, "claims/forbidden.html", status=403)

    try:
        qty2 = int(request.POST.get("qty2") or 0)
        unit_amount = Decimal(request.POST.get("unit_amount") or "0")
    except (ValueError, InvalidOperation):
        return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch.pk}")

    if qty2 <= 0 or unit_amount < 0:
        return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch.pk}")

    po = PurchaseOrder.objects.filter(batch=batch, store=store).order_by("id").first()
    if po is None:
        po = PurchaseOrder.objects.create(
            batch=batch,
            customer=batch.customer,
            store=store,
            entry_mode=PurchaseOrder.EntryMode.MANUAL,
            store_code_raw=store.store_code,
            store_name_raw=store.name,
            source_filename="manual-add",
        )

    last_line_no = po.line_items.aggregate(m=Max("line_no"))["m"] or 0
    POLineItem.objects.create(
        purchase_order=po,
        product=product,
        barcode_raw=product.barcode,
        description_raw=product.description,
        uom_raw=product.uom,
        qty=qty2,
        qty2=qty2,
        unit_amount=unit_amount,
        line_total=Decimal(qty2) * unit_amount,
        line_no=last_line_no + 1,
    )

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch.pk}")


@login_required
def add_claim_inline(request):
    """Add claim directly from store matrix table."""
    if request.method != "POST":
        return redirect("dashboard:store_matrix")

    batch_id = request.POST.get("batch")
    product_id = request.POST.get("product_id")
    store_id = request.POST.get("store_id")
    claim_qty = request.POST.get("claim_qty")

    print(f"DEBUG: Received - batch_id={batch_id}, product_id={product_id}, store_id={store_id}, claim_qty={claim_qty}")

    if batch_id and product_id and store_id and claim_qty:
        try:
            from apps.claims.models import Claim

            claim_qty = int(claim_qty)
            print(f"DEBUG: Parsed claim_qty={claim_qty}")

            if claim_qty > 0:
                # Get ANY purchase order for this batch and store
                po = PurchaseOrder.objects.filter(
                    batch_id=batch_id,
                    store_id=store_id
                ).first()

                print(f"DEBUG: Found PurchaseOrder: {po}")

                if po:
                    claim = Claim.objects.create(
                        purchase_order=po,
                        store_id=store_id,
                        product_id=product_id,
                        qty=claim_qty,
                        note=f"Added from store matrix (batch #{batch_id})",
                        created_by=request.user,
                    )
                    print(f"DEBUG: Claim created successfully: {claim.id}")
                else:
                    print(f"DEBUG: No PurchaseOrder found for batch={batch_id}, store={store_id}")
            else:
                print(f"DEBUG: claim_qty is not > 0")
        except Exception as e:
            print(f"DEBUG: Exception occurred - {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch_id}")


@login_required
def add_compensation_inline(request):
    """Add compensation directly from store matrix table."""
    if request.method != "POST":
        return redirect("dashboard:store_matrix")

    batch_id = request.POST.get("batch")
    product_id = request.POST.get("product_id")
    store_id = request.POST.get("store_id")
    compensation_qty = request.POST.get("compensation_qty")

    if batch_id and product_id and store_id and compensation_qty:
        try:
            from apps.claims.models import Compensation

            compensation_qty = int(compensation_qty)

            if compensation_qty > 0:
                # Get ANY purchase order for this batch and store
                po = PurchaseOrder.objects.filter(
                    batch_id=batch_id,
                    store_id=store_id
                ).first()

                if po:
                    Compensation.objects.create(
                        purchase_order=po,
                        store_id=store_id,
                        product_id=product_id,
                        qty=compensation_qty,
                        note=f"Added from store matrix (batch #{batch_id})",
                        created_by=request.user,
                    )
        except Exception as e:
            print(f"Error adding compensation: {type(e).__name__}: {e}")

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch_id}")


@login_required
def set_claim(request):
    """Set claim quantity for a product-store combination (inline edit from table)."""
    if request.method != "POST" or not staff_required(request.user):
        return render(request, "claims/forbidden.html", status=403)

    batch_id = request.POST.get("batch")
    product_id = request.POST.get("product_id")
    store_id = request.POST.get("store_id")
    claim_qty = request.POST.get("claim_qty")

    if batch_id and product_id and store_id and claim_qty is not None:
        try:
            claim_qty = int(claim_qty)

            # Get ANY purchase order for this batch and store
            po = PurchaseOrder.objects.filter(
                batch_id=batch_id,
                store_id=store_id
            ).first()

            if po:
                # Delete existing claims for this product-store-batch combination
                Claim.objects.filter(
                    purchase_order__batch_id=batch_id,
                    store_id=store_id,
                    product_id=product_id
                ).delete()

                # Create new claim if quantity > 0
                if claim_qty > 0:
                    Claim.objects.create(
                        purchase_order=po,
                        store_id=store_id,
                        product_id=product_id,
                        qty=claim_qty,
                        note=f"Set from store matrix (batch #{batch_id})",
                        created_by=request.user,
                    )
        except Exception as e:
            print(f"Error setting claim: {type(e).__name__}: {e}")

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch_id}")


@login_required
def set_compensation(request):
    """Set compensation quantity for a product-store combination (inline edit from table)."""
    if request.method != "POST" or not staff_required(request.user):
        return render(request, "claims/forbidden.html", status=403)

    batch_id = request.POST.get("batch")
    product_id = request.POST.get("product_id")
    store_id = request.POST.get("store_id")
    compensation_qty = request.POST.get("compensation_qty")

    if batch_id and product_id and store_id and compensation_qty is not None:
        try:
            compensation_qty = int(compensation_qty)

            # Get ANY purchase order for this batch and store
            po = PurchaseOrder.objects.filter(
                batch_id=batch_id,
                store_id=store_id
            ).first()

            if po:
                # Delete existing compensations for this product-store-batch combination
                Compensation.objects.filter(
                    purchase_order__batch_id=batch_id,
                    store_id=store_id,
                    product_id=product_id
                ).delete()

                # Create new compensation if quantity > 0
                if compensation_qty > 0:
                    Compensation.objects.create(
                        purchase_order=po,
                        store_id=store_id,
                        product_id=product_id,
                        qty=compensation_qty,
                        note=f"Set from store matrix (batch #{batch_id})",
                        created_by=request.user,
                    )
        except Exception as e:
            print(f"Error setting compensation: {type(e).__name__}: {e}")

    return redirect(f"{reverse('dashboard:store_matrix')}?batch={batch_id}")


@login_required
def bulk_adjust(request):
    """Fill claim & compensation quantities for every product of a store in
    one screen. Pick a batch + store, all products the store ordered in that
    batch show up with claim/compensation inputs prefilled to current values,
    and one submit saves them all at once (set semantics: a blank or 0 clears
    any existing claim/compensation for that product)."""
    if not staff_required(request.user):
        return render(request, "claims/forbidden.html", status=403)

    batches = PurchaseOrderBatch.objects.order_by("-uploaded_at")[:30]
    batch_id = request.POST.get("batch") if request.method == "POST" else request.GET.get("batch")
    store_id = request.POST.get("store") if request.method == "POST" else request.GET.get("store")

    # Stores available for the selected batch
    store_options = []
    if batch_id:
        store_options = list(
            Store.objects.filter(
                purchase_orders__batch_id=batch_id
            ).distinct().order_by("name")
        )

    if request.method == "POST" and batch_id and store_id:
        po = PurchaseOrder.objects.filter(batch_id=batch_id, store_id=store_id).first()
        if po:
            for key, value in request.POST.items():
                if key.startswith("claim_"):
                    model, kind = Claim, "claim"
                elif key.startswith("comp_"):
                    model, kind = Compensation, "comp"
                else:
                    continue

                product_id = key.split("_", 1)[1]
                try:
                    qty = int(value) if value.strip() else 0
                except (ValueError, AttributeError):
                    continue

                model.objects.filter(
                    purchase_order__batch_id=batch_id,
                    store_id=store_id,
                    product_id=product_id,
                ).delete()
                if qty > 0:
                    model.objects.create(
                        purchase_order=po,
                        store_id=store_id,
                        product_id=product_id,
                        qty=qty,
                        note=f"Bulk adjust from store (batch #{batch_id})",
                        created_by=request.user,
                    )
        return redirect(f"{reverse('dashboard:bulk_adjust')}?batch={batch_id}&store={store_id}&saved=1")

    # Build product rows for the selected batch + store
    rows = []
    if batch_id and store_id:
        line_qs = (
            POLineItem.objects.filter(
                purchase_order__batch_id=batch_id,
                purchase_order__store_id=store_id,
            )
            .values("product__id", "product__barcode", "product__description", "product__sort_rank")
            .annotate(ordered_qty=Sum("qty2"))
        )
        product_map = {}
        for r in line_qs:
            product_map[r["product__id"]] = {
                "id": r["product__id"],
                "barcode": r["product__barcode"] or "",
                "description": r["product__description"] or "",
                "sort_rank": r["product__sort_rank"],
                "ordered_qty": r["ordered_qty"] or 0,
            }

        claimed = {
            r["product_id"]: r["total"]
            for r in Claim.objects.filter(
                purchase_order__batch_id=batch_id, store_id=store_id
            ).values("product_id").annotate(total=Sum("qty"))
        }
        compensated = {
            r["product_id"]: r["total"]
            for r in Compensation.objects.filter(
                purchase_order__batch_id=batch_id, store_id=store_id
            ).values("product_id").annotate(total=Sum("qty"))
        }

        # Products that only have a claim/compensation (never ordered) still show
        for pid in set(claimed) | set(compensated):
            if pid not in product_map:
                product = Product.objects.filter(pk=pid).first()
                if product:
                    product_map[pid] = {
                        "id": pid,
                        "barcode": product.barcode or "",
                        "description": product.description or "",
                        "sort_rank": product.sort_rank,
                        "ordered_qty": 0,
                    }

        for pid, p in product_map.items():
            p["claimed_qty"] = claimed.get(pid, 0)
            p["compensated_qty"] = compensated.get(pid, 0)
            rows.append(p)

        rows.sort(key=lambda p: (p["sort_rank"] is None, p["sort_rank"] or 0, p["barcode"]))

    context = {
        "batches": batches,
        "store_options": store_options,
        "rows": rows,
        "batch_id": batch_id or "",
        "store_id": store_id or "",
        "saved": request.GET.get("saved") == "1",
    }
    return render(request, "dashboard/bulk_adjust.html", context)


@login_required
def factory_summary(request):
    """Production summary grouped by product group."""
    qs = _filter_line_items(request)

    # Get customer_id from filter
    customer_id = request.GET.get("customer")
    batch_id = request.GET.get("batch")

    # If batch is selected, get customer from batch
    selected_customer = None
    if batch_id:
        batch = PurchaseOrderBatch.objects.filter(pk=batch_id).first()
        if batch:
            selected_customer = batch.customer
    elif customer_id:
        selected_customer = Customer.objects.filter(pk=customer_id).first()

    # Get customer-specific barcodes if customer is selected
    customer_barcodes = {}
    if selected_customer:
        from apps.core.models import CustomerProduct
        cp_list = CustomerProduct.objects.filter(
            customer=selected_customer
        ).select_related('product')
        for cp in cp_list:
            if cp.barcode_override:
                customer_barcodes[cp.product_id] = cp.barcode_override

    # Filter by product group if specified
    group_filter = request.GET.get("group")
    if group_filter:
        qs = qs.filter(product__product_group=group_filter)

    # Build matrix like store_matrix to calculate adjusted quantities per store
    rows = qs.values(
        "product__id",
        "product__barcode",
        "product__description",
        "product__sort_rank",
        "product__product_group",
        "product__min_order_qty",
        "product__image",
        "product__unit_cost",
        "purchase_order__store__id",
    ).annotate(total_qty2=Sum("qty2"))

    products = {}
    matrix = defaultdict(dict)
    stores = set()

    for row in rows:
        store_id = row["purchase_order__store__id"]
        product_id = row["product__id"]
        stores.add(store_id)

        if product_id not in products:
            # Use customer-specific barcode if available
            effective_barcode = customer_barcodes.get(product_id) or row["product__barcode"] or "(unmapped)"

            products[product_id] = {
                "id": product_id,
                "barcode": effective_barcode,
                "description": row["product__description"],
                "sort_rank": row["product__sort_rank"],
                "product_group": row["product__product_group"],
                "min_order_qty": row["product__min_order_qty"] or 0,
                "image": row["product__image"],
                "unit_cost": row["product__unit_cost"] or 0,
            }

        matrix[product_id][store_id] = row["total_qty2"]

    claimed_by_product, claimed_by_product_store = _claimed_totals(request)
    compensated_by_product, compensated_by_product_store = _compensation_totals(request)

    # Check for claims that create new product/store pairs
    for pid, sid in claimed_by_product_store:
        stores.add(sid)
        if pid is not None and pid not in products:
            product = Product.objects.filter(pk=pid).first()
            if product:
                # Use customer-specific barcode if available
                effective_barcode = customer_barcodes.get(pid) or product.barcode

                products[pid] = {
                    "id": pid,
                    "barcode": effective_barcode,
                    "description": product.description,
                    "sort_rank": product.sort_rank,
                    "product_group": product.product_group,
                    "min_order_qty": product.min_order_qty or 0,
                    "image": product.image.url if product.image else None,
                    "unit_cost": product.unit_cost or 0,
                }

    # Check for compensations that create new product/store pairs
    for pid, sid in compensated_by_product_store:
        stores.add(sid)
        if pid is not None and pid not in products:
            product = Product.objects.filter(pk=pid).first()
            if product:
                # Use customer-specific barcode if available
                effective_barcode = customer_barcodes.get(pid) or product.barcode

                products[pid] = {
                    "id": pid,
                    "barcode": effective_barcode,
                    "description": product.description,
                    "sort_rank": product.sort_rank,
                    "product_group": product.product_group,
                    "min_order_qty": product.min_order_qty or 0,
                    "image": product.image.url if product.image else None,
                    "unit_cost": product.unit_cost or 0,
                }

    single_batch_id = request.GET.get("batch") or None
    overrides = {}
    if single_batch_id:
        for o in StoreProductOverride.objects.filter(purchase_order_batch_id=single_batch_id):
            overrides[(o.product_id, o.store_id)] = o.override_qty

    # Calculate totals per product, applying min qty and overrides per store
    groups_data = defaultdict(lambda: {"products": [], "total_qty": 0, "total_amount": 0, "total_claim_amount": 0})

    for pid, p in products.items():
        original_total = 0
        adjusted_order_total = 0  # Order qty with minimum adjustments (NO claims/compensations)
        claimed_total = claimed_by_product.get(pid, 0)
        compensated_total = compensated_by_product.get(pid, 0)
        unit_cost = p["unit_cost"]

        for sid in stores:
            qty = matrix[pid].get(sid, 0)
            claimed = claimed_by_product_store.get((pid, sid), 0)
            compensated = compensated_by_product_store.get((pid, sid), 0)
            minimum = p["min_order_qty"]

            original_total += qty

            # Calculate adjusted order qty (PO only, with minimum - NO claims/compensations)
            if (pid, sid) in overrides:
                adjusted_order_qty = overrides[(pid, sid)]
            elif qty > 0 and minimum > 0 and qty < minimum:
                # Only apply minimum if store actually ordered (qty > 0)
                adjusted_order_qty = minimum
            else:
                adjusted_order_qty = qty

            adjusted_order_total += adjusted_order_qty

        # Final net qty = adjusted order + claims + compensations
        final_net_qty = adjusted_order_total + claimed_total + compensated_total

        # Calculate amounts
        order_amount = adjusted_order_total * unit_cost
        claimed_amount = claimed_total * unit_cost
        compensated_amount = compensated_total * unit_cost
        net_amount = final_net_qty * unit_cost

        group_name = p["product_group"] or "ไม่ระบุกลุ่ม"

        product_data = {
            "id": pid,
            "barcode": p["barcode"],
            "description": p["description"],
            "image": p["image"],
            "unit_cost": unit_cost,
            "total_qty2": adjusted_order_total,  # Adjusted order qty (PO only, with minimum)
            "claimed_qty": claimed_total,
            "compensated_qty": compensated_total,
            "net_qty2": final_net_qty,  # Adjusted order + claims + compensations
            "order_amount": order_amount,
            "claimed_amount": claimed_amount,
            "compensated_amount": compensated_amount,
            "net_amount": net_amount,
        }

        groups_data[group_name]["group_name"] = group_name
        groups_data[group_name]["products"].append(product_data)
        groups_data[group_name]["total_qty"] += final_net_qty
        groups_data[group_name]["total_amount"] += net_amount
        groups_data[group_name]["total_claim_amount"] += claimed_amount

    # Sort products within each group
    for group_data in groups_data.values():
        group_data["products"].sort(key=lambda p: (p["barcode"] or ""))

    # Convert to list and sort by group name
    groups_list = sorted(groups_data.values(), key=lambda g: g["group_name"])

    # Get all unique product groups for filter
    all_groups = Product.objects.filter(is_active=True).exclude(product_group="").values_list("product_group", flat=True).distinct().order_by("product_group")

    unmapped_total = qs.filter(product__isnull=True).aggregate(total=Sum("qty2"))["total"] or 0

    context = {
        "groups": groups_list,
        "unmapped_total": unmapped_total,
        "batches": PurchaseOrderBatch.objects.order_by("-uploaded_at")[:30],
        "customers": Customer.objects.filter(is_active=True),
        "stores": Store.objects.filter(is_active=True),
        "all_groups": all_groups,
    }
    return render(request, "dashboard/factory_summary.html", context)


@login_required
def shipping_summary(request):
    """Shipping summary table showing all stores and products for logistics department"""
    qs = _filter_line_items(request)

    # Get filter parameters
    batch_id = request.GET.get("batch")
    customer_id = request.GET.get("customer")

    # Get selected customer
    selected_customer = None
    if batch_id:
        batch = PurchaseOrderBatch.objects.filter(pk=batch_id).first()
        if batch:
            selected_customer = batch.customer
    elif customer_id:
        selected_customer = Customer.objects.filter(pk=customer_id).first()

    # Get customer-specific barcodes if customer is selected
    customer_barcodes = {}
    if selected_customer:
        from apps.core.models import CustomerProduct
        cp_list = CustomerProduct.objects.filter(
            customer=selected_customer
        ).select_related('product')
        for cp in cp_list:
            if cp.barcode_override:
                customer_barcodes[cp.product_id] = cp.barcode_override

    rows = qs.values(
        "product__id", "product__barcode", "product__description",
        "product__sort_rank", "product__min_order_qty", "product__image",
        "purchase_order__store__id", "purchase_order__store__name",
    ).annotate(total_qty2=Sum("qty2"), total_line_amount=Sum("line_total"))

    # Initialize stores and products dictionaries
    stores = {}
    products = {}
    matrix = defaultdict(dict)

    # Load products based on customer filter
    if selected_customer:
        # If customer is selected, only show products that have orders or have CustomerProduct entries
        from apps.core.models import CustomerProduct

        # Get products from orders
        ordered_product_ids = set(qs.values_list('product_id', flat=True).distinct())

        # Get products with customer-specific settings
        customer_product_ids = set(
            CustomerProduct.objects.filter(customer=selected_customer)
            .values_list('product_id', flat=True)
        )

        # Combine both sets
        relevant_product_ids = ordered_product_ids | customer_product_ids
        all_products = Product.objects.filter(is_active=True, id__in=relevant_product_ids)
    else:
        # No customer filter - show all active products
        all_products = Product.objects.filter(is_active=True)

    for product in all_products:
        # Use customer-specific barcode if available
        effective_barcode = customer_barcodes.get(product.id) or product.barcode or "(unmapped)"

        products[product.id] = {
            "id": product.id,
            "barcode": effective_barcode,
            "description": product.description or "",
            "sort_rank": product.sort_rank,
            "min_order_qty": product.min_order_qty or 0,
            "image": product.image.name if product.image else None,
        }

    # Load all active stores based on filters
    if customer_id:
        # Show only stores for selected customer
        all_stores = Store.objects.filter(is_active=True, customer_id=customer_id)
    elif batch_id:
        # Show stores that have POs in this batch
        batch_store_ids = PurchaseOrder.objects.filter(batch_id=batch_id).values_list('store_id', flat=True).distinct()
        all_stores = Store.objects.filter(is_active=True, id__in=batch_store_ids)
    else:
        # Show all active stores
        all_stores = Store.objects.filter(is_active=True)

    for store in all_stores:
        stores[store.id] = store.name

    # Fill matrix with ordered quantities
    for row in rows:
        store_id = row["purchase_order__store__id"]
        product_id = row["product__id"]

        if product_id and store_id:
            qty = row["total_qty2"]
            matrix[product_id][store_id] = qty

    _, claimed_by_product_store = _claimed_totals(request)
    _, compensated_by_product_store = _compensation_totals(request)

    # Add stores from claims that might not be in the initial store list
    for pid, sid in claimed_by_product_store:
        if sid is not None and sid not in stores:
            store = Store.objects.filter(pk=sid).first()
            if store and store.is_active:
                stores[sid] = store.name

    # Add stores from compensations that might not be in the initial store list
    for pid, sid in compensated_by_product_store:
        if sid is not None and sid not in stores:
            store = Store.objects.filter(pk=sid).first()
            if store and store.is_active:
                stores[sid] = store.name

    sorted_store_ids = sorted(stores, key=lambda sid: stores[sid])
    sorted_product_ids = sorted(
        products, key=lambda pid: (products[pid]["sort_rank"] is None, products[pid]["sort_rank"] or 0, products[pid]["barcode"])
    )

    single_batch_id = request.GET.get("batch") or None
    overrides = {}
    if single_batch_id:
        for o in StoreProductOverride.objects.filter(purchase_order_batch_id=single_batch_id):
            overrides[(o.product_id, o.store_id)] = o.override_qty

    # Build shipping table with adjusted quantities - now shows ALL products and ALL stores
    table_rows = []
    store_totals = defaultdict(int)
    store_claimed_totals = defaultdict(int)
    store_adjustment_totals = defaultdict(int)

    for pid in sorted_product_ids:
        p = products[pid]
        cells = []
        row_total = 0
        row_claimed_total = 0
        row_adjustment_total = 0

        for sid in sorted_store_ids:
            qty = matrix[pid].get(sid, 0)  # Will be 0 if not ordered
            claimed = claimed_by_product_store.get((pid, sid), 0)
            compensated = compensated_by_product_store.get((pid, sid), 0)
            net_qty = qty + claimed + compensated
            minimum = p["min_order_qty"]

            # Calculate display_qty for ORDER column (not including claims in display)
            overridden = (pid, sid) in overrides
            if overridden:
                display_qty = overrides[(pid, sid)]
            elif qty > 0 and minimum > 0 and qty < minimum:
                # Apply minimum only to actual order qty if store ordered
                display_qty = minimum
            else:
                # If qty=0 (not ordered), show 0 even if there are claims
                display_qty = qty

            # Calculate net for production total (order + claims + compensations, with minimum applied)
            if overridden:
                net_for_total = overrides[(pid, sid)] + claimed + compensated
            elif qty > 0 and net_qty > 0 and minimum > 0 and net_qty < minimum:
                net_for_total = minimum
            else:
                net_for_total = net_qty

            cells.append({
                'qty': display_qty,  # Order qty only, with minimum if ordered
                'claimed': claimed,  # Claim qty separate
                'adjustment': compensated,  # Compensation qty separate
            })
            row_total += net_for_total
            row_claimed_total += claimed
            row_adjustment_total += compensated
            store_totals[sid] += net_for_total
            store_claimed_totals[sid] += claimed
            store_adjustment_totals[sid] += compensated

        # Add row even if row_total is 0 to show all products
        table_rows.append({
            "product": p,
            "cells": cells,
            "row_total": row_total,
            "row_claimed_total": row_claimed_total,
            "row_adjustment_total": row_adjustment_total,
        })

    # Calculate grand total
    grand_total = sum(store_totals.values())
    grand_claimed_total = sum(store_claimed_totals.values())
    grand_adjustment_total = sum(store_adjustment_totals.values())

    # Prepare store columns with totals for easier template iteration
    store_columns = [
        {
            "name": stores[sid],
            "total": store_totals[sid],
            "claimed_total": store_claimed_totals[sid],
            "adjustment_total": store_adjustment_totals[sid],
        }
        for sid in sorted_store_ids
    ]

    context = {
        "store_names": [stores[sid] for sid in sorted_store_ids],
        "store_columns": store_columns,
        "table_rows": table_rows,
        "grand_total": grand_total,
        "grand_claimed_total": grand_claimed_total,
        "grand_adjustment_total": grand_adjustment_total,
        "batches": PurchaseOrderBatch.objects.order_by("-uploaded_at")[:30],
        "customers": Customer.objects.filter(is_active=True),
        "stores": Store.objects.filter(is_active=True),
        "single_batch_id": single_batch_id,
    }
    return render(request, "dashboard/shipping_summary.html", context)


@login_required
def delivery_note_list(request):
    """List all delivery notes"""
    delivery_notes = DeliveryNote.objects.select_related("store", "store__customer", "batch", "created_by").all()

    # Get latest batch as default
    latest_batch = PurchaseOrderBatch.objects.order_by('-uploaded_at').first()

    # Apply filters
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    batch_id = request.GET.get('batch', '')
    customer_id = request.GET.get('customer', '')
    store_id = request.GET.get('store', '')

    # Default to latest batch if no filters applied
    if not any([search, status, batch_id, customer_id, store_id]) and latest_batch:
        batch_id = str(latest_batch.pk)

    if search:
        delivery_notes = delivery_notes.filter(
            Q(dn_number__icontains=search) |
            Q(store__name__icontains=search)
        )

    if status:
        delivery_notes = delivery_notes.filter(status=status)

    if batch_id:
        delivery_notes = delivery_notes.filter(batch_id=batch_id)

    if customer_id:
        delivery_notes = delivery_notes.filter(store__customer_id=customer_id)

    if store_id:
        delivery_notes = delivery_notes.filter(store_id=store_id)

    delivery_notes = delivery_notes.order_by('-created_at')

    # Get filter options
    batches = PurchaseOrderBatch.objects.order_by('-uploaded_at')[:30]
    customers = Customer.objects.filter(is_active=True).order_by('name')
    stores = Store.objects.filter(is_active=True).order_by('name')

    context = {
        "delivery_notes": delivery_notes,
        "search": search,
        "status_filter": status,
        "batch_filter": batch_id,
        "customer_filter": customer_id,
        "store_filter": store_id,
        "batches": batches,
        "customers": customers,
        "stores": stores,
    }
    return render(request, "dashboard/delivery_note_list.html", context)


@login_required
def create_delivery_notes_from_batch(request, batch_id):
    """Create delivery notes for all stores in a batch"""
    from collections import defaultdict
    from decimal import Decimal
    from django.db.models import Sum

    batch = get_object_or_404(PurchaseOrderBatch, pk=batch_id)

    # Detect customer from batch
    selected_customer = batch.customer if hasattr(batch, 'customer') and batch.customer else None

    # Load customer-specific barcode overrides
    customer_barcodes = {}
    if selected_customer:
        from apps.core.models import CustomerProduct
        cp_list = CustomerProduct.objects.filter(
            customer=selected_customer
        ).select_related('product')
        for cp in cp_list:
            if cp.barcode_override:
                customer_barcodes[cp.product_id] = cp.barcode_override

    # Get all store quantities from the batch
    qs = POLineItem.objects.filter(purchase_order__batch=batch)

    rows = qs.values(
        "product__id", "product__barcode", "product__description",
        "product__sort_rank", "product__min_order_qty",
        "purchase_order__store__id",
    ).annotate(total_qty2=Sum("qty2"), total_line_amount=Sum("line_total"))

    stores = {}
    products = {}
    matrix = defaultdict(dict)
    price_matrix = defaultdict(dict)

    for row in rows:
        store_id = row["purchase_order__store__id"]
        product_id = row["product__id"]

        # Skip unmapped products (product_id is NULL)
        if product_id is None:
            continue

        if store_id and store_id not in stores:
            stores[store_id] = Store.objects.get(pk=store_id)

        if product_id not in products:
            effective_barcode = customer_barcodes.get(product_id) or row["product__barcode"]
            products[product_id] = {
                "id": product_id,
                "sort_rank": row["product__sort_rank"],
                "barcode": effective_barcode,
                "min_order_qty": row["product__min_order_qty"] or 0,
            }

        qty = row["total_qty2"]
        amount = row["total_line_amount"] or 0
        matrix[product_id][store_id] = qty

        # Calculate unit price
        if qty > 0:
            price_matrix[product_id][store_id] = Decimal(str(amount)) / Decimal(str(qty))
        else:
            price_matrix[product_id][store_id] = Decimal('0')

    # Get claims
    _, claimed_by_product_store = _claimed_totals(request)

    # Get overrides
    overrides = {}
    for o in StoreProductOverride.objects.filter(purchase_order_batch_id=batch_id):
        overrides[(o.product_id, o.store_id)] = o.override_qty

    sorted_product_ids = sorted(
        products, key=lambda pid: (products[pid]["sort_rank"] is None, products[pid]["sort_rank"] or 0, products[pid]["barcode"])
    )

    # First position (PO, line) of each product in each store's POs, so DN
    # lines follow the order printed on the customer's PO.
    po_position = {}
    for pid, sid, po_id, line_no in qs.filter(product__isnull=False).values_list(
        "product_id", "purchase_order__store_id", "purchase_order_id", "line_no"
    ):
        key = (pid, sid)
        pos = (po_id, line_no)
        if key not in po_position or pos < po_position[key]:
            po_position[key] = pos
    fallback_rank = {pid: idx for idx, pid in enumerate(sorted_product_ids)}

    # If GET request, show form to select delivery dates
    if request.method != "POST":
        from datetime import date
        today = date.today()

        context = {
            "batch": batch,
            "stores": sorted(stores.values(), key=lambda s: s.name),
            "today": today,
        }
        return render(request, "dashboard/create_delivery_notes_form.html", context)

    # POST request - Create delivery notes for each store
    created_dns = []
    for store_id, store in stores.items():
        # Get delivery date for this store
        delivery_date_key = f"delivery_date_{store_id}"
        delivery_date_str = request.POST.get(delivery_date_key)

        delivery_date = None
        if delivery_date_str:
            from datetime import datetime
            try:
                delivery_date = datetime.strptime(delivery_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        # Calculate quantities for this store (excluding claims from delivery note)
        store_items = []
        subtotal = Decimal('0')

        store_product_ids = sorted(
            sorted_product_ids,
            key=lambda pid: (
                (pid, store_id) not in po_position,
                po_position.get((pid, store_id), (0, 0)),
                fallback_rank[pid],
            ),
        )

        for pid in store_product_ids:
            p = products[pid]
            qty = matrix[pid].get(store_id, 0)
            minimum = p["min_order_qty"]
            unit_price = price_matrix[pid].get(store_id, Decimal('0'))

            # Delivery note should NOT include claims - only actual orders
            # If store didn't order this product (qty = 0), don't include it at all
            if qty == 0:
                # Check if there's an override that forces quantity > 0
                if (pid, store_id) in overrides and overrides[(pid, store_id)] > 0:
                    display_qty = overrides[(pid, store_id)]
                else:
                    continue  # Skip this product - store didn't order it

            # Store ordered this product (qty > 0)
            remark = ""
            overridden = (pid, store_id) in overrides
            if overridden:
                display_qty = overrides[(pid, store_id)]
            elif minimum > 0 and qty < minimum:
                # Apply minimum only if store actually ordered
                display_qty = minimum
                remark = f"ปรับขั้นต่ำ (สั่ง {qty})"
            else:
                display_qty = qty

            if display_qty > 0:
                amount = Decimal(str(display_qty)) * unit_price
                subtotal += amount

                store_items.append({
                    "product_id": pid,
                    "quantity": display_qty,
                    "unit_price": unit_price,
                    "amount": amount,
                    "remark": remark,
                })

        # Create delivery note if store has items
        if store_items:
            # Calculate VAT and grand total
            vat_rate = Decimal('7.00')
            vat_amount = subtotal * (vat_rate / Decimal('100'))
            grand_total = subtotal + vat_amount

            # Get customer info for snapshot
            customer = store.customer
            customer_head_office_address = customer.head_office_address or ""
            customer_tax_id = customer.tax_id or ""

            # Get all PO order numbers for this batch
            po_numbers = list(
                batch.purchase_orders.filter(store=store)
                .exclude(order_no="")
                .values_list("order_no", flat=True)
                .distinct()
            )
            po_numbers_str = ", ".join(po_numbers) if po_numbers else ""

            dn = DeliveryNote.objects.create(
                store=store,
                batch=batch,
                delivery_address=store.address or store.name,
                customer_head_office_address=customer_head_office_address,
                customer_tax_id=customer_tax_id,
                po_numbers=po_numbers_str,
                delivery_date=delivery_date,
                subtotal=subtotal,
                vat_rate=vat_rate,
                vat_amount=vat_amount,
                grand_total=grand_total,
                created_by=request.user,
            )

            # Create line items (no claimed_quantity field needed)
            for idx, item in enumerate(store_items, start=1):
                DeliveryNoteItem.objects.create(
                    delivery_note=dn,
                    product_id=item["product_id"],
                    quantity=item["quantity"],
                    claimed_quantity=0,  # Delivery notes don't include claims
                    unit_price=item["unit_price"],
                    amount=item["amount"],
                    line_no=idx,
                    remark=item["remark"],
                )

            created_dns.append(dn)

    _sync_billing_statements_for_delivery_notes(created_dns)

    return redirect(f"{reverse('dashboard:delivery_note_list')}?batch={batch.pk}")


# FlowAccount display names keyed by Customer.code (fallback: Customer.name).
# Must match the customer name shown in the FlowAccount dropdown exactly.
FLOWACCOUNT_CUSTOMER_NAMES = {
    "DONKI": "DONKI (THAILAND) CO.,LTD",
}

# Body of the generated Playwright test (plain string - `${...}` is TypeScript).
_FLOWACCOUNT_TEST_BODY = """  test.setTimeout(0); // ปิด timeout เพราะมีจุดหยุดรอผู้ใช้ (login / ตรวจสอบเอกสาร)

  await page.goto('https://advance.flowaccount.com');

  // หยุดให้ผู้ใช้ล็อกอินและเลือกบริษัทเอง โดยไม่เก็บรหัสผ่านไว้ในโค้ด
  // เสร็จแล้วกด Resume (▶) ใน Playwright Inspector เพื่อทำงานต่อ
  await page.pause();

  for (const branch of BRANCHES) {
    await page.locator('[data-test="ใบกำกับภาษี"]').click();
    await page.locator('[data-test="create-new-button"]').click();

    const customerSearch = page.getByRole('textbox', { name: 'เลือกลูกค้า หรือพิมพ์เพื่อสร้างใหม่' });
    await customerSearch.waitFor({ state: 'visible' });
    await customerSearch.fill(CUSTOMER_SEARCH);
    await page.locator('.tt-item.tt-suggestion.tt-selectable')
      .filter({ hasText: CUSTOMER_NAME })
      .first()
      .click();

    for (let row = 0; row < branch.items.length; row++) {
      const item = branch.items[row];

      if (row >= 3) {
        await page.getByTestId('add-line-item-button').click();
      }

      await page.getByTestId(`product-dropdown-input-table-row-${row}`)
        .getByRole('textbox', { name: 'ชื่อสินค้า' })
        .fill(item.barcode);
      await page.getByTestId(`product-dropdown-input-table-row-${row}`)
        .getByText(`รหัสสินค้า: ${item.barcode}`)
        .click();
      await page.getByTestId(`quantity-input-table-row-${row}`).fill(item.qty);
      await page.getByTestId(`unit-price-input-table-row-${row}`).fill(item.price);
    }

    await page.getByTestId('remarks-text-area')
      .fill([branch.branchName, branch.branchAddress].filter(Boolean).join('\\n'));

    // หยุดก่อนบันทึก เพื่อให้ตรวจสอบข้อมูลบนหน้าจอด้วยตนเอง
    // กด Resume (▶) เพื่อบันทึกเอกสาร แล้วสคริปต์จะทำสาขาถัดไปต่อให้เอง
    await page.pause();

    await page.getByRole('button', { name: 'บันทึกเอกสาร' }).click();
    await page.getByRole('button', { name: 'ปิดหน้าต่าง' }).click();
    await page.locator('[data-test="create-new-button"]').waitFor({ state: 'visible', timeout: 30000 });
  }
});
"""


def _ts_quote(value):
    """Quote a value as a single-quoted TypeScript string literal."""
    text = (
        str(value).replace("\\", "\\\\").replace("'", "\\'")
        .replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
    )
    return f"'{text}'"


def _ts_price(value):
    """Format a Decimal price compactly for the script ('50', '12.5')."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


@login_required
def export_flowaccount_playwright(request, batch_id):
    """Download one Playwright spec file that creates FlowAccount tax invoices
    for every delivery note in the batch (one section per branch)."""
    from apps.core.models import CustomerProduct

    batch = get_object_or_404(PurchaseOrderBatch, pk=batch_id)

    delivery_notes = list(
        DeliveryNote.objects.filter(batch=batch)
        .select_related("store", "store__customer")
        .prefetch_related("items__product")
        .order_by("store__name")
    )

    if not delivery_notes:
        return redirect(f"{reverse('dashboard:delivery_note_list')}?batch={batch.pk}")

    customer = delivery_notes[0].store.customer
    customer_name = FLOWACCOUNT_CUSTOMER_NAMES.get(customer.code, customer.name)
    customer_search = customer_name[:3].lower()

    # Customer-specific barcode overrides (same rule as DN creation)
    customer_barcodes = {}
    for cp in CustomerProduct.objects.filter(customer=customer).exclude(barcode_override=""):
        customer_barcodes[cp.product_id] = cp.barcode_override

    branch_blocks = []
    for dn in delivery_notes:
        item_lines = "\n".join(
            f"      {{ barcode: {_ts_quote(customer_barcodes.get(item.product_id) or item.product.barcode)}, qty: {_ts_quote(item.quantity)}, price: {_ts_quote(_ts_price(item.unit_price))} }},"
            for item in dn.items.all()
        )
        branch_blocks.append(
            "  {\n"
            f"    branchName: {_ts_quote(dn.store.name)}, // {dn.dn_number}\n"
            f"    branchAddress: {_ts_quote(dn.store.address.strip())},\n"
            "    items: [\n"
            f"{item_lines}\n"
            "    ],\n"
            "  },"
        )

    filename = f"flowaccount-batch-{batch.pk}.spec.ts"
    title = f"สร้างใบกำกับภาษีจาก Delivery Notes - Batch #{batch.pk}"
    created_str = datetime.now().strftime("%d/%m/%Y %H:%M")

    script = (
        "import { test } from '@playwright/test';\n"
        "\n"
        f"// สร้างอัตโนมัติจากระบบ PO Dashboard - Batch #{batch.pk} ({created_str})\n"
        f"// รัน: npx playwright test {filename} --headed\n"
        "// สคริปต์จะหยุดให้ล็อกอิน 1 ครั้ง และหยุดให้ตรวจสอบก่อนบันทึกเอกสารของแต่ละสาขา\n"
        "\n"
        "// ชื่อลูกค้าตามที่แสดงใน FlowAccount (แก้ไขได้ถ้าไม่ตรง)\n"
        f"const CUSTOMER_SEARCH = {_ts_quote(customer_search)};\n"
        f"const CUSTOMER_NAME = {_ts_quote(customer_name)};\n"
        "\n"
        "// ข้อมูลแต่ละสาขา: บาร์โค้ดสินค้า (barcode), จำนวน (qty), ราคาต่อหน่วย (price) และชื่อ/ที่อยู่สาขา (branchName + branchAddress ใส่ในหมายเหตุ)\n"
        "const BRANCHES = [\n"
        + "\n".join(branch_blocks)
        + "\n];\n"
        "\n"
        f"test({_ts_quote(title)}, async ({{ page }}) => {{\n"
        + _FLOWACCOUNT_TEST_BODY
    )

    response = HttpResponse(script, content_type="application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@login_required
def delivery_note_detail(request, dn_id):
    """View single delivery note"""
    from apps.core.models import CompanyProfile

    dn = get_object_or_404(
        DeliveryNote.objects.select_related("store", "store__customer", "batch", "created_by")
        .prefetch_related("items__product")
        , pk=dn_id
    )

    # Get company profile
    company = CompanyProfile.get_active()

    # Calculate total quantity
    total_quantity = sum(item.quantity for item in dn.items.all())

    # Paginate items - 5 per page
    items = list(dn.items.all())
    items_per_page = 5
    pages = []
    for i in range(0, len(items), items_per_page):
        pages.append(items[i:i + items_per_page])

    context = {
        "dn": dn,
        "company": company,
        "total_quantity": total_quantity,
        "pages": pages,
    }
    return render(request, "dashboard/delivery_note_detail.html", context)


def _dn_print_context(dn):
    """Build per-DN context (pages of 5 items + total quantity) for printing."""
    items = list(dn.items.all())
    items_per_page = 5
    pages = [items[i:i + items_per_page] for i in range(0, len(items), items_per_page)]
    return {
        "dn": dn,
        "pages": pages,
        "total_quantity": sum(item.quantity for item in items),
    }


def delivery_note_batch_print(request, batch_id):
    """Print/download every delivery note in a batch as one document."""
    from apps.core.models import CompanyProfile

    batch = get_object_or_404(PurchaseOrderBatch, pk=batch_id)
    dns = (
        DeliveryNote.objects.filter(batch=batch)
        .select_related("store", "store__customer", "batch", "created_by")
        .prefetch_related("items__product")
        .order_by("store__name", "dn_number")
    )

    documents = [_dn_print_context(dn) for dn in dns]

    context = {
        "batch": batch,
        "documents": documents,
        "company": CompanyProfile.get_active(),
    }
    return render(request, "dashboard/delivery_note_batch_print.html", context)


@login_required
def export_batch_sales_to_sheets(request, batch_id):
    """Export delivery note sales data for a batch to Google Sheets"""
    from django.contrib import messages
    from .google_sheets import export_delivery_notes_to_sheets

    batch = get_object_or_404(PurchaseOrderBatch, pk=batch_id)

    try:
        result = export_delivery_notes_to_sheets(batch)

        if result['success']:
            messages.success(request, result['message'])
        else:
            messages.error(request, result['message'])
    except Exception as e:
        messages.error(request, f'เกิดข้อผิดพลาด: {str(e)}')

    # Redirect back to the referring page or batch list
    return redirect(request.META.get('HTTP_REFERER', 'dashboard:delivery_note_list'))


@login_required
def confirm_delivery_note(request, dn_id):
    """Confirm a delivery note"""
    if request.method != "POST":
        return redirect("dashboard:delivery_note_detail", dn_id=dn_id)

    dn = get_object_or_404(DeliveryNote, pk=dn_id)

    if dn.status == DeliveryNote.Status.DRAFT:
        from django.utils import timezone
        dn.status = DeliveryNote.Status.CONFIRMED
        dn.confirmed_at = timezone.now()
        dn.save(update_fields=["status", "confirmed_at"])

    return redirect("dashboard:delivery_note_detail", dn_id=dn.id)


@login_required
def mark_delivered(request, dn_id):
    """Mark delivery note as delivered"""
    if request.method != "POST":
        return redirect("dashboard:delivery_note_detail", dn_id=dn_id)

    dn = get_object_or_404(DeliveryNote, pk=dn_id)

    if dn.status == DeliveryNote.Status.CONFIRMED:
        from django.utils import timezone
        dn.status = DeliveryNote.Status.DELIVERED
        dn.delivered_at = timezone.now()
        dn.save(update_fields=["status", "delivered_at"])

    return redirect("dashboard:delivery_note_detail", dn_id=dn.id)


@login_required
def delete_delivery_note(request, dn_id):
    """Delete a delivery note, removing it from any billing statements first"""
    if request.method != "POST":
        return redirect("dashboard:delivery_note_list")

    dn = get_object_or_404(DeliveryNote, pk=dn_id)

    from django.db import transaction
    from decimal import Decimal

    with transaction.atomic():
        # Remove this DN from any billing statements and recalculate totals
        affected_invoices = set()
        for item in dn.invoice_items.select_related("invoice").all():
            affected_invoices.add(item.invoice)
            item.delete()

        for invoice in affected_invoices:
            subtotal = sum(invoice.line_items.values_list("amount", flat=True), Decimal("0"))
            invoice.subtotal = subtotal
            invoice.vat_amount = subtotal * (Decimal(invoice.vat_rate) / Decimal("100"))
            invoice.grand_total = subtotal + invoice.vat_amount
            invoice.save(update_fields=["subtotal", "vat_amount", "grand_total"])

        dn.delete()

    from django.contrib import messages
    messages.success(request, f"ลบ Delivery Note {dn.dn_number} เรียบร้อยแล้ว")

    return redirect("dashboard:delivery_note_list")


@login_required
def invoice_list(request):
    """List all invoices (detailed type only)"""
    from .models import Invoice

    # Filter only detailed invoices
    invoices = Invoice.objects.filter(
        invoice_type=Invoice.InvoiceType.DETAILED_INVOICE
    ).select_related("customer", "created_by").order_by("-created_at")

    # Apply filters
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    customer_id = request.GET.get('customer', '')
    month = request.GET.get('month', '')
    year = request.GET.get('year', '')

    if search:
        invoices = invoices.filter(
            Q(invoice_number__icontains=search) |
            Q(customer__name__icontains=search)
        )

    if status:
        invoices = invoices.filter(status=status)

    if customer_id:
        invoices = invoices.filter(customer_id=customer_id)

    if month:
        invoices = invoices.filter(invoice_month=int(month))

    if year:
        invoices = invoices.filter(invoice_year=int(year))

    # Get all customers for filter dropdown
    customers = Customer.objects.filter(is_active=True).order_by('name')

    context = {
        "invoices": invoices,
        "customers": customers,
        "search": search,
        "status_filter": status,
        "customer_filter": customer_id,
        "month_filter": month,
        "year_filter": year,
    }
    return render(request, "dashboard/invoice_list.html", context)


@login_required
def billing_statement_list(request):
    """List all billing statements (summary type)"""
    from .models import Invoice

    # Filter only billing statement type invoices
    invoices = Invoice.objects.filter(
        invoice_type=Invoice.InvoiceType.BILLING_STATEMENT
    ).select_related("customer", "created_by").order_by("-created_at")

    # Apply filters
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    customer_id = request.GET.get('customer', '')
    month = request.GET.get('month', '')
    year = request.GET.get('year', '')

    if search:
        invoices = invoices.filter(
            Q(invoice_number__icontains=search) |
            Q(customer__name__icontains=search)
        )

    if status:
        invoices = invoices.filter(status=status)

    if customer_id:
        invoices = invoices.filter(customer_id=customer_id)

    if month:
        invoices = invoices.filter(invoice_month=int(month))

    if year:
        invoices = invoices.filter(invoice_year=int(year))

    # Get all customers for filter dropdown
    customers = Customer.objects.filter(is_active=True).order_by('name')

    context = {
        "invoices": invoices,
        "customers": customers,
        "search": search,
        "status_filter": status,
        "customer_filter": customer_id,
        "month_filter": month,
        "year_filter": year,
    }
    return render(request, "dashboard/billing_statement_list.html", context)


@login_required
def create_invoice(request):
    """Create invoice from delivery notes for a customer and month"""
    from .models import Invoice, InvoiceLineItem
    from apps.core.models import Customer
    from django.db.models import Q
    from datetime import datetime, timedelta
    from decimal import Decimal

    if request.method != "POST":
        # Show form to select customer and month
        customers = Customer.objects.filter(is_active=True).order_by("name")

        # Get available months from all delivery notes (not just confirmed)
        dns = DeliveryNote.objects.all().order_by("-created_at")
        months = set()
        for dn in dns:
            months.add((dn.created_at.year, dn.created_at.month))

        months_list = sorted(months, reverse=True)

        context = {
            "customers": customers,
            "months": months_list,
        }
        return render(request, "dashboard/create_invoice.html", context)

    # Process form submission
    customer_id = request.POST.get("customer_id")
    year_month = request.POST.get("year_month", "")

    if not year_month or "-" not in year_month:
        return redirect("dashboard:create_invoice")

    year, month = year_month.split("-")
    year = int(year)
    month = int(month)

    customer = get_object_or_404(Customer, pk=customer_id)

    # Check if invoice already exists (check with invoice_type)
    existing = Invoice.objects.filter(
        customer=customer,
        invoice_year=year,
        invoice_month=month,
        invoice_type=Invoice.InvoiceType.BILLING_STATEMENT
    ).first()

    from django.contrib import messages

    if existing:
        added = _sync_billing_statement(existing)
        if added:
            messages.success(request, f"เพิ่ม Delivery Note ใหม่ {added} รายการเข้าใบวางบิล {existing.invoice_number}")
        return redirect("dashboard:invoice_detail", invoice_id=existing.id)

    if not _billing_month_delivery_notes(customer, year, month).exists():
        messages.warning(request, f"ไม่พบ Delivery Notes สำหรับ {customer.name} ในเดือน {month}/{year}")
        return redirect("dashboard:create_invoice")

    # Create invoice
    invoice = Invoice.objects.create(
        customer=customer,
        invoice_month=month,
        invoice_year=year,
        billing_address=customer.head_office_address or "",
        customer_tax_id=customer.tax_id or "",
        subtotal=Decimal('0'),
        vat_amount=Decimal('0'),
        grand_total=Decimal('0'),
        created_by=request.user,
        invoice_type=Invoice.InvoiceType.BILLING_STATEMENT,
    )
    _sync_billing_statement(invoice)

    return redirect("dashboard:invoice_detail", invoice_id=invoice.id)


def _billing_month_delivery_notes(customer, year, month):
    from datetime import date

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return DeliveryNote.objects.filter(
        store__customer=customer,
        created_at__gte=start_date,
        created_at__lt=end_date,
    )


def _sync_billing_statement(invoice):
    """Append the month's delivery notes that are not yet on the billing statement.

    Existing lines (including manual ones and their edits) are left untouched.
    Returns the number of lines added.
    """
    from decimal import Decimal
    from .models import Invoice, InvoiceLineItem

    if invoice.status in (Invoice.Status.PAID, Invoice.Status.CANCELLED):
        return 0

    linked_dn_ids = set(
        invoice.line_items.exclude(delivery_note=None).values_list("delivery_note_id", flat=True)
    )
    new_dns = (
        _billing_month_delivery_notes(invoice.customer, invoice.invoice_year, invoice.invoice_month)
        .exclude(pk__in=linked_dn_ids)
        .prefetch_related("items__product")
        .order_by("created_at", "id")
    )

    last_line_no = max(invoice.line_items.values_list("line_no", flat=True), default=0)
    added = 0
    for dn in new_dns:
        items = dn.items.all()
        product_groups = {item.product.product_group for item in items if item.product.product_group}
        added += 1
        InvoiceLineItem.objects.create(
            invoice=invoice,
            delivery_note=dn,
            description=" & ".join(sorted(product_groups)) if product_groups else "สินค้าทั่วไป",
            quantity=sum(item.quantity for item in items),
            unit="PCS",
            amount=dn.subtotal,
            line_no=last_line_no + added,
        )

    if added:
        subtotal = sum(invoice.line_items.values_list("amount", flat=True), Decimal("0"))
        invoice.subtotal = subtotal
        invoice.vat_amount = subtotal * (Decimal(invoice.vat_rate) / Decimal("100"))
        invoice.grand_total = subtotal + invoice.vat_amount
        invoice.save(update_fields=["subtotal", "vat_amount", "grand_total"])
    return added


def _sync_billing_statements_for_delivery_notes(delivery_notes):
    from .models import Invoice

    from django.utils import timezone

    periods = set()
    for dn in delivery_notes:
        created = timezone.localtime(dn.created_at)
        periods.add((dn.store.customer_id, created.year, created.month))
    for customer_id, year, month in periods:
        for invoice in Invoice.objects.filter(
            customer_id=customer_id,
            invoice_year=year,
            invoice_month=month,
            invoice_type=Invoice.InvoiceType.BILLING_STATEMENT,
        ).select_related("customer"):
            _sync_billing_statement(invoice)


@login_required
def invoice_detail(request, invoice_id):
    """View single invoice"""
    from .models import Invoice
    from apps.core.models import CompanyProfile

    invoice = get_object_or_404(
        Invoice.objects.select_related("customer", "created_by")
        .prefetch_related("line_items__delivery_note")
        , pk=invoice_id
    )

    # Get company profile
    company = CompanyProfile.get_active()

    line_items = list(invoice.line_items.all())

    # Calculate total quantity
    total_quantity = sum(item.quantity for item in line_items)

    context = {
        "invoice": invoice,
        "company": company,
        "total_quantity": total_quantity,
    }

    # Select template based on invoice type
    if invoice.invoice_type == Invoice.InvoiceType.BILLING_STATEMENT:
        template = "dashboard/billing_statement_detail.html"
        # Paginate items - 10 per page
        items_per_page = 10
        context["pages"] = [
            line_items[i:i + items_per_page]
            for i in range(0, len(line_items), items_per_page)
        ] or [[]]
    else:
        template = "dashboard/invoice_detail.html"

    return render(request, template, context)


def _parse_line_order(value):
    value = (value or "").strip()
    return int(value) if value.isdigit() else None


@login_required
def edit_invoice(request, invoice_id):
    """Edit invoice number and line item descriptions"""
    from .models import Invoice

    invoice = get_object_or_404(
        Invoice.objects.select_related("customer")
        .prefetch_related("line_items__delivery_note")
        , pk=invoice_id
    )

    if request.method == "POST":
        from django.contrib import messages
        from django.db import transaction
        from decimal import InvalidOperation
        from itertools import zip_longest

        # Parse manually added rows before saving anything
        new_rows = []
        new_fields = zip_longest(
            request.POST.getlist("new_invoice_no"),
            request.POST.getlist("new_quantity"),
            request.POST.getlist("new_unit"),
            request.POST.getlist("new_amount"),
            request.POST.getlist("new_order"),
            fillvalue="",
        )
        for doc_no, qty, unit, amount, order in new_fields:
            doc_no, qty, unit, amount = doc_no.strip(), qty.strip(), unit.strip(), amount.strip()
            if not (doc_no or qty or amount):
                continue
            try:
                quantity = int(qty or 0)
                amount_value = Decimal(amount.replace(",", "") or "0")
            except (ValueError, InvalidOperation):
                messages.error(request, f"จำนวนหรือยอดเงินของรายการใหม่ไม่ถูกต้อง: {doc_no or '-'}")
                return redirect("dashboard:edit_invoice", invoice_id=invoice.id)
            new_rows.append((doc_no, quantity, unit or "PCS", amount_value, _parse_line_order(order)))

        delete_ids = {
            int(pk) for pk in request.POST.getlist("delete_item") if pk.isdigit()
        }

        # Update invoice number
        new_invoice_number = request.POST.get("invoice_number", "").strip()
        if new_invoice_number and new_invoice_number != invoice.invoice_number:
            # Check if new number already exists
            if Invoice.objects.filter(invoice_number=new_invoice_number).exclude(pk=invoice.pk).exists():
                messages.error(request, f"เลขที่ Invoice {new_invoice_number} มีอยู่แล้ว")
            else:
                invoice.invoice_number = new_invoice_number
                invoice.save(update_fields=["invoice_number"])

        # Update PO numbers
        new_po_numbers = request.POST.get("po_numbers", "").strip()
        if new_po_numbers != invoice.po_numbers:
            invoice.po_numbers = new_po_numbers
            invoice.save(update_fields=["po_numbers"])

        default_description = request.POST.get("default_description", "").strip()

        with transaction.atomic():
            # Update line item external invoice numbers
            for line_item in invoice.line_items.all():
                if line_item.id in delete_ids:
                    continue
                invoice_no_key = f"invoice_no_{line_item.id}"
                new_invoice_no = request.POST.get(invoice_no_key, "").strip()
                if new_invoice_no != line_item.external_invoice_number:
                    line_item.external_invoice_number = new_invoice_no
                    line_item.save(update_fields=["external_invoice_number"])

            invoice.line_items.filter(id__in=delete_ids).delete()

            # Sort key: requested position, then rows the user moved before rows
            # left in place, then original order.
            sort_keys = {}
            for line_item in invoice.line_items.order_by("line_no", "id"):
                requested = _parse_line_order(request.POST.get(f"order_{line_item.id}"))
                if requested is None:
                    sort_keys[line_item.id] = (line_item.line_no, 1, line_item.line_no)
                else:
                    moved = 0 if requested != line_item.line_no else 1
                    sort_keys[line_item.id] = (requested, moved, line_item.line_no)

            end = max((key[0] for key in sort_keys.values()), default=0)
            for offset, (doc_no, quantity, unit, amount_value, requested) in enumerate(new_rows, 1):
                new_item = InvoiceLineItem.objects.create(
                    line_no=end + offset,
                    invoice=invoice,
                    delivery_note=None,
                    external_invoice_number=doc_no,
                    description=default_description,
                    quantity=quantity,
                    unit=unit,
                    amount=amount_value,
                )
                if requested is None:
                    sort_keys[new_item.id] = (end + offset, 1, end + offset)
                else:
                    sort_keys[new_item.id] = (requested, 0, end + offset)

            remaining = sorted(invoice.line_items.order_by("line_no", "id"), key=lambda item: sort_keys[item.id])
            for line_no, line_item in enumerate(remaining, 1):
                if line_item.line_no != line_no:
                    line_item.line_no = line_no
                    line_item.save(update_fields=["line_no"])

            if delete_ids or new_rows:
                subtotal = sum((item.amount for item in remaining), Decimal("0"))
                invoice.subtotal = subtotal
                invoice.vat_amount = subtotal * (invoice.vat_rate / Decimal("100"))
                invoice.grand_total = invoice.subtotal + invoice.vat_amount
                invoice.save(update_fields=["subtotal", "vat_amount", "grand_total"])

            # Update default description for all line items
            if default_description:
                invoice.line_items.update(description=default_description)

        return redirect("dashboard:invoice_detail", invoice_id=invoice.id)

    context = {
        "invoice": invoice,
    }
    return render(request, "dashboard/edit_invoice.html", context)


@login_required
def delete_invoice(request, invoice_id):
    """Delete an invoice"""
    from .models import Invoice

    if request.method != "POST":
        return redirect("dashboard:invoice_list")

    invoice = get_object_or_404(Invoice, pk=invoice_id)
    invoice.delete()

    return redirect("dashboard:invoice_list")


@login_required
def update_invoice_status(request, invoice_id):
    """Update invoice status with professional workflow"""
    from .models import Invoice
    from django.contrib import messages
    from django.utils import timezone

    if request.method != "POST":
        return redirect("dashboard:invoice_detail", invoice_id=invoice_id)

    invoice = get_object_or_404(Invoice, pk=invoice_id)
    new_status = request.POST.get("status")

    # Status validation and workflow rules
    allowed_transitions = {
        Invoice.Status.DRAFT: [Invoice.Status.SENT, Invoice.Status.CANCELLED],
        Invoice.Status.SENT: [Invoice.Status.WAITING_PAYMENT, Invoice.Status.CANCELLED],
        Invoice.Status.WAITING_PAYMENT: [Invoice.Status.PAID, Invoice.Status.CANCELLED],
        Invoice.Status.PAID: [],  # Cannot change from paid
        Invoice.Status.CANCELLED: [],  # Cannot change from cancelled
    }

    if new_status not in [s[0] for s in Invoice.Status.choices]:
        messages.error(request, "สถานะไม่ถูกต้อง")
        return redirect("dashboard:invoice_detail", invoice_id=invoice_id)

    # Check if transition is allowed
    if invoice.status not in allowed_transitions:
        messages.error(request, f"ไม่สามารถเปลี่ยนสถานะจาก {invoice.get_status_display()} ได้")
        return redirect("dashboard:invoice_detail", invoice_id=invoice_id)

    if new_status not in allowed_transitions[invoice.status]:
        messages.error(request, f"ไม่สามารถเปลี่ยนจาก {invoice.get_status_display()} เป็น {dict(Invoice.Status.choices)[new_status]} ได้")
        return redirect("dashboard:invoice_detail", invoice_id=invoice_id)

    # Update status and track timestamps
    old_status = invoice.status
    invoice.status = new_status

    if new_status == Invoice.Status.SENT:
        invoice.sent_at = timezone.now()
        messages.success(request, f"เปลี่ยนสถานะเป็น 'ส่งเอกสารแล้ว' เรียบร้อย")

    elif new_status == Invoice.Status.WAITING_PAYMENT:
        if not invoice.sent_at:
            invoice.sent_at = timezone.now()
        messages.success(request, f"เปลี่ยนสถานะเป็น 'รอเงิน' เรียบร้อย")

    elif new_status == Invoice.Status.PAID:
        invoice.paid_at = timezone.now()
        messages.success(request, f"บันทึกการชำระเงินเรียบร้อย")

    elif new_status == Invoice.Status.CANCELLED:
        invoice.cancelled_at = timezone.now()
        cancellation_reason = request.POST.get("cancellation_reason", "")
        invoice.cancellation_reason = cancellation_reason
        messages.warning(request, f"ยกเลิก Invoice เรียบร้อย")

    invoice.save()

    return redirect("dashboard:invoice_detail", invoice_id=invoice_id)


@login_required
def invoice_receipt(request, invoice_id):
    """View receipt version of invoice"""
    from .models import Invoice
    from apps.core.models import CompanyProfile

    invoice = get_object_or_404(
        Invoice.objects.select_related("customer", "created_by")
        .prefetch_related("line_items__delivery_note")
        , pk=invoice_id
    )

    # Get company profile
    company = CompanyProfile.get_active()

    line_items = list(invoice.line_items.all())

    # Calculate total quantity
    total_quantity = sum(item.quantity for item in line_items)

    # Paginate items - 10 per page (same layout as billing statement)
    items_per_page = 10
    pages = [
        line_items[i:i + items_per_page]
        for i in range(0, len(line_items), items_per_page)
    ] or [[]]

    context = {
        "invoice": invoice,
        "company": company,
        "total_quantity": total_quantity,
        "pages": pages,
    }
    return render(request, "dashboard/invoice_receipt.html", context)


@login_required
def create_manual_invoice(request):
    """Create invoice manually without delivery notes"""
    from .models import Invoice, InvoiceLineItem
    from apps.core.models import Customer
    from django.contrib import messages
    import json

    if request.method != "POST":
        # Show form
        customers = Customer.objects.filter(is_active=True).order_by("name")

        # Get current year and month for defaults
        from datetime import date
        today = date.today()

        context = {
            "customers": customers,
            "current_year": today.year,
            "current_month": today.month,
        }
        return render(request, "dashboard/create_manual_invoice.html", context)

    # Process form submission
    customer_id = request.POST.get("customer_id")
    year = int(request.POST.get("invoice_year"))
    month = int(request.POST.get("invoice_month"))
    po_numbers = request.POST.get("po_numbers", "").strip()

    customer = get_object_or_404(Customer, pk=customer_id)

    # Check if invoice already exists for this customer and month (check with type)
    existing = Invoice.objects.filter(
        customer=customer,
        invoice_year=year,
        invoice_month=month,
        invoice_type=Invoice.InvoiceType.DETAILED_INVOICE
    ).first()

    if existing:
        messages.warning(request, f"Invoice สำหรับ {customer.name} เดือน {month}/{year} มีอยู่แล้ว")
        return redirect("dashboard:invoice_detail", invoice_id=existing.id)

    # Get line items from form (JavaScript will send as JSON)
    line_items_json = request.POST.get("line_items", "[]")
    line_items_data = json.loads(line_items_json)

    if not line_items_data:
        messages.error(request, "กรุณาเพิ่มรายการสินค้าอย่างน้อย 1 รายการ")
        return redirect("dashboard:create_manual_invoice")

    # Create invoice
    invoice = Invoice.objects.create(
        customer=customer,
        invoice_month=month,
        invoice_year=year,
        billing_address=customer.head_office_address or "",
        customer_tax_id=customer.tax_id or "",
        po_numbers=po_numbers,
        subtotal=Decimal('0'),
        vat_amount=Decimal('0'),
        grand_total=Decimal('0'),
        created_by=request.user,
        invoice_type=Invoice.InvoiceType.DETAILED_INVOICE,
    )

    # Create line items
    subtotal = Decimal('0')
    for idx, item_data in enumerate(line_items_data, 1):
        description = item_data.get('description', '')
        quantity = int(item_data.get('quantity', 0))
        unit = item_data.get('unit', 'PCS')
        amount = Decimal(str(item_data.get('amount', 0)))

        InvoiceLineItem.objects.create(
            invoice=invoice,
            delivery_note=None,  # Manual invoice has no delivery note
            description=description,
            quantity=quantity,
            unit=unit,
            amount=amount,
            line_no=idx,
        )

        subtotal += amount

    # Calculate totals
    vat_rate = Decimal('7.00')
    vat_amount = subtotal * (vat_rate / Decimal('100'))
    grand_total = subtotal + vat_amount

    invoice.subtotal = subtotal
    invoice.vat_amount = vat_amount
    invoice.grand_total = grand_total
    invoice.save()

    messages.success(request, f"สร้าง Invoice {invoice.invoice_number} สำเร็จ")
    return redirect("dashboard:invoice_detail", invoice_id=invoice.id)


@login_required
def create_invoice_from_selected_dns(request):
    """Create invoice by selecting specific delivery notes"""
    from .models import Invoice, InvoiceLineItem
    from apps.core.models import Customer
    from django.contrib import messages
    from datetime import date

    if request.method != "POST":
        # Show form to select customer and see their delivery notes
        customer_id = request.GET.get('customer_id')

        customers = Customer.objects.filter(is_active=True).order_by("name")
        delivery_notes = []
        selected_customer = None

        if customer_id:
            selected_customer = get_object_or_404(Customer, pk=customer_id)
            # Get all delivery notes for this customer
            delivery_notes = DeliveryNote.objects.filter(
                store__customer=selected_customer
            ).prefetch_related("items__product").order_by("-created_at")

        # Get current year and month for defaults
        today = date.today()

        context = {
            "customers": customers,
            "delivery_notes": delivery_notes,
            "selected_customer": selected_customer,
            "current_year": today.year,
            "current_month": today.month,
        }
        return render(request, "dashboard/create_invoice_from_selected_dns.html", context)

    # Process form submission
    customer_id = request.POST.get("customer_id")
    year = int(request.POST.get("invoice_year"))
    month = int(request.POST.get("invoice_month"))
    dn_ids = request.POST.getlist("delivery_note_ids")

    if not dn_ids:
        messages.error(request, "กรุณาเลือก Delivery Notes อย่างน้อย 1 รายการ")
        return redirect(f"{reverse('dashboard:create_invoice_from_selected_dns')}?customer_id={customer_id}")

    customer = get_object_or_404(Customer, pk=customer_id)

    # Get selected delivery notes
    delivery_notes = DeliveryNote.objects.filter(
        id__in=dn_ids,
        store__customer=customer
    ).prefetch_related("items__product")

    if not delivery_notes.exists():
        messages.error(request, "ไม่พบ Delivery Notes ที่เลือก")
        return redirect("dashboard:create_invoice_from_selected_dns")

    # Collect all PO numbers from selected DNs
    po_numbers_list = []
    for dn in delivery_notes:
        if dn.po_numbers:
            po_numbers_list.append(dn.po_numbers)
    po_numbers_combined = ", ".join(set(po_numbers_list))  # Remove duplicates

    # Create invoice
    invoice = Invoice.objects.create(
        customer=customer,
        invoice_month=month,
        invoice_year=year,
        billing_address=customer.head_office_address or "",
        customer_tax_id=customer.tax_id or "",
        po_numbers=po_numbers_combined,
        subtotal=Decimal('0'),
        vat_amount=Decimal('0'),
        grand_total=Decimal('0'),
        created_by=request.user,
        invoice_type=Invoice.InvoiceType.DETAILED_INVOICE,
    )

    # Create line items from selected delivery notes
    # Each product in DN becomes a separate line item
    subtotal = Decimal('0')
    line_no = 1

    for dn in delivery_notes:
        # Get all items from this delivery note
        dn_items = dn.items.select_related('product').all()

        for dn_item in dn_items:
            # Use the amount from delivery note item
            item_amount = dn_item.amount

            # Create invoice line item for each product
            InvoiceLineItem.objects.create(
                invoice=invoice,
                delivery_note=dn,
                description=dn_item.product.description,
                quantity=dn_item.quantity,
                unit="PCS",
                amount=item_amount,
                line_no=line_no,
            )

            subtotal += item_amount
            line_no += 1

    # Calculate totals
    vat_rate = Decimal('7.00')
    vat_amount = subtotal * (vat_rate / Decimal('100'))
    grand_total = subtotal + vat_amount

    invoice.subtotal = subtotal
    invoice.vat_amount = vat_amount
    invoice.grand_total = grand_total
    invoice.save()

    messages.success(request, f"สร้าง Invoice {invoice.invoice_number} จาก {delivery_notes.count()} Delivery Notes สำเร็จ")
    return redirect("dashboard:invoice_detail", invoice_id=invoice.id)


@login_required
def quotation_list(request):
    """List all quotations"""
    from .models import Quotation
    from apps.core.models import Customer

    quotations = Quotation.objects.select_related("customer", "created_by").order_by("-created_at")

    # Filter by customer
    customer_filter = request.GET.get('customer')
    if customer_filter:
        quotations = quotations.filter(customer_id=customer_filter)

    # Filter by status
    status_filter = request.GET.get('status')
    if status_filter:
        quotations = quotations.filter(status=status_filter)

    customers = Customer.objects.filter(is_active=True).order_by('name')

    context = {
        "quotations": quotations,
        "customers": customers,
        "selected_customer": customer_filter,
        "selected_status": status_filter,
    }
    return render(request, "dashboard/quotation_list.html", context)


@login_required
def create_quotation(request):
    """Create a new quotation"""
    from .models import Quotation, QuotationLineItem
    from apps.core.models import Customer, Product, CompanyProfile
    from datetime import datetime, timedelta
    from decimal import Decimal

    if request.method == "POST":
        customer_id = request.POST.get("customer")
        customer = get_object_or_404(Customer, pk=customer_id)

        # Create quotation
        quotation = Quotation.objects.create(
            customer=customer,
            billing_address=customer.head_office_address or customer.name,
            customer_tax_id=customer.tax_id,
            contact_person=request.POST.get("contact_person", ""),
            contact_email=request.POST.get("contact_email", ""),
            contact_phone=request.POST.get("contact_phone", ""),
            valid_until=datetime.now().date() + timedelta(days=30),
            payment_terms=request.POST.get("payment_terms", "ระยะเวลา 30 วัน"),
            delivery_terms=request.POST.get("delivery_terms", "ส่งสินค้าภายใน 7 วันทำการ"),
            notes=request.POST.get("notes", ""),
            discount_percent=Decimal(request.POST.get("discount_percent", 0)),
            created_by=request.user,
        )

        # Add line items
        product_ids = request.POST.getlist("product_id")
        quantities = request.POST.getlist("quantity")
        unit_prices = request.POST.getlist("unit_price")
        descriptions = request.POST.getlist("description")
        show_images = request.POST.getlist("show_image")

        for idx, product_id in enumerate(product_ids):
            if product_id:
                product = Product.objects.get(pk=product_id)
                QuotationLineItem.objects.create(
                    quotation=quotation,
                    product=product,
                    description=descriptions[idx] if idx < len(descriptions) else product.description,
                    quantity=int(quantities[idx]) if idx < len(quantities) else 1,
                    unit_price=Decimal(unit_prices[idx]) if idx < len(unit_prices) else Decimal("0"),
                    show_image=str(product_id) in show_images,
                    line_no=idx + 1,
                )

        # Calculate totals
        quotation.calculate_totals()

        return redirect("dashboard:quotation_detail", quotation_id=quotation.id)

    # GET request - show form
    customers = Customer.objects.filter(is_active=True).order_by("name")
    products = Product.objects.filter(is_active=True).order_by("sort_rank", "barcode")

    context = {
        "customers": customers,
        "products": products,
    }
    return render(request, "dashboard/create_quotation.html", context)


@login_required
def quotation_detail(request, quotation_id):
    """View single quotation"""
    from .models import Quotation
    from apps.core.models import CompanyProfile

    quotation = get_object_or_404(
        Quotation.objects.select_related("customer", "created_by")
        .prefetch_related("line_items__product")
        , pk=quotation_id
    )

    # Get company profile
    company = CompanyProfile.get_active()

    context = {
        "quotation": quotation,
        "company": company,
    }
    return render(request, "dashboard/quotation_detail.html", context)


@login_required
def edit_quotation(request, quotation_id):
    """Edit quotation"""
    from .models import Quotation, QuotationLineItem
    from apps.core.models import Product
    from decimal import Decimal

    quotation = get_object_or_404(
        Quotation.objects.select_related("customer")
        .prefetch_related("line_items__product")
        , pk=quotation_id
    )

    if request.method == "POST":
        # Update quotation fields
        quotation.contact_person = request.POST.get("contact_person", "")
        quotation.contact_email = request.POST.get("contact_email", "")
        quotation.contact_phone = request.POST.get("contact_phone", "")
        quotation.payment_terms = request.POST.get("payment_terms", "")
        quotation.delivery_terms = request.POST.get("delivery_terms", "")
        quotation.notes = request.POST.get("notes", "")
        quotation.discount_percent = Decimal(request.POST.get("discount_percent", 0))

        valid_until = request.POST.get("valid_until")
        if valid_until:
            from datetime import datetime
            quotation.valid_until = datetime.strptime(valid_until, "%Y-%m-%d").date()

        quotation.save()

        # Delete existing line items
        quotation.line_items.all().delete()

        # Add new line items
        product_ids = request.POST.getlist("product_id")
        quantities = request.POST.getlist("quantity")
        unit_prices = request.POST.getlist("unit_price")
        descriptions = request.POST.getlist("description")
        show_images = request.POST.getlist("show_image")

        for idx, product_id in enumerate(product_ids):
            if product_id:
                product = Product.objects.get(pk=product_id)
                QuotationLineItem.objects.create(
                    quotation=quotation,
                    product=product,
                    description=descriptions[idx] if idx < len(descriptions) else product.description,
                    quantity=int(quantities[idx]) if idx < len(quantities) else 1,
                    unit_price=Decimal(unit_prices[idx]) if idx < len(unit_prices) else Decimal("0"),
                    show_image=str(product_id) in show_images,
                    line_no=idx + 1,
                )

        # Recalculate totals
        quotation.calculate_totals()

        return redirect("dashboard:quotation_detail", quotation_id=quotation.id)

    # GET request
    products = Product.objects.filter(is_active=True).order_by("sort_rank", "barcode")

    context = {
        "quotation": quotation,
        "products": products,
    }
    return render(request, "dashboard/edit_quotation.html", context)


@login_required
def delete_quotation(request, quotation_id):
    """Delete a quotation"""
    from .models import Quotation

    if request.method != "POST":
        return redirect("dashboard:quotation_list")

    quotation = get_object_or_404(Quotation, pk=quotation_id)
    quotation.delete()

    return redirect("dashboard:quotation_list")


@login_required
def update_quotation_status(request, quotation_id):
    """Update quotation status"""
    from .models import Quotation
    from datetime import datetime

    if request.method != "POST":
        return redirect("dashboard:quotation_detail", quotation_id=quotation_id)

    quotation = get_object_or_404(Quotation, pk=quotation_id)
    new_status = request.POST.get("status")

    if new_status in ["DRAFT", "SENT", "ACCEPTED", "REJECTED"]:
        quotation.status = new_status

        # Set sent_at timestamp when status changes to SENT
        if new_status == "SENT" and not quotation.sent_at:
            quotation.sent_at = datetime.now()

        quotation.save()

    return redirect("dashboard:quotation_detail", quotation_id=quotation_id)


