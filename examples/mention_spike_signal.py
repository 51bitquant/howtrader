"""
Send a signal to the howtrader webhook when mentions of a coin jump.

The mention counts come from the AssetFeed Market Data API
(https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=howtrader). The script asks for 7 days. The data
arrives late, so the newest day can be the day before yesterday: it compares
the latest day that has data with the average of the 6 days before it. If that
day is at least 3 times higher (and has at least 20 mentions), the script posts
one signal to the webhook served by tv_script.py:

    {"tv_id": "...", "action": "mention_spike", "asset": "bitcoin",
     "date": "...", "mentions": ..., "average": ..., "passphrase": "..."}

A mention count says how much a coin is talked about. It is not price data and
it says nothing about direction, so the action is not long/short/exit.

Receive the signal with MentionSpikeAlertStrategy (examples/strategies), which
only writes it to the log. Start tv_script.py from the examples folder so the
strategy is found, then add it in the TradingView window or in
howtrader/tv_strategy_setting.json, with a tv_id of its own:

    {"btc_mention_alert": {"class_name": "MentionSpikeAlertStrategy",
                           "tv_id": "btc_mentions",
                           "vt_symbol": "BTCUSDT.BINANCE",
                           "setting": {}}}

usage (with tv_script.py running, once a day):

    export ASSETFEED_API_KEY=your_key
    export HOWTRADER_PASSPHRASE=passphrase_from_vt_setting_json
    python mention_spike_signal.py bitcoin --tv-id btc_mentions
"""

import argparse
import json
import os
from datetime import date, datetime, timezone
from typing import List, Optional

import requests

API_URL = "https://api.assetfeed.com/api/v2/get_chart_data"
DAYS = 7


def find_spike(series: List[dict], today: date, multiplier: float, min_mentions: int) -> Optional[dict]:
    """
    Check the latest day that has arrived against the 6 days with data before it.
    A day without a value has not arrived, it is not a zero. Today is unfinished.
    """
    arrived = sorted(
        (point["date"], point["value"])
        for point in series
        if point["value"] is not None and point["date"] < str(today)
    )
    if len(arrived) < DAYS:
        print(f"only {len(arrived)} days of data, {DAYS} are needed")
        return None

    day, last = arrived[-1]
    baseline = [value for _, value in arrived[-DAYS:-1]]
    average = sum(baseline) / len(baseline)
    if last < min_mentions or last < multiplier * average:
        return None

    return {"date": day, "mentions": last, "average": round(average, 2)}


def get_mentions(api_key: str, identifier: str) -> List[dict]:
    """daily mention counts of a coin, one point per UTC day."""
    response = requests.get(
        API_URL,
        params={"class": "crypto", "identifier": identifier, "kind": "mentions", "days": DAYS},
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=10,
    )
    body = response.json()
    if not body.get("success"):
        error = body.get("error") or {}
        raise RuntimeError(f"AssetFeed API error {response.status_code}: {error.get('message')}")
    return body["data"]["series"]


def run(argv: Optional[List[str]] = None, today: Optional[date] = None) -> int:
    parser = argparse.ArgumentParser(description="Send a howtrader signal when mentions of a coin jump.")
    parser.add_argument("identifier", help="AssetFeed coin identifier, e.g. bitcoin")
    parser.add_argument("--tv-id", required=True, help="tv_id of the strategy that receives the signal")
    parser.add_argument("--webhook", default="http://127.0.0.1:9999/webhook")
    parser.add_argument("--multiplier", type=float, default=3.0, help="how many times above average (default 3)")
    parser.add_argument("--min-mentions", type=int, default=20, help="ignore days below this count (default 20)")
    args = parser.parse_args(argv)

    api_key = os.environ.get("ASSETFEED_API_KEY")
    if not api_key:
        print("please set the ASSETFEED_API_KEY environment variable")
        return 1

    today = today or datetime.now(timezone.utc).date()

    try:
        spike = find_spike(get_mentions(api_key, args.identifier), today, args.multiplier, args.min_mentions)
        if not spike:
            print(f"no mention spike for {args.identifier}, nothing sent")
            return 0

        signal = {
            "passphrase": os.environ.get("HOWTRADER_PASSPHRASE", "howtrader"),
            "tv_id": args.tv_id,
            "action": "mention_spike",
            "asset": args.identifier,
            **spike,
        }
        result = requests.post(args.webhook, data=json.dumps(signal), timeout=10).json()
    except (requests.RequestException, ValueError, RuntimeError) as error:
        print(error)
        return 1

    print(result)
    return 0 if result.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(run())
