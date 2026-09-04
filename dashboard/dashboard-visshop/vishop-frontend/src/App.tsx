import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  PieChart, Pie, Cell, ResponsiveContainer, Tooltip as ReTooltip,
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip as BarTooltip
} from "recharts";
import { AlertTriangle, Bell, Gauge, Image as ImageIcon, Package, Rows3, Settings, Upload, Search, CheckCircle2, Trash2, Check, Video, Camera, Link2 } from "lucide-react";

/* Brand palette */
const BRAND = {
  primaryDark:   "#5025d1",
  primary:       "#673de6",
  indigo:        "#6366F1",
  azure:         "#357df9",
  azureDark:     "#265ab2",
  danger:        "#fc5185",
  dangerDark:    "#d63163",
  grayBg:        "#f2f3f6",
  warning:       "#f59e0b",
  alert:         "#ef4444",
};

/* Types */
type Stats  = { totalShelves: number; totalProducts: number; fillPct: number; emptyPct: number };
type Shelf  = { id: string; totalProducts: number; gaps?: number; emptyPct: number; status: "OK"|"Warning"|"Alert"; isFilled?: boolean };
type DetectionBox = { x1: number; y1: number; x2: number; y2: number };
type Detections = { shelves: DetectionBox[]; products: DetectionBox[]; emptySpaces: DetectionBox[] };
type AnalysisStatus = "ready" | "running" | "paused" | "completed" | "error";
type AnalysisEvent = { time: number; hasEmptySpace: boolean; emptyPct: number };

type AlertT = {
  id: string;
  createdAt: string;
  severity: "warning" | "alert";
  shelfId: string;
  emptyPct: number;
  gaps: number;
  products: number;
  message: string;
  imageUrl?: string;
  sentToTelegram?: boolean;
  read?: boolean;
};

type Config = {
  alerts_enabled: boolean;            // legacy
  save_alerts?: boolean;              // store alerts in dashboard
  retention_days?: number;

  telegram_chat_id: string;
  manager_id: string;
  whatsapp_manager_phone?: string;
  notification_cooldown_seconds?: number;
  warn_empty_pct: number;
  warn_min_products: number;
  alert_empty_pct: number;
  alert_min_products: number;

  empty_conf: number | string;
  product_conf: number | string;
  shelf_conf: number | string;

  draw_shelf_boxes?: boolean;
  draw_empty_boxes?: boolean;
  draw_boxes?: boolean;               // legacy fallback

  store_name: string;
  timezone: string;
};

const numberFmt  = (n?: number) => (typeof n === "number" ? n.toLocaleString() : "—");
const percentFmt = (p?: number) => (typeof p === "number" ? `${p.toFixed(1)}%` : "—");

/* Donut */
function OverallDonutBrand({
  fillPct,
  emptyPct,
  title = "Shelf Fill Rate",
  subtitle = "Overall image (Filled vs Empty)",
}: {
  fillPct: number; emptyPct: number; title?: string; subtitle?: string;
}) {
  const data = [
    { name: "Filled", value: Math.max(0, Math.min(100, fillPct)) },
    { name: "Empty",  value: Math.max(0, Math.min(100, emptyPct)) },
  ];

  return (
      <div className="rounded-2xl border border-zinc-200 bg-white p-6 shadow-sm transition duration-200 hover:shadow-md">
      <div className="mb-1 text-lg font-semibold">{title}</div>
      <div className="mb-4 text-sm text-zinc-500">{subtitle}</div>

      <div className="relative mx-auto h-[360px] w-full">
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <div className="text-5xl font-extrabold tracking-tight text-zinc-900">
            {fillPct.toFixed(1)}%
          </div>
          <div className="mt-1 text-xs uppercase tracking-wide text-zinc-500">Filled</div>
        </div>

        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <defs>
              <linearGradient id="gradFilled" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%"  stopColor={BRAND.indigo} />
                <stop offset="100%" stopColor={BRAND.azure} />
              </linearGradient>
              <linearGradient id="gradEmpty" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%"  stopColor={BRAND.danger} />
                <stop offset="100%" stopColor={BRAND.dangerDark} />
              </linearGradient>
            </defs>

            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius={92}
              outerRadius={124}
              startAngle={90}
              endAngle={-270}
              paddingAngle={2}
              stroke="transparent"
              style={{ filter: "drop-shadow(0 2px 10px rgba(0,0,0,.08))" }}
              isAnimationActive
            >
              <Cell fill="url(#gradFilled)" />
              <Cell fill="url(#gradEmpty)" />
            </Pie>

            <ReTooltip
              formatter={(v: any, n: any) => [`${Number(v).toFixed(1)}%`, n]}
              contentStyle={{
                borderRadius: 12,
                border: "1px solid rgba(0,0,0,.08)",
                boxShadow: "0 8px 24px rgba(0,0,0,.08)",
              }}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-3 flex items-center justify-center gap-8 text-sm">
        <div className="flex items-center gap-2">
          <span className="inline-block h-2.5 w-2.5 rounded-full"
            style={{ background: `linear-gradient(45deg, ${BRAND.indigo}, ${BRAND.azure})` }} />
          <span className="text-zinc-600">Filled</span>
          <span className="font-semibold text-zinc-900">({fillPct.toFixed(1)}%)</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-block h-2.5 w-2.5 rounded-full"
            style={{ background: `linear-gradient(45deg, ${BRAND.danger}, ${BRAND.dangerDark})` }} />
          <span className="text-zinc-600">Empty</span>
          <span className="font-semibold text-zinc-900">({emptyPct.toFixed(1)}%)</span>
        </div>
      </div>
    </div>
  );
}

/* Stat card */
function StatCard({ title, value, icon }: { title: string; value: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="group col-span-12 rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm transition duration-200 hover:-translate-y-0.5 hover:shadow-md sm:col-span-6 lg:col-span-3">
      <div className="flex items-center justify-between">
        <div className="text-sm font-medium text-zinc-500">{title}</div>
        <div className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-indigo-600 to-blue-500 text-white shadow-sm">{icon}</div>
      </div>
      <div className="mt-3 text-2xl font-bold tracking-tight text-zinc-900">{value}</div>
      <div className="mt-2 h-1 w-10 rounded-full bg-gradient-to-r from-indigo-500 to-blue-400" />
    </div>
  );
}

