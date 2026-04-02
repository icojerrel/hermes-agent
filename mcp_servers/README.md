# MCP Servers

Custom MCP servers that extend the Hermes agent with external integrations.

## tradingview_tradovate.py

Combines **TradingView** technical analysis data with **Tradovate** futures order execution.

### Install dependencies

```bash
pip install "hermes-agent[tradingview]"
# or directly:
pip install tradingview-ta fastmcp httpx
```

### Environment variables

| Variable | Required | Description |
|---|---|---|
| `TRADOVATE_USERNAME` | yes | Tradovate login name |
| `TRADOVATE_PASSWORD` | yes | Tradovate password |
| `TRADOVATE_APP_ID` | yes | App name registered at Tradovate developer portal |
| `TRADOVATE_APP_VERSION` | no | App version string (default: `1.0`) |
| `TRADOVATE_CID` | yes | Numeric client ID from Tradovate developer portal |
| `TRADOVATE_SECRET` | yes | Client secret from Tradovate developer portal |
| `TRADOVATE_ENV` | no | `demo` (default) or `live` |
| `TRADOVATE_TIMEOUT` | no | HTTP timeout in seconds (default: `20`) |

### Run the server

```bash
# stdio (default for MCP clients)
fastmcp run mcp_servers/tradingview_tradovate.py:mcp

# HTTP transport
fastmcp run mcp_servers/tradingview_tradovate.py:mcp --transport http --port 8100
```

### Add to Hermes config

In `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  tradingview_tradovate:
    command: "fastmcp"
    args: ["run", "mcp_servers/tradingview_tradovate.py:mcp"]
    env:
      TRADOVATE_USERNAME: "your_username"
      TRADOVATE_PASSWORD: "your_password"
      TRADOVATE_APP_ID: "HermesAgent"
      TRADOVATE_CID: "12345"
      TRADOVATE_SECRET: "your_secret"
      TRADOVATE_ENV: "demo"
```

### Available tools

| Tool | Description |
|---|---|
| `tv_get_analysis` | TradingView TA summary + indicators for one symbol |
| `tv_get_multi_analysis` | TA for multiple symbols in one call |
| `tradovate_get_accounts` | List Tradovate accounts |
| `tradovate_get_account_summary` | Cash balance and margin info |
| `tradovate_get_contracts` | Search futures contracts by symbol |
| `tradovate_get_positions` | Open futures positions |
| `tradovate_get_orders` | Open / recent orders |
| `tradovate_place_order` | Submit Market / Limit / Stop / StopLimit order |
| `tradovate_cancel_order` | Cancel an open order |
| `tradovate_liquidate_position` | Close a position at market |
