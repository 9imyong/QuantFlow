"""Check the local tunnel origin without printing credentials or cookies."""
import base64
import json
import secrets
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path


def fields(path):
    return dict(line.split("=", 1) for line in Path(path).read_text().splitlines()
                if line.strip() and not line.startswith("#"))


host = fields(".env.tunnel")["PUBLIC_HOST"]
origin = "https://" + host
cookies = SimpleCookie()


def check(path, status=200, data=None, **headers):
    conn = HTTPConnection("127.0.0.1", 18486, timeout=5)
    conn.request("POST" if data else "GET", path, json.dumps(data) if data else None,
                 {"Host": host, "Origin": origin, "Content-Type": "application/json",
                  "Cookie": "; ".join(c.key + "=" + c.coded_value for c in cookies.values()), **headers})
    response = conn.getresponse()
    assert response.status == status, (path, response.status)
    for key, value in response.getheaders():
        if key.lower() == "set-cookie":
            assert "secure" in value.lower()
            cookies.load(value)
    body = response.read()
    conn.close()
    return body


check("/", 403, Host="invalid.example")
assert b"<html" in check("/")
csrf = json.loads(check("/api/session"))["csrf"]
creds = fields(".logininfo")
check("/api/login", data={"username": creds["loginid"], "password": creds["passwd"]},
      **{"X-CSRFToken": csrf})
assert json.loads(check("/api/state"))["mode"] == "MOCK"
ws = {"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13",
      "Sec-WebSocket-Key": base64.b64encode(secrets.token_bytes(16)).decode()}
check("/ws/state", 403, Origin="https://invalid.example", **ws)
check("/ws/state", 101, **ws)
print("OK: host, UI, login, secure cookies, MOCK, WebSocket origin and upgrade")
