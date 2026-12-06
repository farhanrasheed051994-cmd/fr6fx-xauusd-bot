import {
  ColorType,
  createChart,
  CrosshairMode,
  IChartApi,
  ISeriesApi,
} from "lightweight-charts";
import React, { useEffect, useMemo, useRef, useState } from "react";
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
    view_mode?: string;
    accent?: string;
  };
  candles15m: CandleItem[];
  candles5m: CandleItem[];
  captions: CaptionItem[];
}

const SAFE_LEFT = 48;
const SAFE_WIDTH = 984;
const CHART_HEIGHT = 940;
const PLOT_WIDTH = 885;

export const TradingViewReel: React.FC<ReelProps> = ({
  session,
  hookTitle,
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

  const [t2 = 4, t3 = 9, t4 = 15, t5 = 20] = stageTimes;
  const stage = t >= t5 ? 5 : t >= t4 ? 4 : t >= t3 ? 3 : t >= t2 ? 2 : 1;

  const accentColor = chartFocus?.accent || "#f97316";
  const viewMode = chartFocus?.view_mode || "default";
  const tickPulse = Math.sin(frame * 0.24) * 0.28;
  const activeCandles =
    stage >= 5 && candles5m.length > 0 ? candles5m : candles15m;

  useEffect(() => {
    if (!chartContainerRef.current) return;
    chartContainerRef.current.innerHTML = "";

    const dynamicBarSpacing =
      activeCandles.length <= 35 ? 26 : activeCandles.length >= 90 ? 11 : 19;

    const chart = createChart(chartContainerRef.current, {
      width: SAFE_WIDTH,
      height: CHART_HEIGHT,
      layout: {
        background: { type: ColorType.Solid, color: "#131722" },
        textColor: "#e2e8f0",
        fontSize: 23,
      },
      grid: {
        vertLines: { color: "#1e222d" },
        horzLines: { color: "#1e222d" },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: {
        borderColor: "#334155",
        scaleMargins: { top: 0.08, bottom: 0.06 },
      },
      timeScale: {
        borderColor: "#334155",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 3,
        barSpacing: dynamicBarSpacing,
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
  }, [stage >= 5, viewMode]);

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
  const captionChunks = useMemo(() => {
    const sorted = [...captions].sort((a, b) => a.start - b.start);
    const chunks: CaptionItem[][] = [];
    let current: CaptionItem[] = [];
    for (let i = 0; i < sorted.length; i++) {
      const item = sorted[i];
      current.push(item);
      const isPrice = /^\$?\d{3,5}$/.test(item.word);
      const nextIsRangeWord =
        i + 1 < sorted.length && /^(to|and|-)$/i.test(sorted[i + 1].word);
      if (current.length >= 3 && !(isPrice && nextIsRangeWord)) {
        chunks.push(current);
        current = [];
      }
    }
    if (current.length > 0) chunks.push(current);
    return chunks;
  }, [captions]);

  const currentChunk =
    captionChunks.find(
      (ch) => t >= ch[0].start - 0.05 && t <= ch[ch.length - 1].end + 0.14,
    ) || [];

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
    config: { damping: 16, stiffness: 115 },
  });

  const cursorX = interpolate(wipeProgress, [0, 1], [180, 860]);
  const cursorY =
    stage >= 5 && zoneCoords.entry != null
      ? zoneCoords.entry
      : stage >= 4 && zoneCoords.watchHigh != null
        ? zoneCoords.watchHigh
        : stage === 3 && zoneCoords.demLow != null
          ? zoneCoords.demLow
          : (zoneCoords.supHigh ?? 340);

  const lastCandle = activeCandles[activeCandles.length - 1];
  const calloutBadge = chartFocus?.callout_label || "LIQUIDITY MAP";

  return (
    <AbsoluteFill
      style={{ backgroundColor: "#0b0e14", fontFamily: "sans-serif" }}
    >
      <Audio src={staticFile("voiceover.mp3")} />

      {/* Top Session Pill */}
      <div
        style={{
          position: "absolute",
          top: 170,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          backgroundColor: "#131722",
          border: `2px solid ${accentColor}`,
          borderRadius: 12,
          padding: "10px 20px",
          fontSize: 22,
          fontWeight: 800,
        }}
      >
        <span style={{ color: accentColor }}>
          ● FR6 FX • {session.toUpperCase()} [{stage >= 5 ? "5M" : "15M"}]
        </span>
        <span style={{ color: "#38bdf8" }}>
          XAUUSD ${(Number(smc.live_price) + tickPulse).toFixed(2)}
        </span>
      </div>

      {/* Bold Hook Headline */}
      <div
        style={{
          position: "absolute",
          top: 232,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          color: "#ffffff",
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 0.5,
        }}
      >
        {hookTitle}
      </div>

      {/* Enlarged Mobile TradingView Chart Card */}
      <div
        style={{
          position: "absolute",
          top: 294,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          height: CHART_HEIGHT + 46,
          borderRadius: 16,
          border: `2px solid ${accentColor}`,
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
          <span style={{ color: "#e2e8f0" }}>
            🟡 XAUUSD • {stage >= 5 ? "5m" : "15m"} • {smc.bias_label}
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
                  x={28}
                  y={Math.min(zoneCoords.asiaHigh, zoneCoords.asiaLow)}
                  width={390}
                  height={Math.max(
                    Math.abs(zoneCoords.asiaLow - zoneCoords.asiaHigh),
                    20,
                  )}
                  fill="rgba(99, 102, 241, 0.14)"
                  stroke="#818cf8"
                  strokeWidth={2}
                  strokeDasharray="6 4"
                />
                <text
                  x={38}
                  y={Math.min(zoneCoords.asiaHigh, zoneCoords.asiaLow) - 8}
                  fill="#a5b4fc"
                  fontSize={20}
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
                      26,
                    )}
                    fill="rgba(242, 54, 69, 0.24)"
                    stroke="#f23645"
                    strokeWidth={2.5}
                  />
                  <text
                    x={16}
                    y={Math.min(zoneCoords.supHigh, zoneCoords.supLow) - 8}
                    fill="#fca5a5"
                    fontSize={20}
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
                      26,
                    )}
                    fill="rgba(8, 153, 129, 0.24)"
                    stroke="#089981"
                    strokeWidth={2.5}
                  />
                  <text
                    x={16}
                    y={Math.max(zoneCoords.demHigh, zoneCoords.demLow) + 24}
                    fill="#6ee7b7"
                    fontSize={20}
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
                    x={410}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow)}
                    width={475 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.watchLow - zoneCoords.watchHigh),
                      30,
                    )}
                    fill="rgba(250, 204, 21, 0.26)"
                    stroke="#facc15"
                    strokeWidth={3}
                  />
                  <text
                    x={422}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow) - 8}
                    fill="#fde047"
                    fontSize={20}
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
                    x={660}
                    y={Math.min(zoneCoords.entry, zoneCoords.tp)}
                    width={220 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.tp - zoneCoords.entry),
                      24,
                    )}
                    fill="rgba(8, 153, 129, 0.32)"
                    stroke="#089981"
                    strokeWidth={2}
                  />
                  <rect
                    x={660}
                    y={Math.min(zoneCoords.entry, zoneCoords.sl)}
                    width={220 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.sl - zoneCoords.entry),
                      18,
                    )}
                    fill="rgba(242, 54, 69, 0.32)"
                    stroke="#f23645"
                    strokeWidth={2}
                  />
                  <rect
                    x={665}
                    y={zoneCoords.entry - 18}
                    width={210}
                    height={36}
                    rx={8}
                    fill="#1e293b"
                    stroke="#38bdf8"
                    strokeWidth={2}
                  />
                  <text
                    x={770}
                    y={zoneCoords.entry + 6}
                    textAnchor="middle"
                    fill="#ffffff"
                    fontSize={18}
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
          </svg>
        </div>
      </div>

      {/* 3 Institutional Level Cards Row */}
      <div
        style={{
          position: "absolute",
          top: 1298,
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
              fontSize: 25,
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
              fontSize: 25,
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
              fontSize: 25,
              fontWeight: 900,
              marginTop: 4,
            }}
          >
            ${smc.demand_low}–${smc.demand_high}
          </div>
        </div>
      </div>

      {/* Bold Yellow Subtitles Safely Above Shorts Bottom UI */}
      {currentChunk.length > 0 && (
        <div
          style={{
            position: "absolute",
            top: 1412,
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
