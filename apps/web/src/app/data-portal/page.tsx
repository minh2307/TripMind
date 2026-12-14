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
  sub_type: string;
  total_pois: number;
  pct_has_hours: number;
  pct_has_price: number;
  pct_stale: number;
  avg_dq_score: number;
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
}

interface LineageResult {
  destination_id: string;
  canonical_name: string;
  lineage_records: {
    lineage_id: string;
    bronze_object_uri: string;
    silver_record_id: string;
    gold_snapshot_id: string;
  }[];
}

export default function DataPortalPage() {
  const { user, token, loading: authLoading } = useAuth();
  const [provinces, setProvinces] = useState<ProvinceCoverage[]>([]);
  const [runs, setRuns] = useState<PipelineRunRow[]>([]);
  const [quarantine, setQuarantine] = useState<QuarantineRow[]>([]);
  const [corrections, setCorrections] = useState<Record<string, string>>({});
  const [provinceSearch, setProvinceSearch] = useState("");
  const [lineageId, setLineageId] = useState("");
  const [lineageResult, setLineageResult] = useState<LineageResult | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lineageError, setLineageError] = useState<string | undefined>(undefined);
  const [quarantineErrors, setQuarantineErrors] = useState<Record<string, string | undefined>>({});

  const loadPortal = useCallback(async () => {
    if (!token || !isAdminRole(user?.role)) return;
    setError(null);
    try {
      const [covRes, runsRes, qRes] = await Promise.all([
        apiFetch<{ provinces: ProvinceCoverage[] }>("/api/v1/analytics/coverage"),
        apiFetch<{ items: PipelineRunRow[] }>("/api/v1/pipeline-runs?limit=20"),
        apiFetch<{ items: QuarantineRow[] }>("/api/v1/quarantine?limit=30"),
      ]);
      setProvinces(covRes.provinces || []);
      setRuns(runsRes.items || []);
      setQuarantine(qRes.items || []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải Data Portal.");
    }
  }, [token, user?.role]);

  useEffect(() => {
    if (!authLoading) {
      void loadPortal();
    }
  }, [authLoading, loadPortal]);

  async function handleResolveQuarantine(qid: string, resolution: "APPROVED_REPLAY" | "DISCARDED") {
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
      const result = await apiFetch<{ status: string }>(`/api/v1/quarantine/${qid}/resolve`, {
        method: "POST",
        body: JSON.stringify({ resolution, corrected_payload: correctedPayload, note: "Reviewed via /data-portal" }),
      });
      setToast(result.status === "APPROVED_REPLAY"
        ? "Đã xếp hàng kiểm định lại dữ liệu đã sửa."
        : result.status === "REPLAYED" ? "Dữ liệu đã qua kiểm định lại." : "Đã loại bỏ bản ghi khỏi hàng đợi.");
      await loadPortal();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof SyntaxError ? "JSON chưa hợp lệ." : "Không thể xử lý bản ghi.");
    }
  }

  async function handleLookupLineage(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLineageResult(null);
    const idErr = validateUuid(lineageId, "UUID điểm đến");
    if (idErr) {
      setLineageError(idErr);
      return;
    }
    setLineageError(undefined);
    try {
      const res = await apiFetch<LineageResult>(
        `/api/v1/destinations/${lineageId.trim()}/lineage`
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
        <h1 className="mt-3 font-headline-sm text-on-tertiary-fixed">
          Yêu cầu quyền ADMIN / DATA_ADMIN
        </h1>
        <p className="mt-1 text-body-md text-on-tertiary-fixed-variant">
          Đăng nhập bằng tài khoản quản trị (`admin@tripmind.vn`) để truy cập Data Portal.
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-primary px-5 py-2.5 text-body-sm font-semibold text-on-primary"
        >
          Đăng nhập
        </Link>
      </div>
    );
  }

  const totalPois = provinces.reduce((sum, p) => sum + p.total_pois, 0);
  const coveredProvinces = provinces.filter((p) => p.total_pois > 0).length;
  const avgStale =
    provinces.length > 0
      ? (provinces.reduce((sum, p) => sum + p.pct_stale, 0) / provinces.length).toFixed(1)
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
                {quarantine.length}
              </span>
            </a>
            <a
              href="#lineage"
              className="flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-on-surface-variant hover:bg-surface-container-low hover:text-primary"
            >
              <span>Data Lineage</span>
            </a>
          </div>

          <div className="mx-1 p-3 rounded-xl bg-surface-container-low border border-outline-variant space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="font-mono-sm text-on-surface-variant">PostGIS Cluster</span>
              <span className="inline-flex items-center gap-1 font-mono-sm text-primary font-semibold">
                <span className="w-2 h-2 rounded-full bg-primary-container" />
                ONLINE
              </span>
            </div>
            <div className="font-mono-sm text-outline">34 Tỉnh SCD2</div>
          </div>
        </aside>

        {/* Main Operational Content */}
        <div className="flex-1 min-w-0 p-4 md:p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="font-headline-md text-on-surface">
                Giám sát Độ phủ, Lineage &amp; Quarantine
              </h1>
              <p className="font-body-md text-on-surface-variant mt-0.5">
                Bảng điều khiển chất lượng dữ liệu (DQ Gate) &amp; phân bổ POI theo chuẩn Nghị quyết
                202/2025.
              </p>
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
              <div className="font-mono-lg text-on-surface mt-2">{totalPois} POIs</div>
              <div className="font-mono-sm text-primary mt-1">PostGIS Serving Ready</div>
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Độ phủ hành chính</span>
              <div className="font-mono-lg text-on-surface mt-2">
                {coveredProvinces} / {provinces.length} tỉnh
              </div>
              <div className="font-mono-sm text-on-surface-variant mt-1">Chuẩn NQ 202/2025</div>
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Tỷ lệ dữ liệu STALE</span>
              <div className="font-mono-lg text-tertiary mt-2">{avgStale}%</div>
              <div className="font-mono-sm text-on-surface-variant mt-1">Theo SLA 30 ngày</div>
            </div>
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4">
              <span className="font-body-sm text-on-surface-variant">Quarantine chờ duyệt</span>
              <div className="font-mono-lg text-error mt-2">{quarantine.length} records</div>
              <div className="font-mono-sm text-on-error-container mt-1">Great Expectations Gate</div>
            </div>
          </section>

          {/* 2. 34-Province Coverage Scorecard */}
          <section
            id="coverage"
            className="bg-surface-container-lowest border border-outline-variant rounded-xl flex flex-col overflow-hidden"
          >
            <div className="border-b border-outline-variant flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4">
              <div>
                <h2 className="font-headline-sm text-on-surface">
                  Bảng điểm Độ phủ 34 Tỉnh/Thành
                </h2>
                <p className="font-mono-sm text-on-surface-variant mt-0.5">
                  mart: fct_provincial_coverage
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

            <div className="overflow-x-auto max-h-96">
              <table className="w-full text-left border-collapse">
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
                        {p.province_name}
                      </td>
                      <td className="px-4 font-mono-md text-on-surface text-right py-2.5">
                        {p.total_pois}
                      </td>
                      <td className="px-4 font-mono-md text-right py-2.5">{p.pct_has_hours}%</td>
                      <td className="px-4 font-mono-md text-right py-2.5">{p.pct_has_price}%</td>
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
          </section>

          {/* 3. Bottom 50/50 Split: PipelineRun + Visual Lineage & Quarantine */}
          <section className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div
              id="pipelines"
              className="bg-surface-container-lowest border border-outline-variant rounded-xl flex flex-col overflow-hidden"
            >
              <div className="p-5 border-b border-outline-variant">
                <h2 className="font-headline-sm text-on-surface">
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
                    {runs.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="py-6 text-center text-on-surface-variant">
                          Chưa có PipelineRun nào.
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
                <h2 className="font-headline-sm text-on-surface">Visual Data Lineage Flow</h2>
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
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Quarantine Inspector */}
              <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 space-y-3">
                <h3 className="font-headline-sm text-on-surface">
                  Quarantine Record Inspector ({quarantine.length})
                </h3>
                {quarantine.length === 0 ? (
                  <p className="text-body-sm text-on-surface-variant">
                    Hàng đợi Quarantine hiện đang trống.
                  </p>
                ) : (
                  quarantine.slice(0, 5).map((item, idx) => {
                    const qid = item.quarantine_id || item.id;
                    return (
                      <div
                        key={qid || idx}
                        className="p-3.5 rounded-lg bg-surface-container-low border border-outline-variant space-y-2"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-body-md font-semibold text-on-surface">
                            {item.raw_name || "Unnamed POI"} ({item.source_name || "Source"})
                          </span>
                          <span className="font-mono-sm text-error">
                            {item.dq_rule_failed || item.failure_reason || "DQ Gate"}
                          </span>
                        </div>
                        {qid && (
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
                                className="px-3 py-1.5 rounded-lg bg-tertiary-container text-on-tertiary text-body-sm font-semibold"
                              >
                                Duyệt &amp; Replay
                              </button>
                              <button
                                type="button"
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
              </div>
            </div>
          </section>
        </div>
      </div>
      <Footer />
    </>
  );
}
