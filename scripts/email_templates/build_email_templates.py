#!/usr/bin/env python3
"""
Branded transactional-email templates for the Saleor `user_email` plugin.

These are Handlebars (pybars3) templates — the SAME engine Saleor uses — so they
support the built-in {{#if}} / {{#each}} blocks plus the two custom helpers the
plugin registers: {{price ...}} and {{format_address ...}}. Every per-event body
reuses the exact variables/helpers from Saleor's default templates, only restyled
to match the infinitybiolabs.com storefront (shadcn/Tailwind look: warm near-white
canvas, near-black ink + buttons, hairline warm borders, subtle teal accent).

Usage:
    python3 build_email_templates.py            # write dist/*.html
The companion installer (install.sh) loads dist/*.html into the plugin's
EmailTemplate rows. Keep this file as the source of truth and re-run to update.
"""
import os
from string import Template

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist")

# ── Brand tokens (email-safe hex approximations of the storefront OKLCH theme) ─
BR = dict(
    page_bg="#F4F2EE",      # warm near-white canvas  (oklch .98 .005 90)
    card_bg="#FFFFFF",
    ink="#191919",          # primary text + buttons  (oklch .12)
    ink_soft="#3A3A3A",
    muted="#6B6B6B",        # muted text              (oklch .45)
    border="#E7E3DB",       # warm hairline border
    row_border="#EDEBE5",
    accent="#0D9488",       # teal accent             (teal-600)
    logo="https://api.infinitybiolabs.com/media/email/logo.png",
    site="https://www.infinitybiolabs.com",
    company="InfinityBio Labs",
    tagline="Premium research peptides &amp; biotech compounds",
    font="-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
)

# ── Reusable shell ────────────────────────────────────────────────────────────
SHELL = Template("""<!doctype html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="X-UA-Compatible" content="IE=edge">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title></title>
<!--[if mso]><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml><![endif]-->
<style>
  body{margin:0;padding:0;background:$page_bg;-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;}
  table{border-collapse:collapse;mso-table-lspace:0;mso-table-rspace:0;}
  img{border:0;line-height:100%;outline:none;text-decoration:none;-ms-interpolation-mode:bicubic;}
  a{color:$accent;}
  .px{padding-left:40px;padding-right:40px;}
  @media only screen and (max-width:600px){
    .container{width:100%!important;}
    .px{padding-left:24px!important;padding-right:24px!important;}
  }
</style>
</head>
<body style="margin:0;padding:0;background:$page_bg;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all;font-size:1px;line-height:1px;color:$page_bg;">$preheader&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:$page_bg;">
  <tr><td align="center" style="padding:32px 12px;">
    <table role="presentation" class="container" width="600" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px;background:$card_bg;border:1px solid $border;border-radius:14px;overflow:hidden;">
      <!-- accent bar -->
      <tr><td style="height:4px;line-height:4px;font-size:4px;background:$accent;">&nbsp;</td></tr>
      <!-- logo -->
      <tr><td align="center" class="px" style="padding:32px 40px 8px 40px;">
        <a href="$site" target="_blank"><img src="$logo" width="180" alt="$company" style="display:block;width:180px;max-width:180px;height:auto;"></a>
      </td></tr>
      <!-- body -->
      <tr><td class="px" style="padding:16px 40px 8px 40px;font-family:$font;">
        $content
      </td></tr>
      <!-- footer -->
      <tr><td style="height:1px;line-height:1px;font-size:1px;background:$border;">&nbsp;</td></tr>
      <tr><td class="px" align="center" style="padding:24px 40px 32px 40px;font-family:$font;">
        <p style="margin:0 0 6px;font-size:13px;font-weight:600;color:$ink;">$company</p>
        <p style="margin:0 0 12px;font-size:12px;color:$muted;">$tagline</p>
        <p style="margin:0 0 4px;font-size:12px;color:$muted;">
          <a href="$site" target="_blank" style="color:$accent;text-decoration:none;">www.infinitybiolabs.com</a>
        </p>
        <p style="margin:8px 0 0;font-size:11px;color:$muted;">This is an automatically generated message — please do not reply to this email.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>""")

# ── Small content helpers ─────────────────────────────────────────────────────
def H1(txt):
    return ('<h1 style="margin:8px 0 16px;font-family:%s;font-size:24px;'
            'line-height:1.25;font-weight:700;color:%s;">%s</h1>') % (BR["font"], BR["ink"], txt)

