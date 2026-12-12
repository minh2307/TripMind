"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus, Users, Wallet } from "lucide-react";
import { ApiError, apiFetch, formatVnd } from "@/lib/api";

const CATEGORIES = ["ACCOMMODATION", "FOOD", "ACTIVITY", "TRANSPORT"] as const;

const BUDGET_ALERT_STYLES = {
  OK: { card: "border-outline-variant bg-surface", fill: "bg-primary" },
  WARNING_80_PERCENT: { card: "border-yellow-300 bg-yellow-50", fill: "bg-yellow-500" },
  BUDGET_EXCEEDED: { card: "border-error bg-error-container/50", fill: "bg-error" },
} as const;

type BudgetAlertStatus = keyof typeof BUDGET_ALERT_STYLES;

interface CategoryBudget {
  category: string;
  limit_vnd: number;
  spent_vnd: number;
  remaining_vnd: number;
  utilization_pct: number;
  alert_status: BudgetAlertStatus;
}

interface BudgetSummary {
  total_limit_vnd: number;
  total_spent_vnd: number;
  total_remaining_vnd: number;
  overall_utilization_pct: number;
  overall_alert_status: BudgetAlertStatus;
  categories: CategoryBudget[];
}

interface GroupMember {
  id: string;
  display_name: string;
}

interface SettlementSummary {
  zero_sum_balance_vnd: number;
  non_ota_notice: string;
  member_balances: { member_id: string; display_name: string; net_balance_vnd: number }[];
  settlements: {
    id: string;
    debtor_name: string;
    creditor_name: string;
    amount_vnd: number;
    is_settled: boolean;
  }[];
}

