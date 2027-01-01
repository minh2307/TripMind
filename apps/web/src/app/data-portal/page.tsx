"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { isAdminRole, useAuth } from "@/lib/auth";
import { Footer } from "@/components/Footer";
import { FieldError } from "@/components/FieldError";
import { validateJsonObject, validateUuid } from "@/lib/validation";

interface ProvinceCoverage {
  province_code: string;
  province_name: string;
  total_pois: number;
  missing_hours: number;
  missing_price: number;
  pct_has_hours: number;
  pct_has_price: number;
  pct_stale: number;
  avg_dq_score: number;
}

interface GoldReport {
  release_id: string;
  processing_date: string;
  date_key: number | null;
  provinces: ProvinceCoverage[];
  source_names: string[];
  search_count: number;
  zero_result_count: number;
  search_demand_daily?: { date_key: number; search_count: number; zero_result_count: number }[];
  affiliate_clicks: Record<string, number>;
  destinations: { total: number; items: {
    destination_id: string; canonical_name: string; source_name: string;
    has_opening_hours: boolean; has_ticket_price: boolean;
  }[] };
}

const affiliateLabels = { HOTEL: "Lưu trú", FOOD: "Ăn uống", ACTIVITY: "Hoạt động", TRANSPORT: "Di chuyển" };
const blankGoldFilters = { release_id: "", source_name: "", date_from: "", date_to: "" };
const PAGE_SIZE = 10;

function goldParams(filters: typeof blankGoldFilters) {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => { if (value.trim()) params.set(key, value.trim()); });
  return params;
}

function displayDateKey(key: number) {
  return String(key).replace(/^(\d{4})(\d{2})(\d{2})$/, "$1-$2-$3");
}

interface PipelineRunRow {
  id: string;
  dag_id: string;
  layer: string;
  source_name: string | null;
  status: string;
  records_in: number;
  records_out: number;
  records_quarantined: number;
}

interface QuarantineRow {
  quarantine_id?: string;
  id?: string;
  source_name?: string;
  raw_name?: string;
  dq_rule_failed?: string;
  failure_reason?: string;
  province_code?: string;
  resolution_status?: string;
  destination_id?: string;
  failed_at?: string;
}

interface LineageResult {
  destination_id: string;
  canonical_name: string;
  lineage_records: {
    lineage_id: string;
    bronze_object_uri: string;
    silver_record_id: string;
    gold_snapshot_id: string;
    release_id?: string;
    source_name?: string;
    bronze_ingestion_id?: string;
  }[];
}

