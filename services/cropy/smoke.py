"""Container-local checks. No special endpoint or external test credential."""
from http.client import HTTPConnection
import json
import sys
from public_api import HOST, ORIGIN, KEYS, Sessions
from worker import RemoteGPU


def post(body, auth="", path="/v1/chat"):
    conn = HTTPConnection("127.0.0.1", 8080, timeout=110)
    try:
        conn.request("POST", path, json.dumps(body), {
            "Content-Type": "application/json", "Host": HOST, "Origin": ORIGIN,
            "X-Forwarded-Proto": "https", "CF-Connecting-IP": "192.0.2.1",
            "Authorization": auth})
        res = conn.getresponse()
        return res.status, json.loads(res.read())
    finally:
        conn.close()


if __name__ == "__main__":
    assert post({})[0] == 401
    assert post({}, "Bearer invalid")[0] == 401
    state = RemoteGPU().status()
    print("GPU", state)
    if "--health" not in sys.argv:
        sessions = Sessions(bytes.fromhex((KEYS/"signing").read_text().strip()))
        token = sessions.issue("192.0.2.1")["token"]
        code, answer = post({"question": "¿Qué mide HWAM en DSSAT? Respondé en una frase.",
                             "build": "smoke"}, "Bearer " + token)
        assert code == 200 and answer.get("text"), (code, answer.get("error"))
        print("API OK", answer["text"][:260])
