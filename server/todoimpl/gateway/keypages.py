"""Where each OmniRoute provider's key comes from (T2639, DOCS-tracking.md, "Getting a key").

kuhy (2026-11-29): the `/gateway` panel took a key but did not say where to get one. Every row now links the
page where that provider makes its keys (`key_page`). A provider not listed here gets a web search for its key
page. A provider that signs in by device code (`DEVICE`) or PKCE (`PKCE`) does not need the paste at all: the
board starts the sign-in, kuhy approves it on the provider's page, and the board saves the key (`signin.py`).

The pages were checked live on 2026-11-29: each one opens, or sends a logged-out browser to its login first.
"""

from __future__ import annotations

from urllib.parse import quote_plus

KEY_PAGES = {
    "agentrouter": "https://agentrouter.org/console/token",
    "agnes": "https://agnes-ai.com",
    "ainative": "https://ainative.studio/dashboard/api-keys",
    "aion": "https://www.aionlabs.ai",
    "api-airforce": "https://api.airforce/dashboard/",
    "bazaarlink": "https://bazaarlink.ai/dashboard/keys",
    "cloudflare-ai": "https://dash.cloudflare.com/profile/api-tokens",
    "freemodel-dev": "https://freemodel.dev/dashboard/keys",
    "gemini": "https://aistudio.google.com/apikey",
    "groq": "https://console.groq.com/keys",
    "inception": "https://platform.inceptionlabs.ai/dashboard/api-keys",
    "kilo-gateway": "https://app.kilo.ai/profile",
    "nvidia": "https://build.nvidia.com/settings/api-keys",
    "openrouter": "https://openrouter.ai/settings/keys",
    "pollinations": "https://enter.pollinations.ai",
    "requesty": "https://app.requesty.ai",
    "routeway": "https://routeway.ai/dashboard/keys",
    "sealion": "https://playground.sea-lion.ai/key-manager",
    "xkiro": "https://xkiro.com/dashboard",
}

# Device-code sign-in: POST here starts one (code, user_code, verificationUrl, expiresIn); GET <here>/<code>
# answers 202 while waiting, 200 {status: approved, token} once approved, 403 denied, 410 expired. The same
# flow and endpoint as OmniRoute's own kilocode OAuth login. The token is saved as kilo-gateway's API key and
# then tested like a pasted one, so a token the gateway refuses shows on the row.
DEVICE = {"kilo-gateway": "https://api.kilo.ai/api/device-auth/codes"}

# Browser sign-in by PKCE (T2640, `pkce.py`): OpenRouter sends the browser back to the board with a code, and
# the board swaps it for a new API key, saved and tested like a pasted one.
PKCE = frozenset({"openrouter"})


def key_page(provider: str) -> str:
    """Return the page where `provider` makes API keys, or a web search for it."""
    return KEY_PAGES.get(provider) or f"https://duckduckgo.com/?q={quote_plus(provider + ' API key')}"


def can_sign_in(provider: str) -> bool:
    """Return whether the board can sign `provider` in by itself (device code or PKCE): no key to paste."""
    return provider in DEVICE or provider in PKCE
