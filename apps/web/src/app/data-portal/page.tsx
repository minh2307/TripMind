"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Database,
  GitBranch,
  ShieldAlert,
} from "lucide-react";
import { ApiError, apiFetch } from "@/lib/api";
import { isAdminRole, useAuth } from "@/lib/auth";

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
  started_at: string;
}

interface QuarantineRow {
  quarantine_id?: string;
  id?: string;
  source_name?: string;
  raw_name?: string;
  dq_rule_failed?: string;
  failure_reason?: string;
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
  source_mappings: {
    source_name: string;
    source_record_id: string;
    license_type: string;
    bronze_object_uri: string;
  }[];
}

export default function DataPortalPage() {
  const { user, token, loading: authLoading } = useAuth();
  const [provinces, setProvinces] = useState<ProvinceCoverage[]>([]);
  const [runs, setRuns] = useState<PipelineRunRow[]>([]);
  const [quarantine, setQuarantine] = useState<QuarantineRow[]>([]);
  const [filterText, setFilterText] = useState("");
  const [lineageId, setLineageId] = useState("");
  const [lineageResult, setLineageResult] = useState<LineageResult | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadPortal = useCallback(async () => {
    if (!token || !isAdminRole(user?.role)) return;
    setError(null);
    try {
      const [covRes, runsRes, qRes] = await Promise.all([
        apiFetch<{ provinces: ProvinceCoverage[] }>("/api/v1/analytics/coverage"),
        apiFetch<{ items: PipelineRunRow[] }>("/api/v1/pipeline-runs?limit=25"),
        apiFetch<{ items: QuarantineRow[] }>("/api/v1/quarantine?limit=30"),
      ]);
      setProvinces(covRes.provinces || []);
      setRuns(runsRes.items || []);
      setQuarantine(qRes.items || []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải dữ liệu Data Portal.");
    }
  }, [token, user?.role]);

  useEffect(() => {
    if (!authLoading) {
      void loadPortal();
    }
  }, [authLoading, loadPortal]);

  async function handleResolveQuarantine(qid: string, resolution: "APPROVED_REPLAY" | "DISCARDED") {
    setStatusMsg(null);
    try {
      await apiFetch(`/api/v1/quarantine/${qid}/resolve`, {
        method: "POST",
        body: JSON.stringify({ resolution, note: "Resolved via /data-portal" }),
      });
      setStatusMsg(`Đã xử lý Quarantine ${qid.slice(0, 8)}: ${resolution}`);
      await loadPortal();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể resolve Quarantine.");
    }
  }

  async function handleLookupLineage(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLineageResult(null);
    try {
      const res = await apiFetch<LineageResult>(
        `/api/v1/destinations/${lineageId.trim()}/lineage`
      );
      setLineageResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm thấy lineage cho POI ID này.");
    }
  }

  if (!authLoading && (!user || !isAdminRole(user.role))) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-amber-200 bg-amber-50 p-8 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-amber-600" />
        <h1 className="mt-3 text-xl font-bold text-amber-950">Yêu cầu quyền ADMIN / DATA_ADMIN</h1>
        <p className="mt-1 text-sm text-amber-800">
          Vui lòng đăng nhập bằng tài khoản quản trị để truy cập Lakehouse Data Portal.
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-brand-primary px-4 py-2 text-sm font-semibold text-white"
        >
          Đăng nhập
        </Link>
      </div>
    );
  }

  const filteredProvinces = provinces.filter(
    (p) =>
      !filterText.trim() ||
      p.province_name.toLowerCase().includes(filterText.toLowerCase()) ||
      p.province_code.includes(filterText.trim())
  );

  const coveredCount = provinces.filter((p) => p.total_pois > 0).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand-ink">
            Data Coverage, Lineage & Quarantine Portal
          </h1>
          <p className="text-sm text-slate-600">
            Scorecard 34 tỉnh/thành, lịch sử Airflow PipelineRun, Data Lineage & duyệt lỗi Great Expectations.
          </p>
        </div>
        <div className="font-mono-code rounded-xl border border-brand-border bg-white px-4 py-2 text-xs font-semibold text-brand-deep">
          {coveredCount} / {provinces.length} tỉnh đã có POI Gold
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {statusMsg}
        </div>
      )}

      {/* 34-Province Coverage Scorecard */}
      <section className="rounded-xl border border-brand-border bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
            <Database className="h-4 w-4 text-brand-primary" />
            Scorecard Độ phủ 34 Tỉnh/Thành
          </h2>
          <input
            type="text"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Lọc theo tên hoặc mã tỉnh..."
            className="rounded-lg border border-brand-border px-3 py-1.5 text-xs"
          />
        </div>

        <div className="mt-3 max-h-80 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 border-b border-brand-border bg-white text-slate-500">
              <tr>
                <th className="py-2">Mã</th>
                <th className="py-2">Tỉnh / Thành phố</th>
                <th className="py-2">POIs</th>
                <th className="py-2">% Giờ mở cửa</th>
                <th className="py-2">% Giá vé</th>
                <th className="py-2">% Stale</th>
                <th className="py-2">Avg DQ</th>
              </tr>
            </thead>
            <tbody>
              {filteredProvinces.map((p) => (
                <tr key={p.province_code} className="border-b border-brand-border/60">
                  <td className="font-mono-code py-2 font-semibold">{p.province_code}</td>
                  <td className="py-2 font-medium text-brand-ink">{p.province_name}</td>
                  <td className="font-mono-code py-2 font-bold text-brand-primary">{p.total_pois}</td>
                  <td className="font-mono-code py-2">{p.pct_has_hours}%</td>
                  <td className="font-mono-code py-2">{p.pct_has_price}%</td>
                  <td className="font-mono-code py-2">{p.pct_stale}%</td>
                  <td className="font-mono-code py-2 font-semibold text-emerald-700">
                    {p.avg_dq_score}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Lineage Lookup */}
      <section className="rounded-xl border border-brand-border bg-white p-5 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
          <GitBranch className="h-4 w-4 text-brand-primary" />
          Truy vết Data Lineage (Bronze → Silver → Gold)
        </h2>
        <form onSubmit={handleLookupLineage} className="mt-3 flex flex-wrap gap-2">
          <input
            type="text"
            required
            value={lineageId}
            onChange={(e) => setLineageId(e.target.value)}
            placeholder="Nhập UUID destination_id..."
            className="font-mono-code min-w-[280px] flex-1 rounded-lg border border-brand-border px-3 py-2 text-xs"
          />
          <button
            type="submit"
            className="rounded-lg bg-brand-primary px-4 py-2 text-xs font-semibold text-white"
          >
            Truy vết Lineage
          </button>
        </form>
        {lineageResult && (
          <div className="mt-4 space-y-2 rounded-xl border border-brand-border bg-brand-subtle p-4 text-xs">
            <div className="font-bold text-brand-ink">{lineageResult.canonical_name}</div>
            {lineageResult.lineage_records.map((lr) => (
              <div key={lr.lineage_id} className="font-mono-code rounded bg-white p-2 text-slate-700">
                Bronze: {lr.bronze_object_uri} → Silver: {lr.silver_record_id} → Gold:{" "}
                {lr.gold_snapshot_id}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Pipeline Runs & Quarantine */}
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="rounded-xl border border-brand-border bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
            <Activity className="h-4 w-4 text-brand-primary" />
            Lịch sử PipelineRun ({runs.length})
          </h2>
          <div className="mt-3 max-h-72 space-y-2 overflow-y-auto">
            {runs.length === 0 ? (
              <p className="text-xs text-slate-500">Chưa có bản ghi PipelineRun.</p>
            ) : (
              runs.map((r) => (
                <div
                  key={r.id}
                  className="rounded-lg border border-brand-border bg-brand-subtle p-3 text-xs"
                >
                  <div className="flex items-center justify-between font-bold">
                    <span>
                      {r.dag_id} ({r.layer})
                    </span>
                    <span className="font-mono-code text-emerald-700">{r.status}</span>
                  </div>
                  <div className="font-mono-code mt-1 text-slate-500">
                    in={r.records_in} • out={r.records_out} • quarantined={r.records_quarantined}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="rounded-xl border border-brand-border bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
            <AlertOctagon className="h-4 w-4 text-brand-accent" />
            Hàng đợi Quarantine ({quarantine.length})
          </h2>
          <div className="mt-3 max-h-72 space-y-2 overflow-y-auto">
            {quarantine.length === 0 ? (
              <p className="text-xs text-slate-500">Không có bản ghi lỗi trong Quarantine.</p>
            ) : (
              quarantine.map((item, idx) => {
                const qid = item.quarantine_id || item.id;
                return (
                  <div
                    key={qid || idx}
                    className="rounded-lg border border-brand-border bg-brand-subtle p-3 text-xs"
                  >
                    <div className="font-bold text-brand-ink">
                      {item.raw_name || "Unnamed POI"} ({item.source_name || "Unknown"})
                    </div>
                    <div className="mt-0.5 text-red-700">
                      {item.dq_rule_failed || item.failure_reason || "DQ Gate violation"}
                    </div>
                    {qid && (
                      <div className="mt-2 flex gap-2">
                        <button
                          type="button"
                          onClick={() => handleResolveQuarantine(qid, "APPROVED_REPLAY")}
                          className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2.5 py-1 font-semibold text-emerald-800"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve Replay
                        </button>
                        <button
                          type="button"
                          onClick={() => handleResolveQuarantine(qid, "DISCARDED")}
                          className="rounded bg-slate-200 px-2.5 py-1 font-semibold text-slate-700"
                        >
                          Discard
                        </button>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
