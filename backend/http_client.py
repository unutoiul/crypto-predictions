"""Shared HTTP session for calls to Binance.

Connection problems (a failed DNS lookup, a dropped connection) and rate-limit / gateway
responses are retried a few times with a short back-off instead of surfacing to the UI.
"""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_retry = Retry(
    total=3,
    connect=3,
    read=2,
    backoff_factor=0.6,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=("GET",),
    raise_on_status=False,
)

session = requests.Session()
session.mount("https://", HTTPAdapter(max_retries=_retry, pool_connections=4, pool_maxsize=16))
session.mount("http://", HTTPAdapter(max_retries=_retry))
