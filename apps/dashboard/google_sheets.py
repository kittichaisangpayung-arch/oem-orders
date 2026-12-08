"""
Google Sheets integration for exporting delivery note sales data
"""
import os
from datetime import datetime
from decimal import Decimal

from google.oauth2 import service_account
from googleapiclient.discovery import build

# Spreadsheet ID from URL
SPREADSHEET_ID = "1ZO1EV2SSWl4RaxckqieZ7vFX_3k2Ef5qTHon0Ftt4EM"
SHEET_NAME = "รายรับ"


def get_sheets_service():
    """Get Google Sheets API service using credentials.json"""
    # Path to credentials file
    credentials_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "credentials.json")

    # Scopes needed for Sheets API
    SCOPES = ['https://www.googleapis.com/auth/spreadsheets']

    credentials = service_account.Credentials.from_service_account_file(
        credentials_path, scopes=SCOPES
    )

    service = build('sheets', 'v4', credentials=credentials)
    return service


def export_delivery_notes_to_sheets(batch):
    """
    Export delivery note sales data for each store in a batch to Google Sheets.

    Args:
        batch: PurchaseOrderBatch instance

    Returns:
        dict with success status and message
    """
    from apps.dashboard.models import DeliveryNote

    # Get all confirmed/delivered delivery notes for this batch
    delivery_notes = DeliveryNote.objects.filter(
        batch=batch,
        status__in=[DeliveryNote.Status.CONFIRMED, DeliveryNote.Status.DELIVERED]
    ).select_related('store', 'store__customer').order_by('store__name')

    if not delivery_notes.exists():
        return {
            'success': False,
            'message': 'ไม่มี Delivery Note ที่ Confirm แล้วใน batch นี้'
        }

    # Prepare data rows
    rows = []
    today = datetime.now().strftime("%d/%m/%Y")

    for dn in delivery_notes:
        row = [
            today,  # วันที่
            dn.store.customer.name,  # ลูกค้า
            dn.store.name,  # สาขา
            dn.dn_number,  # เลขที่ DN
            float(dn.subtotal),  # ยอดก่อน VAT
            float(dn.vat_amount),  # VAT 7%
            float(dn.grand_total),  # ยอดรวม
        ]
        rows.append(row)

    # Send to Google Sheets
    try:
        service = get_sheets_service()
        sheet = service.spreadsheets()

        # Append data to sheet
        body = {
            'values': rows
        }

        result = sheet.values().append(
            spreadsheetId=SPREADSHEET_ID,
            range=f"{SHEET_NAME}!A:G",  # Adjust columns as needed
            valueInputOption='USER_ENTERED',
            insertDataOption='INSERT_ROWS',
            body=body
        ).execute()

        return {
            'success': True,
            'message': f'ส่งยอดขาย {len(rows)} สาขาไปยัง Google Sheets เรียบร้อยแล้ว',
            'rows_added': len(rows)
        }

    except Exception as e:
        return {
            'success': False,
            'message': f'เกิดข้อผิดพลาด: {str(e)}'
        }