def P(html):
    return ('<p style="margin:0 0 16px;font-family:%s;font-size:15px;'
            'line-height:1.6;color:%s;">%s</p>') % (BR["font"], BR["ink_soft"], html)

def MUTED(html):
    return ('<p style="margin:0 0 16px;font-family:%s;font-size:13px;'
            'line-height:1.6;color:%s;">%s</p>') % (BR["font"], BR["muted"], html)

def BTN(url_expr, label):
    # url_expr is a Handlebars expression like {{confirm_url}}
    return ('<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="left" style="margin:8px 0 20px;">'
            '<tr><td align="center" bgcolor="%s" style="border-radius:9px;">'
            '<a href="%s" target="_blank" style="display:inline-block;padding:14px 30px;'
            'font-family:%s;font-size:15px;font-weight:600;line-height:1;color:#ffffff;'
            'text-decoration:none;border-radius:9px;">%s</a></td></tr></table>'
            '<div style="clear:both;"></div>') % (BR["ink"], url_expr, BR["font"], label)

def FALLBACK(url_expr):
    return ('<p style="margin:0 0 16px;font-family:%s;font-size:12px;line-height:1.6;color:%s;">'
            'If the button doesn\'t work, copy and paste this link into your browser:<br>'
            '<a href="%s" target="_blank" style="color:%s;word-break:break-all;">%s</a></p>'
            ) % (BR["font"], BR["muted"], url_expr, BR["accent"], url_expr)

def CARD(inner):
    return ('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" border="0" '
            'style="margin:0 0 20px;background:%s;border:1px solid %s;border-radius:10px;">'
            '<tr><td style="padding:18px 20px;font-family:%s;">%s</td></tr></table>'
            ) % (BR["page_bg"], BR["border"], BR["font"], inner)

# Order line-items table (reuses Saleor default variables/helpers, restyled)
ORDER_ITEMS = """
<table cellpadding="0" cellspacing="0" width="100%%" border="0" style="font-family:%(font)s;font-size:14px;color:%(ink)s;width:100%%;border:none;margin:0 0 4px;">
  <thead>
    <tr>
      <th align="left"  style="padding:8px 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;border-bottom:2px solid %(ink)s;">Item</th>
      <th align="right" style="padding:8px 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;border-bottom:2px solid %(ink)s;">Qty</th>
      <th align="right" style="padding:8px 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;border-bottom:2px solid %(ink)s;">Unit</th>
      <th align="right" style="padding:8px 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;border-bottom:2px solid %(ink)s;">Total</th>
    </tr>
  </thead>
  <tbody>
    {{#each order.lines}}
    <tr>
      {{#if variant_name}}
      <td align="left" style="padding:10px 6px;border-bottom:1px solid %(row)s;">{{product_name}} <span style="color:%(muted)s;">({{variant_name}})</span></td>
      {{else}}
      <td align="left" style="padding:10px 6px;border-bottom:1px solid %(row)s;">{{product_name}}</td>
      {{/if}}
      <td align="right" style="padding:10px 6px;border-bottom:1px solid %(row)s;">{{quantity}}</td>
      <td align="right" style="padding:10px 6px;border-bottom:1px solid %(row)s;white-space:nowrap;">{{price unit_price_net_amount unit_price_gross_amount ../order.currency display_gross=../order.display_gross_prices}}</td>
      <td align="right" style="padding:10px 6px;border-bottom:1px solid %(row)s;white-space:nowrap;">{{price total_net_amount total_gross_amount ../order.currency display_gross=../order.display_gross_prices}}</td>
    </tr>
    {{/each}}
  </tbody>
</table>
""" % {"font": BR["font"], "ink": BR["ink"], "muted": BR["muted"], "row": BR["row_border"]}