/* Dashboard Overview Panel */
function DashboardOverview({ alerts, shelves, stats }: { alerts: AlertT[]; shelves: Shelf[]; stats: Stats | null }) {
  const todayAlerts = alerts.filter(a => {
    const alertDate = new Date(a.createdAt);
    const today = new Date();
    return alertDate.toDateString() === today.toDateString();
  }).length;
  
  const problematicShelves = shelves.filter(s => s.status !== "OK").length;
  const statusCounts = {
    OK: shelves.filter(s => s.status === "OK").length,
    Warning: shelves.filter(s => s.status === "Warning").length,
    Alert: shelves.filter(s => s.status === "Alert").length,
  };
  const avgFillRate = stats?.fillPct ?? 0;
  
  const healthColor = avgFillRate >= 80 ? "text-emerald-600" : avgFillRate >= 60 ? "text-amber-600" : "text-rose-600";
  const healthBg = avgFillRate >= 80 ? "bg-emerald-50" : avgFillRate >= 60 ? "bg-amber-50" : "bg-rose-50";
  
  return (
    <div className="col-span-12 rounded-2xl border border-zinc-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="h-4 w-1 rounded-full bg-gradient-to-b from-indigo-600 to-blue-500" />
          <div className="text-lg font-semibold">Dashboard Overview</div>
        </div>
        <div className="rounded-full bg-zinc-100 px-3 py-1 text-xs font-medium text-zinc-500">Last 24 hours</div>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-xl border border-zinc-100 bg-gradient-to-br from-white to-zinc-50 p-4 shadow-sm">
          <div className="text-xs font-medium text-zinc-500">Today's Alerts</div>
          <div className="mt-1 text-2xl font-bold text-zinc-900">{todayAlerts}</div>
          <div className="mt-1 text-xs text-zinc-400">Total alerts today</div>
        </div>

        <div className="rounded-xl border border-zinc-100 bg-gradient-to-br from-white to-zinc-50 p-4 shadow-sm">
          <div className="text-xs font-medium text-zinc-500">Problematic Shelves</div>
          <div className="mt-1 text-2xl font-bold text-zinc-900">{problematicShelves}/{shelves.length}</div>
          <div className="mt-1 text-xs text-zinc-400">Shelves needing attention</div>
        </div>

        <div className={`rounded-xl ${healthBg} border border-zinc-100 p-4 shadow-sm`}>
          <div className="text-xs font-medium text-zinc-500">Average Fill Rate</div>
          <div className={`mt-1 text-2xl font-bold ${healthColor}`}>{avgFillRate.toFixed(1)}%</div>
          <div className="mt-1 text-xs text-zinc-400">Overall shelf health</div>
        </div>

        <div className="rounded-xl border border-zinc-100 bg-gradient-to-br from-white to-zinc-50 p-4 shadow-sm">
          <div className="text-xs font-medium text-zinc-500">Total Products</div>
          <div className="mt-1 text-2xl font-bold text-zinc-900">{stats?.totalProducts ?? 0}</div>
          <div className="mt-1 text-xs text-zinc-400">Products detected</div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-3 border-t border-zinc-100 pt-4">
        <div className="rounded-xl bg-emerald-50 px-3 py-2">
          <div className="text-xs font-medium text-emerald-700">OK shelves</div>
          <div className="mt-1 text-xl font-bold text-emerald-800">{statusCounts.OK}</div>
        </div>
        <div className="rounded-xl bg-amber-50 px-3 py-2">
          <div className="text-xs font-medium text-amber-700">Warnings</div>
          <div className="mt-1 text-xl font-bold text-amber-800">{statusCounts.Warning}</div>
        </div>
        <div className="rounded-xl bg-rose-50 px-3 py-2">
          <div className="text-xs font-medium text-rose-700">Alerts</div>
          <div className="mt-1 text-xl font-bold text-rose-800">{statusCounts.Alert}</div>
        </div>
      </div>
    </div>
  );
}

