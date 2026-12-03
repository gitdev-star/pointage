"""Small HTTP client for calling django_hr (service key auth)."""
import json
import os
import urllib.parse
import urllib.request

HR_URL = (os.environ.get("DJANGO_HR_URL") or os.environ.get("HR_SERVICE_URL") or "http://django-hr:8002").rstrip("/")
KEY = os.environ.get("SERVICE_INTERNAL_KEY", "")


def call(method, path, payload=None, params=None, timeout=10):
    url = HR_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"X-Service-Key": KEY, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())
