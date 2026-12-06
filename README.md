# smarthome-mcp

MCP server (SSE transport, endpoint `/sse`) with three tools:
- `mqtt_publish(topic, payload)` - publish a command to your MQTT broker
- `camera_snapshot(stream)` - fetch one JPEG still from the tapo-bridge service
- `camera_ptz(direction, duration)` - pan/tilt the camera
- `list_switches()` - list switch devices with states + MQTT command/feedback topics (from dashboard backend)
- `set_switch(device_id, states)` - set a multi-gang switch's full state via the dashboard backend

Auth: pure-ASGI middleware requiring `X-API-Key` header or `?api_key=` query param.

## Run

```bash
cp .env.example .env   # fill in MQTT_BROKER, TAPO_BRIDGE_URL, API_KEY
docker compose up -d --build
```

Point your MCP client at `http://<server-ip>:8000/sse` (SSE transport).
