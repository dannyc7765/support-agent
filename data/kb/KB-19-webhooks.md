---
id: KB-19
title: Webhooks
topic: technical
synthetic: true
---
## Delivery
Webhooks are sent as POST requests. A failed delivery is retried 6 times over 24 hours, then dropped. Your endpoint must answer within 10 seconds.
## Verify a webhook
Check the X-Brindle-Signature header. It is an HMAC SHA-256 of the raw request body, using the signing secret shown under Settings > Developer > Webhooks.
