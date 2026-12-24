from howtrader.app.tradingview.template import TVTemplate


class MentionSpikeAlertStrategy(TVTemplate):
    """提及量激增提醒，只写日志，不下单.

    Write the signal of examples/mention_spike_signal.py to the log.
    It never places an order.
    """

    author: str = "51bitquant"

    def on_init(self) -> None:
        self.write_log("strategy inited")

    def on_signal(self, signal: dict) -> None:
        if signal.get("action") != "mention_spike":
            return

        self.write_log(
            f"mention spike: {signal.get('asset')} had {signal.get('mentions')} mentions "
            f"on {signal.get('date')}, the 6 days before averaged {signal.get('average')}"
        )
