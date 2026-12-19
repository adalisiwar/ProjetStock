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
const ZONE_COLORS = ["#2563eb", "#16a34a", "#f97316", "#9333ea", "#0891b2", "#e11d48", "#ca8a04", "#4f46e5"];

/* Types */
type Stats  = { totalShelves: number; totalProducts: number; fillPct: number; emptyPct: number };
type Shelf  = { id: string; name?: string; displayName?: string; order?: number; totalProducts: number; gaps?: number; emptyPct: number; status: "OK"|"Warning"|"Alert"; isFilled?: boolean };
type ShelfZone = { id: string; name: string; points: { x: number; y: number }[] };
type ShelfLayout = { id: number; name: string; aisle_name?: string; zones: ShelfZone[] };
type DetectionBox = { x1: number; y1: number; x2: number; y2: number };
type DetectionPolygon = {
  points: { x: number; y: number }[];
  name?: string;
  confidence?: number;
  // "bbox_fallback": confident detection whose mask was unusable, drawn as its box.
  maskStatus?: "ok" | "repaired" | "bbox_fallback";
};
type EmptyModelInfo = {
  modelId: string;
  backend: string;
  confidence: number;
  received: number;
  kept: number;
  below_confidence: number;
  small: number;
  duplicates: number;
  invalid_masks: { confidence: number; reason: string; kept_as: string }[];
};
type Detections = {
  shelves: DetectionBox[];
  shelfRows: DetectionPolygon[];
  products: DetectionBox[];
  emptySpaces: DetectionPolygon[];
  emptyProductOverlaps: DetectionPolygon[];
  emptyModel?: EmptyModelInfo;
};
type AnalysisStatus = "ready" | "running" | "paused" | "completed" | "error";
type AnalysisEvent = { time: number; hasEmptySpace: boolean; emptyPct: number };