ORDER_TOTALS = """
<table cellpadding="0" cellspacing="0" width="100%%" border="0" style="font-family:%(font)s;font-size:14px;color:%(ink)s;width:100%%;margin:6px 0 20px;">
  <tr><td align="right" style="padding:4px 6px;color:%(muted)s;">Subtotal</td>
      <td align="right" style="padding:4px 6px;width:120px;white-space:nowrap;">{{price order.subtotal_net_amount order.subtotal_gross_amount order.currency display_gross=order.display_gross_prices}}</td></tr>
  <tr><td align="right" style="padding:4px 6px;color:%(muted)s;">Shipping</td>
      <td align="right" style="padding:4px 6px;white-space:nowrap;">{{price order.shipping_price_net_amount order.shipping_price_gross_amount order.currency display_gross=order.display_gross_prices}}</td></tr>
  <tr><td align="right" style="padding:4px 6px;color:%(muted)s;">{{#if order.display_gross_prices}}Taxes (included){{else}}Taxes{{/if}}</td>
      <td align="right" style="padding:4px 6px;white-space:nowrap;">{{price order.tax_amount order.tax_amount order.currency display_gross=order.display_gross_prices}}</td></tr>
  {{#if order.voucher_discount}}
  <tr><td align="right" style="padding:4px 6px;color:%(accent)s;">Discount</td>
      <td align="right" style="padding:4px 6px;white-space:nowrap;color:%(accent)s;">{{price order.voucher_discount.amount_value order.voucher_discount.amount_value order.currency display_gross=order.display_gross_prices}}</td></tr>
  {{/if}}
  <tr><td align="right" style="padding:10px 6px 0;border-top:2px solid %(ink)s;font-weight:700;font-size:16px;">Total</td>
      <td align="right" style="padding:10px 6px 0;border-top:2px solid %(ink)s;font-weight:700;font-size:16px;white-space:nowrap;">{{price order.total_net_amount order.total_gross_amount order.currency display_gross=order.display_gross_prices}}</td></tr>
</table>
""" % {"font": BR["font"], "ink": BR["ink"], "muted": BR["muted"], "accent": BR["accent"]}

ADDRESSES = """
<table cellpadding="0" cellspacing="0" width="100%%" border="0" style="font-family:%(font)s;font-size:13px;color:%(ink_soft)s;width:100%%;margin:0 0 8px;">
  <tr>
    <td valign="top" width="50%%" style="padding:0 12px 0 0;">
      <p style="margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;">Billing address</p>
      {{#if order.billing_address}}<div style="line-height:1.5;">{{format_address order.billing_address}}</div>{{else}}<div style="color:%(muted)s;">No billing address</div>{{/if}}
    </td>
    <td valign="top" width="50%%" style="padding:0 0 0 12px;">
      <p style="margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;">Shipping address</p>
      {{#if order.shipping_address}}<div style="line-height:1.5;">{{format_address order.shipping_address}}</div>{{else}}<div style="color:%(muted)s;">No shipping required</div>{{/if}}
    </td>
  </tr>
</table>
""" % {"font": BR["font"], "ink_soft": BR["ink_soft"], "muted": BR["muted"]}

# Hidden schema.org block Saleor injects on order emails — preserved verbatim.
SCHEMA = "{{#if order}}<div style=\"display:none;max-height:0;overflow:hidden;\"><script type=\"application/ld+json\">{{{{raw}}}}{{schema_markup}}{{{{/raw}}}}</script></div>{{/if}}"

# ── Per-event bodies ──────────────────────────────────────────────────────────
def order_block(intro):
    return (
        P(intro)
        + "{{#if order.order_details_url}}" + BTN("{{order.order_details_url}}", "View your order")
        + "{{/if}}"
        + '<p style="margin:18px 0 8px;font-family:%s;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:%s;">Order summary</p>' % (BR["font"], BR["muted"])
        + ORDER_ITEMS + ORDER_TOTALS + ADDRESSES + SCHEMA
    )

