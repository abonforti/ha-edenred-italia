"""Constants for the Edenred Italia integration."""

from datetime import timedelta

DOMAIN = "edenred_it"

CONF_REFRESH_TOKEN = "refresh_token"

UPDATE_INTERVAL = timedelta(hours=4)
REQUEST_TIMEOUT = 30

SSO_TOKEN_URL = "https://sso.eu.edenred.io/connect/token"
CLIENT_ID = "0f3ee1562a5244d1b484572c76cd6c40"
PORTAL_URL = "https://beneficiari.edenred.it"
PORTAL_PAGE = "/group/portale-beneficiari"
JSONWS_URL = f"{PORTAL_URL}/api/jsonws/invoke"
JSONWS_PREFIX = "/RIS_Beneficiari-portlet.restinsoap/"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
ACCEPT_LANGUAGE = "it-IT,it;q=0.9"

# Codes of the movements we care about.
ISSUANCE_CODES = frozenset({"01", "03"})
REDEMPTION_CODES = frozenset({"04"})
MOVEMENT_TYPES = "01|03|02|04|20|21|22|23|24"
MOVEMENTS_LOOKBACK_DAYS = 45
REDEMPTION_PREFIX = "Utilizzo BUONI/VOUCHER presso "

# Run in the browser console on the portal: copies the refresh token and removes
# it from the page, so the open portal does not rotate it.
TOKEN_SNIPPET = (
    "(() => { const r = localStorage.refreshToken; "
    "if (!r) return 'No token: reload the portal page while signed in'; "
    "copy(JSON.parse(r).data); localStorage.removeItem('refreshToken'); "
    "return 'Token copied'; })()"
)