type AlertT = {
  id: string;
  createdAt: string;
  severity: "warning" | "alert";
  shelfId: string;
  shelfName?: string;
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
  const [sourcePreviewUrl, setSourcePreviewUrl] = useState<string>();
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
  const [processedVideoUrl, setProcessedVideoUrl] = useState<string>();
  const [processedImageSize, setProcessedImageSize] = useState({ width: 0, height: 0 });
  const [shelfLayouts, setShelfLayouts] = useState<ShelfLayout[]>([]);
  const [selectedLayoutId, setSelectedLayoutId] = useState("");
  const [layoutEditorOpen, setLayoutEditorOpen] = useState(false);
  const [layoutName, setLayoutName] = useState("");
  const [layoutAisleName, setLayoutAisleName] = useState("");
  const [layoutSourceUrl, setLayoutSourceUrl] = useState("");
  const [layoutDraftZones, setLayoutDraftZones] = useState<ShelfZone[]>([]);
  const [drawingPoints, setDrawingPoints] = useState<{ x: number; y: number }[]>([]);
  const [zoneCategoryName, setZoneCategoryName] = useState("");
  const [editorImageSize, setEditorImageSize] = useState({ width: 0, height: 0 });
  const [editorError, setEditorError] = useState<string | null>(null);
  const [savingLayout, setSavingLayout] = useState(false);
  const [showProductDetections, setShowProductDetections] = useState(false);
  const [showShelfRows, setShowShelfRows] = useState(false);
  const [showEmptySpaces, setShowEmptySpaces] = useState(true);
  const [detections, setDetections] = useState<Detections>({
    shelves: [],
    shelfRows: [],
    products: [],
    emptySpaces: [],
    emptyProductOverlaps: [],
  });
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

  const loadShelfLayouts = async () => {
    const response = await fetch("/api/shelf-layouts/");
    if (!response.ok) throw new Error(`Could not load shelf layouts (HTTP ${response.status}).`);
    const data: ShelfLayout[] = await response.json();
    setShelfLayouts(Array.isArray(data) ? data : []);
  };

  useEffect(() => {
    void loadShelfLayouts().catch(error => {
      console.error("Failed to load shelf layouts:", error);
    });
  }, []);

  useEffect(() => {
    if (sourceType !== "camera" || !sourceUrl.trim()) return;
    setSelectedLayoutId("");
    const timer = window.setTimeout(() => {
      void fetch(`/api/shelf-layouts/?source_url=${encodeURIComponent(sourceUrl.trim())}`)
        .then(async response => {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          return await response.json() as ShelfLayout | null;
        })
        .then(layout => {
          if (layout) setSelectedLayoutId(String(layout.id));
        })
        .catch(error => console.error("Failed to match camera shelf layout:", error));
    }, 350);
    return () => window.clearTimeout(timer);
  }, [sourceType, sourceUrl]);

  useEffect(() => {
    if (!selectedFile) {
      setSourcePreviewUrl(undefined);
      return;
    }
    const url = URL.createObjectURL(selectedFile);
    setSourcePreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [selectedFile]);

  const selectedShelfLayout = shelfLayouts.find(layout => String(layout.id) === selectedLayoutId);
  const isCompleteVideoMode = sourceType === "video" && (!liveMode || !!selectedVideoFile);
  const shelfLayoutEditorImage = sourcePreviewUrl || imageUrl;

  const openShelfLayoutEditor = () => {
    if (!shelfLayoutEditorImage) {
      setEditorError("Choose or analyze an image before drawing product zones.");
      return;
    }
    setEditorError(null);
    setDrawingPoints([]);
    setZoneCategoryName("");
    setLayoutDraftZones(selectedShelfLayout?.zones ?? []);
    setLayoutName(selectedShelfLayout?.name ?? "");
    setLayoutAisleName(selectedShelfLayout?.aisle_name ?? "");
    setLayoutSourceUrl(sourceType === "camera" ? sourceUrl : "");
    setLayoutEditorOpen(true);
  };

  const addShelfZone = () => {
    const name = zoneCategoryName.trim();
    if (!name) {
      setEditorError("Enter a category name for this polygon.");
      return;
    }
    if (drawingPoints.length < 3) {
      setEditorError("Draw at least 3 points to create a zone.");
      return;
    }
    setLayoutDraftZones(zones => [
      ...zones,
      { id: crypto.randomUUID().replaceAll("-", ""), name, points: drawingPoints },
    ]);
    setDrawingPoints([]);
    setZoneCategoryName("");
    setEditorError(null);
  };

  const saveShelfLayout = async () => {
    const name = layoutName.trim();
    if (!name || layoutDraftZones.length === 0) {
      setEditorError("Enter a layout name and add at least one category polygon.");
      return;
    }
    setSavingLayout(true);
    setEditorError(null);
    try {
      const body = {
        ...(selectedShelfLayout ? { id: selectedShelfLayout.id } : {}),
        ...(layoutSourceUrl.trim() ? { source_url: layoutSourceUrl.trim() } : {}),
        name,
        aisle_name: layoutAisleName.trim(),
        zones: layoutDraftZones,
      };
      const response = await fetch("/api/shelf-layouts/", {
        method: selectedShelfLayout ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(typeof data?.detail === "string" ? data.detail : `Could not save layout (HTTP ${response.status}).`);
      }
      const savedLayout = data as ShelfLayout;
      setShelfLayouts(layouts => [
        ...layouts.filter(layout => layout.id !== savedLayout.id),
        savedLayout,
      ].sort((a, b) => a.name.localeCompare(b.name)));
      setSelectedLayoutId(String(savedLayout.id));
      setLayoutEditorOpen(false);
    } catch (error) {
      setEditorError(error instanceof Error ? error.message : "Could not save layout.");
    } finally {
      setSavingLayout(false);
    }
  };

  const deleteSelectedShelfLayout = async () => {
    if (!selectedShelfLayout) return;
    try {
      const response = await fetch(`/api/shelf-layouts/${selectedShelfLayout.id}/`, { method: "DELETE" });
      if (!response.ok) throw new Error(`Could not delete layout (HTTP ${response.status}).`);
      setShelfLayouts(layouts => layouts.filter(layout => layout.id !== selectedShelfLayout.id));
      setSelectedLayoutId("");
    } catch (error) {
      console.error("Failed to delete shelf layout:", error);
      setEditorError(error instanceof Error ? error.message : "Could not delete layout.");
    }
  };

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
      name: s.displayName ?? s.name ?? s.id,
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
    setLiveMode(sourceType === "camera");
    setImageUrl(undefined);
    setProcessedVideoUrl(undefined);
  }, [sourceType]);

  useEffect(() => {
    if (!selectedVideoFile) {
      setVideoPreviewUrl(undefined);
      return;
    }

    const objectUrl = URL.createObjectURL(selectedVideoFile);
    setVideoPreviewUrl(objectUrl);
    setProcessedVideoUrl(undefined);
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
      if (videoPlaying || loading || (sourceType === "video" && !liveMode)) return;

      const scale = Math.min(rect.width / video.videoWidth, rect.height / video.videoHeight);
      const offsetX = (rect.width - video.videoWidth * scale) / 2;
      const offsetY = (rect.height - video.videoHeight * scale) / 2;
      const drawPolygons = (
        polygons: DetectionPolygon[],
        color: string,
        label: string,
        solidColor = false,
        drawLabel = true,
      ) => {
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = 3;
        context.font = "600 12px sans-serif";
        polygons.forEach(({ points, name }, index) => {
          if (points.length < 3) return;
          const polygonColor = solidColor ? color : ZONE_COLORS[index % ZONE_COLORS.length];
          const scaledPoints = points.map(({ x, y }) => ({
            x: offsetX + x * scale,
            y: offsetY + y * scale,
          }));
          context.beginPath();
          context.moveTo(scaledPoints[0].x, scaledPoints[0].y);
          scaledPoints.slice(1).forEach(({ x, y }) => context.lineTo(x, y));
          context.closePath();
          context.fillStyle = polygonColor;
          context.globalAlpha = 0.3;
          context.fill();
          context.globalAlpha = 1;
          context.strokeStyle = polygonColor;
          context.stroke();
          const left = Math.min(...scaledPoints.map(point => point.x));
          const top = Math.min(...scaledPoints.map(point => point.y));
          if (drawLabel) {
            const polygonLabel = name || label;
            const textWidth = context.measureText(polygonLabel).width + 10;
            context.fillStyle = polygonColor;
            context.fillRect(left, Math.max(offsetY, top - 20), textWidth, 20);
            context.fillStyle = "white";
            context.fillText(polygonLabel, left + 5, Math.max(offsetY + 14, top - 6));
            context.fillStyle = polygonColor;
          }
        });
      };

      const drawProductBoxes = (boxes: DetectionBox[], color: string, label: string) => {
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = 2;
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

      if (showShelfRows) {
        drawPolygons(detections.shelfRows, "#2563eb", "Shelf row");
      }
      if (showProductDetections) {
        drawProductBoxes(detections.products, "#16a34a", "Product");
      }
      if (showEmptySpaces) {
        drawPolygons(detections.emptySpaces, "#f97316", "empty", true, false);
      }
    };

    video.addEventListener("loadedmetadata", draw);
    window.addEventListener("resize", draw);
    draw();
    return () => {
      video.removeEventListener("loadedmetadata", draw);
      window.removeEventListener("resize", draw);
    };
  }, [detections, liveMode, loading, showEmptySpaces, showProductDetections, showShelfRows, sourceType, videoPlaying, videoPreviewUrl]);

  useEffect(() => {
    if (
      !liveMode
      || sourceType === "image"
      || (sourceType === "video" && (selectedVideoFile || (videoPreviewUrl && !videoPlaying)))
    ) {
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
    if (loading || analysisAbortRef.current) return;
    if (!completeVideo && sourceType === "video" && videoRef.current?.ended) return;

    const sampleVideoFrame = liveMode && sourceType === "video" && !!videoPreviewUrl && !selectedVideoFile;
    const videoElement = sampleVideoFrame ? videoRef.current : null;
    if (sampleVideoFrame && (!videoElement || !videoElement.videoWidth || !videoElement.videoHeight)) {
      alert("Wait for the selected video to finish loading, then analyze again.");
      return;
    }
    const sampledVideoTime = videoElement?.currentTime;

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
    if (completeVideo) {
      setAnalyzedFrames(0);
      setAnalysisEvents([]);
      setImageUrl(undefined);
      setProcessedVideoUrl(undefined);
    }
    const abortController = new AbortController();
    analysisAbortRef.current = abortController;
    try {
      const fd = new FormData();
      fd.append("source_type", sampleVideoFrame ? "image" : sourceType);
      if (selectedLayoutId) fd.append("shelf_layout_id", selectedLayoutId);
      if (liveMode && !completeVideo && !sampleVideoFrame) fd.append("max_frames", "1");
      if (completeVideo) fd.append("complete_video", "1");
      if (liveMode && !completeVideo && !sampleVideoFrame && videoRef.current && Number.isFinite(videoRef.current.currentTime)) {
        fd.append("timestamp_ms", String(Math.round(videoRef.current.currentTime * 1000)));
      }

      if (sampleVideoFrame && videoElement) {
        if (!videoElement.paused) videoElement.pause();
        const frameCanvas = document.createElement("canvas");
        frameCanvas.width = videoElement.videoWidth;
        frameCanvas.height = videoElement.videoHeight;
        const frameContext = frameCanvas.getContext("2d");
        if (!frameContext) throw new Error("Could not capture the current video frame.");
        frameContext.drawImage(videoElement, 0, 0, frameCanvas.width, frameCanvas.height);
        const frameBlob = await new Promise<Blob>((resolve, reject) => {
          frameCanvas.toBlob(
            blob => blob ? resolve(blob) : reject(new Error("Could not encode the captured video frame.")),
            "image/jpeg",
            0.95,
          );
        });
        fd.append("file", frameBlob, "video-frame.jpg");
      } else if (isImageSource && selectedFile) {
        fd.append("file", selectedFile);
      } else if (sourceType === "video" && selectedVideoFile) {
        fd.append("file", selectedVideoFile);
      } else {
        fd.append("source_url", sourceUrl.trim());
      }

      const endpoint = !sampleVideoFrame && (completeVideo || (liveMode && (sourceType === "video" || sourceType === "camera")))
        ? "/api/analyse/live/"
        : "/api/analyse/";

      const res = await fetch(endpoint, { method: "POST", body: fd, signal: abortController.signal });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        const detail = typeof err?.detail === "string"
          ? err.detail
          : `Analysis failed (HTTP ${res.status})`;
        throw new Error(detail);
      }
      const data = await res.json();
      if (completeVideo && typeof data.annotated_video_url !== "string") {
        throw new Error("Video analysis finished without an annotated output video.");
      }

      setImageUrl(data.image_url);
      if (completeVideo) setProcessedVideoUrl(data.annotated_video_url);
      setDetections({
        shelves: data.detections?.shelves ?? [],
        shelfRows: data.detections?.shelfRows ?? [],
        products: data.detections?.products ?? [],
        emptySpaces: data.detections?.emptySpaces ?? [],
        emptyProductOverlaps: data.detections?.emptyProductOverlaps ?? [],
        emptyModel: data.detections?.emptyModel,
      });
      setStats(data.stats);
      setShelves(data.shelves || []);
      const isVideoAnalysis = completeVideo || (liveMode && (sourceType === "video" || sourceType === "camera"));
      const framesInResponse = Number.isFinite(data.frames_analyzed)
        ? Math.max(0, Math.trunc(data.frames_analyzed))
        : isVideoAnalysis ? 0 : 1;
      if (isVideoAnalysis && framesInResponse === 0) {
        throw new Error("Video analysis completed without processing any frames.");
      }
      setAnalyzedFrames(previous => (
        completeVideo
          ? framesInResponse
          : liveMode && (sourceType === "video" || sourceType === "camera")
            ? previous + framesInResponse
            : framesInResponse
      ));
      setLastAnalyzedAt(new Date().toLocaleTimeString());
      if (liveMode && sourceType === "video" && videoRef.current) {
        setAnalysisEvents(previous => [
          ...previous,
          {
            time: sampledVideoTime ?? videoRef.current?.currentTime ?? 0,
            hasEmptySpace: (data.detections?.emptySpaces?.length ?? 0) > 0,
            emptyPct: data.stats?.emptyPct ?? 0,
          },
        ].slice(-100));
      }
      if (sampleVideoFrame) {
        setAnalysisStatus("paused");
      } else if (!liveMode || completeVideo || (sourceType === "video" && videoRef.current?.ended)) {
        setAnalysisStatus("completed");
      }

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
            {detections.emptyModel && (
              <span
                className="text-xs text-zinc-500"
                title={`Threshold ${Math.round(detections.emptyModel.confidence * 100)}%; received ${detections.emptyModel.received}; filtered below threshold ${detections.emptyModel.below_confidence}, small ${detections.emptyModel.small}, duplicates ${detections.emptyModel.duplicates}.`}
              >
                Empty-space model: <strong>{detections.emptyModel.modelId}</strong> ({detections.emptyModel.backend}) ·
                {detections.emptyModel.received} received / {detections.emptyModel.kept} shown
                {detections.emptyModel.duplicates > 0 && ` · ${detections.emptyModel.duplicates} duplicate(s) removed`}
              </span>
            )}
            {lastAnalyzedAt && <span className="text-sm text-zinc-500">Last update: {lastAnalyzedAt}</span>}
            {videoDuration > 0 && videoPreviewUrl && (
              <div className="min-w-[220px] flex-1 basis-full sm:basis-auto">
                <div className="mb-1 flex justify-between text-[11px] text-zinc-500">
                  <span>Source video progress</span>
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

                <div className="space-y-2 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3">
                  <label className="block text-xs font-medium text-zinc-700" htmlFor="shelf-layout-select">
                    Product categories / camera layout
                  </label>
                  <select
                    id="shelf-layout-select"
                    value={selectedLayoutId}
                    onChange={event => setSelectedLayoutId(event.target.value)}
                    className="w-full rounded-lg border border-zinc-200 bg-white px-3 py-2 text-sm"
                  >
                    <option value="">Use detected shelf rows</option>
                    {shelfLayouts.map(layout => (
                      <option key={layout.id} value={layout.id}>
                        {layout.name} ({layout.zones.length} categories)
                      </option>
                    ))}
                  </select>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] leading-4 text-zinc-500">
                      Choose a saved camera layout or draw named category polygons.
                    </span>
                    <button
                      type="button"
                      onClick={openShelfLayoutEditor}
                      disabled={!sourcePreviewUrl && !imageUrl}
                      className="shrink-0 rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs font-medium text-indigo-700 disabled:opacity-50"
                    >
                      {selectedShelfLayout ? "Edit zones" : "Draw zones"}
                    </button>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs text-zinc-600">
                    <input
                      type="checkbox"
                      checked={liveMode}
                      onChange={(e) => setLiveMode(e.target.checked)}
                      disabled={sourceType === "image" || !!selectedVideoFile}
                    />
                    Live stream mode
                  </label>
                  <button
                    onClick={() => {
                    void analyze(isCompleteVideoMode);
                    }}
                    aria-disabled={loading || (sourceType === "image" ? !selectedFile : !sourceUrl.trim())}
                    disabled={loading || (sourceType === "image" ? !selectedFile : sourceType === "video" ? !(sourceUrl.trim() || selectedVideoFile) : !sourceUrl.trim())}
                    className="inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-white transition active:scale-[.98] disabled:opacity-60 bg-gradient-to-r from-indigo-600 to-blue-500 shadow-sm hover:from-indigo-700 hover:to-blue-600 focus:outline-none focus:ring-2 focus:ring-indigo-300"
                  >
                    {loading
                      ? "Analyzing..."
                      : isCompleteVideoMode
                        ? "Analyze every frame"
                        : liveMode && (sourceType === "video" || sourceType === "camera")
                          ? "Analyze stream"
                          : "Analyze"}
                  </button>
                  {loading && !isCompleteVideoMode && (
                    <button
                      type="button"
                      onClick={stopAnalysis}
                      className="inline-flex items-center justify-center rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-700 transition hover:bg-rose-100"
                    >
                      Stop
                    </button>
                  )}
                </div>
                {sourceType === "video" && videoPreviewUrl && (
                  <p className="text-[11px] leading-4 text-zinc-500">
                    Every decoded frame is analyzed locally; the annotated result preserves source order and timing. Full processing may take several minutes.
                  </p>
                )}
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
                    <div className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Source video</div>
                    <div className="relative h-[360px] overflow-hidden rounded-xl bg-black">
                      <video
                        ref={videoRef}
                        src={videoPreviewUrl}
                        controls
                        muted
                        playsInline
                        onLoadedMetadata={(event) => {
                          setVideoDuration(event.currentTarget.duration);
                          setVideoCurrentTime(event.currentTarget.currentTime);
                        }}
                        onTimeUpdate={(event) => setVideoCurrentTime(event.currentTarget.currentTime)}
                        onPlay={() => setVideoPlaying(true)}
                        onPause={() => {
                          setVideoPlaying(false);
                          if (!videoRef.current?.ended && !analysisAbortRef.current) {
                            setAnalysisStatus("paused");
                          }
                        }}
                        onEnded={() => {
                          setVideoPlaying(false);
                          if (!analysisAbortRef.current && analyzedFrames > 0) {
                            setAnalysisStatus("completed");
                          }
                        }}
                        className="h-full w-full object-contain"
                      />
                      <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full" />
                    </div>
                    {processedVideoUrl ? (
                      <p className="mt-3 text-xs text-zinc-500">
                        {analyzedFrames} frames analyzed. Scrub the annotated result to inspect detections frame by frame.
                      </p>
                    ) : (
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
                    )}
                  </div>
                )}
                <div>
                  {!processedVideoUrl && <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={showProductDetections}
                        onChange={event => setShowProductDetections(event.target.checked)}
                      />
                      <span className="text-green-700">Products ({detections.products.length})</span>
                    </label>
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={showShelfRows}
                        onChange={event => setShowShelfRows(event.target.checked)}
                      />
                      <span className="text-blue-700">
                        {selectedShelfLayout ? "Category zones" : "Shelf areas"} ({detections.shelves.length})
                      </span>
                    </label>
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={showEmptySpaces}
                        onChange={event => setShowEmptySpaces(event.target.checked)}
                      />
                      <span className="text-rose-700">Empty spaces ({detections.emptySpaces.length})</span>
                    </label>
                  </div>}
                  {processedVideoUrl ? (
                    <div className="h-[360px] w-full overflow-hidden rounded-xl bg-black">
                      <video
                        key={processedVideoUrl}
                        src={processedVideoUrl}
                        controls
                        playsInline
                        className="h-full w-full object-contain"
                      />
                    </div>
                  ) : imageUrl ? (
                    <div className="relative h-[360px] w-full overflow-hidden rounded-xl bg-zinc-50">
                      <img
                        src={imageUrl}
                        alt="Processed detection"
                        className="h-full w-full object-contain"
                        onLoad={event => setProcessedImageSize({
                          width: event.currentTarget.naturalWidth,
                          height: event.currentTarget.naturalHeight,
                        })}
                      />
                      {processedImageSize.width > 0 && processedImageSize.height > 0 && (
                        <svg
                          className="pointer-events-none absolute inset-0 h-full w-full"
                          viewBox={`0 0 ${processedImageSize.width} ${processedImageSize.height}`}
                          preserveAspectRatio="xMidYMid meet"
                          aria-hidden="true"
                        >
                          <defs>
                            <pattern
                              id="empty-product-overlap"
                              width="8"
                              height="8"
                              patternUnits="userSpaceOnUse"
                              patternTransform="rotate(45)"
                            >
                              <rect width="8" height="8" fill="#f59e0b" fillOpacity="0.12" />
                              <line x1="0" y1="0" x2="0" y2="8" stroke="#b45309" strokeWidth="1" />
                            </pattern>
                          </defs>
                          {showShelfRows && detections.shelfRows.map(({ points, name }, index) => (
                            <polygon
                              key={`shelf-row-${index}`}
                              points={points.map(({ x, y }) => `${x},${y}`).join(" ")}
                              fill={ZONE_COLORS[index % ZONE_COLORS.length]}
                              fillOpacity="0.3"
                              stroke={ZONE_COLORS[index % ZONE_COLORS.length]}
                              strokeWidth="1.5"
                              strokeLinejoin="round"
                              vectorEffect="non-scaling-stroke"
                            >
                              <title>{name || "Detected shelf row"}</title>
                            </polygon>
                          ))}
                          {showEmptySpaces && detections.emptySpaces.map(({ points, maskStatus }, index) => {
                            const isBoxFallback = maskStatus === "bbox_fallback";
                            return (
                              <g key={`empty-${index}`}>
                                <polygon
                                  points={points.map(({ x, y }) => `${x},${y}`).join(" ")}
                                  fill={isBoxFallback ? "#facc15" : "#f97316"}
                                  fillOpacity="0.12"
                                  stroke={isBoxFallback ? "#ca8a04" : "#ea580c"}
                                  strokeWidth="1.6"
                                  strokeDasharray={isBoxFallback ? "5 3" : undefined}
                                  strokeLinejoin="round"
                                  vectorEffect="non-scaling-stroke"
                                >
                                  <title>
                                    {`Empty space${isBoxFallback ? " (mask unavailable, box shown)" : ""}`}
                                  </title>
                                </polygon>
                              </g>
                            );
                          })}
                          {showProductDetections && detections.products.map(({ x1, y1, x2, y2 }, index) => (
                            <rect
                              key={`product-${index}`}
                              x={x1}
                              y={y1}
                              width={x2 - x1}
                              height={y2 - y1}
                              fill="#22c55e"
                              fillOpacity="0.05"
                              stroke="#16a34a"
                              strokeWidth="1.25"
                              vectorEffect="non-scaling-stroke"
                            >
                              <title>{`Product ${index + 1}`}</title>
                            </rect>
                          ))}
                          {showEmptySpaces && detections.emptyProductOverlaps.map(({ points }, index) => (
                            <polygon
                              key={`empty-product-overlap-${index}`}
                              points={points.map(({ x, y }) => `${x},${y}`).join(" ")}
                              fill="url(#empty-product-overlap)"
                              stroke="#b45309"
                              strokeWidth="1.25"
                              strokeDasharray="4 3"
                              strokeLinejoin="round"
                              vectorEffect="non-scaling-stroke"
                            >
                              <title>Product detection overlaps an empty-space prediction; excluded from empty-area statistics.</title>
                            </polygon>
                          ))}
                        </svg>
                      )}
                    </div>
                  ) : (
                    <div className="flex h-[360px] items-center justify-center rounded-xl border border-dashed border-zinc-300 text-sm text-zinc-500">
                      Annotated results will appear here after analysis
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
                      <td className="px-3 py-2 font-medium">{s.displayName ?? s.name ?? `Shelf ${s.id}`}</td>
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
                    <div className="font-medium">{a.shelfName || `Shelf ${a.shelfId}`}</div>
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

      {layoutEditorOpen && shelfLayoutEditorImage && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4">
          <div className="flex max-h-[95vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
            <div className="flex items-start justify-between border-b border-zinc-200 px-5 py-4">
              <div>
                <h2 className="text-lg font-semibold">Configure product categories</h2>
                <p className="mt-1 text-sm text-zinc-500">Click around each shelf area to draw a polygon, then name its category.</p>
              </div>
              <button
                type="button"
                onClick={() => setLayoutEditorOpen(false)}
                className="rounded-lg border border-zinc-200 px-3 py-1.5 text-sm text-zinc-600 hover:bg-zinc-50"
              >
                Close
              </button>
            </div>

            <div className="grid min-h-0 flex-1 gap-4 overflow-y-auto p-5 lg:grid-cols-[minmax(0,1fr)_300px]">
              <div className="flex min-h-[300px] items-center justify-center overflow-hidden rounded-xl bg-zinc-900/5 p-2">
                <div className="relative flex max-h-[68vh] max-w-full items-center justify-center">
                  <img
                    src={shelfLayoutEditorImage}
                    alt="Image for drawing shelf category polygons"
                    className="block max-h-[68vh] max-w-full object-contain"
                    onLoad={event => setEditorImageSize({
                      width: event.currentTarget.naturalWidth,
                      height: event.currentTarget.naturalHeight,
                    })}
                  />
                  {editorImageSize.width > 0 && editorImageSize.height > 0 && (
                    <svg
                      viewBox={`0 0 ${editorImageSize.width} ${editorImageSize.height}`}
                      preserveAspectRatio="xMidYMid meet"
                      className="absolute inset-0 h-full w-full cursor-crosshair"
                      onClick={event => {
                        const matrix = event.currentTarget.getScreenCTM();
                        if (!matrix) return;
                        const cursor = event.currentTarget.createSVGPoint();
                        cursor.x = event.clientX;
                        cursor.y = event.clientY;
                        const point = cursor.matrixTransform(matrix.inverse());
                        const x = point.x / editorImageSize.width;
                        const y = point.y / editorImageSize.height;
                        if (x < 0 || x > 1 || y < 0 || y > 1) return;
                        setDrawingPoints(current => [...current, { x, y }]);
                        setEditorError(null);
                      }}
                    >
                      {layoutDraftZones.map((zone, index) => {
                        const color = ZONE_COLORS[index % ZONE_COLORS.length];
                        return (
                        <g key={zone.id}>
                          <polygon
                            points={zone.points.map(({ x, y }) => `${x * editorImageSize.width},${y * editorImageSize.height}`).join(" ")}
                            fill={color}
                            fillOpacity="0.34"
                            stroke={color}
                            strokeWidth="2.5"
                            vectorEffect="non-scaling-stroke"
                          />
                          <text
                            x={zone.points[0].x * editorImageSize.width + 8}
                            y={zone.points[0].y * editorImageSize.height + 20}
                            fill="#ffffff"
                            stroke={color}
                            strokeWidth="3"
                            paintOrder="stroke"
                            fontSize="16"
                            fontWeight="700"
                          >
                            {zone.name || `Category ${index + 1}`}
                          </text>
                        </g>
                      );})}
                      {drawingPoints.length > 0 && (
                        <>
                          {drawingPoints.length >= 2 && (
                            <polyline
                              points={drawingPoints.map(({ x, y }) => `${x * editorImageSize.width},${y * editorImageSize.height}`).join(" ")}
                              fill="none"
                              stroke="#f59e0b"
                              strokeWidth="2"
                              strokeDasharray="5 4"
                              vectorEffect="non-scaling-stroke"
                            />
                          )}
                          {drawingPoints.map(({ x, y }, index) => (
                            <circle
                              key={`drawing-point-${index}`}
                              cx={x * editorImageSize.width}
                              cy={y * editorImageSize.height}
                              r="4"
                              fill="#f59e0b"
                              stroke="#ffffff"
                              strokeWidth="1.5"
                              vectorEffect="non-scaling-stroke"
                            />
                          ))}
                        </>
                      )}
                    </svg>
                  )}
                </div>
              </div>

              <div className="space-y-4">
                <label className="block text-sm font-medium text-zinc-700">
                  Camera name
                  <input
                    value={layoutName}
                    onChange={event => setLayoutName(event.target.value)}
                    maxLength={100}
                    placeholder="e.g. Camera 1"
                    className="mt-1 w-full rounded-lg border border-zinc-200 px-3 py-2 text-sm"
                  />
                </label>
                <label className="block text-sm font-medium text-zinc-700">
                  Aisle
                  <input
                    value={layoutAisleName}
                    onChange={event => setLayoutAisleName(event.target.value)}
                    maxLength={100}
                    placeholder="e.g. Drinks aisle"
                    className="mt-1 w-full rounded-lg border border-zinc-200 px-3 py-2 text-sm"
                  />
                </label>
                <label className="block text-sm font-medium text-zinc-700">
                  Camera stream URL (optional)
                  <input
                    value={layoutSourceUrl}
                    onChange={event => setLayoutSourceUrl(event.target.value)}
                    placeholder="Link this layout to a camera URL for automatic selection"
                    className="mt-1 w-full rounded-lg border border-zinc-200 px-3 py-2 text-sm"
                  />
                </label>
                <label className="block text-sm font-medium text-zinc-700">
                  Category for the polygon
                  <input
                    value={zoneCategoryName}
                    onChange={event => setZoneCategoryName(event.target.value)}
                    maxLength={100}
                    placeholder="e.g. Soft drinks"
                    className="mt-1 w-full rounded-lg border border-zinc-200 px-3 py-2 text-sm"
                  />
                </label>
                <div className="text-xs text-zinc-500">
                  Click at least 3 points on the image. Coordinates are saved proportionally, so the layout can be reused with resized frames from the same camera view.
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={addShelfZone}
                    className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                  >
                    Add category ({drawingPoints.length} points)
                  </button>
                  <button
                    type="button"
                    onClick={() => setDrawingPoints(points => points.slice(0, -1))}
                    disabled={drawingPoints.length === 0}
                    className="rounded-lg border border-zinc-200 px-3 py-2 text-sm disabled:opacity-50"
                  >
                    Undo point
                  </button>
                </div>

                <div className="space-y-2">
                  <div className="text-sm font-semibold">Categories ({layoutDraftZones.length})</div>
                  {layoutDraftZones.map((zone, index) => (
                    <div key={zone.id} className="flex items-center justify-between gap-2 rounded-lg border border-zinc-200 px-3 py-2 text-sm">
                      <span className="flex min-w-0 items-center gap-2">
                        <span
                          className="h-3 w-3 shrink-0 rounded-sm"
                          style={{ backgroundColor: ZONE_COLORS[index % ZONE_COLORS.length] }}
                        />
                        <span className="truncate">{zone.name}</span>
                      </span>
                      <button
                        type="button"
                        onClick={() => setLayoutDraftZones(zones => zones.filter(candidate => candidate.id !== zone.id))}
                        className="text-xs font-medium text-rose-600 hover:underline"
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                </div>

                {editorError && <p className="text-sm text-rose-600" role="alert">{editorError}</p>}
                <div className="flex flex-wrap gap-2 border-t border-zinc-200 pt-4">
                  <button
                    type="button"
                    onClick={() => void saveShelfLayout()}
                    disabled={savingLayout}
                    className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                  >
                    {savingLayout ? "Saving…" : "Save layout"}
                  </button>
                  {selectedShelfLayout && (
                    <button
                      type="button"
                      onClick={() => void deleteSelectedShelfLayout()}
                      className="rounded-lg border border-rose-200 px-3 py-2 text-sm font-medium text-rose-600 hover:bg-rose-50"
                    >
                      Delete layout
                    </button>
                  )}
                </div>
              </div>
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
                          placeholder="42101426 or +21642101426"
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

                  <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    <div className="font-semibold">Refill alert policy</div>
                    <p className="mt-1">
                      Notify when any section is at least 20% empty. The overall empty percentage is shown as context.
                      Notification percentages are rounded to the nearest 5%.
                    </p>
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

                  <div className="mt-2 text-xs text-zinc-500">
                    Choose product and shelf-row overlays above the preview. Empty-space polygons are always shown.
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