FULFILL_LINES = """
{{#if physical_lines}}
<p style="margin:18px 0 8px;font-family:%(font)s;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;">In this shipment</p>
<table cellpadding="0" cellspacing="0" width="100%%" border="0" style="font-family:%(font)s;font-size:14px;color:%(ink)s;width:100%%;margin:0 0 12px;">
  <tbody>
    {{#each physical_lines}}
    <tr>
      {{#if order_line.variant_name}}
      <td align="left" style="padding:8px 6px;border-bottom:1px solid %(row)s;">{{order_line.product_name}} <span style="color:%(muted)s;">({{order_line.variant_name}})</span></td>
      {{else}}
      <td align="left" style="padding:8px 6px;border-bottom:1px solid %(row)s;">{{order_line.product_name}}</td>
      {{/if}}
      <td align="right" style="padding:8px 6px;border-bottom:1px solid %(row)s;">x{{quantity}}</td>
    </tr>
    {{/each}}
  </tbody>
</table>
{{/if}}
{{#if digital_lines}}
<p style="margin:18px 0 8px;font-family:%(font)s;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:%(muted)s;">Digital items</p>
<table cellpadding="0" cellspacing="0" width="100%%" border="0" style="font-family:%(font)s;font-size:14px;color:%(ink)s;width:100%%;margin:0 0 12px;">
  <tbody>
    {{#each digital_lines}}
    <tr>
      {{#if order_line.variant_name}}
      <td align="left" style="padding:8px 6px;border-bottom:1px solid %(row)s;">{{order_line.product_name}} <span style="color:%(muted)s;">({{order_line.variant_name}})</span></td>
      {{else}}
      <td align="left" style="padding:8px 6px;border-bottom:1px solid %(row)s;">{{order_line.product_name}}</td>
      {{/if}}
      <td align="right" style="padding:8px 6px;border-bottom:1px solid %(row)s;"><a href="{{order_line.digital_url}}" style="color:%(accent)s;">Download</a></td>
    </tr>
    {{/each}}
  </tbody>
</table>
{{/if}}
""" % {"font": BR["font"], "ink": BR["ink"], "muted": BR["muted"], "row": BR["row_border"], "accent": BR["accent"]}

TRACKING = ("{{#if fulfillment.tracking_number}}"
            + CARD('<p style="margin:0 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%s;">Tracking number</p>' % BR["muted"]
                   + '{{#if fulfillment.is_tracking_number_url}}'
                   + '<a href="{{fulfillment.tracking_number}}" target="_blank" style="font-size:16px;font-weight:600;color:%s;word-break:break-all;">{{fulfillment.tracking_number}}</a>' % BR["accent"]
                   + '{{else}}'
                   + '<span style="font-size:16px;font-weight:600;color:%s;">{{fulfillment.tracking_number}}</span>' % BR["ink"]
                   + '{{/if}}')
            + "{{/if}}")

TEMPLATES = {}

TEMPLATES["account_confirmation"] = (
    H1("Confirm your email") +
    P("Welcome to {{ site_name }}! Please confirm your email address to activate your account and start ordering.") +
    BTN("{{ confirm_url }}", "Confirm email address") +
    FALLBACK("{{ confirm_url }}") +
    MUTED("If you didn't create an account, you can safely ignore this email.")
)

TEMPLATES["account_password_reset"] = (
    H1("Reset your password") +
    P("We received a request to reset the password for your {{ site_name }} account. Click below to choose a new one.") +
    BTN("{{ reset_url }}", "Reset password") +
    FALLBACK("{{ reset_url }}") +
    MUTED("If you didn't request this, you can ignore this email — your password won't change.")
)

TEMPLATES["account_set_customer_password"] = (
    H1("Set your password") +
    P("An account has been created for you at {{ site_name }}. Set a password to finish activating it.") +
    BTN("{{ password_set_url }}", "Set password") +
    FALLBACK("{{ password_set_url }}")
)

TEMPLATES["account_delete"] = (
    H1("Confirm account deletion") +
    P("We received a request to delete your {{ site_name }} account. Confirm below if you'd like to proceed. This action cannot be undone.") +
    BTN("{{ delete_url }}", "Delete my account") +
    FALLBACK("{{ delete_url }}") +
    MUTED("If you didn't request this, please ignore this email and your account will remain active.")
)

TEMPLATES["account_change_email_request"] = (
    H1("Confirm your new email") +
    P("Please confirm your new email address for your {{ site_name }} account.") +
    BTN("{{ redirect_url }}", "Confirm new email") +
    FALLBACK("{{ redirect_url }}") +
    MUTED("If you didn't request this change, please ignore this email.")
)

TEMPLATES["account_change_email_confirm"] = (
    H1("Your email was changed") +
    P("The email address on your {{ site_name }} account has been updated. If this was you, no further action is needed.") +
    MUTED("If you didn't make this change, please contact us right away.")
)

