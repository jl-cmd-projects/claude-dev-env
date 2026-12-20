# Reach the hub

The hub listens on every interface, so the printed addresses work from a phone on the same Wi-Fi and over Tailscale. When the hub listens beyond this machine and no `--token` or `AGENT_HUB_TOKEN` is set, it makes up a token and prints the address with it. Open that address once: the hub stores the token in a cookie and drops it from the address bar. Scripts send `Authorization: Bearer <token>`. An empty token stops the server. `--host 127.0.0.1` keeps the hub on this machine with no token. Posts need `Content-Type: application/json` and are refused from pages on other sites.
