# smarthome-mcp

MCP server (Streamable HTTP, endpoint `/mcp`) with two tools:
- `mqtt_publish(topic, payload)` - publish a command to your MQTT broker
- `camera_snapshot(stream)` - fetch one JPEG still from the tapo-bridge service

Auth: pure-ASGI middleware requiring `X-API-Key` header or `?api_key=` query param.

## Run

```bash
cp .env.example .env   # fill in MQTT_BROKER, TAPO_BRIDGE_URL, API_KEY
docker build -t smarthome-mcp .
docker run -d --name smarthome-mcp -p 8000:8000 --env-file .env smarthome-mcp
```

Point your MCP client at `http://<server-ip>:8000/mcp` with header `X-API-Key: <key>`.
