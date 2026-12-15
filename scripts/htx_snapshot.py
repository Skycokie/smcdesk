from src.htx import fetch_klines, fetch_ticker
from src.liquidity import all_liquidity_levels, detect_sweeps
from src.session import to_et
from src.structure import detect_structure, latest_bias
from src.zones import detect_fvgs

PAIRS = [
    "btcusdt",
    "ethusdt",
    "solusdt",
    "xrpusdt",
    "dogeusdt",
    "bnbusdt",
    "adausdt",
    "avaxusdt",
    "linkusdt",
    "suiusdt",
    "ltcusdt",
    "nearusdt",
]


def main() -> None:
    print(
        f"{'PAIR':10} {'PRICE':>12} {'SPREAD':>10} {'BIAS 15m':12} {'LAST SWEEP 5m':28} {'1m ET'}"
    )
    for symbol in PAIRS:
        bars_15 = fetch_klines(symbol, "15Min", 200)
        bars_5 = fetch_klines(symbol, "5Min", 200)
        bars_1 = fetch_klines(symbol, "1Min", 3)
        ticker = fetch_ticker(symbol)
        events, _ = detect_structure(bars_15, fvgs=detect_fvgs(bars_15))
        bias = latest_bias(events)
        price = ticker["close"] if ticker else bars_1[-1].close
        spread = ticker["spread"] if ticker else 0.0
        bias_txt = f"{bias.kind.value} {bias.side.value}" if bias else "none"
        levels = all_liquidity_levels(bars_5, tol=max(price * 0.0003, 1e-8))
        sweeps = detect_sweeps(bars_5, levels, lookback=24)
        sweep_txt = "-"
        if sweeps:
            last = sweeps[-1]
            sweep_txt = (
                f"{last.level.kind} {last.level.source[:12]} "
                f"{to_et(last.timestamp).strftime('%H:%M')}"
            )
        print(
            f"{symbol.upper():10} {price:12.6g} {spread:10.6g} {bias_txt:12} "
            f"{sweep_txt:28} {to_et(bars_1[-1].timestamp).strftime('%H:%M')}"
        )


if __name__ == "__main__":
    main()
