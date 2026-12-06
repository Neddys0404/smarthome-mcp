import base64
import os
from urllib.parse import parse_qs

import httpx
import paho.mqtt.client as mqtt
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ImageContent, TextContent

# DNS-rebinding protection rejects non-localhost Host headers (421).
# This server is LAN-only and protected by the API key middleware below.
mcp = FastMCP(
    "smarthome",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)

MQTT_BROKER = os.environ["MQTT_BROKER"]
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER") or None
MQTT_PASS = os.environ.get("MQTT_PASS") or None
BRIDGE_URL = os.environ.get("TAPO_BRIDGE_URL", "http://tapo-bridge:8080")
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "http://192.168.0.52:8000")
API_KEY = os.environ["API_KEY"]


def _publish(topic: str, payload: str) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    client.connect(MQTT_BROKER, MQTT_PORT, timeout=5)
    info = client.publish(topic, payload, qos=1)
    info.wait_for_publish()
    client.disconnect()


@mcp.tool()
def mqtt_publish(topic: str, payload: str) -> str:
    """Publish a command to an MQTT topic on the home broker.
    Use for smart home devices, e.g. topic='home/livingroom/light/set'
    payload='{"state": "ON"}'."""
    _publish(topic, payload)
    return f"Published to {topic}: {payload}"


@mcp.tool()
async def camera_snapshot(stream: int = 1) -> list:
    """Get a current still image (JPEG) from the home Tapo CCTV camera.
    stream=1 is high resolution, stream=2 is low resolution."""
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(f"{BRIDGE_URL}/snapshot",
                                params={"stream": stream, "api_key": API_KEY})
    if resp.status_code != 200:
        return [TextContent(type="text", text=f"Camera error {resp.status_code}: {resp.text}")]
    return [
        ImageContent(type="image", data=base64.b64encode(resp.content).decode(),
                     mimeType="image/jpeg"),
        TextContent(type="text", text=f"Snapshot from stream{stream} captured."),
    ]


@mcp.tool()
async def list_switches() -> list:
    """List all smart-home switch devices from the dashboard backend, with
    current states, MQTT command topic and feedback topic. Call this first to
    discover device ids and topics before using mqtt_publish."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{DASHBOARD_URL}/api/devices/topics")
    if resp.status_code != 200:
        return [TextContent(type="text", text=f"Dashboard error {resp.status_code}: {resp.text}")]
    data = resp.json()
    lines = []
    for d in data.get("devices", []):
        names = d.get("switch_names") or []
        states = d.get("states") or []
        sw = ", ".join(
            f"{names[i] if i < len(names) else 'Switch ' + str(i + 1)}: {'ON' if s else 'OFF'}"
            for i, s in enumerate(states))
        lines.append(
            f"- {d.get('name') or d['id']} ({d['id']}) [{d.get('room')}] "
            f"online={d.get('online')} | {sw}\n"
            f"  command topic: {d['command_topic']} (payload: bitmask string, "
            f"rightmost char = switch 1, e.g. '0011' = first two on)\n"
            f"  feedback topic: {d['feedback_topic']} (device heartbeat, e.g. 'online, 0011')")
    return [TextContent(type="text", text="Switch devices:\n" + "\n".join(lines))]


@mcp.tool()
async def set_switch(device_id: str, states: list[bool]) -> list:
    """Set the full state of one multi-gang switch device via the dashboard
    backend (sends ONE MQTT command). states = list of booleans per gang,
    e.g. [true, false, true] = gang1 on, gang2 off, gang3 on.
    Use list_switches first to get valid device ids."""
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(f"{DASHBOARD_URL}/api/devices/{device_id}/switches",
                                 json={"states": states})
    if resp.status_code != 200:
        return [TextContent(type="text", text=f"Failed {resp.status_code}: {resp.text}")]
    d = resp.json()
    names = d.get("switch_names") or []
    sw = ", ".join(f"{names[i] if i < len(names) else 'Switch ' + str(i + 1)}: {'ON' if s else 'OFF'}"
                   for i, s in enumerate(d.get("states", [])))
    return [TextContent(type="text",
                        text=f"Command sent to {d.get('name') or device_id}. Requested state: {sw}. "
                             f"Verify actuation via the feedback topic shown by list_switches "
                             f"(device heartbeat, e.g. 'online, 0011').")]


@mcp.tool()
async def camera_ptz(direction: str, duration: float = 1.0) -> list[TextContent]:
    """Pan/tilt the home CCTV camera. direction: 'up', 'down', 'left' or
    'right'. duration: how many seconds to move (default 1)."""
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{BRIDGE_URL}/ptz",
                                 params={"direction": direction, "duration": duration,
                                         "api_key": API_KEY})
    return [TextContent(type="text", text=f"PTZ {direction}: HTTP {resp.status_code} {resp.text}")]


class AuthMiddleware:
    """Pure ASGI middleware: reject requests without a valid X-API-Key header."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        key = None
        for name, value in (scope.get("headers") or []):
            if name == b"x-api-key":
                key = value.decode()
                break
        if key is None:
            qs = scope.get("query_string", b"").decode()
            key = parse_qs(qs).get("api_key", [None])[0]
        if key != API_KEY:
            body = b'{"error":"unauthorized"}'
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


if __name__ == "__main__":
    import uvicorn

    app = mcp.sse_app()   # Changed from streamable_http_app to sse_app
    app.add_middleware(AuthMiddleware)
    uvicorn.run(app, host="0.0.0.0", port=8000)
