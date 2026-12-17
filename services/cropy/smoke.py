"""Container-local checks. No special endpoint or external test credential."""
from http.client import HTTPConnection
import json
import sys
from public_api import HOST, ORIGIN, KEYS, Sessions
from public_api import configured_provider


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
    client = configured_provider()
    print("Provider", client.status())
    client.close()
    if "--health" not in sys.argv:
        sessions = Sessions(bytes.fromhex((KEYS/"signing").read_text().strip()))
        token = sessions.issue("192.0.2.1")["token"]
        # Verify a structured Chat answer through the public adapter. Health
        # checks never contact the provider or spend generation quota.
        code, answer = post({"question": "¿Qué mide HWAM y en qué unidades?",
                             "sdk": "HWAM = Yield at harvest maturity (kg [dm]/ha).",
                             "build": "smoke"}, "Bearer " + token)
        assert code == 200, (code, answer.get("error"))
        response = json.loads(answer["text"])
        assert "kg" in response["text"].lower()
        print("Chat OK")
