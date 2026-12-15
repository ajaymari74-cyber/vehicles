"""Server-side GST Invoice PDF generator using ReportLab."""
from io import BytesIO

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.billing.models import Invoice
from apps.catalog.models import ShopSettings


def generate_invoice_pdf_bytes(invoice: Invoice) -> bytes:
    """Render a clean Arul Jothi GST Tax Invoice PDF for an Order/Invoice."""
    order = invoice.order
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    elements = []

    shop = ShopSettings.objects.first()
    shop_name = shop.name if shop else getattr(settings, "SHOP_NAME", "Aruljothi Auto Spares")
    shop_tagline = shop.tagline if shop else "All Bike Spare Parts Under One Roof"
    shop_gstin = (shop.gstin if shop else getattr(settings, "SHOP_GSTIN", "")) or "Pending Confirmation"
    shop_address = (
        shop.address
        if shop
        else getattr(settings, "SHOP_ADDRESS", "Opposite SK Jewellery, 49, TVR Road, Lakshmangudi")
    )
    shop_phone = shop.phone if shop else getattr(settings, "SHOP_PHONE", "7708805630")

    elements.append(Paragraph(f"<b>{shop_name}</b> — TAX INVOICE", styles["Title"]))
    elements.append(
        Paragraph(
            f"{shop_tagline} | GSTIN: {shop_gstin} | Phone: {shop_phone}<br/>{shop_address}",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 6 * mm))

    wa_phone = order.whatsapp_number or order.customer_phone or "-"
    meta_data = [
        ["Invoice No:", invoice.invoice_number, "Order No:", order.order_number],
        ["Date:", invoice.issued_at.strftime("%d %b %Y %H:%M"), "Source:", order.source.upper()],
        ["Customer:", order.customer_name, "WhatsApp:", wa_phone],
        ["Fulfillment:", order.fulfillment_type.title(), "Payment:", order.payment_status.upper()],
    ]
    meta_table = Table(meta_data, colWidths=[28 * mm, 62 * mm, 28 * mm, 62 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F6F8")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D0D5DD")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 6 * mm))

    rows = [["#", "Part / SKU", "HSN", "Qty", "Rate", "GST%", "Tax", "Total"]]
    for idx, item in enumerate(order.items.all(), start=1):
        rows.append(
            [
                str(idx),
                f"{item.part_name_snapshot}\n({item.sku_snapshot})",
                item.hsn_snapshot,
                str(item.quantity),
                f"Rs.{item.unit_price}",
                f"{item.gst_rate}%",
                f"Rs.{item.tax_amount}",
                f"Rs.{item.line_total}",
            ]
        )

    items_table = Table(
        rows,
        colWidths=[10 * mm, 62 * mm, 16 * mm, 12 * mm, 20 * mm, 15 * mm, 20 * mm, 25 * mm],
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#181B20")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D5DD")),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 6 * mm))

    totals = [
        ["Taxable Subtotal:", f"Rs.{order.subtotal}"],
        ["CGST:", f"Rs.{order.cgst_amount}"],
        ["SGST:", f"Rs.{order.sgst_amount}"],
        ["IGST:", f"Rs.{order.igst_amount}"],
        ["Delivery Fee:", f"Rs.{order.delivery_fee}"],
        ["Discount:", f"- Rs.{order.discount_amount}"],
        ["Grand Total:", f"Rs.{order.total_amount}"],
    ]
    totals_table = Table(totals, colWidths=[45 * mm, 35 * mm], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ECEEFF")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D0D5DD")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(totals_table)
    elements.append(Spacer(1, 8 * mm))
    elements.append(
        Paragraph(
            f"Thank you for choosing {shop_name} ({shop_tagline})! Ride Safe... Ride Better...",
            styles["Italic"],
        )
    )

    doc.build(elements)
    return buffer.getvalue()