/* Top bar */
function TopBar() {
  return (
    <div className="rounded-3xl border border-zinc-200 bg-white/80 px-4 py-3 shadow-md backdrop-blur">
      <div className="flex items-center justify-between gap-4">
        <div className="flex w-full max-w-[520px] items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-50 px-3 py-2 shadow-sm transition focus-within:border-indigo-400 focus-within:ring-2 focus-within:ring-indigo-100">
          <Search className="h-4 w-4 text-zinc-400" aria-hidden="true" />
          <input aria-label="Search dashboard" placeholder="Search..." className="flex-1 bg-transparent text-sm outline-none placeholder:text-zinc-400" />
        </div>
        <div className="flex items-center gap-3">
          <button aria-label="Notifications" className="relative grid h-10 w-10 place-items-center rounded-xl border border-zinc-200 bg-white text-zinc-600 shadow-sm transition hover:bg-zinc-50 hover:text-indigo-600 hover:shadow focus:outline-none focus:ring-2 focus:ring-indigo-200">
            <Bell className="h-5 w-5" />
          </button>
          <div className="hidden items-center gap-3 rounded-xl border border-zinc-200 bg-white px-3 py-1.5 shadow-sm sm:flex">
            <div className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-indigo-600 to-blue-500 text-xs font-bold text-white">VS</div>
            <div className="leading-tight">
              <div className="text-sm font-semibold text-zinc-800">Store Manager</div>
              <div className="flex items-center gap-1 text-[11px] font-medium text-emerald-600">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Online
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* Alert badge style */
function severityBadge(s: AlertT["severity"]) {
  if (s === "alert") return "rounded-full bg-rose-500/15 px-2 py-0.5 text-rose-600";
  return "rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-600";
}

export default function App() {
  const [loading, setLoading] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedVideoFile, setSelectedVideoFile] = useState<File | null>(null);
  const [sourceType, setSourceType] = useState<"image" | "video" | "camera">("image");
  const [sourceUrl, setSourceUrl] = useState("");
  const [liveMode, setLiveMode] = useState(false);
  const liveTimerRef = useRef<number | null>(null);
  const analysisAbortRef = useRef<AbortController | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [videoPreviewUrl, setVideoPreviewUrl] = useState<string>();
  const [videoPlaying, setVideoPlaying] = useState(false);
  const [videoDuration, setVideoDuration] = useState(0);
  const [videoCurrentTime, setVideoCurrentTime] = useState(0);
  const [analysisEvents, setAnalysisEvents] = useState<AnalysisEvent[]>([]);
  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatus>("ready");
  const [analyzedFrames, setAnalyzedFrames] = useState(0);
  const [lastAnalyzedAt, setLastAnalyzedAt] = useState<string>();

  const [imageUrl, setImageUrl] = useState<string>();
  const [detections, setDetections] = useState<Detections>({ shelves: [], products: [], emptySpaces: [] });
  const [stats, setStats] = useState<Stats | null>(null);
  const [shelves, setShelves] = useState<Shelf[]>([]);
  const [shelfStatusFilter, setShelfStatusFilter] = useState<"all" | Shelf["status"]>("all");
  const [alerts, setAlerts] = useState<AlertT[]>([]);
  const [alertsOpen, setAlertsOpen] = useState(false);

  const [settingsOpen, setSettingsOpen] = useState(false);
  const [cfg, setCfg] = useState<Config | null>(null);
  const [savingCfg, setSavingCfg] = useState(false);
  const [configMessage, setConfigMessage] = useState<string | null>(null);

  const asStr = (v: any) => (v === null || v === undefined ? "" : String(v));

  // allow partial decimals while typing
  const setNum = (key: keyof Config, raw: string) => {
    const s = raw;
    const n = s.replace(",", ".");
    const ok = n === "" || /^(\d+(\.\d*)?|\.\d*)$/.test(n);
    if (ok) setCfg((c) => (c ? { ...c, [key]: s } : c));
  };

  // numeric normalize on save
  const toNum = (v: any, fallback: number) => {
    const s = String(v ?? "").replace(",", ".");
    const num = parseFloat(s);
    return Number.isFinite(num) ? num : fallback;
  };

  /* Alerts API helpers */
  const applyRetention = (arr: AlertT[]) => {
    const days = cfg?.retention_days ?? 0;
    if (!days || days <= 0) return arr;
    const cutoff = Date.now() - days * 24 * 60 * 60 * 1000;
    return arr.filter(a => new Date(a.createdAt).getTime() >= cutoff);
  };

  const listAlerts = async () => {
    try {
      const r = await fetch("/api/alerts/");
      if (!r.ok) return;
      const data: AlertT[] = await r.json();
      setAlerts(applyRetention(Array.isArray(data) ? data : []));
    } catch {}
  };

  const markAllReadAPI = async () => {
    try { await fetch("/api/alerts/mark_all", { method: "POST" }); } catch {}
  };
  const markOneReadAPI = async (id: string) => {
    try {
      await fetch("/api/alerts/mark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id })
      });
    } catch {}
  };
  const deleteOneAPI = async (id: string) => {
    try { await fetch(`/api/alerts/${id}`, { method: "DELETE" }); } catch {}
  };
  const clearAllAPI = async () => {
    try {
      const response = await fetch("/api/alerts/", { method: "DELETE" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setAlerts([]);
    } catch (error) {
      console.error("Failed to clear alerts:", error);
      await listAlerts();
    }
  };

  useEffect(() => { listAlerts(); }, []);
  useEffect(() => { setAlerts(prev => applyRetention(prev)); }, [cfg?.retention_days]);

  const loadCfg = async () => {
    try {
      const r = await fetch("/api/settings/");
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const data: Config = await r.json();
      const norm: Config = {
        ...data,
        save_alerts: (data as any).save_alerts ?? data.alerts_enabled ?? true,
        retention_days: typeof (data as any).retention_days === "number" ? (data as any).retention_days : 7,
        manager_id: (data as any).manager_id ?? "",
        whatsapp_manager_phone: (data as any).whatsapp_manager_phone ?? "",
        notification_cooldown_seconds: Number((data as any).notification_cooldown_seconds ?? 90),
        empty_conf: asStr((data as any).empty_conf),
        product_conf: asStr((data as any).product_conf),
        shelf_conf: asStr((data as any).shelf_conf),
        draw_shelf_boxes:
          (data as any).draw_shelf_boxes ?? (data as any).draw_boxes ?? true,
        draw_empty_boxes:
          (data as any).draw_empty_boxes ?? (data as any).draw_boxes ?? true,
      };
      setCfg(norm);
    } catch (e) {
      console.error("Failed to load settings:", e);
      alert("Failed to load settings.");
    }
  };

  const saveCfg = async () => {
    if (!cfg) return;
    const phoneDigits = String(cfg.whatsapp_manager_phone ?? "").replace(/\D/g, "");
    const localPhone = phoneDigits.startsWith("216") ? phoneDigits.slice(3) : phoneDigits;
    if (localPhone.length !== 8) {
      setConfigMessage("Enter a valid Tunisian manager phone number with 8 digits.");
      return;
    }

    setSavingCfg(true);
    setConfigMessage(null);
    try {
      const body = {
        alerts_enabled: cfg.alerts_enabled,
        save_alerts: !!cfg.save_alerts,
        retention_days: Number(cfg.retention_days) || 0,

        telegram_chat_id: cfg.telegram_chat_id,
        manager_id: cfg.manager_id,
        whatsapp_manager_phone: cfg.whatsapp_manager_phone ?? "",
        notification_cooldown_seconds: Number(cfg.notification_cooldown_seconds ?? 90),
        warn_empty_pct: cfg.warn_empty_pct,
        warn_min_products: cfg.warn_min_products,
        alert_empty_pct: cfg.alert_empty_pct,
        alert_min_products: cfg.alert_min_products,

        empty_conf:  toNum(cfg.empty_conf,  0.3),
        product_conf: toNum(cfg.product_conf, 0.25),
        shelf_conf:   toNum(cfg.shelf_conf,   0.25),

        draw_shelf_boxes: !!cfg.draw_shelf_boxes,
        draw_empty_boxes: !!cfg.draw_empty_boxes,
        draw_boxes: !!(cfg.draw_shelf_boxes || cfg.draw_empty_boxes),

        store_name: cfg.store_name,
        timezone: cfg.timezone,
      };

      const r = await fetch("/api/settings/", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setConfigMessage("Settings saved successfully.");
    } catch (e) {
      console.error(e);
      setConfigMessage("Settings could not be saved. Check the backend and try again.");
    } finally {
      setSavingCfg(false);
    }
  };

  const stockBars = useMemo(
    () => shelves.map(s => ({
      name: s.id,
      Filled: Math.max(0, 100 - (s.emptyPct ?? 0)),
      Empty:  Math.max(0, (s.emptyPct ?? 0)),
    })),
    [shelves]
  );

  const filteredShelves = useMemo(
    () => shelfStatusFilter === "all"
      ? shelves
      : shelves.filter(shelf => shelf.status === shelfStatusFilter),
    [shelves, shelfStatusFilter]
  );

  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (sourceType === "image") {
      setLiveMode(false);
    } else {
      setLiveMode(true);
    }
  }, [sourceType]);

  useEffect(() => {
    if (!selectedVideoFile) {
      setVideoPreviewUrl(undefined);
      return;
    }

    const objectUrl = URL.createObjectURL(selectedVideoFile);
    setVideoPreviewUrl(objectUrl);
    setAnalysisEvents([]);
    setVideoDuration(0);
    setVideoCurrentTime(0);
    setAnalyzedFrames(0);
    setAnalysisStatus("ready");
    return () => URL.revokeObjectURL(objectUrl);
  }, [selectedVideoFile]);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || !videoPreviewUrl) return;

    const draw = () => {
      if (!video.videoWidth || !video.videoHeight) return;
      const rect = video.getBoundingClientRect();
      const pixelRatio = window.devicePixelRatio || 1;
      canvas.width = Math.round(rect.width * pixelRatio);
      canvas.height = Math.round(rect.height * pixelRatio);
      const context = canvas.getContext("2d");
      if (!context) return;
      context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      context.clearRect(0, 0, rect.width, rect.height);

      const scale = Math.min(rect.width / video.videoWidth, rect.height / video.videoHeight);
      const offsetX = (rect.width - video.videoWidth * scale) / 2;
      const offsetY = (rect.height - video.videoHeight * scale) / 2;
      const drawBoxes = (boxes: DetectionBox[], color: string, label: string) => {
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = 3;
        context.font = "600 12px sans-serif";
        boxes.forEach(({ x1, y1, x2, y2 }) => {
          const left = offsetX + x1 * scale;
          const top = offsetY + y1 * scale;
          const width = (x2 - x1) * scale;
          const height = (y2 - y1) * scale;
          context.strokeRect(left, top, width, height);
          const textWidth = context.measureText(label).width + 10;
          context.fillRect(left, Math.max(offsetY, top - 20), textWidth, 20);
          context.fillStyle = "white";
          context.fillText(label, left + 5, Math.max(offsetY + 14, top - 6));
          context.fillStyle = color;
        });
      };

      drawBoxes(detections.emptySpaces, "#dc2626", "Empty space");
    };

    video.addEventListener("loadedmetadata", draw);
    window.addEventListener("resize", draw);
    draw();
    return () => {
      video.removeEventListener("loadedmetadata", draw);
      window.removeEventListener("resize", draw);
    };
  }, [detections, videoPreviewUrl]);

  useEffect(() => {
    if (!liveMode || sourceType === "image" || (sourceType === "video" && videoPreviewUrl && !videoPlaying)) {
      if (liveTimerRef.current) {
        window.clearInterval(liveTimerRef.current);
        liveTimerRef.current = null;
      }
      return;
    }

    if (!sourceUrl.trim() && !selectedVideoFile) {
      return;
    }

    void analyze();
    liveTimerRef.current = window.setInterval(() => {
      void analyze();
    }, 10000);

    return () => {
      if (liveTimerRef.current) {
        window.clearInterval(liveTimerRef.current);
        liveTimerRef.current = null;
      }
    };
  }, [liveMode, sourceType, sourceUrl, selectedVideoFile, videoPreviewUrl, videoPlaying]);

  const analyze = async (completeVideo = false) => {
    if (loading) return;
    if (!completeVideo && sourceType === "video" && videoRef.current?.ended) return;

    const isImageSource = sourceType === "image";
    const hasFile = !!selectedFile;
    const hasUrl = !!sourceUrl.trim();
    const hasVideoSource = sourceType === "video" ? hasUrl || !!selectedVideoFile : hasUrl;

    if (isImageSource && !hasFile) {
      alert("Please choose an image file first.");
      return;
    }

    if ((sourceType === "video" || sourceType === "camera") && !hasVideoSource) {
      alert("Please enter a video or camera URL.");
      return;
    }

    setLoading(true);
    setAnalysisStatus("running");
    const abortController = new AbortController();
    analysisAbortRef.current = abortController;
    try {
      const fd = new FormData();
      fd.append("source_type", sourceType);
      if (liveMode) fd.append("max_frames", "1");
      if (completeVideo) fd.append("complete_video", "1");
      if (liveMode && videoRef.current && Number.isFinite(videoRef.current.currentTime)) {
        fd.append("timestamp_ms", String(Math.round(videoRef.current.currentTime * 1000)));
      }

      if (isImageSource && selectedFile) {
        fd.append("file", selectedFile);
      } else if (sourceType === "video" && selectedVideoFile) {
        fd.append("file", selectedVideoFile);
      } else {
        fd.append("source_url", sourceUrl.trim());
      }

      const endpoint = liveMode && (sourceType === "video" || sourceType === "camera")
        ? "/api/analyse/live/"
        : "/api/analyse/";

      const res = await fetch(endpoint, { method: "POST", body: fd, signal: abortController.signal });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "prediction failed");
      }
      const data = await res.json();

      setImageUrl(data.image_url);
      setDetections(data.detections || { shelves: [], products: [], emptySpaces: [] });
      setStats(data.stats);
      setShelves(data.shelves || []);
      setAnalyzedFrames(data.frames_analyzed ?? 1);
      setLastAnalyzedAt(new Date().toLocaleTimeString());
      if (liveMode && sourceType === "video" && videoRef.current) {
        setAnalysisEvents(previous => [
          ...previous,
          {
            time: videoRef.current?.currentTime ?? 0,
            hasEmptySpace: (data.detections?.emptySpaces?.length ?? 0) > 0,
            emptyPct: data.stats?.emptyPct ?? 0,
          },
        ].slice(-100));
      }
      if (!liveMode || completeVideo) setAnalysisStatus("completed");

      const allowSave = cfg?.save_alerts ?? cfg?.alerts_enabled ?? true;
      if (allowSave && Array.isArray(data.alerts) && data.alerts.length > 0) {
        setAlerts(prev => applyRetention([...(data.alerts as AlertT[]), ...prev]));
        setAlertsOpen(true);
      }
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") {
        setAnalysisStatus("paused");
        return;
      }
      console.error(e);
      setAnalysisStatus("error");
      alert(e instanceof Error ? e.message : "Analyze failed");
    } finally {
      if (analysisAbortRef.current === abortController) {
        analysisAbortRef.current = null;
      }
      setLoading(false);
    }
  };

  const stopAnalysis = () => {
    if (liveTimerRef.current) {
      window.clearInterval(liveTimerRef.current);
      liveTimerRef.current = null;
    }
    analysisAbortRef.current?.abort();
    if (videoRef.current && !videoRef.current.paused) {
      videoRef.current.pause();
    }
    setLiveMode(false);
    setAnalysisStatus("paused");
  };

  const unreadCount = alerts.filter(a => !a.read).length;

  const statusLabel: Record<AnalysisStatus, string> = {
    ready: "Ready",
    running: "Analyzing",
    paused: "Paused",
    completed: "Completed",
    error: "Error",
  };
  const statusClass: Record<AnalysisStatus, string> = {
    ready: "bg-zinc-100 text-zinc-600",
    running: "bg-blue-100 text-blue-700",
    paused: "bg-amber-100 text-amber-700",
    completed: "bg-emerald-100 text-emerald-700",
    error: "bg-rose-100 text-rose-700",
  };

  const markAllRead = () => {
    setAlerts(prev => prev.map(a => ({ ...a, read: true })));
    markAllReadAPI();
  };

  const markOneRead = (id: string) => {
    setAlerts(prev => prev.map(a => a.id === id ? { ...a, read: true } : a));
    markOneReadAPI(id);
  };

  const deleteOne = (id: string) => {
    setAlerts(prev => prev.filter(a => a.id !== id));
    deleteOneAPI(id);
  };

  const clearAll = () => {
    clearAllAPI();
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-100 via-slate-50 to-indigo-50/60 text-zinc-800">
      <div className="mx-auto grid max-w-[1440px] grid-cols-12 items-start gap-5 p-4 md:p-6">
        {/* Sidebar */}
        <aside className="col-span-12 self-start md:sticky md:top-6 md:col-span-3 lg:col-span-2">
          <div className="flex h-[calc(100vh-3rem)] flex-col rounded-3xl border border-zinc-200 bg-white p-4 shadow-md">
            <div className="mb-6 px-1">
              <img src="/v.png" alt="visshopAI" className="h-40 w-60" />
            </div>

            <nav className="mt-2 space-y-1">
              <a className="flex items-center gap-3 rounded-xl bg-gradient-to-r from-indigo-600 to-blue-500 px-3 py-2 text-sm font-semibold text-white shadow-sm">
                <Gauge className="h-4 w-4" /> Dashboard
              </a>

              <button
                onClick={() => setAlertsOpen(true)}
                className="relative flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-medium text-zinc-600 transition hover:bg-zinc-100"
              >
                <Bell className="h-4 w-4" /> Alerts
                {unreadCount > 0 && (
                  <span className="ml-auto inline-flex min-w-[22px] items-center justify-center rounded-full bg-rose-500 px-1.5 text-xs font-semibold text-white">
                    {unreadCount}
                  </span>
                )}
              </button>

              <button
                onClick={() => { setSettingsOpen(true); loadCfg(); }}
                className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-medium text-zinc-600 transition hover:bg-zinc-100"
              >
                <Settings className="h-4 w-4" /> Configuration
              </button>
            </nav>

            <div className="mt-auto rounded-2xl border border-zinc-100 bg-gradient-to-br from-zinc-50 to-white p-3 text-xs font-medium text-zinc-400">
              © {new Date().getFullYear()} visshopAI
            </div>
          </div>
        </aside>

        {/* Main */}
        <main className="col-span-12 space-y-5 md:col-span-9 lg:col-span-10">
          <TopBar />

          <DashboardOverview alerts={alerts} shelves={shelves} stats={stats} />

          <div className="mb-2">
            <div className="text-xs font-semibold uppercase tracking-wider text-indigo-500">Shelf Monitoring</div>
            <h1 className="text-2xl font-bold tracking-tight text-zinc-900">Welcome to the Dashboard</h1>
            <p className="text-sm text-zinc-500">Analyze shelf stock from a local image, a video URL, or a camera stream URL.</p>
          </div>

          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-zinc-200 bg-white px-4 py-3 shadow-sm">
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusClass[analysisStatus]}`}>
              {statusLabel[analysisStatus]}
            </span>
            <span className="text-sm text-zinc-600">Frames analyzed: <strong>{analyzedFrames}</strong></span>
            {lastAnalyzedAt && <span className="text-sm text-zinc-500">Last update: {lastAnalyzedAt}</span>}
            {videoDuration > 0 && videoPreviewUrl && (
              <div className="min-w-[220px] flex-1 basis-full sm:basis-auto">
                <div className="mb-1 flex justify-between text-[11px] text-zinc-500">
                  <span>Video progress</span>
                  <span>{`${Math.round((videoCurrentTime / videoDuration) * 100)}%`}</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-zinc-100">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-blue-500 transition-all"
                    style={{ width: `${Math.min(100, Math.max(0, (videoCurrentTime / videoDuration) * 100))}%` }}
                  />
                </div>
              </div>
            )}
          </div>

          {/* Row 1: Upload + Processed Image */}
          <div className="grid grid-cols-12 gap-4">
            {/* Source selector */}
            <div className="col-span-12 rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm xl:col-span-4">
              <div className="mb-3 flex items-center gap-2">
                <span className="h-4 w-1 rounded-full bg-gradient-to-b from-indigo-600 to-blue-500" />
                <span className="font-semibold">Input Source</span>
              </div>
              <div className="flex min-h-[180px] flex-col gap-3 rounded-2xl border-2 border-dashed border-zinc-300 p-6">
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { key: "image", label: "Image", icon: ImageIcon },
                    { key: "video", label: "Video URL", icon: Video },
                    { key: "camera", label: "Camera URL", icon: Camera },
                  ].map(({ key, label, icon: Icon }) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setSourceType(key as "image" | "video" | "camera")}
                      className={`flex flex-col items-center justify-center gap-2 rounded-xl border px-3 py-3 text-sm font-medium transition ${
                        sourceType === key
                          ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                          : "border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                      {label}
                    </button>
                  ))}
                </div>

                {sourceType === "image" ? (
                  <>
                    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-zinc-200 bg-zinc-50 p-4 text-center">
                      <ImageIcon className="h-9 w-9 opacity-70" />
                      <p className="text-sm font-medium">Select an image then click Analyze</p>
                      <p className="text-xs text-zinc-500">JPG/PNG, clear shelf photo</p>
                    </div>
                    <input
                      ref={inputRef}
                      type="file"
                      accept="image/*"
                      hidden
                      onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                    />
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => inputRef.current?.click()}
                        aria-label="Choose image file"
                        className="inline-flex items-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2 text-sm shadow-sm transition hover:bg-zinc-50 focus:outline-none focus:ring-2 focus:ring-indigo-100 active:scale-[.98]"
                      >
                        <Upload className="h-4 w-4" /> Choose image
                      </button>
                    </div>
                    <div className="text-xs text-zinc-500">{selectedFile ? selectedFile.name : "No file selected"}</div>
                  </>
                ) : (
                  <div className="space-y-3 rounded-xl border border-zinc-200 bg-zinc-50 p-4">
                    <div className="flex items-center gap-2 text-sm font-medium text-zinc-700">
                      <Link2 className="h-4 w-4" />
                      {sourceType === "video" ? "Video URL" : "Camera stream URL"}
                    </div>
                    {sourceType === "video" && (
                      <>
                        <input
                          type="file"
                          accept="video/*"
                          onChange={(e) => setSelectedVideoFile(e.target.files?.[0] ?? null)}
                          className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-400"
                        />
                        <div className="text-xs text-zinc-500">{selectedVideoFile ? selectedVideoFile.name : "No local video selected"}</div>
                      </>
                    )}
                    <input
                      type="url"
                      value={sourceUrl}
                      onChange={(e) => setSourceUrl(e.target.value)}
                      placeholder={sourceType === "video" ? "https://example.com/video.mp4 (optional)" : "http://192.168.1.10:8080/video"}
                      className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-400"
                    />
                    <div className="text-xs text-zinc-500">
                      {sourceType === "video"
                        ? "Select a local video or enter a remote URL; the model will sample frames for analysis."
                        : "The system will read the first available frame from the camera HTTP stream."}
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs text-zinc-600">
                    <input
                      type="checkbox"
                      checked={liveMode}
                      onChange={(e) => setLiveMode(e.target.checked)}
                      disabled={sourceType === "image"}
                    />
                    Live stream mode
                  </label>
                  <button
                    onClick={() => void analyze(sourceType === "video" && !videoPreviewUrl)}
                    aria-disabled={loading || (sourceType === "image" ? !selectedFile : !sourceUrl.trim())}
                    disabled={loading || (sourceType === "image" ? !selectedFile : sourceType === "video" ? !(sourceUrl.trim() || selectedVideoFile) : !sourceUrl.trim())}
                    className="inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-white transition active:scale-[.98] disabled:opacity-60 bg-gradient-to-r from-indigo-600 to-blue-500 shadow-sm hover:from-indigo-700 hover:to-blue-600 focus:outline-none focus:ring-2 focus:ring-indigo-300"
                  >
                    {loading ? "Analyzing..." : liveMode && (sourceType === "video" || sourceType === "camera") ? "Analyze stream" : "Analyze"}
                  </button>
                  {loading && (
                    <button
                      type="button"
                      onClick={stopAnalysis}
                      className="inline-flex items-center justify-center rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-700 transition hover:bg-rose-100"
                    >
                      Stop
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* Processed Image */}
            <div className="col-span-12 rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm xl:col-span-8">
              <div className="mb-3 flex items-center gap-2">
                <span className="h-4 w-1 rounded-full bg-gradient-to-b from-indigo-600 to-blue-500" />
                <span className="font-semibold">Video and detection</span>
              </div>
              <div className={videoPreviewUrl ? "grid gap-4 md:grid-cols-2" : "block"}>
                {videoPreviewUrl && (
                  <div>
                    <div className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Live detections</div>
                    <div className="relative h-[360px] overflow-hidden rounded-xl bg-black">
                      <video
                        ref={videoRef}
                        src={videoPreviewUrl}
                        controls
                        muted
                        autoPlay
                        playsInline
                        onLoadedMetadata={(event) => {
                          setVideoDuration(event.currentTarget.duration);
                          setVideoCurrentTime(event.currentTarget.currentTime);
                        }}
                        onTimeUpdate={(event) => setVideoCurrentTime(event.currentTarget.currentTime)}
                        onPlay={() => setVideoPlaying(true)}
                        onPause={() => {
                          setVideoPlaying(false);
                          if (!videoRef.current?.ended && !loading) {
                            setAnalysisStatus("paused");
                            void analyze();
                          }
                        }}
                        onEnded={() => {
                          setVideoPlaying(false);
                          setAnalysisStatus("completed");
                        }}
                        className="h-full w-full object-contain"
                      />
                      <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full" />
                    </div>
                    <div className="mt-3 rounded-xl border border-zinc-200 bg-zinc-50 p-3">
                      <div className="mb-2 flex items-center justify-between text-xs text-zinc-500">
                        <span>Empty-space timeline</span>
                        <span>{analysisEvents.filter(event => event.hasEmptySpace).length} detections</span>
                      </div>
                      <div className="relative h-2 rounded-full bg-zinc-200">
                        {videoDuration > 0 && analysisEvents.map((event, index) => (
                          <button
                            key={`${event.time}-${index}`}
                            type="button"
                            title={`${Math.floor(event.time / 60)}:${String(Math.floor(event.time % 60)).padStart(2, "0")} - ${event.hasEmptySpace ? `Empty ${event.emptyPct.toFixed(1)}%` : "No empty space"}`}
                            onClick={() => {
                              if (videoRef.current) videoRef.current.currentTime = event.time;
                            }}
                            className={`absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow ${event.hasEmptySpace ? "bg-rose-500" : "bg-zinc-400"}`}
                            style={{ left: `${Math.min(100, Math.max(0, (event.time / videoDuration) * 100))}%` }}
                          />
                        ))}
                      </div>
                      <div className="mt-2 flex justify-between text-[11px] text-zinc-400">
                        <span>00:00</span>
                        <span>{videoDuration ? `${Math.floor(videoDuration / 60)}:${String(Math.floor(videoDuration % 60)).padStart(2, "0")}` : "--:--"}</span>
                      </div>
                    </div>
                  </div>
                )}
                <div>
                  <div className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Detection boxes</div>
                  {imageUrl ? (
                    <img src={imageUrl} alt="Processed detection" className="h-[360px] w-full rounded-xl bg-zinc-50 object-contain" />
                  ) : (
                    <div className="flex h-[360px] items-center justify-center rounded-xl border border-dashed border-zinc-300 text-sm text-zinc-500">
                      Processed image will appear here after prediction
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Row 2: Stat Cards */}
          <div className="grid grid-cols-12 gap-4">
            <StatCard title="Total Shelves"   value={numberFmt(stats?.totalShelves)} icon={<Rows3 className="h-4 w-4" />} />
            <StatCard title="Total Products"  value={numberFmt(stats?.totalProducts)} icon={<Package className="h-4 w-4" />} />
            <StatCard title="Fill %"          value={percentFmt(stats?.fillPct)} />
            <StatCard title="Empty %"         value={percentFmt(stats?.emptyPct)} />
          </div>

          {/* Row 4: Overall Donut */}
          <OverallDonutBrand
            fillPct={stats?.fillPct ?? 0}
            emptyPct={stats?.emptyPct ?? 0}
            title="Shelf Fill Rate"
            subtitle="Overall image (Filled vs Empty)"
          />

          {/* Row 3: Stock Level per Shelf */}
          <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center gap-2">
              <span className="h-4 w-1 rounded-full bg-gradient-to-b from-indigo-600 to-blue-500" />
              <span className="font-semibold">Stock Level Status (per Shelf)</span>
            </div>
            <div className="h-[300px]">
              {shelves.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-zinc-500">
                  No data yet — analyze an image to see shelves.
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={stockBars}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" />
                    <YAxis unit="%" />
                    <BarTooltip />
                    <Bar dataKey="Filled" stackId="a" fill={BRAND.azure} />
                    <Bar dataKey="Empty"  stackId="a" fill={BRAND.danger} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Row 5: Table */}
          <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="h-4 w-1 rounded-full bg-gradient-to-b from-indigo-600 to-blue-500" />
                <span className="font-semibold">Shelf Details</span>
                <span className="text-xs text-zinc-500">{filteredShelves.length} of {shelves.length}</span>
              </div>
              <label className="flex items-center gap-2 text-xs font-medium text-zinc-500">
                Status
                <select
                  value={shelfStatusFilter}
                  onChange={event => setShelfStatusFilter(event.target.value as "all" | Shelf["status"])}
                  className="rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-sm font-medium text-zinc-700 outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
                >
                  <option value="all">All</option>
                  <option value="Alert">Alert</option>
                  <option value="Warning">Warning</option>
                  <option value="OK">OK</option>
                </select>
              </label>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-sm" role="table">
                <thead>
                  <tr className="border-b border-zinc-200 bg-zinc-50">
                    <th className="px-3 py-2 text-left font-semibold">Shelf ID</th>
                    <th className="px-3 py-2 text-left font-semibold">Total Products</th>
                    <th className="px-3 py-2 text-left font-semibold">Gaps</th>
                    <th className="px-3 py-2 text-left font-semibold">Empty %</th>
                    <th className="px-3 py-2 text-left font-semibold">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {shelves.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-zinc-500">
                        No data yet — analyze an image to start.
                      </td>
                    </tr>
                  )}
                  {shelves.length > 0 && filteredShelves.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-zinc-500">
                        No shelves match this status.
                      </td>
                    </tr>
                  )}
                  {filteredShelves.map((s) => (
                    <tr key={s.id} className="border-b border-zinc-100 last:border-0">
                      <td className="px-3 py-2 font-medium">{s.id}</td>
                      <td className="px-3 py-2">{numberFmt(s.totalProducts)}</td>
                      <td className="px-3 py-2">{numberFmt(s.gaps ?? 0)}</td>
                      <td className="px-3 py-2">{percentFmt(s.emptyPct)}</td>
                      <td className="px-3 py-2">
                        <span
                          className={
                            s.status === "Alert"
                              ? "rounded-full bg-rose-500/15 px-2 py-0.5 text-rose-600"
                              : s.status === "Warning"
                              ? "rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-600"
                              : "rounded-full bg-emerald-500/15 px-2 py-0.5 text-emerald-600"
                          }
                        >
                          {s.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </main>
      </div>

      {/* Alerts panel */}
      {alertsOpen && (
        <div className="fixed inset-0 z-50 flex">
          <div className="flex-1 bg-black/40" onClick={() => setAlertsOpen(false)} />
          <div className="h-full w-[420px] overflow-y-auto border-l border-zinc-200 bg-white p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="text-lg font-semibold">Alerts</div>
              <div className="flex items-center gap-2">
                <button
                  onClick={markAllRead}
                  className="inline-flex items-center gap-1 rounded-lg border border-zinc-200 bg-white px-2 py-1 text-xs font-medium text-zinc-600 shadow-sm transition hover:bg-zinc-50"
                >
                  <CheckCircle2 className="h-4 w-4" /> Mark all read
                </button>
                <button
                  onClick={clearAll}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-xs font-medium text-rose-600 shadow-sm transition hover:bg-rose-100"
                >
                  <Trash2 className="h-4 w-4" /> Clear all
                </button>
                <button onClick={() => setAlertsOpen(false)} className="rounded-lg border border-zinc-200 bg-white px-3 py-1 text-sm font-medium text-zinc-600 shadow-sm transition hover:bg-zinc-50">
                  Close
                </button>
              </div>
            </div>

            <div className="space-y-3">
              {alerts.length === 0 && <p className="text-sm text-zinc-500">No alerts yet.</p>}

              {alerts.map((a) => (
                <div
                  key={a.id}
                  className={`rounded-xl border p-3 ${a.read ? "opacity-90" : "border-zinc-300"} bg-white`}
                >
                  <div className="mb-1 flex items-center justify-between">
                    <div className="font-medium">Shelf {a.shelfId}</div>
                    <div className="text-xs text-zinc-500">{new Date(a.createdAt).toLocaleString()}</div>
                  </div>

                  <div className="flex items-start gap-2 text-sm">
                    <AlertTriangle className={`mt-0.5 h-4 w-4 ${a.severity === "alert" ? "text-rose-600" : "text-amber-600"}`} />
                    <div className="flex-1">
                      <div className="mb-1">{a.message}</div>
                      <div className="text-xs text-zinc-500">
                        empty {a.emptyPct?.toFixed?.(1) ?? a.emptyPct}% • gaps {a.gaps} • products {a.products}
                        {a.sentToTelegram ? " • sent to Telegram" : ""}
                      </div>
                      {a.imageUrl && (
                        <a href={a.imageUrl} target="_blank" rel="noreferrer" className="mt-2 inline-block">
                          <img
                            src={a.imageUrl}
                            alt="Processed"
                            className="h-28 w-full rounded-lg border object-cover"
                          />
                        </a>
                      )}
                    </div>
                  </div>

                  <div className="mt-2 flex items-center justify-between">
                    <div className="text-xs">
                      <span className={severityBadge(a.severity)}>{a.severity}</span>
                    </div>
                    <div className="flex items-center gap-1 text-xs">
                      {!a.read && (
                          <button
                            onClick={() => markOneRead(a.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-zinc-200 bg-white px-2 py-1 font-medium text-zinc-600 transition hover:bg-zinc-50"
                          >
                            <Check className="h-3.5 w-3.5" /> Mark read
                          </button>
                        )}
                        <button
                          onClick={() => deleteOne(a.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 font-medium text-rose-600 transition hover:bg-rose-100"
                        >
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Settings panel */}
      {settingsOpen && (
        <div className="fixed inset-0 z-50 flex">
          <div className="flex-1 bg-black/40" onClick={() => setSettingsOpen(false)} />
          <div className="h-full w-[460px] overflow-y-auto border-l border-zinc-200 bg-white p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="text-lg font-semibold">Configuration</div>
              <button onClick={() => setSettingsOpen(false)} className="rounded-lg border border-zinc-200 bg-white px-3 py-1 text-sm font-medium text-zinc-600 shadow-sm transition hover:bg-zinc-50">Close</button>
            </div>

            {!cfg ? (
              <div className="text-sm text-zinc-500">Loading…</div>
            ) : (
              <div className="space-y-6">
                {/* Alerts */}
                <section className="rounded-2xl border p-3">
                  <div className="mb-2 font-medium">Alerts</div>

                  <div className={`mb-3 flex items-start gap-2 rounded-xl border p-3 text-sm ${
                    cfg.whatsapp_manager_phone
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : "border-amber-200 bg-amber-50 text-amber-700"
                  }`}>
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                    <div>
                      <div className="font-medium">
                        WhatsApp notifications {cfg.whatsapp_manager_phone ? "ready" : "incomplete"}
                      </div>
                      <div className="mt-0.5 text-xs opacity-80">
                        The webhook stays protected in the backend environment configuration.
                      </div>
                    </div>
                  </div>

                  <label className="mb-2 flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={!!(cfg.save_alerts ?? cfg.alerts_enabled)}
                      onChange={e => setCfg({ ...cfg!, save_alerts: e.target.checked })}
                    />
                    Save alerts to dashboard
                  </label>

                  <label className="mb-2 mt-1 flex items-center gap-2 opacity-80">
                    <input
                      type="checkbox"
                      checked={cfg.alerts_enabled}
                      onChange={e => setCfg({ ...cfg!, alerts_enabled: e.target.checked })}
                    />
                    Enable alerts (legacy)
                  </label>

                  <div className="mt-3 rounded-xl border border-zinc-200 bg-zinc-50 p-3">
                    <div className="mb-2 text-sm font-medium">Notifications</div>
                    <div className="space-y-3">
                      <div>
                      </div>
                      <div>
                        <div className="text-xs text-zinc-500 mb-1">Telegram chat ID</div>
                        <input
                          className="w-full rounded border px-3 py-2"
                          value={cfg.telegram_chat_id ?? ""}
                          onChange={e => setCfg({ ...cfg!, telegram_chat_id: e.target.value })}
                          placeholder="-1001234567890"
                        />
                      </div>
                      <div>
                        <div className="text-xs text-zinc-500 mb-1">WhatsApp manager phone</div>
                        <input
                          type="tel"
                          className="w-full rounded border px-3 py-2"
                          value={cfg.whatsapp_manager_phone ?? ""}
                          onChange={e => setCfg({ ...cfg!, whatsapp_manager_phone: e.target.value })}
                          placeholder="55720370 or +21655720370"
                        />
                        <div className="mt-1 text-xs text-zinc-500">Saved as +216 followed by the 8-digit number.</div>
                      </div>
                      <div>
                        <div className="text-xs text-zinc-500 mb-1">Notification cooldown (seconds)</div>
                        <input
                          type="number" min={0}
                          className="w-full rounded border px-3 py-2"
                          value={Number(cfg.notification_cooldown_seconds ?? 90)}
                          onChange={e => setCfg({ ...cfg!, notification_cooldown_seconds: Number(e.target.value) || 90 })}
                        />
                      </div>
                      {configMessage && (
                        <div className="rounded-lg bg-zinc-100 px-3 py-2 text-xs text-zinc-600" role="status">
                          {configMessage}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="mt-2 grid grid-cols-2 gap-3">
                    <div className="col-span-2">
                      <div className="text-xs text-zinc-500 mb-1">Retention days</div>
                      <input
                        type="number" min={0}
                        className="w-full rounded border px-3 py-2"
                        value={Number(cfg.retention_days ?? 0)}
                        onChange={e => setCfg({ ...cfg!, retention_days: Number(e.target.value) })}
                      />
                    </div>
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-3">
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Warning empty %</div>
                      <input
                        type="number" step="0.1" className="w-full rounded border px-3 py-2"
                        value={cfg.warn_empty_pct}
                        onChange={e => setCfg({ ...cfg!, warn_empty_pct: Number(e.target.value) })}
                      />
                    </div>
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Warning min products</div>
                      <input
                        type="number" className="w-full rounded border px-3 py-2"
                        value={cfg.warn_min_products}
                        onChange={e => setCfg({ ...cfg!, warn_min_products: Number(e.target.value) })}
                      />
                    </div>
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Alert empty %</div>
                      <input
                        type="number" step="0.1" className="w-full rounded border px-3 py-2"
                        value={cfg.alert_empty_pct}
                        onChange={e => setCfg({ ...cfg!, alert_empty_pct: Number(e.target.value) })}
                      />
                    </div>
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Alert min products</div>
                      <input
                        type="number" className="w-full rounded border px-3 py-2"
                        value={cfg.alert_min_products}
                        onChange={e => setCfg({ ...cfg!, alert_min_products: Number(e.target.value) })}
                      />
                    </div>
                  </div>
                </section>

                {/* Detection */}
                <section className="rounded-2xl border p-3">
                  <div className="mb-2 font-medium">Detection</div>

                  <div className="mb-3">
                    <div className="text-xs text-zinc-500 mb-1">Empty confidence</div>
                    <input
                      type="text" inputMode="decimal"
                      className="w-full rounded border px-3 py-2"
                      value={asStr(cfg.empty_conf)}
                      onChange={(e) => setNum("empty_conf", e.target.value)}
                    />
                  </div>

                  <div className="mb-3">
                    <div className="text-xs text-zinc-500 mb-1">Product confidence</div>
                    <input
                      type="text" inputMode="decimal"
                      className="w-full rounded border px-3 py-2"
                      value={asStr(cfg.product_conf)}
                      onChange={(e) => setNum("product_conf", e.target.value)}
                    />
                  </div>

                  <div className="mb-3">
                    <div className="text-xs text-zinc-500 mb-1">Shelf confidence</div>
                    <input
                      type="text" inputMode="decimal"
                      className="w-full rounded border px-3 py-2"
                      value={asStr(cfg.shelf_conf)}
                      onChange={(e) => setNum("shelf_conf", e.target.value)}
                    />
                  </div>

                  <div className="mt-2 grid grid-cols-1 gap-2">
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={!!cfg.draw_shelf_boxes}
                        onChange={e => setCfg({ ...cfg!, draw_shelf_boxes: e.target.checked })}
                      />
                      Draw shelf boxes
                    </label>
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={!!cfg.draw_empty_boxes}
                        onChange={e => setCfg({ ...cfg!, draw_empty_boxes: e.target.checked })}
                      />
                      Draw empty-space boxes
                    </label>
                  </div>
                </section>

                {/* General */}
                <section className="rounded-2xl border p-3">
                  <div className="mb-2 font-medium">General</div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Store / Project name</div>
                      <input
                        className="w-full rounded border px-3 py-2"
                        value={cfg.store_name}
                        onChange={e => setCfg({ ...cfg!, store_name: e.target.value })}
                      />
                    </div>
                    <div>
                      <div className="text-xs text-zinc-500 mb-1">Timezone</div>
                      <input
                        className="w-full rounded border px-3 py-2"
                        value={cfg.timezone}
                        onChange={e => setCfg({ ...cfg!, timezone: e.target.value })}
                      />
                    </div>
                  </div>
                </section>

                <div className="flex justify-end">
                  <button
                    onClick={saveCfg}
                    disabled={savingCfg}
                    className="inline-flex items-center justify-center rounded-xl bg-gradient-to-r from-indigo-600 to-blue-500 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:from-indigo-700 hover:to-blue-600 active:scale-[.98] disabled:opacity-60"
                  >
                    {savingCfg ? "Saving…" : "Save"}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
