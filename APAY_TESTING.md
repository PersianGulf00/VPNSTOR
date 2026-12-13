# APay checkout and automatic provisioning

The bundled installer now includes an APay checkout flow in the Node.js API. It is disabled until the merchant token and HTTPS callback URL are configured on the server. The webhook secret is optional when the APay create response includes a payment ID; the backend can poll the authenticated verify endpoint. The browser never receives the merchant token or webhook secret.

## Configure on the server

1. Revoke any APay bearer token that has been shared in chat, logs, or source code. Create a fresh token in APay. Do not send the new token to anyone or commit it.
2. A webhook secret is optional in the current integration. If APay does not show one, leave it blank: the API will poll the authenticated verify endpoint instead. For polling, APay's create response must contain the payment `id`.
3. Edit the server environment file locally:

   ```bash
   sudoedit /opt/vortexnet/server/.env
   ```

   Set these values (use the actual secret values locally, not in chat):

   ```dotenv
   APAY_TOKEN=replace-with-fresh-token
   APAY_WEBHOOK_SECRET=replace-with-webhook-secret-or-leave-blank
   APAY_CALLBACK_URL=https://vortexnett.shop/api/apay/webhook
   ```

   Keep the file private (`chmod 600`). Restart the API so systemd reloads the environment:

   ```bash
   sudo chmod 600 /opt/vortexnet/server/.env
   sudo systemctl restart norkhiz-api
   sudo systemctl status norkhiz-api --no-pager
   ```

4. Configure the same callback URL in APay's merchant panel if the dashboard requires it. The site must be reachable over HTTPS.

## What the code checks

- Shop prices are in toman; the API sends `price * 10` as rial.
- The create-payment response must include an HTTPS `pay_url` on `apaygate.shop` (or one of its subdomains) and an integer `pay_amount`.
- If a webhook secret is configured, the callback is checked against the exact raw body and `X-APay-Timestamp` using HMAC-SHA256 and constant-time signature comparison. Without a secret, webhook contents are ignored; the backend polls APay's authenticated verify endpoint every minute and after customer return.
- The API calls `POST /api/v1/payments/:id/verify`. It requires `verified: true` and a verified `payment.pay_amount` or `payment.amount` (or the corresponding top-level field) equal to the saved `pay_amount`. A mismatch or missing amount fails closed: the order is not provisioned.
- Only after verification does the backend provision the Pasarguard user and mark the order approved. Returning to `return_url` alone never approves an order.

The provider's exact create/verify response shapes were not independently confirmed. For polling, the create response must include the payment ID. If APay returns the verified amount under a different field, the handler intentionally refuses fulfillment; obtain a sanitized successful verify response from APay and adapt the validator before a live sale.

## Test safely

Use APay's official sandbox/test mode if available. Otherwise make a low-value test payment you are willing to spend. Confirm all three outcomes:

1. Checkout redirects to APay.
2. With a webhook secret configured, a bad signature is rejected. Without one, the webhook body is ignored and the server polls APay directly. An unpaid or mismatched verification never activates the order.
3. A successful server-side verification activates the order and creates the service once; a signed webhook, when configured, can trigger the same process immediately.

Do not use the APay phone/SMS-forwarder APK for this flow. It is not needed for gateway verification and SMS access can expose bank OTPs. The gateway webhook plus server-side verification is the payment confirmation mechanism.
