"""mitmproxy addon: turns the raw capture into a REDACTED file safe to paste to Claude.

Usage on the VPS (after the capture):
    mitmdump -nq -r /root/capture/capture.flows -s export_capture.py
Writes /root/capture/capture-redacted.json. Read it before sharing.

Keeps: URLs, methods, header NAMES, JSON structure, session names/times/IDs.
Removes: passwords, tokens, cookies, auth headers, API keys, email/phone/address.
"""
import json
import re

from mitmproxy import http

OUT = "/root/capture/capture-redacted.json"
HOST_HINTS = ("lifetime", "ltf", "lt.life")
SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key", "ocp-apim-subscription-key", "x-ltf-jwe", "x-ltf-ssoid", "x-ltf-profile"}
SECRET_KEYS = re.compile(r"pass|token|secret|jwt|jwe|ssoid|session|cookie|auth|credential|card|ssn|birth|dob", re.I)
PERSONAL_KEYS = re.compile(r"email|phone|mobile|address|street|zip|postal|first.?name|last.?name", re.I)
JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

flows = []


def scrub(v, key=""):
    if isinstance(v, dict):
        return {k: scrub(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [scrub(x, key) for x in v[:25]]  # long schedules: first 25 items show the shape
    if SECRET_KEYS.search(key):
        return f"<REDACTED secret, len={len(str(v))}>"
    if PERSONAL_KEYS.search(key):
        return "<REDACTED personal>"
    if isinstance(v, str):
        return EMAIL.sub("<email>", JWT.sub("<jwt>", v))
    return v


def body(raw: bytes | None):
    if not raw:
        return None
    try:
        return scrub(json.loads(raw))
    except ValueError:
        text = raw.decode("utf-8", "replace")
        if "=" in text and "&" in text:  # form-encoded (often a login form)
            return {k: scrub(v, k) for k, _, v in (p.partition("=") for p in text.split("&"))}
        return EMAIL.sub("<email>", JWT.sub("<jwt>", text[:3000]))


def headers(h):
    return {k: ("<REDACTED>" if k.lower() in SECRET_HEADERS else v) for k, v in h.items()}


def response(flow: http.HTTPFlow):
    if not any(x in flow.request.pretty_host.lower() for x in HOST_HINTS):
        return
    url = re.sub(r"(token|key|sig|code)=[^&]+", r"\1=<REDACTED>", flow.request.pretty_url, flags=re.I)
    flows.append({
        "method": flow.request.method,
        "url": EMAIL.sub("<email>", url),
        "request_headers": headers(flow.request.headers),
        "request_body": body(flow.request.raw_content),
        "status": flow.response.status_code if flow.response else None,
        "response_headers": headers(flow.response.headers) if flow.response else None,
        "response_body": body(flow.response.raw_content) if flow.response else None,
    })


def done():
    with open(OUT, "w") as f:
        json.dump(flows, f, indent=1)
    print(f"Wrote {len(flows)} Life Time requests to {OUT}")
