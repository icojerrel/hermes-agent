"""
TradingView + Tradovate MCP Server

Exposes two groups of tools to the Hermes agent:

TradingView (read-only market data & TA):
  - tv_get_analysis        – technical analysis summary for one symbol
  - tv_get_multi_analysis  – TA for a list of symbols at once

Tradovate (futures brokerage):
  - tradovate_get_accounts        – list accounts
  - tradovate_get_account_summary – cash balance + margin for an account
  - tradovate_get_contracts        – search / look up futures contracts
  - tradovate_get_positions        – open positions
  - tradovate_get_orders           – open / recent orders
  - tradovate_place_order          – submit a new order
  - tradovate_cancel_order         – cancel an existing order
  - tradovate_liquidate_position   – liquidate (close) an open position

Required environment variables
-------------------------------
TRADOVATE_USERNAME
TRADOVATE_PASSWORD
TRADOVATE_APP_ID          – application name registered with Tradovate
TRADOVATE_APP_VERSION     – e.g. "1.0"
TRADOVATE_CID             – numeric client id
TRADOVATE_SECRET          – client secret
TRADOVATE_ENV             – "demo"  (default) or "live"
"""

from __future__ import annotations

import os
import time
import threading
from typing import Any

import httpx
from fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Server instance
# ---------------------------------------------------------------------------

mcp = FastMCP("TradingView + Tradovate")

# ---------------------------------------------------------------------------
# Tradovate helpers
# ---------------------------------------------------------------------------

_ENV = os.getenv("TRADOVATE_ENV", "demo").lower()
_TRADOVATE_BASE = (
    "https://live.tradovateapi.com/v1"
    if _ENV == "live"
    else "https://demo.tradovateapi.com/v1"
)
_TRADOVATE_AUTH_URL = f"{_TRADOVATE_BASE}/auth/accesstokenrequest"
_TRADOVATE_RENEW_URL = f"{_TRADOVATE_BASE}/auth/renewaccesstoken"

_REQUEST_TIMEOUT = float(os.getenv("TRADOVATE_TIMEOUT", "20"))

# Thread-safe token cache
_token_lock = threading.Lock()
_access_token: str | None = None
_token_expiry: float = 0.0  # unix timestamp


def _tradovate_login() -> str:
    """Authenticate with Tradovate and return an access token."""
    global _access_token, _token_expiry

    username = os.environ["TRADOVATE_USERNAME"]
    password = os.environ["TRADOVATE_PASSWORD"]
    app_id = os.environ["TRADOVATE_APP_ID"]
    app_version = os.getenv("TRADOVATE_APP_VERSION", "1.0")
    cid = int(os.environ["TRADOVATE_CID"])
    secret = os.environ["TRADOVATE_SECRET"]

    payload = {
        "name": username,
        "password": password,
        "appId": app_id,
        "appVersion": app_version,
        "cid": cid,
        "sec": secret,
        "deviceId": "hermes-agent",
    }
    with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
        resp = client.post(_TRADOVATE_AUTH_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()

    if "errorText" in data:
        raise RuntimeError(f"Tradovate login failed: {data['errorText']}")

    _access_token = data["accessToken"]
    # expirationTime is an ISO-8601 string; fall back to 55-minute window
    _token_expiry = time.time() + 55 * 60
    return _access_token


def _get_token() -> str:
    """Return a valid access token, refreshing if necessary."""
    with _token_lock:
        if _access_token is None or time.time() >= _token_expiry:
            return _tradovate_login()
        return _access_token


def _tv_headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Authorization": f"Bearer {_get_token()}",
    }


def _tv_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json: Any = None,
) -> Any:
    url = f"{_TRADOVATE_BASE.rstrip('/')}/{path.lstrip('/')}"
    with httpx.Client(timeout=_REQUEST_TIMEOUT, headers=_tv_headers()) as client:
        resp = client.request(method, url, params=params, json=json)
        resp.raise_for_status()
        return resp.json()


# ---------------------------------------------------------------------------
# TradingView tools (via tradingview-ta)
# ---------------------------------------------------------------------------

