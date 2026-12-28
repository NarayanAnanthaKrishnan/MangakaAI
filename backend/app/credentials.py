"""Request-local credentials; never retain credentials in shared state."""
from contextvars import ContextVar
from fastapi import HTTPException
from mage_space import Mage as SDKMage
from .config import REQUIRE_USER_API_KEY
funding_source = ContextVar('funding_source', default=None)
request_key = ContextVar('mage_request_key', default=None)

def require_key():
    if funding_source.get() in {'trial', 'server'}:
        import os
        from .config import MOCK
        key = os.getenv('MAGE_API_KEY') or ('mage_sk_mock_sponsor' if MOCK else None)
        if not key:
            raise HTTPException(503, 'Sponsored tracking is temporarily unavailable.')
        return key
    key = request_key.get()
    if REQUIRE_USER_API_KEY and (not key):
        raise HTTPException(401, {'code': 'mage_key_required', 'message': 'Re-enter your Mage key to resume tracking this job.'})
    return key

def Mage(**kwargs):
    if REQUIRE_USER_API_KEY:
        kwargs.update(api_key=require_key(), base_url='https://api.mage.space')
    return SDKMage(**kwargs)

def identifier():
    import hmac
    from .config import SECRET
    key = require_key()
    return hmac.new(SECRET.encode(), key.encode(), 'sha256').hexdigest() if REQUIRE_USER_API_KEY else None

def check_identifier(saved):
    import hmac
    # Legacy server-funded rows predate credential identifiers. Ownership is
    # checked before this function; new BYOK rows never receive this exemption.
    if funding_source.get() == 'server' and not saved:
        return
    if REQUIRE_USER_API_KEY and (not saved or not hmac.compare_digest(saved, identifier())):
        raise HTTPException(409, {'code': 'mage_key_mismatch', 'message': 'Reconnect the original Mage key to resume this creation.'})

def provider_auth_error(error):
    if funding_source.get() == 'trial' and getattr(error, 'status', None) in {401, 403}:
        raise HTTPException(503, 'Sponsored tracking is temporarily unavailable.') from None
    if REQUIRE_USER_API_KEY and getattr(error, 'status', None) in {401, 403}:
        raise HTTPException(401, {'code': 'mage_key_required', 'message': 'Reconnect your Mage API key to continue.'}) from None