export default function DataPortalPage() {
  const { user, token, loading: authLoading } = useAuth();
  const [report, setReport] = useState<GoldReport | null>(null);
  const [drill, setDrill] = useState<{ province: ProvinceCoverage; offset: number } | null>(null);
  const [drillReport, setDrillReport] = useState<GoldReport | null>(null);
  const [goldDraft, setGoldDraft] = useState(blankGoldFilters);
  const [goldFilters, setGoldFilters] = useState(blankGoldFilters);
  const [exporting, setExporting] = useState(false);
  const [loading, setLoading] = useState(false);
  const [health, setHealth] = useState<{ ready: boolean; detail: string } | null>(null);
  const [runs, setRuns] = useState<PipelineRunRow[] | null>([]);
  const [quarantine, setQuarantine] = useState<QuarantineRow[]>([]);
  const [queueTotal, setQueueTotal] = useState<number | null>(0);
  const [queueOffset, setQueueOffset] = useState(0);
  const [reviewStatus, setReviewStatus] = useState("OPEN");
  const [queueSource, setQueueSource] = useState("");
  const [corrections, setCorrections] = useState<Record<string, string>>({});
  const [provinceSearch, setProvinceSearch] = useState("");
  const [lineageId, setLineageId] = useState("");
  const [lineageResult, setLineageResult] = useState<LineageResult | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lineageError, setLineageError] = useState<string | undefined>(undefined);
  const [quarantineErrors, setQuarantineErrors] = useState<Record<string, string | undefined>>({});
  const [resolving, setResolving] = useState<string | null>(null);
  const provinces = report?.provinces ?? [];
  const drillRows = drillReport?.destinations;
  const maxDailySearches = (report?.search_demand_daily ?? []).reduce((max, row) => Math.max(max, row.search_count), 1);

  const loadPortal = useCallback(async (signal?: AbortSignal) => {
    if (!token || !isAdminRole(user?.role)) return;
    setError(null);
    setLoading(true);
    setHealth(null);
    const queue = new URLSearchParams({
      limit: String(PAGE_SIZE), offset: String(queueOffset), review_status: reviewStatus,
    });
    if (queueSource) queue.set("source_name", queueSource);
    const readiness = apiFetch<{ status: string }>("/ready", { token: null, cache: "no-store", signal })
      .then((result) => {
        if (!signal?.aborted) setHealth({ ready: result.status === "ready", detail: "" });
      })
      .catch((err: unknown) => {
        if (!signal?.aborted) setHealth({ ready: false, detail: err instanceof ApiError ? err.message : "Không kết nối được tới API." });
      });
    const [gold, pipelines, review] = await Promise.allSettled([
      apiFetch<GoldReport>(`/api/v1/analytics/coverage/gold?${goldParams(goldFilters)}`, { signal }),
      apiFetch<{ items: PipelineRunRow[] }>("/api/v1/pipeline-runs?limit=20", { signal }),
      apiFetch<{ items: QuarantineRow[]; total: number }>(`/api/v1/quarantine?${queue}`, { signal }),
    ]);
    if (signal?.aborted) return;
    setReport(gold.status === "fulfilled" ? gold.value : null);
    setRuns(pipelines.status === "fulfilled" ? pipelines.value.items : null);
    setQuarantine(review.status === "fulfilled" ? review.value.items : []);
    setQueueTotal(review.status === "fulfilled" ? review.value.total ?? review.value.items.length : null);
    const failures = [gold, pipelines, review].flatMap((item) => item.status === "rejected"
      ? [item.reason instanceof ApiError ? item.reason.message : "Không thể tải một phần dữ liệu."] : []);
    if (failures.length) setError([...new Set(failures)].join(" "));
    await readiness;
    if (!signal?.aborted) setLoading(false);
  }, [token, user?.role, goldFilters, queueOffset, reviewStatus, queueSource]);

  useEffect(() => {
    if (authLoading) return;
    const controller = new AbortController();
    void loadPortal(controller.signal);
    return () => controller.abort();
  }, [authLoading, loadPortal]);

  const releaseId = report?.release_id;
  useEffect(() => {
    setDrillReport(null);
    if (!releaseId || !drill) return;
    const controller = new AbortController();
    const params = goldParams({ ...goldFilters, release_id: releaseId });
    params.set("province_code", drill.province.province_code);
    params.set("limit", String(PAGE_SIZE));
    params.set("offset", String(drill.offset));
    apiFetch<GoldReport>(`/api/v1/analytics/coverage/gold?${params}`, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setDrillReport(result); })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(err instanceof ApiError ? err.message : "Không thể tải điểm đến của tỉnh.");
      });
    return () => controller.abort();
  }, [releaseId, drill, goldFilters]);

  async function downloadCoverage(format: "csv" | "parquet") {
    if (!releaseId || exporting || loading) return;
    setExporting(true);
    setError(null);
    try {
      const params = goldParams({ ...goldFilters, release_id: releaseId });
      params.set("format", format);
      const blob = await apiFetch(`/api/v1/analytics/coverage/export?${params}`, { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `gold-coverage-${releaseId.slice(0, 12)}.${format}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải báo cáo Gold.");
    } finally {
      setExporting(false);
    }
  }

  async function handleResolveQuarantine(qid: string, resolution: "APPROVED_REPLAY" | "DISCARDED") {
    if (resolving) return;
    setToast(null);
    setError(null);
    try {
      let correctedPayload: Record<string, unknown> | undefined;
      if (resolution === "APPROVED_REPLAY") {
        const jsonErr = validateJsonObject(corrections[qid] || "", "dữ liệu đã xác minh (JSON)");
        if (jsonErr) {
          setQuarantineErrors((prev) => ({ ...prev, [qid]: jsonErr }));
          setError(jsonErr);
          return;
        }
        correctedPayload = JSON.parse((corrections[qid] || "").trim()) as Record<string, unknown>;
      }
      setQuarantineErrors((prev) => ({ ...prev, [qid]: undefined }));
      setResolving(qid);
      const result = await apiFetch<{ status: string }>(`/api/v1/quarantine/${qid}/resolve`, {
        method: "POST",
        body: JSON.stringify({ resolution, corrected_payload: correctedPayload, note: "Reviewed via /data-portal" }),
      });
      setToast(result.status === "APPROVED_REPLAY"
        ? "Đã xếp hàng kiểm định lại dữ liệu đã sửa."
        : result.status === "REPLAYED" ? "Dữ liệu đã qua kiểm định lại." : "Đã loại bỏ bản ghi khỏi hàng đợi.");
      if (reviewStatus === "OPEN" && quarantine.length === 1 && queueOffset > 0) setQueueOffset(queueOffset - PAGE_SIZE);
      else await loadPortal();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof SyntaxError ? "JSON chưa hợp lệ." : "Không thể xử lý bản ghi.");
    } finally {
      setResolving(null);
    }
  }

  async function handleLookupLineage(e: FormEvent) {
    e.preventDefault();
    const idErr = validateUuid(lineageId, "UUID điểm đến");
    if (idErr) {
      setLineageError(idErr);
      return;
    }
    setLineageError(undefined);
    await lookupLineage(lineageId.trim());
  }

  async function lookupLineage(id: string) {
    setError(null);
    setLineageResult(null);
    try {
      const res = await apiFetch<LineageResult>(
        `/api/v1/destinations/${encodeURIComponent(id)}/lineage`
      );
      setLineageResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm thấy Lineage cho POI ID này.");
    }
  }

  if (!authLoading && (!user || !isAdminRole(user.role))) {
    return (
      <div className="max-w-lg mx-auto my-12 rounded-2xl border border-tertiary-fixed-dim bg-tertiary-fixed p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-tertiary">admin_panel_settings</span>
        <h1 className="mt-3 font-headline-sm text-headline-sm text-on-tertiary-fixed">
          Trang này dành cho quản trị viên
        </h1>
        <p className="mt-1 text-body-md text-on-tertiary-fixed-variant">
          {user ? "Tài khoản hiện tại không có quyền xem dữ liệu quản trị." : "Đăng nhập bằng tài khoản quản trị để tiếp tục."}
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-primary px-5 py-2.5 text-body-sm font-semibold text-on-primary"
        >
          {user ? "Đổi tài khoản" : "Đăng nhập"}
        </Link>
      </div>
    );
  }

  const totalPois = provinces.reduce((sum, p) => sum + p.total_pois, 0);
  const coveredProvinces = provinces.filter((p) => p.total_pois > 0).length;
  const avgStale =
    totalPois > 0
      ? (provinces.reduce((sum, p) => sum + p.pct_stale * p.total_pois, 0) / totalPois).toFixed(1)
      : "0.0";

  const filteredProvinces = provinces.filter(
    (p) =>
      !provinceSearch.trim() ||
      p.province_name.toLowerCase().includes(provinceSearch.toLowerCase()) ||
      p.province_code.toLowerCase().includes(provinceSearch.toLowerCase())
  );

  return (
    <>
      <div className="flex w-full min-h-[calc(100vh-4rem)]">
        {/* Left Sidebar (220px — exact Stitch) */}
        <aside className="w-[220px] shrink-0 hidden lg:flex flex-col bg-surface-container-lowest border-r border-outline-variant px-3 justify-between py-4">
          <div className="space-y-1">
            <div className="px-3 pb-2">
              <span className="font-mono-sm text-outline uppercase tracking-wider">
                Data Operations
              </span>
            </div>
            <a
              href="#coverage"
              className="flex items-center gap-2.5 px-3 py-2.5 rounded-lg bg-primary-fixed text-on-primary-fixed-variant font-body-md font-semibold"
            >
              <span>Độ phủ 34 tỉnh</span>
            </a>
            <a
              href="#pipelines"
              className="flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-on-surface-variant hover:bg-surface-container-low hover:text-primary"
            >
              <span>Pipeline &amp; DQ Runs</span>
            </a>
            <a
              href="#quarantine"
              className="flex items-center justify-between px-3 py-2.5 rounded-lg text-on-surface-variant hover:bg-surface-container-low hover:text-primary"
            >
              <span>Hàng đợi Quarantine</span>
              <span className="px-1.5 py-0.5 rounded-full bg-error-container text-on-error-container font-mono-sm font-semibold">
                {queueTotal ?? "–"}
              </span>
            </a>
            <a
              href="#lineage"
              className="flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-on-surface-variant hover:bg-surface-container-low hover:text-primary"
            >
              <span>Data Lineage</span>
            </a>
          </div>

        </aside>

        {/* Main Operational Content */}
        <div className="flex-1 min-w-0 p-4 md:p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="font-headline-md text-headline-md text-on-surface">
                Giám sát chất lượng dữ liệu
              </h1>
              <p className="font-body-md text-on-surface-variant mt-0.5">
                Bảng điều khiển chất lượng dữ liệu (DQ Gate) &amp; phân bổ POI theo chuẩn Nghị quyết
                202/2025.
              </p>
            </div>
            <div className="space-y-1 text-body-sm">
              <div className="flex flex-wrap items-center gap-3">
                <span role="status" className={health?.ready ? "text-primary" : "text-on-surface-variant"}>
                  {health?.ready ? "Sẵn sàng" : health ? "Không sẵn sàng" : "Đang kiểm tra"}
                </span>
                <button type="button" disabled={loading} onClick={() => void loadPortal()}
                  className="rounded-lg border border-outline-variant px-3 py-2 font-semibold text-primary">
                  {loading ? "Đang tải…" : "Tải lại dữ liệu"}
                </button>
              </div>
              {health?.detail && <p className="text-error">{health.detail}</p>}
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-error bg-error-container p-3 text-body-sm text-on-error-container">
              {error}
            </div>
          )}
          {toast && (
            <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed p-3 text-body-sm font-medium text-on-primary-fixed-variant">
              {toast}
            </div>
          )}

          {/* 1. Top Health KPI Row */}
          <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Tổng POI Gold hợp lệ</span>
              <div className="font-mono-lg text-on-surface mt-2">{report ? `${totalPois} POIs` : "–"}</div>
              {report && <div className="font-mono-sm text-primary mt-1">Release {report.release_id.slice(0, 12)}</div>}
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Độ phủ hành chính</span>
              <div className="font-mono-lg text-on-surface mt-2">
                {report ? `${coveredProvinces} / ${provinces.length} tỉnh` : "–"}
              </div>
              <div className="font-mono-sm text-on-surface-variant mt-1">Chuẩn NQ 202/2025</div>
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Tỷ lệ dữ liệu STALE</span>
              <div className="font-mono-lg text-tertiary mt-2">{report ? `${avgStale}%` : "–"}</div>
              <div className="font-mono-sm text-on-surface-variant mt-1">Theo snapshot Gold</div>
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Kết quả hàng đợi đang lọc</span>
              <div className="font-mono-lg text-error mt-2">{queueTotal === null ? "–" : `${queueTotal} bản ghi`}</div>
            </div>
          </section>

          {/* 2. 34-Province Coverage Scorecard */}
          <section
            id="coverage"
            className="bg-surface-container-lowest border border-outline-variant rounded-xl flex flex-col overflow-hidden"
          >
            <div className="border-b border-outline-variant flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4">
              <div>
                <h2 className="font-headline-sm text-headline-sm text-on-surface">
                  Bảng điểm Độ phủ 34 Tỉnh/Thành
                </h2>
                <p className="font-mono-sm text-on-surface-variant mt-0.5">
                  {report?.date_key ? `Snapshot ${displayDateKey(report.date_key)}`
                    : "Chưa có snapshot trong khoảng ngày đã chọn"}
                </p>
              </div>
              <input
                type="text"
                value={provinceSearch}
                onChange={(e) => setProvinceSearch(e.target.value)}
                placeholder="Tìm tỉnh/thành..."
                className="w-full sm:w-64 h-9 px-3 rounded-lg bg-surface-container-low border border-outline-variant font-body-sm"
              />
            </div>
            <form noValidate onSubmit={(event) => {
              event.preventDefault();
              if (goldDraft.release_id.trim() && !/^[a-f0-9]{64}$/.test(goldDraft.release_id.trim())) {
                setError("Mã release phải gồm 64 ký tự hex.");
                return;
              }
              if (goldDraft.date_from && goldDraft.date_to && goldDraft.date_from > goldDraft.date_to) {
                setError("Từ ngày phải trước hoặc bằng đến ngày.");
                return;
              }
              setDrill(null);
              setGoldFilters({ ...goldDraft });
            }} className="flex flex-wrap items-end gap-3 border-b border-outline-variant p-4 text-body-sm">
              <label className="grid gap-1">
                Release Gold
                <input value={goldDraft.release_id} onChange={(event) => setGoldDraft({ ...goldDraft, release_id: event.target.value })}
                  placeholder="Đang công bố" className="rounded border border-outline-variant p-2" />
              </label>
              <label className="grid gap-1">
                Nguồn dữ liệu Gold
                <select value={goldDraft.source_name} onChange={(event) => setGoldDraft({ ...goldDraft, source_name: event.target.value })}
                  className="rounded border border-outline-variant p-2">
                  <option value="">Tất cả nguồn</option>
                  {[...new Set([...(report?.source_names ?? []), goldDraft.source_name].filter(Boolean))]
                    .map((source) => <option key={source}>{source}</option>)}
                </select>
              </label>
              <label className="grid gap-1">
                Từ ngày Gold
                <input type="date" value={goldDraft.date_from} onChange={(event) => setGoldDraft({ ...goldDraft, date_from: event.target.value })}
                  className="rounded border border-outline-variant p-2" />
              </label>
              <label className="grid gap-1">
                Đến ngày Gold
                <input type="date" value={goldDraft.date_to} onChange={(event) => setGoldDraft({ ...goldDraft, date_to: event.target.value })}
                  className="rounded border border-outline-variant p-2" />
              </label>
              <button type="submit" disabled={loading} className="rounded-lg bg-primary px-3 py-2 text-on-primary">
                Áp dụng bộ lọc Gold
              </button>
              {(["csv", "parquet"] as const).map((format) => (
                <button key={format} type="button" disabled={!report || loading || exporting}
                  onClick={() => void downloadCoverage(format)}
                  className="rounded-lg border border-outline-variant px-3 py-2 text-primary">
                  Tải {format === "csv" ? "CSV" : "Parquet"}
                </button>
              ))}
            </form>
            {report && (
              <div className="grid gap-3 border-b border-outline-variant p-4 text-body-sm md:grid-cols-2">
                <div>
                  <p className="font-semibold">Nhu cầu tìm kiếm</p>
                  <p>{report.search_count} lượt tìm • {report.zero_result_count} lượt không có kết quả</p>
                  <ul className="max-h-32 overflow-y-auto" aria-label="Lượt tìm theo ngày">
                    {report.search_demand_daily?.map((row) => (
                      <li key={row.date_key} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-2">
                        <span>{displayDateKey(row.date_key)}</span>
                        <meter aria-label={`Lượt tìm ngày ${displayDateKey(row.date_key)}`}
                          max={maxDailySearches} value={row.search_count} className="w-full" />
                        <span>{row.search_count}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <div aria-label="Lượt nhấp đối tác theo nhóm">
                  <p className="font-semibold">Lượt nhấp đối tác</p>
                  {Object.entries(affiliateLabels).map(([group, label]) => (
                    <div key={group} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-2">
                      <span>{label}</span>
                      <meter aria-label={`Lượt nhấp đối tác ${label}`}
                        max={Math.max(1, ...Object.values(report.affiliate_clicks ?? {}))}
                        value={report.affiliate_clicks?.[group] ?? 0} className="w-full" />
                      <span>{report.affiliate_clicks?.[group] ?? 0}</span>
                    </div>
                  ))}
                </div>
                {goldFilters.source_name && <p className="text-on-surface-variant">Bộ lọc nguồn áp dụng cho độ phủ POI.</p>}
              </div>
            )}

            <div className="overflow-x-auto max-h-96">
              <table aria-label="Độ phủ theo tỉnh" className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-surface-container-low border-b border-outline-variant">
                  <tr>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant">Mã tỉnh</th>
                    <th className="py-3 px-4 font-body-sm font-semibold text-on-surface-variant">
                      Tên tỉnh mới
                    </th>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                      Tổng POI
                    </th>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                      % Giờ mở cửa
                    </th>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                      % Giá vé
                    </th>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                      % STALE
                    </th>
                    <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                      Avg DQ Score
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {filteredProvinces.map((p) => (
                    <tr key={p.province_code} className="hover:bg-surface-container-low">
                      <td className="px-4 font-mono-md text-on-surface-variant py-2.5">
                        {p.province_code}
                      </td>
                      <td className="px-4 font-body-md font-semibold text-on-surface py-2.5">
                        <button type="button" className="text-primary underline"
                          aria-expanded={drill?.province.province_code === p.province_code}
                          onClick={() => setDrill({ province: p, offset: 0 })}>{p.province_name}</button>
                      </td>
                      <td className="px-4 font-mono-md text-on-surface text-right py-2.5">
                        {p.total_pois}
                      </td>
                      <td className="px-4 font-mono-md text-right py-2.5">{p.pct_has_hours}% · Thiếu {p.missing_hours}</td>
                      <td className="px-4 font-mono-md text-right py-2.5">{p.pct_has_price}% · Thiếu {p.missing_price}</td>
                      <td className="px-4 font-mono-md text-primary text-right py-2.5">
                        {p.pct_stale}%
                      </td>
                      <td className="px-4 text-right py-2.5">
                        <span className="inline-flex px-2 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-mono-sm font-semibold">
                          {p.avg_dq_score}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {drill && (
              <section className="space-y-2 border-t border-outline-variant p-4 text-body-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold">Điểm đến · {drill.province.province_name}</h3>
                  <button type="button" onClick={() => setDrill(null)} className="text-primary underline">Đóng chi tiết</button>
                </div>
                {drillReport && (
                  <p>{drillReport.search_count} lượt tìm · {Object.entries(affiliateLabels).map(([group, label]) =>
                    `${label}: ${drillReport.affiliate_clicks[group]}`).join(" · ")}</p>
                )}
                {drillRows?.total === 0 && <p>Không có điểm đến khớp bộ lọc.</p>}
                {drillRows?.items.map((item) => (
                  <p key={item.destination_id} className="flex flex-wrap items-center justify-between gap-2">
                    <span>{item.canonical_name} · {item.source_name}
                      {!item.has_opening_hours && " · Thiếu giờ"}
                      {!item.has_ticket_price && " · Thiếu giá"}
                    </span>
                    <button type="button" className="text-primary underline" onClick={() => {
                      setLineageId(item.destination_id);
                      void lookupLineage(item.destination_id);
                      document.getElementById("lineage")?.scrollIntoView({ block: "start" });
                    }}>Truy vết {item.canonical_name}</button>
                  </p>
                ))}
                {drillRows && drillRows.total > PAGE_SIZE && (
                  <div className="flex gap-3 text-primary">
                    <button type="button" disabled={!drill.offset} onClick={() => setDrill({ ...drill, offset: drill.offset - PAGE_SIZE })}>Trang trước điểm đến</button>
                    <button type="button" disabled={drill.offset + PAGE_SIZE >= drillRows.total}
                      onClick={() => setDrill({ ...drill, offset: drill.offset + PAGE_SIZE })}>Trang sau điểm đến</button>
                  </div>
                )}
              </section>
            )}
          </section>

          {/* 3. Bottom 50/50 Split: PipelineRun + Visual Lineage & Quarantine */}
          <section className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div
              id="pipelines"
              className="bg-surface-container-lowest border border-outline-variant rounded-xl flex flex-col overflow-hidden"
            >
              <div className="p-5 border-b border-outline-variant">
                <h2 className="font-headline-sm text-headline-sm text-on-surface">
                  Lịch sử PipelineRun &amp; Great Expectations DQ Gate
                </h2>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-outline-variant bg-surface-container-low">
                      <th className="py-3 px-4 font-mono-sm text-on-surface-variant">DAG ID</th>
                      <th className="py-3 px-4 font-mono-sm text-on-surface-variant">Trạng thái</th>
                      <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                        In / Out
                      </th>
                      <th className="py-3 px-4 font-mono-sm text-on-surface-variant text-right">
                        Quarantined
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant">
                    {!runs?.length ? (
                      <tr>
                        <td colSpan={4} className="py-6 text-center text-on-surface-variant">
                          {runs ? "Chưa có lần chạy pipeline nào." : "Chưa tải được lịch sử pipeline."}
                        </td>
                      </tr>
                    ) : (
                      runs.map((r) => (
                        <tr key={r.id} className="hover:bg-surface-container-low">
                          <td className="py-3 px-4 font-mono-sm text-on-surface">{r.dag_id}</td>
                          <td className="py-3 px-4">
                            <span className="inline-flex px-2 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-mono-sm font-semibold">
                              {r.status}
                            </span>
                          </td>
                          <td className="py-3 px-4 font-mono-sm text-right">
                            {r.records_in} / {r.records_out}
                          </td>
                          <td className="py-3 px-4 font-mono-sm text-right text-error font-semibold">
                            {r.records_quarantined}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="space-y-4" id="quarantine">
              <div
                id="lineage"
                className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 space-y-4"
              >
                <h2 className="font-headline-sm text-headline-sm text-on-surface">Truy vết nguồn dữ liệu</h2>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 items-center">
                  {[
                    { title: "Bronze", sub: "MinIO Iceberg" },
                    { title: "Silver", sub: "DuckDB Dedup" },
                    { title: "Gold", sub: "dbt Star Schema" },
                  ].map((s) => (
                    <div
                      key={s.title}
                      className="p-3 rounded-lg bg-surface-container-low border border-outline-variant text-center"
                    >
                      <div className="font-mono-sm text-primary font-semibold">{s.title}</div>
                      <div className="font-mono-sm text-on-surface-variant mt-0.5">{s.sub}</div>
                    </div>
                  ))}
                  <div className="p-3 rounded-lg bg-primary-fixed border border-primary-container text-center">
                    <div className="font-mono-sm text-on-primary-fixed-variant font-semibold">
                      Serving
                    </div>
                    <div className="font-mono-sm text-on-primary-fixed-variant mt-0.5">PostGIS</div>
                  </div>
                </div>

                <form noValidate onSubmit={handleLookupLineage} className="space-y-1">
                  <div className="flex gap-2">
                    <input
                      type="text"
                      aria-label="UUID điểm đến"
                      value={lineageId}
                      onChange={(e) => {
                        setLineageId(e.target.value);
                        if (lineageError) setLineageError(undefined);
                      }}
                      aria-invalid={Boolean(lineageError)}
                      aria-describedby={lineageError ? "lineage-id-error" : undefined}
                      placeholder="Tra cứu UUID destination_id..."
                      className={`flex-1 h-9 px-3 rounded-lg border bg-surface font-mono-sm ${
                        lineageError ? "border-error" : "border-outline-variant"
                      }`}
                    />
                    <button
                      type="submit"
                      className="px-4 h-9 rounded-lg bg-primary text-on-primary text-body-sm font-semibold"
                    >
                      Truy vết
                    </button>
                  </div>
                  <FieldError id="lineage-id-error" message={lineageError} className="text-xs font-medium text-error" />
                </form>

                {lineageResult && (
                  <div className="p-3 rounded-lg bg-surface-container-low border border-outline-variant font-mono-sm space-y-1">
                    <div className="font-bold text-on-surface">{lineageResult.canonical_name}</div>
                    {lineageResult.lineage_records.map((lr) => (
                      <div key={lr.lineage_id} className="text-on-surface-variant break-all">
                        {lr.bronze_object_uri} → {lr.silver_record_id} → {lr.gold_snapshot_id}
                        {lr.release_id && <p>Release {lr.release_id} · {lr.source_name}</p>}
                        {lr.bronze_ingestion_id && <p>Bronze ingestion {lr.bronze_ingestion_id}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Quarantine Inspector */}
              <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 space-y-3">
                <h3 className="font-headline-sm text-headline-sm text-on-surface">Kiểm duyệt dữ liệu ({queueTotal ?? "–"})</h3>
                <div className="flex flex-wrap gap-2 text-body-sm">
                  <label className="grid gap-1">
                    Trạng thái kiểm duyệt
                    <select value={reviewStatus} onChange={(e) => { setReviewStatus(e.target.value); setQueueOffset(0); }}
                      className="rounded border border-outline-variant p-2">
                      <option value="OPEN">Chờ duyệt</option>
                      <option value="APPROVED_REPLAY">Đang chờ kiểm định lại</option>
                      <option value="REPLAYED">Đã kiểm định lại</option>
                      <option value="DISCARDED">Đã loại bỏ</option>
                      <option value="ALL">Tất cả trạng thái</option>
                    </select>
                  </label>
                  <label className="grid gap-1">
                    Nguồn hàng đợi
                    <select value={queueSource} onChange={(e) => { setQueueSource(e.target.value); setQueueOffset(0); }}
                      className="rounded border border-outline-variant p-2">
                      <option value="">Tất cả nguồn</option>
                      <option value="USER_FEEDBACK">Phản hồi du khách</option>
                      {(report?.source_names ?? []).map((source) => <option key={source}>{source}</option>)}
                    </select>
                  </label>
                </div>
                {quarantine.length === 0 ? (
                  <p className="text-body-sm text-on-surface-variant">
                    {queueTotal === null ? "Chưa tải được hàng đợi kiểm duyệt." : "Hàng đợi Quarantine hiện đang trống."}
                  </p>
                ) : (
                  quarantine.map((item, idx) => {
                    const qid = item.quarantine_id || item.id;
                    return (
                      <div
                        key={qid || idx}
                        className="p-3.5 rounded-lg bg-surface-container-low border border-outline-variant space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-x-3 [overflow-wrap:anywhere]">
                          <span className="font-body-md font-semibold text-on-surface">
                            {item.raw_name || "Unnamed POI"} ({item.source_name || "Source"})
                          </span>
                          <span className="font-mono-sm text-error">
                            {item.dq_rule_failed || item.failure_reason || "DQ Gate"}
                          </span>
                        </div>
                        {item.resolution_status && <p className="text-body-sm">{item.resolution_status}</p>}
                        {qid && (!item.resolution_status || item.resolution_status === "OPEN") && (
                          <form
                            noValidate
                            onSubmit={(e) => {
                              e.preventDefault();
                              void handleResolveQuarantine(qid, "APPROVED_REPLAY");
                            }}
                            className="space-y-2"
                          >
                            <label className="block text-body-sm text-on-surface-variant">
                              Dữ liệu đã xác minh (JSON)
                              <textarea
                                value={corrections[qid] || ""}
                                onChange={(event) => {
                                  setCorrections((previous) => ({ ...previous, [qid]: event.target.value }));
                                  if (quarantineErrors[qid]) {
                                    setQuarantineErrors((prev) => ({ ...prev, [qid]: undefined }));
                                  }
                                }}
                                aria-invalid={Boolean(quarantineErrors[qid])}
                                placeholder={'{"latitude":16.06,"longitude":108.22}'}
                                className={`mt-1 block w-full rounded-lg border bg-surface p-2 font-mono-sm ${
                                  quarantineErrors[qid] ? "border-error" : "border-outline-variant"
                                }`}
                                rows={3}
                              />
                            </label>
                            <FieldError message={quarantineErrors[qid]} className="text-xs font-medium text-error" />
                            <div className="flex gap-2">
                              <button
                                type="submit"
                                disabled={Boolean(resolving)}
                                className="px-3 py-1.5 rounded-lg bg-tertiary-container text-on-tertiary text-body-sm font-semibold"
                              >
                                Duyệt &amp; Replay
                              </button>
                              <button
                                type="button"
                                disabled={Boolean(resolving)}
                                onClick={() => handleResolveQuarantine(qid, "DISCARDED")}
                                className="px-3 py-1.5 rounded-lg border border-outline-variant bg-white text-body-sm font-semibold"
                              >
                                Bỏ qua
                              </button>
                            </div>
                          </form>
                        )}
                      </div>
                    );
                  })
                )}
                {queueTotal !== null && queueTotal > PAGE_SIZE && (
                  <nav aria-label="Phân trang hàng đợi" className="flex items-center gap-3 text-body-sm">
                    <button type="button" disabled={loading || queueOffset === 0}
                      onClick={() => setQueueOffset(queueOffset - PAGE_SIZE)} className="text-primary">Trang trước hàng đợi</button>
                    <span>{queueOffset + 1}–{Math.min(queueOffset + PAGE_SIZE, queueTotal)} / {queueTotal}</span>
                    <button type="button" disabled={loading || queueOffset + PAGE_SIZE >= queueTotal}
                      onClick={() => setQueueOffset(queueOffset + PAGE_SIZE)} className="text-primary">Trang sau hàng đợi</button>
                  </nav>
                )}
              </div>
            </div>
          </section>
        </div>
      </div>
      <Footer />
    </>
  );
}