INTERVALS = {
    "1m": None,
    "5m": None,
    "15m": None,
    "30m": None,
    "1h": None,
    "2h": None,
    "4h": None,
    "1d": None,
    "1W": None,
    "1M": None,
}


def _import_ta():
    try:
        from tradingview_ta import TA_Handler, Interval  # type: ignore
        return TA_Handler, Interval
    except ImportError as exc:
        raise RuntimeError(
            "tradingview-ta is not installed. "
            "Run: pip install tradingview-ta"
        ) from exc


def _interval_const(interval_str: str):
    """Map a human-readable interval string to a tradingview_ta Interval constant."""
    _, Interval = _import_ta()
    mapping = {
        "1m": Interval.INTERVAL_1_MINUTE,
        "5m": Interval.INTERVAL_5_MINUTES,
        "15m": Interval.INTERVAL_15_MINUTES,
        "30m": Interval.INTERVAL_30_MINUTES,
        "1h": Interval.INTERVAL_1_HOUR,
        "2h": Interval.INTERVAL_2_HOURS,
        "4h": Interval.INTERVAL_4_HOURS,
        "1d": Interval.INTERVAL_1_DAY,
        "1W": Interval.INTERVAL_1_WEEK,
        "1M": Interval.INTERVAL_1_MONTH,
    }
    if interval_str not in mapping:
        raise ValueError(
            f"Unknown interval '{interval_str}'. "
            f"Valid options: {list(mapping.keys())}"
        )
    return mapping[interval_str]


@mcp.tool
def tv_get_analysis(
    symbol: str,
    exchange: str = "NASDAQ",
    screener: str = "america",
    interval: str = "1h",
) -> dict[str, Any]:
    """Get TradingView technical analysis for a single symbol.

    Args:
        symbol:   Ticker symbol, e.g. "AAPL", "ES1!", "BTCUSDT"
        exchange: Exchange name as used on TradingView, e.g. "NASDAQ",
                  "CME", "BINANCE"
        screener: TradingView screener region: "america", "crypto",
                  "forex", "cfd", etc.
        interval: Candle interval – one of 1m, 5m, 15m, 30m, 1h, 2h,
                  4h, 1d, 1W, 1M
    """
    TA_Handler, _ = _import_ta()
    handler = TA_Handler(
        symbol=symbol.upper(),
        exchange=exchange.upper(),
        screener=screener.lower(),
        interval=_interval_const(interval),
    )
    analysis = handler.get_analysis()
    return {
        "symbol": symbol,
        "exchange": exchange,
        "screener": screener,
        "interval": interval,
        "summary": analysis.summary,
        "oscillators": analysis.oscillators,
        "moving_averages": analysis.moving_averages,
        "indicators": analysis.indicators,
    }


@mcp.tool
def tv_get_multi_analysis(
    symbols_exchanges: list[dict[str, str]],
    screener: str = "america",
    interval: str = "1h",
) -> list[dict[str, Any]]:
    """Get TradingView technical analysis for multiple symbols at once.

    Args:
        symbols_exchanges: List of {"symbol": "AAPL", "exchange": "NASDAQ"} dicts.
        screener: TradingView screener region (applies to all symbols).
        interval: Candle interval (applies to all symbols).

    Example:
        symbols_exchanges=[
            {"symbol": "ES1!", "exchange": "CME"},
            {"symbol": "NQ1!", "exchange": "CME"},
        ]
    """
    results = []
    for item in symbols_exchanges:
        try:
            result = tv_get_analysis(
                symbol=item["symbol"],
                exchange=item.get("exchange", "NASDAQ"),
                screener=screener,
                interval=interval,
            )
        except Exception as exc:
            result = {
                "symbol": item.get("symbol"),
                "exchange": item.get("exchange"),
                "error": str(exc),
            }
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# Tradovate tools
# ---------------------------------------------------------------------------


@mcp.tool
def tradovate_get_accounts() -> list[dict[str, Any]]:
    """List all Tradovate accounts linked to the authenticated user."""
    return _tv_request("GET", "/account/list")


@mcp.tool
def tradovate_get_account_summary(account_id: int) -> dict[str, Any]:
    """Get cash balance and margin info for a Tradovate account.

    Args:
        account_id: Numeric Tradovate account ID (from tradovate_get_accounts).
    """
    return _tv_request("GET", "/cashBalance/getcashbalancesnapshot", params={"accountId": account_id})


