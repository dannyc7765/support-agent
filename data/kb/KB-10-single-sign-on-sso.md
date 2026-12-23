---
id: KB-10
title: Single sign-on (SSO)
topic: access
synthetic: true
---
## Requirements
SSO uses SAML 2.0 and needs the Business plan. Okta, Microsoft Entra ID and Google Workspace are tested. SCIM user provisioning is not supported.
## Setup
An Owner opens Settings > Security > Single sign-on, uploads the identity provider metadata file and tests one user before choosing Require SSO. Owners can still sign in with a password if the identity provider is down.
