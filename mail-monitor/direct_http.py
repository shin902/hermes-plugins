"""HTTP opener for fixed, trusted endpoints: no proxies, no redirects.

Source: `_shared/direct_http.py`. The file of this name inside a plugin is a copy written
by `_shared/sync.py`; edit the source and run that script, never the copy.
"""

import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Redirect refused')


def direct_opener():
    """An opener that ignores proxy settings and refuses every redirect, so a request
    carrying credentials or private data reaches only the URL it was built for."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