@mcp.tool
def tradovate_get_contracts(
    symbol: str | None = None,
    product_id: int | None = None,
) -> list[dict[str, Any]]:
    """Search for futures contracts on Tradovate.

    Provide either a symbol prefix (e.g. "ES") or a productId.

    Args:
        symbol:     Symbol prefix to search for, e.g. "ES", "NQ", "CL".
        product_id: Numeric Tradovate product ID (alternative to symbol).
    """
    if symbol:
        return _tv_request("GET", "/contract/suggest", params={"t": symbol, "l": 20})
    if product_id:
        return _tv_request("GET", "/contract/ldeps", params={"masterid": product_id})
    return _tv_request("GET", "/contract/list")


@mcp.tool
def tradovate_get_positions(account_id: int | None = None) -> list[dict[str, Any]]:
    """Get open futures positions on Tradovate.

    Args:
        account_id: Filter by account. If omitted, returns all positions.
    """
    if account_id is not None:
        return _tv_request("GET", "/position/ldeps", params={"masterid": account_id})
    return _tv_request("GET", "/position/list")


@mcp.tool
def tradovate_get_orders(account_id: int | None = None) -> list[dict[str, Any]]:
    """Get open or recent orders on Tradovate.

    Args:
        account_id: Filter by account. If omitted, returns all orders.
    """
    if account_id is not None:
        return _tv_request("GET", "/order/ldeps", params={"masterid": account_id})
    return _tv_request("GET", "/order/list")


@mcp.tool
def tradovate_place_order(
    account_id: int,
    symbol: str,
    action: str,
    qty: int,
    order_type: str = "Market",
    price: float | None = None,
    stop_price: float | None = None,
    time_in_force: str = "GTC",
    text: str = "",
) -> dict[str, Any]:
    """Place a futures order on Tradovate.

    Args:
        account_id:    Tradovate account ID.
        symbol:        Contract symbol, e.g. "ESU4", "NQM4".
        action:        "Buy" or "Sell".
        qty:           Number of contracts (positive integer).
        order_type:    "Market", "Limit", "Stop", or "StopLimit".
        price:         Limit price (required for Limit and StopLimit orders).
        stop_price:    Stop price (required for Stop and StopLimit orders).
        time_in_force: "Day", "GTC", "GTD", "IOC", "FOK". Default "GTC".
        text:          Optional order note/label.
    """
    action = action.capitalize()
    if action not in ("Buy", "Sell"):
        raise ValueError("action must be 'Buy' or 'Sell'")

    order_type = order_type.capitalize()
    valid_types = {"Market", "Limit", "Stop", "Stoplimit"}
    if order_type.lower() not in {t.lower() for t in valid_types}:
        raise ValueError(f"order_type must be one of: {list(valid_types)}")

    payload: dict[str, Any] = {
        "accountSpec": "",          # will be resolved server-side via accountId
        "accountId": account_id,
        "action": action,
        "symbol": symbol,
        "orderQty": qty,
        "orderType": order_type,
        "timeInForce": time_in_force,
        "isAutomated": True,
    }
    if price is not None:
        payload["price"] = price
    if stop_price is not None:
        payload["stopPrice"] = stop_price
    if text:
        payload["text"] = text

    return _tv_request("POST", "/order/placeorder", json=payload)


@mcp.tool
def tradovate_cancel_order(order_id: int) -> dict[str, Any]:
    """Cancel an open order on Tradovate.

    Args:
        order_id: Numeric Tradovate order ID.
    """
    return _tv_request("POST", "/order/cancelorder", json={"orderId": order_id})


@mcp.tool
def tradovate_liquidate_position(
    account_id: int,
    contract_id: int,
) -> dict[str, Any]:
    """Liquidate (close) an open position on Tradovate at market.

    Args:
        account_id:  Tradovate account ID.
        contract_id: Tradovate contract ID of the position to close.
    """
    return _tv_request(
        "POST",
        "/order/liquidateposition",
        json={"accountId": account_id, "contractId": contract_id, "admin": False},
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
