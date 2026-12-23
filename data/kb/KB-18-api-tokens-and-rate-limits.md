---
id: KB-18
title: API tokens and rate limits
topic: technical
synthetic: true
---
## Tokens
Create a token under Settings > Developer. Tokens expire after 365 days and are shown only once. The API is available on Team and Business.
## Rate limits
Each token can make 120 requests per minute. Above that, the API returns status 429 with a Retry-After header; wait that many seconds before trying again.
