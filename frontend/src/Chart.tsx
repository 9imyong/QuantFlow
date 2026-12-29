import { useEffect, useRef } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  ColorType,
} from "lightweight-charts";
import type { Stock } from "./domain";
export function Chart({
  stock,
  light,
  label = "샘플 1분봉과 거래량",
}: {
  stock: Pick<Stock, "bars">;
  light: boolean;
  label?: string;
}) {
  const node = useRef<HTMLDivElement>(null);
  const bars = stock.bars;
  const renderBars = useRef<(rows: Stock["bars"]) => void>(() => {});
  useEffect(() => {
    const grid = { color: light ? "#e8edf3" : "#202a38" };
    const chart = createChart(node.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#8493a9",
      },
      grid: { vertLines: grid, horzLines: grid },
      timeScale: { timeVisible: true, secondsVisible: false },
      localization: {
        priceFormatter: (n: number) => n.toLocaleString("ko-KR"),
      },
    });
    const upColor = "#ff6175",
      downColor = "#549eff";
    const candles = chart.addSeries(CandlestickSeries, {
      upColor,
      downColor,
      wickUpColor: upColor,
      wickDownColor: downColor,
      borderVisible: false,
    });
    candles
      .priceScale()
      .applyOptions({ scaleMargins: { top: 0.08, bottom: 0.26 } });

    const volume = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceLineVisible: false,
      lastValueVisible: false,
    });
    volume
      .priceScale()
      .applyOptions({ scaleMargins: { top: 0.81, bottom: 0 } });
    renderBars.current = (bars) => {
      candles.setData(bars);
      volume.setData(
        bars.map((b) => ({
          time: b.time,
          value: b.volume,
          color: (b.close >= b.open ? upColor : downColor) + "70",
        })),
      );
    };
    renderBars.current(stock.bars);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [light]);
  useEffect(() => renderBars.current(bars), [bars]);
  return <div ref={node} className="h-[320px] min-w-0" aria-label={label} />;
}