export function TripFinancePanel({ tripId }: { tripId: string }) {
  const [budgets, setBudgets] = useState<BudgetSummary | null>(null);
  const [limits, setLimits] = useState<Record<string, string>>({
    ACCOMMODATION: "2000000",
    FOOD: "1500000",
    ACTIVITY: "1000000",
    TRANSPORT: "1000000",
  });
  const [itemCat, setItemCat] = useState<string>("FOOD");
  const [itemTitle, setItemTitle] = useState("");
  const [itemAmount, setItemAmount] = useState("");

  const [members, setMembers] = useState<GroupMember[]>([]);
  const [settlements, setSettlements] = useState<SettlementSummary | null>(null);
  const [newMemberName, setNewMemberName] = useState("");
  const [payerId, setPayerId] = useState("");
  const [expenseTitle, setExpenseTitle] = useState("");
  const [expenseAmount, setExpenseAmount] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadFinance = useCallback(async () => {
    try {
      const [bRes, mRes, sRes] = await Promise.all([
        apiFetch<BudgetSummary>(`/api/v1/finance/trips/${tripId}/budgets`),
        apiFetch<{ items: GroupMember[] }>(`/api/v1/finance/trips/${tripId}/members`),
        apiFetch<SettlementSummary>(`/api/v1/finance/trips/${tripId}/settlements`),
      ]);
      setBudgets(bRes);
      if (bRes.categories?.length) {
        const nextLimits: Record<string, string> = {};
        bRes.categories.forEach((c) => {
          nextLimits[c.category] = String(c.limit_vnd);
        });
        setLimits((prev) => ({ ...prev, ...nextLimits }));
      }
      setMembers(mRes.items || []);
      if (mRes.items?.length && !payerId) {
        setPayerId(mRes.items[0].id);
      }
      setSettlements(sRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi tải dữ liệu tài chính.");
    }
  }, [tripId, payerId]);

  useEffect(() => {
    void loadFinance();
  }, [loadFinance]);

  async function handleSaveLimits(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/budgets`, {
        method: "PUT",
        body: JSON.stringify({
          budgets: CATEGORIES.map((cat) => ({
            category: cat,
            limit_vnd: Math.max(0, parseInt(limits[cat] || "0", 10) || 0),
          })),
        }),
      });
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi lưu hạn mức.");
    }
  }

  async function handleAddBudgetItem(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const amount = parseInt(itemAmount, 10);
    if (!Number.isFinite(amount) || amount <= 0) {
      setError("Số tiền chi tiêu phải là số nguyên dương (VND).");
      return;
    }
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/budget-items`, {
        method: "POST",
        body: JSON.stringify({
          category: itemCat,
          title: itemTitle,
          amount_vnd: amount,
        }),
      });
      setItemTitle("");
      setItemAmount("");
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi thêm khoản chi.");
    }
  }

  async function handleAddMember(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/members`, {
        method: "POST",
        body: JSON.stringify({ display_name: newMemberName }),
      });
      setNewMemberName("");
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi thêm thành viên.");
    }
  }

  async function handleAddGroupExpense(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const amount = parseInt(expenseAmount, 10);
    if (!payerId || !Number.isFinite(amount) || amount <= 0) {
      setError("Vui lòng chọn người trả và nhập số tiền VND > 0.");
      return;
    }
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/group-expenses`, {
        method: "POST",
        body: JSON.stringify({
          payer_member_id: payerId,
          title: expenseTitle,
          amount_vnd: amount,
          split_mode: "EQUAL",
          participant_member_ids: members.map((m) => m.id),
        }),
      });
      setExpenseTitle("");
      setExpenseAmount("");
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi chia tiền nhóm.");
    }
  }

  async function toggleSettlement(settlementId: string, current: boolean) {
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/settlements/${settlementId}`, {
        method: "PATCH",
        body: JSON.stringify({ is_settled: !current }),
      });
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi cập nhật đối soát.");
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-xl border border-error bg-error-container p-3 text-body-sm text-on-error-container">
          {error}
        </div>
      )}

      {/* M6 Budgets */}
      <section className="rounded-xl border border-outline-variant bg-surface-container-lowest p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-headline-sm text-on-surface">
            <Wallet className="h-4 w-4 text-primary" />
            Ngân sách chuyến đi M6 (VND • Cảnh báo 80% / 100%)
          </h2>
          {budgets && (
            <span className="font-mono-md text-on-surface-variant">
              Tổng chi: {formatVnd(budgets.total_spent_vnd)} / {formatVnd(budgets.total_limit_vnd)} (
              {budgets.overall_utilization_pct}%)
            </span>
          )}
        </div>

        <form onSubmit={handleSaveLimits} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {CATEGORIES.map((cat) => {
            const info = budgets?.categories?.find((c) => c.category === cat);
            const status = info?.alert_status ?? "OK";
            const alertStyle = BUDGET_ALERT_STYLES[status] ?? BUDGET_ALERT_STYLES.OK;
            const filledPercent = Math.min(info?.utilization_pct ?? 0, 100);
            return (
              <div key={cat} className={`rounded-xl border p-3 ${alertStyle.card}`}>
                <div className="flex flex-wrap items-center justify-between gap-x-2 text-body-sm font-bold">
                  <span>{cat}</span>
                  <span className="font-mono-sm">{status}</span>
                </div>
                <input
                  type="number"
                  min={0}
                  value={limits[cat] || "0"}
                  onChange={(e) => setLimits((prev) => ({ ...prev, [cat]: e.target.value }))}
                  className="font-mono-sm mt-2 w-full rounded-lg border border-outline-variant bg-white px-2.5 py-1.5"
                />
                {info && (
                  <>
                    <p className="mt-1 text-[11px] text-on-surface-variant">
                      Đã chi: {formatVnd(info.spent_vnd)} ({info.utilization_pct}%)
                    </p>
                    <div
                      role="progressbar"
                      aria-label={`Ngân sách ${cat}`}
                      aria-valuenow={filledPercent}
                      aria-valuetext={`${info.utilization_pct}%`}
                      className="mt-2 h-2 overflow-hidden rounded-full bg-surface-container-highest"
                    >
                      <div className={`h-full ${alertStyle.fill}`} style={{ width: `${filledPercent}%` }} />
                    </div>
                  </>
                )}
              </div>
            );
          })}
          <button
            type="submit"
            className="rounded-xl bg-primary px-4 py-2 text-body-sm font-semibold text-on-primary hover:bg-on-primary-fixed-variant"
          >
            Lưu hạn mức M6
          </button>
        </form>

        <form
          onSubmit={handleAddBudgetItem}
          className="mt-4 flex flex-wrap gap-2 border-t border-outline-variant pt-4"
        >
          <select
            value={itemCat}
            onChange={(e) => setItemCat(e.target.value)}
            className="rounded-lg border border-outline-variant bg-white px-3 py-2 text-body-sm"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            type="text"
            required
            value={itemTitle}
            onChange={(e) => setItemTitle(e.target.value)}
            placeholder="Tên khoản chi (vd: Bữa tối hải sản)..."
            className="min-w-[200px] flex-1 rounded-lg border border-outline-variant bg-white px-3 py-2 text-body-sm"
          />
          <input
            type="number"
            required
            min={1}
            value={itemAmount}
            onChange={(e) => setItemAmount(e.target.value)}
            placeholder="Số tiền VND"
            className="font-mono-sm w-36 rounded-lg border border-outline-variant bg-white px-3 py-2"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-lg bg-tertiary-container px-4 py-2 text-body-sm font-semibold text-on-tertiary hover:bg-tertiary"
          >
            <Plus className="h-4 w-4" />
            Ghi chi tiêu
          </button>
        </form>
      </section>

      {/* M8 Zero-Sum Group Settlement */}
      <section className="rounded-xl border border-outline-variant bg-surface-container-lowest p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-headline-sm text-on-surface">
            <Users className="h-4 w-4 text-primary" />
            Chia tiền nhóm &amp; Bù trừ Zero-Sum M8 (Non-OTA)
          </h2>
          {settlements && (
            <span className="font-mono-sm rounded-full bg-primary-fixed px-3 py-1 font-semibold text-on-primary-fixed-variant">
              Zero-Sum Check: {settlements.zero_sum_balance_vnd} ₫
            </span>
          )}
        </div>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          {settlements?.non_ota_notice ||
            "TripMind chỉ tính toán bù trừ tối ưu <= N-1 giao dịch, không giữ hay chuyển tiền hộ."}
        </p>

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-outline-variant bg-surface p-4">
            <h3 className="text-body-md font-bold text-on-surface">
              Thành viên ({members.length})
            </h3>
            <form onSubmit={handleAddMember} className="flex gap-2">
              <input
                type="text"
                required
                value={newMemberName}
                onChange={(e) => setNewMemberName(e.target.value)}
                placeholder="Tên thành viên..."
                className="flex-1 rounded-lg border border-outline-variant bg-white px-3 py-1.5 text-body-sm"
              />
              <button
                type="submit"
                className="rounded-lg bg-primary px-3 py-1.5 text-body-sm font-semibold text-on-primary"
              >
                Thêm
              </button>
            </form>
            <div className="space-y-1.5">
              {(settlements?.member_balances || []).map((mb) => (
                <div
                  key={mb.member_id}
                  className="flex items-center justify-between rounded-lg border border-outline-variant/60 bg-white px-3 py-2 text-body-sm"
                >
                  <span className="font-medium text-on-surface">{mb.display_name}</span>
                  <span
                    className={`font-mono-sm font-bold ${
                      mb.net_balance_vnd >= 0 ? "text-primary" : "text-error"
                    }`}
                  >
                    {mb.net_balance_vnd >= 0 ? "+" : ""}
                    {formatVnd(mb.net_balance_vnd)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-outline-variant bg-surface p-4">
            <h3 className="text-body-md font-bold text-on-surface">
              Thêm khoản chi chung (Chia đều)
            </h3>
            <form onSubmit={handleAddGroupExpense} className="space-y-2">
              <select
                value={payerId}
                onChange={(e) => setPayerId(e.target.value)}
                className="w-full rounded-lg border border-outline-variant bg-white px-3 py-1.5 text-body-sm"
              >
                <option value="">-- Chọn người trả tiền --</option>
                {members.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name}
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  value={expenseTitle}
                  onChange={(e) => setExpenseTitle(e.target.value)}
                  placeholder="Nội dung chi..."
                  className="flex-1 rounded-lg border border-outline-variant bg-white px-3 py-1.5 text-body-sm"
                />
                <input
                  type="number"
                  required
                  min={1}
                  value={expenseAmount}
                  onChange={(e) => setExpenseAmount(e.target.value)}
                  placeholder="VND"
                  className="font-mono-sm w-28 rounded-lg border border-outline-variant bg-white px-2.5 py-1.5"
                />
              </div>
              <button
                type="submit"
                className="w-full rounded-lg bg-tertiary-container py-2 text-body-sm font-semibold text-on-tertiary hover:bg-tertiary"
              >
                Chia đều &amp; Tính bù trừ
              </button>
            </form>

            <div className="space-y-1.5 pt-2">
              <h4 className="text-body-sm font-bold text-on-surface-variant">
                Gợi ý chuyển khoản tối ưu:
              </h4>
              {(settlements?.settlements || []).length === 0 ? (
                <p className="text-body-sm text-on-surface-variant">Không phát sinh công nợ.</p>
              ) : (
                settlements?.settlements.map((s) => (
                  <div
                    key={s.id}
                    className="flex items-center justify-between rounded-lg border border-outline-variant bg-white px-3 py-2 text-body-sm"
                  >
                    <span>
                      <b>{s.debtor_name}</b> → <b>{s.creditor_name}</b>:{" "}
                      <span className="font-mono-sm font-bold text-primary">
                        {formatVnd(s.amount_vnd)}
                      </span>
                    </span>
                    <button
                      type="button"
                      onClick={() => toggleSettlement(s.id, s.is_settled)}
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                        s.is_settled
                          ? "bg-primary-fixed text-on-primary-fixed-variant"
                          : "bg-surface-container text-on-surface-variant"
                      }`}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {s.is_settled ? "Đã thanh toán" : "Đánh dấu đã trả"}
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
