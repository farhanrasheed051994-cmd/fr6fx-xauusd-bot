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
    live_pulse?: boolean; // opt-in cosmetic tick animation (synthetic movement)
  };
  candles15m: CandleItem[];
  candles5m: CandleItem[];
  captions: CaptionItem[];
}

const SAFE_LEFT = 48;
const SAFE_WIDTH = 984;
const CHART_HEIGHT = 860;
const PLOT_WIDTH = 885;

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

  const container15mRef = useRef<HTMLDivElement>(null);
  const container5mRef = useRef<HTMLDivElement>(null);
  const series15mRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const series5mRef = useRef<ISeriesApi<"Candlestick"> | null>(null);

  const [zoneCoords, setZoneCoords] = useState<Record<string, number | null>>(
    {},
  );

  const [t2 = 4, t3 = 9, t4 = 14, t5 = 18, t6 = 22] = stageTimes;
  const stage = t >= t6 ? 6 : t >= t5 ? 5 : t >= t4 ? 4 : t >= t3 ? 3 : t >= t2 ? 2 : 1;
  const is5mActive = stage >= 5 && candles5m.length > 0;

  const accentColor = session.toLowerCase().includes("london") ? "#f59e0b" : session.toLowerCase().includes("new york") ? "#38bdf8" : (chartFocus?.accent || "#f97316");
  const viewMode = chartFocus?.view_mode || "default";
  // Synthetic price wiggle is OFF by default: the reel must show real prices only.
  const tickPulse = chartFocus?.live_pulse ? Math.sin(frame * 0.24) * 0.28 : 0;
  const askBase = Number(smc.gold_ask ?? smc.live_price); // real MT5 ask, not bid + fake spread
  useEffect(() => {
    const buildChart = (
      el: HTMLDivElement | null,
      barCount: number,
    ): { chart: IChartApi; series: ISeriesApi<"Candlestick"> } | null => {
      if (!el) return null;
      el.innerHTML = "";
      const spacing = barCount <= 35 ? 28 : barCount >= 90 ? 12 : 21;
      const chart = createChart(el, {
        width: SAFE_WIDTH,
        height: CHART_HEIGHT,
        layout: {
          background: { type: ColorType.Solid, color: "#0f1218" },
          textColor: "#e2e8f0",
          fontSize: 22,
        },
        grid: {
          vertLines: { color: "rgba(255, 255, 255, 0.045)" },
          horzLines: { color: "rgba(255, 255, 255, 0.045)" },
        },
        crosshair: { mode: CrosshairMode.Normal },
        rightPriceScale: {
          borderColor: "#334155",
          scaleMargins: { top: 0.09, bottom: 0.07 },
        },
        timeScale: {
          borderColor: "#334155",
          timeVisible: true,
          secondsVisible: false,
          rightOffset: 2,
          barSpacing: spacing,
        },
      });
      const series = chart.addCandlestickSeries({
        upColor: "#089981",
        downColor: "#f23645",
        borderVisible: false,
        wickUpColor: "#089981",
        wickDownColor: "#f23645",
      });
      return { chart, series };
    };

    const c15 = buildChart(container15mRef.current, candles15m.length);
    const c5 = buildChart(container5mRef.current, candles5m.length);

    if (c15) series15mRef.current = c15.series;
    if (c5) series5mRef.current = c5.series;

    return () => {
      c15?.chart.remove();
      c5?.chart.remove();
      series15mRef.current = null;
      series5mRef.current = null;
    };
  }, [viewMode]);

  useEffect(() => {
    const pulseLast = (bars: CandleItem[]) =>
      bars.map((c, idx, arr) => {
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

    if (series15mRef.current && candles15m.length > 0) {
      const visibleCount =
        stage === 1
          ? Math.max(
              candles15m.length -
                6 +
                Math.min(6, Math.floor((t / Math.max(t2, 1)) * 7)),
              14,
            )
          : candles15m.length;
      series15mRef.current.setData(
        pulseLast(candles15m.slice(0, visibleCount)) as any,
      );
    }

    if (series5mRef.current && candles5m.length > 0) {
      series5mRef.current.setData(pulseLast(candles5m) as any);
    }

    const activeSeries = is5mActive
      ? series5mRef.current
      : series15mRef.current;
    if (!activeSeries) return;

    const toY = (price: any) =>
      price != null ? activeSeries.priceToCoordinate(Number(price)) : null;

    setZoneCoords({
      asiaHigh: toY(smc.asia_high),
      asiaLow: toY(smc.asia_low),
      supHigh: toY(smc.supply_high),
      supLow: toY(smc.supply_low),
      demHigh: toY(smc.demand_high),
      demLow: toY(smc.demand_low),
      watchHigh: toY(smc.watch_high),
      watchLow: toY(smc.watch_low),
      eq: toY(smc.equilibrium),
      entry: toY(smc.trade_setup?.entry),
      sl: toY(smc.trade_setup?.sl),
      tp: toY(smc.trade_setup?.tp),
    });
  }, [stage, is5mActive, Math.floor(frame / 2)]);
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
    stage === 6 ? t6 * fps : stage === 5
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

  const introZoom = interpolate(t, [0, 1.5], [0.26, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const baseDrift = introZoom + interpolate(t, [1.5, Math.max(durationSec, 10)], [1.0, 1.05], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const zoomBoost = interpolate(t, [t4 - 0.4, t4 + 0.7], [0, 0.11], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const cameraScale = Number((baseDrift + zoomBoost).toFixed(4));
  const cameraTranslateX = interpolate(
    t,
    [0, t4 - 0.4, t4 + 0.7],
    [0, -10, -56],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    },
  );
  const hookPop = spring({
    frame,
    fps,
    config: { damping: 13, stiffness: 140 },
  });
  const drawSweep = interpolate(wipeProgress, [0, 1], [240, 0]);
  const drawArrow = interpolate(wipeProgress, [0, 1], [320, 0]);

  const cursorX = interpolate(wipeProgress, [0, 1], [180, 860]);
  const cursorY =
    stage >= 6 && zoneCoords.entry != null
      ? zoneCoords.entry
      : stage >= 4 && zoneCoords.watchHigh != null
        ? zoneCoords.watchHigh
        : stage === 3 && zoneCoords.demLow != null
          ? zoneCoords.demLow
          : (zoneCoords.supHigh ?? 340);

  const activeCandles = is5mActive ? candles5m : candles15m;
  const lastCandle = activeCandles[activeCandles.length - 1];
  const calloutBadge = chartFocus?.callout_label || "LIQUIDITY MAP";
  return (
    <AbsoluteFill
      style={{
        background:
          "radial-gradient(circle at 50% 18%, #172033 0%, #0b0e14 65%, #07090d 100%)",
        fontFamily: "sans-serif",
      }}
    >
      <Audio src={staticFile("voiceover.mp3")} loop={false} endAt={Math.max(1, Math.floor((durationSec - 0.28) * fps))} />

      {/* Top Session Pill */}
      <div
        style={{
          position: "absolute",
          top: 166,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          backgroundColor: "rgba(19, 23, 34, 0.92)",
          border: `2px solid ${accentColor}`,
          boxShadow: `0 0 24px ${accentColor}33`,
          borderRadius: 14,
          padding: "11px 22px",
          fontSize: 22,
          fontWeight: 800,
        }}
      >
        <span style={{ color: accentColor }}>
          ● FR6 FX • {session.toUpperCase()} [
          {is5mActive ? "5M EXECUTION" : "15M STRUCTURE"}]
        </span>
        <span style={{ color: "#38bdf8" }}>
          XAUUSD ${(Number(smc.live_price) + tickPulse).toFixed(2)}
        </span>
      </div>

      {/* Bold Hook Headline with Opening Slam */}
      <div
        style={{
          position: "absolute",
          top: 268,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          color: "#ffffff",
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 0.6,
          textShadow: "0 4px 22px rgba(250, 204, 21, 0.32)",
          transform: `scale(${interpolate(hookPop, [0, 1], [1.14, 1.0])})`,
          transformOrigin: "left center",
        }}
      >
        {hookTitle}
      </div>

      {/* Enlarged Mobile TradingView Chart Card */}
      <div
        style={{
          position: "absolute",
          top: 334,
          left: SAFE_LEFT,
          width: SAFE_WIDTH,
          height: CHART_HEIGHT + 46,
          borderRadius: 18,
          border: `2px solid ${accentColor}`,
          boxShadow: "0 18px 48px rgba(0, 0, 0, 0.65)",
          backgroundColor: "#131722",
          overflow: "hidden",
        }}
      >
        {/* TradingView Header Bar */}
        <div
          style={{
            height: 46,
            padding: "0 18px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            borderBottom: "1px solid #2a2e39",
            backgroundColor: "#161b26",
            fontSize: 20,
            fontWeight: 800,
            zIndex: 10,
            position: "relative",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span style={{ color: "#f8fafc" }}>
              Gold Spot / U.S. Dollar • {is5mActive ? "5m" : "15m"} • FR6FX
            </span>
            <span style={{ backgroundColor: "#1e1b24", border: "1px solid #f23645", color: "#fda4af", padding: "2px 8px", borderRadius: 5, fontSize: 15 }}>
              SELL {(Number(smc.live_price) + tickPulse).toFixed(2)}
            </span>
            <span style={{ backgroundColor: "#172033", border: "1px solid #2962ff", color: "#93c5fd", padding: "2px 8px", borderRadius: 5, fontSize: 15 }}>
              BUY {(askBase + tickPulse).toFixed(2)}
            </span>
          </div>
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

        {/* Camera Zoom & Pan Viewport */}
        <div
          style={{
            position: "relative",
            width: SAFE_WIDTH,
            height: CHART_HEIGHT,
            transform: `scale(${cameraScale}) translateX(${cameraTranslateX}px)`,
            transformOrigin: "center center",
          }}
        >
          <div
            ref={container15mRef}
            style={{
              position: "absolute",
              inset: 0,
              opacity: is5mActive ? 0 : 1,
            }}
          />
          <div
            ref={container5mRef}
            style={{
              position: "absolute",
              inset: 0,
              opacity: is5mActive ? 1 : 0,
            }}
          />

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
            <defs>
              <linearGradient id="supGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#f23645" stopOpacity="0.14" />
                <stop offset="100%" stopColor="#f23645" stopOpacity="0.34" />
              </linearGradient>
              <linearGradient id="demGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#089981" stopOpacity="0.14" />
                <stop offset="100%" stopColor="#089981" stopOpacity="0.34" />
              </linearGradient>
              <linearGradient id="watchGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#facc15" stopOpacity="0.18" />
                <stop offset="100%" stopColor="#facc15" stopOpacity="0.36" />
              </linearGradient>
            </defs>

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
                  fontSize={19}
                  fontWeight="bold"
                >
                  ASIA LIQUIDITY (${smc.asia_low}–${smc.asia_high})
                </text>
              </g>
            )}

            {/* LuxAlgo Premium / Strong High Band */}
            {stage >= 2 &&
              zoneCoords.supHigh != null &&
              zoneCoords.supLow != null && (
                <g>
                  <rect
                    x={210}
                    y={Math.min(zoneCoords.supHigh, zoneCoords.supLow)}
                    width={(PLOT_WIDTH - 210) * wipeProgress}
                    height={Math.max(Math.abs(zoneCoords.supLow - zoneCoords.supHigh), 30)}
                    fill="rgba(242, 54, 69, 0.24)"
                    stroke="rgba(242, 54, 69, 0.55)"
                    strokeWidth={1.5}
                  />
                  <text x={540} y={Math.min(zoneCoords.supHigh, zoneCoords.supLow) - 7} textAnchor="middle" fill="#f87171" fontSize={16} fontWeight="bold">
                    Premium
                  </text>
                  <text x={PLOT_WIDTH - 12} y={Math.min(zoneCoords.supHigh, zoneCoords.supLow) - 7} textAnchor="end" fill="#fca5a5" fontSize={16} fontWeight="bold">
                    Strong High (${smc.supply_high})
                  </text>
                </g>
              )}

            {/* LuxAlgo 50% Equilibrium Band */}
            {stage >= 2 && zoneCoords.eq != null && (
              <g>
                <rect
                  x={210}
                  y={zoneCoords.eq - 12}
                  width={(PLOT_WIDTH - 210) * wipeProgress}
                  height={24}
                  fill="rgba(148, 163, 184, 0.16)"
                  stroke="rgba(148, 163, 184, 0.35)"
                  strokeWidth={1}
                />
                <text x={PLOT_WIDTH - 12} y={zoneCoords.eq + 5} textAnchor="end" fill="#94a3b8" fontSize={16} fontWeight="bold">
                  Equilibrium (${smc.equilibrium})
                </text>
              </g>
            )}

            {/* LuxAlgo Discount / Weak Low Band */}
            {stage >= 3 &&
              zoneCoords.demHigh != null &&
              zoneCoords.demLow != null && (
                <g>
                  <rect
                    x={210}
                    y={Math.min(zoneCoords.demHigh, zoneCoords.demLow)}
                    width={(PLOT_WIDTH - 210) * wipeProgress}
                    height={Math.max(Math.abs(zoneCoords.demLow - zoneCoords.demHigh), 30)}
                    fill="rgba(8, 153, 129, 0.24)"
                    stroke="rgba(8, 153, 129, 0.55)"
                    strokeWidth={1.5}
                  />
                  <text x={540} y={Math.max(zoneCoords.demHigh, zoneCoords.demLow) + 20} textAnchor="middle" fill="#34d399" fontSize={16} fontWeight="bold">
                    Discount
                  </text>
                  <text x={PLOT_WIDTH - 12} y={Math.max(zoneCoords.demHigh, zoneCoords.demLow) + 20} textAnchor="end" fill="#6ee7b7" fontSize={16} fontWeight="bold">
                    Weak Low (${smc.demand_low})
                  </text>
                </g>
              )}
            {stage >= 4 &&
              zoneCoords.watchHigh != null &&
              zoneCoords.watchLow != null && (
                <g>
                  <rect
                    x={390}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow)}
                    width={495 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.watchLow - zoneCoords.watchHigh),
                      32,
                    )}
                    fill="url(#watchGrad)"
                    stroke="#facc15"
                    strokeWidth={3}
                  />
                  <text
                    x={402}
                    y={Math.min(zoneCoords.watchHigh, zoneCoords.watchLow) - 8}
                    fill="#fde047"
                    fontSize={19}
                    fontWeight="bold"
                  >
                    🎯 {calloutBadge} (${smc.watch_low}–${smc.watch_high})
                  </text>
                </g>
              )}

            {stage >= 6 &&
              zoneCoords.entry != null &&
              zoneCoords.sl != null &&
              zoneCoords.tp != null && (
                <g>
                  <rect
                    x={645}
                    y={Math.min(zoneCoords.entry, zoneCoords.tp)}
                    width={235 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.tp - zoneCoords.entry),
                      26,
                    )}
                    fill="rgba(8, 153, 129, 0.34)"
                    stroke="#089981"
                    strokeWidth={2}
                  />
                  <rect
                    x={645}
                    y={Math.min(zoneCoords.entry, zoneCoords.sl)}
                    width={235 * wipeProgress}
                    height={Math.max(
                      Math.abs(zoneCoords.sl - zoneCoords.entry),
                      20,
                    )}
                    fill="rgba(242, 54, 69, 0.34)"
                    stroke="#f23645"
                    strokeWidth={2}
                  />
                  <rect
                    x={652}
                    y={zoneCoords.entry - 19}
                    width={220}
                    height={38}
                    rx={9}
                    fill="#0f172a"
                    stroke="#38bdf8"
                    strokeWidth={2.2}
                  />
                  <text
                    x={762}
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

            {/* Hand-Drawn Liquidity Sweep Arc */}
            {stage >= 2 && zoneCoords.asiaHigh != null && zoneCoords.asiaLow != null && (
              <g>
                <path
                  d={
                    smc.trade_setup?.direction === "SHORT"
                      ? `M 160 ${zoneCoords.asiaHigh + 16} Q 290 ${zoneCoords.asiaHigh - 34} 420 ${zoneCoords.asiaHigh + 12}`
                      : `M 160 ${zoneCoords.asiaLow - 16} Q 290 ${zoneCoords.asiaLow + 34} 420 ${zoneCoords.asiaLow - 12}`
                  }
                  fill="none"
                  stroke="#facc15"
                  strokeWidth={3.2}
                  strokeDasharray="240"
                  strokeDashoffset={drawSweep}
                  strokeLinecap="round"
                />
                <text
                  x={290}
                  y={
                    smc.trade_setup?.direction === "SHORT"
                      ? zoneCoords.asiaHigh - 26
                      : zoneCoords.asiaLow + 38
                  }
                  textAnchor="middle"
                  fill="#fde047"
                  fontSize={17}
                  fontWeight="900"
                >
                  LIQUIDITY SWEEP
                </text>
              </g>
            )}

            {/* Hand-Drawn Directional Trade Trajectory Arrow */}
            {stage >= 4 && zoneCoords.entry != null && zoneCoords.tp != null && (
              <g>
                <defs>
                  <marker id="tradeArrow" markerWidth="10" markerHeight="10" refX="7" refY="3.5" orient="auto">
                    <polygon points="0 0, 9 3.5, 0 7" fill="#38bdf8" />
                  </marker>
                </defs>
                <path
                  d={`M 540 ${zoneCoords.entry} Q 610 ${(zoneCoords.entry + zoneCoords.tp) / 2} 660 ${zoneCoords.tp}`}
                  fill="none"
                  stroke="#38bdf8"
                  strokeWidth={3.5}
                  strokeDasharray="320"
                  strokeDashoffset={drawArrow}
                  strokeLinecap="round"
                  markerEnd="url(#tradeArrow)"
                />
              </g>
            )}

            <line
              x1={0}
              y1={cursorY}
              x2={PLOT_WIDTH}
              y2={cursorY}
              stroke="rgba(255,255,255,0.20)"
              strokeDasharray="4 4"
            />
            <line
              x1={cursorX}
              y1={0}
              x2={cursorX}
              y2={CHART_HEIGHT}
              stroke="rgba(255,255,255,0.20)"
              strokeDasharray="4 4"
            />
          </svg>
        </div>

        <div style={{ position: "absolute", bottom: 34, left: 18, color: "rgba(226, 232, 240, 0.65)", fontSize: 18, fontWeight: 800, zIndex: 11, pointerEvents: "none" }}>
          TradingView • LuxAlgo SMC
        </div>

        {/* Human-Edit DXY Correlation Cutaway Pill */}
        {stage >= 2 && stage <= 4 && smc.dxy_bias && !smc.dxy_stale && (
          <div
            style={{
              position: "absolute",
              top: 58,
              right: 112,
              backgroundColor: "rgba(15, 23, 42, 0.92)",
              border: "1.5px solid #38bdf8",
              borderRadius: 10,
              padding: "7px 14px",
              color: "#e0f2fe",
              fontSize: 17,
              fontWeight: 800,
              zIndex: 12,
              boxShadow: "0 6px 18px rgba(0,0,0,0.5)",
            }}
          >
            DXY {smc.dxy_bias}
          </div>
        )}
      </div>

      {/* 3 Institutional Level Cards Row */}
      <div
        style={{
          position: "absolute",
          top: 1254,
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
            top: 1372,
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
              boxShadow: "0 10px 30px rgba(0, 0, 0, 0.75)",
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
              const cleanW = w.word.replace(/[^a-zA-Z0-9]/g, "").toUpperCase();
              const isNumber = /^\d{3,5}$/.test(cleanW);
              const isDanger = /^(CANCELLED|INVALID|STOP|TRAP|SWEPT|BREAKS)$/.test(cleanW);
              const pop = spring({
                frame: frame - w.start * fps,
                fps,
                config: { damping: 13 },
              });
              const wordColor = active
                ? isDanger
                  ? "#fb7185"
                  : isNumber
                    ? "#38bdf8"
                    : "#facc15"
                : isNumber
                  ? "#bae6fd"
                  : "#ffffff";
              return (
                <span
                  key={idx}
                  style={{
                    fontSize: isNumber || isDanger ? 52 : 46,
                    fontWeight: 900,
                    color: wordColor,
                    display: "inline-block",
                    transform: active
                      ? `scale(${1 + pop * 0.08}) rotate(${idx % 2 === 0 ? -1.5 : 1.5}deg)`
                      : "scale(1)",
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
