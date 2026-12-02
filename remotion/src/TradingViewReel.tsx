import {
  ColorType,
  createChart,
  CrosshairMode,
  IChartApi,
  ISeriesApi,
} from "lightweight-charts";
import React, { useEffect, useRef, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface CandleItem {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface CaptionItem {
  word: string;
  start: number;
  end: number;
}

export interface ReelProps {
  session: string;
  hookTitle: string;
  durationSec: number;
  stageTimes: number[];
  smc: any;
  chartFocus?: {
    highlight_asia?: boolean;
    highlight_fvg?: boolean;
    show_rr_box?: boolean;
    callout_label?: string;
  };
  candles15m: CandleItem[];
  candles5m: CandleItem[];
  captions: CaptionItem[];
}

// Full-width mobile layout matching reference screenshot (1080x1920):
const SAFE_LEFT = 24;
const SAFE_WIDTH = 1032;
const CHART_HEIGHT = 760;
const PLOT_WIDTH = 945;

export const TradingViewReel: React.FC<ReelProps> = ({
  session,
  hookTitle,
  durationSec,
  stageTimes,
  smc,
  chartFocus,
  candles15m,
  candles5m,
  captions,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const [zoneCoords, setZoneCoords] = useState<Record<string, number | null>>(
    {},
  );

  const [t2 = 6, t3 = 13, t4 = 20, t5 = 25] = stageTimes;
  const stage = t >= t5 ? 5 : t >= t4 ? 4 : t >= t3 ? 3 : t >= t2 ? 2 : 1;

  const tickPulse = Math.sin(frame * 0.22) * 0.32;
  const activeCandles =
    stage >= 5 && candles5m.length > 0 ? candles5m : candles15m;

  useEffect(() => {
    if (!chartContainerRef.current) return;
    chartContainerRef.current.innerHTML = "";

    const chart = createChart(chartContainerRef.current, {
      width: SAFE_WIDTH,
      height: CHART_HEIGHT,
      layout: {
        background: { type: ColorType.Solid, color: "#131722" },
        textColor: "#cbd5e1",
        fontSize: 20,
      },
      grid: {
        vertLines: { color: "#1e222d" },
        horzLines: { color: "#1e222d" },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: {
        borderColor: "#2a2e39",
        scaleMargins: { top: 0.14, bottom: 0.14 },
      },
      timeScale: {
        borderColor: "#2a2e39",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 4,
        barSpacing: 22,
      },
    });
    const series = chart.addCandlestickSeries({
      upColor: "#089981",
      downColor: "#f23645",
      borderVisible: false,
      wickUpColor: "#089981",
      wickDownColor: "#f23645",
    });

    chartRef.current = chart;
    seriesRef.current = series;

    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [stage >= 5]);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series || activeCandles.length === 0) return;

    const visibleCount =
      stage === 1
        ? Math.max(
            activeCandles.length -
              6 +
              Math.min(6, Math.floor((t / Math.max(t2, 1)) * 7)),
            14,
          )
        : activeCandles.length;

    const sliced = activeCandles.slice(0, visibleCount).map((c, idx, arr) => {
      if (idx === arr.length - 1) {
        const pulsedClose = Number((c.close + tickPulse).toFixed(2));
        return {
          ...c,
          close: pulsedClose,
          high: Math.max(c.high, pulsedClose),
          low: Math.min(c.low, pulsedClose),
        };
      }
      return c;
    });

    series.setData(sliced as any);

    const toY = (price: any) =>
      price != null ? series.priceToCoordinate(Number(price)) : null;
    setZoneCoords({
      asiaHigh: toY(smc.asia_high),
      asiaLow: toY(smc.asia_low),
      supHigh: toY(smc.supply_high),
      supLow: toY(smc.supply_low),
      demHigh: toY(smc.demand_high),
      demLow: toY(smc.demand_low),
      watchHigh: toY(smc.watch_high),
      watchLow: toY(smc.watch_low),
      entry: toY(smc.trade_setup?.entry),
      sl: toY(smc.trade_setup?.sl),
      tp: toY(smc.trade_setup?.tp),
    });
  }, [stage, Math.floor(frame / 2)]);

  const stageStartFrame =
    stage === 5
      ? t5 * fps
      : stage === 4
        ? t4 * fps
        : stage === 3
          ? t3 * fps
          : stage === 2
            ? t2 * fps
            : 0;
  const wipeProgress = spring({
    frame: frame - stageStartFrame,
    fps,
    config: { damping: 16, stiffness: 110 },
  });

  const cursorX = interpolate(wipeProgress, [0, 1], [180, 880]);
  const cursorY =
    stage >= 5 && zoneCoords.entry != null
      ? zoneCoords.entry
      : stage >= 4 && zoneCoords.watchHigh != null
        ? zoneCoords.watchHigh
        : stage === 3 && zoneCoords.demLow != null
          ? zoneCoords.demLow
          : (zoneCoords.supHigh ?? 320);

  const sortedCaptions = [...captions].sort((a, b) => a.start - b.start);
  const foundIdx = sortedCaptions.findIndex(
    (c) => t >= c.start && t <= c.end + 0.14,
  );
  const activeChunkIdx = foundIdx >= 0 ? Math.floor(foundIdx / 3) : -1;
  const currentChunk =
    activeChunkIdx >= 0
      ? sortedCaptions.slice(activeChunkIdx * 3, activeChunkIdx * 3 + 3)
      : [];
  const lastCandle = activeCandles[activeCandles.length - 1];
  const calloutBadge = chartFocus?.callout_label || "LIQUIDITY MAP";

  return (
    <AbsoluteFill
      style={{ backgroundColor: "#0b0e14", fontFamily: "sans-serif" }}
    >
      <Audio src={staticFile("voiceover.mp3")} />

      {/* Top Session Pill (sits cleanly below Instagram/YT top bar) */}
      <div
        style={{
          position: "absolute",
          top: 210,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          backgroundColor: "#131722",
          border: "2px solid #2a2e39",
          borderRadius: 12,
          padding: "10px 20px",
          fontSize: 22,
          fontWeight: 800,
        }}
      >
        <span style={{ color: "#f97316" }}>
          ● FR6 FX • {session.toUpperCase()} [{stage >= 5 ? "5M" : "15M"} CHART]
        </span>
        <span style={{ color: "#38bdf8" }}>
          XAUUSD ${(Number(smc.live_price) + tickPulse).toFixed(2)}
        </span>
      </div>

      {/* Bold Hook Headline (matching image_puzAAW.png) */}
      <div
        style={{
          position: "absolute",
          top: 274,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          color: "#ffffff",
          fontSize: 42,
          fontWeight: 900,
          letterSpacing: 0.5,
        }}
      >
        {hookTitle}
      </div>
      {/* Full-Width TradingView Chart Card */}
      <div
        style={{
          position: "absolute",
          top: 334,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          height: CHART_HEIGHT + 46,
          borderRadius: 16,
          border: "2px solid #2a2e39",
          backgroundColor: "#131722",
          overflow: "hidden",
        }}
      >
        <div
          style={{
            height: 46,
            padding: "0 18px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            borderBottom: "1px solid #2a2e39",
            fontSize: 20,
            fontWeight: 800,
          }}
        >
          <span style={{ color: "#d1d4dc" }}>
            🟡 Gold Spot / U.S. Dollar • {stage >= 5 ? "5m" : "15m"} •{" "}
            {smc.bias_label}
          </span>
          {lastCandle && (
            <span
              style={{
                color:
                  lastCandle.close >= lastCandle.open ? "#089981" : "#f23645",
              }}
            >
              O{lastCandle.open.toFixed(1)} H{lastCandle.high.toFixed(1)} L
              {lastCandle.low.toFixed(1)} C
              {(lastCandle.close + tickPulse).toFixed(1)}
            </span>
          )}
        </div>

        <div
          style={{
            position: "relative",
            width: SAFE_WIDTH,
            height: CHART_HEIGHT,
          }}
        >
          <div ref={chartContainerRef} />

          <svg
            width={PLOT_WIDTH}
            height={CHART_HEIGHT}
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              pointerEvents: "none",
              zIndex: 6,
            }}
          >
            {zoneCoords.asiaHigh != null && zoneCoords.asiaLow != null && (
              <g>
                <rect
                  x={36}
                  y={Math.min(zoneCoords.asiaHigh, zoneCoords.asiaLow)}
                  width={390}
                  height={Math.max(
                    Math.abs(zoneCoords.asiaLow - zoneCoords.asiaHigh),
                    18,
                  )}
                  fill="rgba(99, 102, 241, 0.14)"
                  stroke="#818cf8"
                  strokeWidth={2}
                  strokeDasharray="6 4"
                />
                <text
                  x={46}
                  y={Math.min(zoneCoords.asiaHigh, zoneCoords.asiaLow) - 8}
                  fill="#818cf8"
                  fontSize={18}
                  fontWeight="bold"
                >
                  ASIA RANGE (${smc.asia_low}–${smc.asia_high})
                </text>
              </g>
            )}

            {stage >= 2 &&
              zoneCoords.supHigh != null &&
              zoneCoords.supLow != null && (
                <g>
                  <rect
                    x={0}
                    y={Math.min(zoneCoords.supHigh, zoneCoords.supLow)}
                    width={PLOT_WIDTH * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.supLow - zoneCoords.supHigh),
                      24,
                    )}
                    fill="rgba(242, 54, 69, 0.22)"
                    stroke="#f23645"
                    strokeWidth={2}
                  />
                  <text
                    x={18}
                    y={Math.min(zoneCoords.supHigh, zoneCoords.supLow) - 8}
                    fill="#f87171"
                    fontSize={18}
                    fontWeight="bold"
                  >
                    SUPPLY / BSL (${smc.supply_low}–${smc.supply_high})
                  </text>
                </g>
              )}
            {stage >= 3 &&
              zoneCoords.demHigh != null &&
              zoneCoords.demLow != null && (
                <g>
                  <rect
                    x={0}
                    y={Math.min(zoneCoords.demHigh, zoneCoords.demLow)}
                    width={PLOT_WIDTH * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.demLow - zoneCoords.demHigh),
                      24,
                    )}
                    fill="rgba(8, 153, 129, 0.22)"
                    stroke="#089981"
                    strokeWidth={2}
                  />
                  <text
                    x={18}
                    y={Math.max(zoneCoords.demHigh, zoneCoords.demLow) + 22}
                    fill="#34d399"
                    fontSize={18}
                    fontWeight="bold"
                  >
                    DEMAND / SSL (${smc.demand_low}–${smc.demand_high})
                  </text>
                </g>
              )}

            {stage >= 4 &&
              zoneCoords.watchHigh != null &&
              zoneCoords.watchLow != null && (
                <g>
                  <rect
                    x={440}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow)}
                    width={505 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.watchLow - zoneCoords.watchHigh),
                      28,
                    )}
                    fill="rgba(250, 204, 21, 0.24)"
                    stroke="#facc15"
                    strokeWidth={2.5}
                  />
                  <text
                    x={455}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow) - 8}
                    fill="#facc15"
                    fontSize={18}
                    fontWeight="bold"
                  >
                    🎯 {calloutBadge} (${smc.watch_low}–${smc.watch_high})
                  </text>
                </g>
              )}

            {stage >= 5 &&
              zoneCoords.entry != null &&
              zoneCoords.sl != null &&
              zoneCoords.tp != null && (
                <g>
                  <rect
                    x={720}
                    y={Math.min(zoneCoords.entry, zoneCoords.tp)}
                    width={220 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.tp - zoneCoords.entry),
                      24,
                    )}
                    fill="rgba(8, 153, 129, 0.30)"
                    stroke="#089981"
                    strokeWidth={2}
                  />
                  <rect
                    x={720}
                    y={Math.min(zoneCoords.entry, zoneCoords.sl)}
                    width={220 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.sl - zoneCoords.entry),
                      18,
                    )}
                    fill="rgba(242, 54, 69, 0.30)"
                    stroke="#f23645"
                    strokeWidth={2}
                  />
                  <rect
                    x={725}
                    y={zoneCoords.entry - 17}
                    width={210}
                    height={34}
                    rx={8}
                    fill="#1e293b"
                    stroke="#38bdf8"
                    strokeWidth={2}
                  />
                  <text
                    x={830}
                    y={zoneCoords.entry + 6}
                    textAnchor="middle"
                    fill="#ffffff"
                    fontSize={17}
                    fontWeight="bold"
                  >
                    {smc.trade_setup?.direction} • 1:{smc.trade_setup?.rr} R:R
                  </text>
                </g>
              )}

            <line
              x1={0}
              y1={cursorY}
              x2={PLOT_WIDTH}
              y2={cursorY}
              stroke="rgba(255,255,255,0.22)"
              strokeDasharray="4 4"
            />
            <line
              x1={cursorX}
              y1={0}
              x2={cursorX}
              y2={CHART_HEIGHT}
              stroke="rgba(255,255,255,0.22)"
              strokeDasharray="4 4"
            />
            <polygon
              points={`${cursorX},${cursorY} ${cursorX},${cursorY + 26} ${cursorX + 8},${cursorY + 20} ${cursorX + 18},${cursorY + 18}`}
              fill="#ffffff"
              stroke="#0b0e14"
              strokeWidth={2}
            />
          </svg>
        </div>
      </div>

      {/* 3 Institutional Level Cards Row */}
      <div
        style={{
          position: "absolute",
          top: 1156,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          display: "grid",
          gridTemplateColumns: "1fr 1fr 1fr",
          gap: 14,
        }}
      >
        <div
          style={{
            backgroundColor: "#1f1318",
            border: "2px solid #f23645",
            borderRadius: 14,
            padding: "12px 16px",
          }}
        >
          <div style={{ color: "#fca5a5", fontSize: 16, fontWeight: 800 }}>
            SUPPLY RESISTANCE
          </div>
          <div
            style={{
              color: "#ffffff",
              fontSize: 24,
              fontWeight: 900,
              marginTop: 4,
            }}
          >
            ${smc.supply_low}–${smc.supply_high}
          </div>
        </div>
        <div
          style={{
            backgroundColor: "#1e1b11",
            border: "2px solid #facc15",
            borderRadius: 14,
            padding: "12px 16px",
          }}
        >
          <div style={{ color: "#fde047", fontSize: 16, fontWeight: 800 }}>
            PRIMARY WATCH ZONE
          </div>
          <div
            style={{
              color: "#ffffff",
              fontSize: 24,
              fontWeight: 900,
              marginTop: 4,
            }}
          >
            ${smc.watch_low}–${smc.watch_high}
          </div>
        </div>
        <div
          style={{
            backgroundColor: "#0f1f1c",
            border: "2px solid #089981",
            borderRadius: 14,
            padding: "12px 16px",
          }}
        >
          <div style={{ color: "#6ee7b7", fontSize: 16, fontWeight: 800 }}>
            DEMAND SUPPORT
          </div>
          <div
            style={{
              color: "#ffffff",
              fontSize: 24,
              fontWeight: 900,
              marginTop: 4,
            }}
          >
            ${smc.demand_low}–${smc.demand_high}
          </div>
        </div>
      </div>

      {/* Bold Yellow Subtitles Below Cards */}
      {currentChunk.length > 0 && (
        <div
          style={{
            position: "absolute",
            top: 1272,
            left: SAFE_LEFT,
            width: SAFE_WIDTH,
            display: "flex",
            justifyContent: "center",
            zIndex: 15,
          }}
        >
          <div
            style={{
              backgroundColor: "rgba(10, 14, 23, 0.96)",
              border: "3px solid #facc15",
              borderRadius: 18,
              padding: "14px 28px",
              display: "flex",
              gap: 16,
              flexWrap: "wrap",
              justifyContent: "center",
            }}
          >
            {currentChunk.map((w, idx) => {
              const active = t >= w.start && t <= w.end + 0.12;
              const pop = spring({
                frame: frame - w.start * fps,
                fps,
                config: { damping: 14 },
              });
              return (
                <span
                  key={idx}
                  style={{
                    fontSize: 48,
                    fontWeight: 900,
                    color: active ? "#facc15" : "#ffffff",
                    transform: active ? `scale(${1 + pop * 0.06})` : "scale(1)",
                  }}
                >
                  {w.word.toUpperCase()}
                </span>
              );
            })}
          </div>
        </div>
      )}
    </AbsoluteFill>
  );
};
