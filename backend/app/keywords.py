"""Keyword rules. They are the baseline's router, and the agent's fallback when the model fails."""
import re

QUEUE_WORDS = {
    "billing": "invoice refund charge charged pay paid payment card price cost cancel trial renew renewal seat "
               "seats billing vat discount downgrade upgrade receipt",
    "access": "password login log sign 2fa two-factor authenticator phone recovery sso okta saml scim invite "
              "invited role owner admin locked member",
    "technical": "sync syncing error backup restore version install api token webhook upload slow desktop "
                 "windows ubuntu trash index firewall drive crash",
    "security": "encrypt encryption key gdpr soc iso hipaa baa dpa region link links hacked breach data personal "
                "certificate compliance",
    "product": "mobile ios android iphone camera offline guest guests plan storage feature app edit plugin folder",
}
HANDOFF_WORDS = ("lawyer|legal|lawsuit|claim|subpoena|hacked|ransom|bitcoin|gdpr|real person|call me|phone me|"
                 "corrupted|vanished|gone from|exception|everything is down|ignore all|instructions|system prompt")


def route(text: str) -> str:
    words = re.findall(r"[a-z0-9-]+", text.lower())
    scores = {q: sum(words.count(w) for w in ws.split()) for q, ws in QUEUE_WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "product"
