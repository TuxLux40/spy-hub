# API keys (runtime only)

This directory is mounted into the dashboard, tools and GEV containers.
Do not commit anything here except this README.

Typical files (mode 0600):

- `xai.key` — xAI/Grok assistant (or set it under SETTINGS > KEYS)
- `gev.env` — God's Eye View provider keys (`GEV_*`)
- `shodan` / `api_key` — optional, once a Shodan key is available

The dashboard SETTINGS > KEYS page can write these from a phone.