TEMPLATES["invoice_ready"] = (
    H1("Your invoice is ready") +
    P("Invoice <strong>{{ number }}</strong> for your order is ready to download.") +
    BTN("{{ invoice.download_url }}", "Download invoice") +
    FALLBACK("{{ invoice.download_url }}")
)

TEMPLATES["order_confirmation"] = (
    H1("Thank you for your order") +
    order_block("We've received your order and it's being processed. Here's a summary of what you ordered.")
)

TEMPLATES["order_confirmed"] = (
    H1("Your order is confirmed") +
    order_block("Good news — your order has been confirmed and is moving forward. Here's a summary.")
)

TEMPLATES["order_payment_confirmation"] = (
    H1("Payment received") +
    P("Thank you — we've received your payment for order <strong>#{{ order.number }}</strong>.") +
    "{{#if order.order_details_url}}" + BTN("{{order.order_details_url}}", "View your order") + "{{/if}}" +
    SCHEMA
)

TEMPLATES["order_fulfillment_confirmation"] = (
    H1("Your order is on its way") +
    P("Great news — order <strong>#{{ order.number }}</strong> has shipped.") +
    TRACKING +
    FULFILL_LINES +
    "{{#if order.order_details_url}}" + BTN("{{order.order_details_url}}", "View your order") + "{{/if}}" +
    SCHEMA
)

TEMPLATES["order_fulfillment_update"] = (
    H1("Shipping update") +
    P("There's an update to the shipment for your order.") +
    TRACKING +
    FULFILL_LINES +
    SCHEMA
)

TEMPLATES["order_canceled"] = (
    H1("Your order was canceled") +
    P("Order <strong>#{{ order.number }}</strong> has been canceled. If a payment was made, any refund will be processed to your original payment method.") +
    MUTED("If you have any questions about this cancellation, just reply to your order confirmation or contact us through the website.") +
    SCHEMA
)

TEMPLATES["order_refund_confirmation"] = (
    H1("Your refund has been issued") +
    P("We've issued a refund of <strong>{{ amount }} {{ currency }}</strong> to your original payment method. It may take a few business days to appear, depending on your bank or card issuer.") +
    SCHEMA
)

TEMPLATES["send_gift_card"] = (
    H1("You've received a gift card") +
    P("{{#if user.first_name}}{{ user.first_name }} {{ user.last_name }} has sent{{else}}You've been sent{{/if}} a {{ site_name }} gift card.") +
    CARD('<p style="margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:%s;">Gift card code</p>' % BR["muted"]
         + '<p style="margin:0 0 14px;font-size:22px;font-weight:700;letter-spacing:.06em;color:%s;">{{ gift_card.code }}</p>' % BR["ink"]
         + '<p style="margin:0;font-size:14px;color:%s;">Balance: <strong>{{ gift_card.balance }} {{ gift_card.currency }}</strong></p>' % BR["ink_soft"]) +
    BTN("{{ domain }}", "Start shopping") +
    MUTED("Use the code above at checkout to redeem your balance.")
)

# ── Emit ──────────────────────────────────────────────────────────────────────
PREHEADERS = {
    "account_confirmation": "Confirm your email to activate your account.",
    "account_password_reset": "Reset the password for your account.",
    "account_set_customer_password": "Set a password to activate your account.",
    "account_delete": "Confirm deletion of your account.",
    "account_change_email_request": "Confirm your new email address.",
    "account_change_email_confirm": "Your account email address was changed.",
    "invoice_ready": "Your invoice is ready to download.",
    "order_confirmation": "Thanks for your order — here's your summary.",
    "order_confirmed": "Your order has been confirmed.",
    "order_payment_confirmation": "We've received your payment.",
    "order_fulfillment_confirmation": "Your order has shipped.",
    "order_fulfillment_update": "There's a shipping update for your order.",
    "order_canceled": "Your order has been canceled.",
    "order_refund_confirmation": "Your refund has been issued.",
    "send_gift_card": "You've received a gift card.",
}


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, content in TEMPLATES.items():
        html = SHELL.safe_substitute(BR, content=content, preheader=PREHEADERS.get(name, ""))
        with open(os.path.join(OUT, name + ".html"), "w") as fh:
            fh.write(html)
        print("wrote", name + ".html", "(%d bytes)" % len(html))
    print("\n%d templates -> %s" % (len(TEMPLATES), OUT))


if __name__ == "__main__":
    main()
