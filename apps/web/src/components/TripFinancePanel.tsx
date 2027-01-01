"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus, Users, Wallet } from "lucide-react";
import { ApiError, apiFetch, formatVnd } from "@/lib/api";
import { FieldError } from "@/components/FieldError";
import {
  FieldErrors,
  hasValidationErrors,
  validateInt,
  validateOneOf,
  validateRequiredText,
} from "@/lib/validation";

const CATEGORIES = ["ACCOMMODATION", "FOOD", "ACTIVITY", "TRANSPORT"] as const;
const CATEGORY_LABELS = { ACCOMMODATION: "Lưu trú", FOOD: "Ăn uống", ACTIVITY: "Hoạt động", TRANSPORT: "Di chuyển" };
const ALERT_LABELS = { OK: "Trong ngân sách", WARNING_80_PERCENT: "Sắp hết ngân sách", BUDGET_EXCEEDED: "Đã chạm hạn mức" };

const BUDGET_ALERT_STYLES = {
  OK: { card: "border-outline-variant bg-surface", fill: "bg-primary" },
  WARNING_80_PERCENT: { card: "border-yellow-300 bg-yellow-50", fill: "bg-yellow-500" },
  BUDGET_EXCEEDED: { card: "border-error bg-error-container/50", fill: "bg-error" },
} as const;

type BudgetAlertStatus = keyof typeof BUDGET_ALERT_STYLES;
type ExpenseField = "payerId" | "title" | "amount" | "participants" | "splits";
type ExpenseSplit = { member_id: string; amount_vnd: number };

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
  items?: { id: string; category: keyof typeof CATEGORY_LABELS; title: string; amount_vnd: number }[];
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
  expenses?: { id: string; payer_member_id: string; title: string; amount_vnd: number }[];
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
  const [splitMode, setSplitMode] = useState<"EQUAL" | "CUSTOM">("EQUAL");
  const [excludedMembers, setExcludedMembers] = useState<string[]>([]);
  const [customShares, setCustomShares] = useState<Record<string, string>>({});
  const [lastSplits, setLastSplits] = useState<ExpenseSplit[]>([]);
  const [savingExpense, setSavingExpense] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [limitErrors, setLimitErrors] = useState<FieldErrors<string>>({});
  const [budgetItemErrors, setBudgetItemErrors] = useState<FieldErrors<"category" | "title" | "amount">>({});
  const [memberError, setMemberError] = useState<string | undefined>(undefined);
  const [groupExpenseErrors, setGroupExpenseErrors] = useState<FieldErrors<ExpenseField>>({});
  const participants = members.filter((member) => !excludedMembers.includes(member.id));
  const balances = settlements?.member_balances ?? [];
  const maxBalance = balances.reduce((max, member) => Math.max(max, Math.abs(member.net_balance_vnd)), 1);
  const transfers = settlements?.settlements ?? [];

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
      setPayerId((current) => mRes.items?.some((member) => member.id === current)
        ? current : mRes.items?.[0]?.id ?? "");
      setSettlements(sRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi tải dữ liệu tài chính.");
    }
  }, [tripId]);

  useEffect(() => {
    void loadFinance();
  }, [loadFinance]);

  async function handleSaveLimits(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const nextErrors: FieldErrors<string> = {};
    for (const cat of CATEGORIES) {
      const msg = validateInt(limits[cat] ?? "", `hạn mức ${CATEGORY_LABELS[cat].toLowerCase()}`, { min: 0 });
      if (msg) nextErrors[cat] = msg;
    }
    if (hasValidationErrors(nextErrors)) {
      setLimitErrors(nextErrors);
      return;
    }
    setLimitErrors({});
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/budgets`, {
        method: "PUT",
        body: JSON.stringify({
          budgets: CATEGORIES.map((cat) => ({
            category: cat,
            limit_vnd: Number((limits[cat] ?? "0").trim()),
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
    const nextErrors: FieldErrors<"category" | "title" | "amount"> = {
      category: validateOneOf(itemCat, CATEGORIES, "danh mục"),
      title: validateRequiredText(itemTitle, "tên khoản chi", { min: 1, max: 200 }),
      amount: validateInt(itemAmount, "số tiền chi tiêu", { min: 1 }),
    };
    if (hasValidationErrors(nextErrors)) {
      setBudgetItemErrors(nextErrors);
      return;
    }
    setBudgetItemErrors({});
    const amount = Number(itemAmount.trim());
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/budget-items`, {
        method: "POST",
        body: JSON.stringify({
          category: itemCat,
          title: itemTitle.trim(),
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
    let nextErr = validateRequiredText(newMemberName, "tên thành viên", { min: 1, max: 120 });
    if (!nextErr) {
      const normalized = newMemberName.trim().toLowerCase();
      if (members.some((m) => m.display_name.trim().toLowerCase() === normalized)) {
        nextErr = "Thành viên này đã có trong nhóm.";
      }
    }
    if (nextErr) {
      setMemberError(nextErr);
      return;
    }
    setMemberError(undefined);
    try {
      await apiFetch(`/api/v1/finance/trips/${tripId}/members`, {
        method: "POST",
        body: JSON.stringify({ display_name: newMemberName.trim() }),
      });
      setNewMemberName("");
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi thêm thành viên.");
    }
  }

  async function handleAddGroupExpense(e: FormEvent) {
    e.preventDefault();
    if (savingExpense) return;
    setError(null);
    const payerError =
      members.length === 0
        ? "Vui lòng thêm ít nhất 1 thành viên trước khi chia tiền."
        : !payerId || !members.some((m) => m.id === payerId)
          ? "Vui lòng chọn người trả tiền."
          : undefined;
    const nextErrors: FieldErrors<ExpenseField> = {
      payerId: payerError,
      title: validateRequiredText(expenseTitle, "nội dung chi", { min: 1, max: 200 }),
      amount: validateInt(expenseAmount, "số tiền chia nhóm", { min: 1 }),
      participants: members.length && !participants.length ? "Chọn ít nhất một người tham gia chia tiền." : undefined,
    };
    const amount = Number(expenseAmount.trim());
    const splits: ExpenseSplit[] = [];
    if (splitMode === "CUSTOM" && participants.length) {
      for (const member of participants) {
        const raw = customShares[member.id] ?? "";
        const message = validateInt(raw, `phần của ${member.display_name}`, { min: 0 });
        if (message) {
          nextErrors.splits = message;
          break;
        }
        splits.push({ member_id: member.id, amount_vnd: Number(raw.trim()) });
      }
      if (!nextErrors.splits && !nextErrors.amount &&
        splits.reduce((sum, split) => sum + BigInt(split.amount_vnd), BigInt(0)) !== BigInt(amount)) {
        nextErrors.splits = "Tổng phần chia phải bằng số tiền chi chung.";
      }
    }
    if (hasValidationErrors(nextErrors)) {
      setGroupExpenseErrors(nextErrors);
      return;
    }
    setGroupExpenseErrors({});
    setSavingExpense(true);
    try {
      const result = await apiFetch<{ splits: ExpenseSplit[] }>(`/api/v1/finance/trips/${tripId}/group-expenses`, {
        method: "POST",
        body: JSON.stringify({
          payer_member_id: payerId,
          title: expenseTitle.trim(),
          amount_vnd: amount,
          split_mode: splitMode,
          ...(splitMode === "EQUAL"
            ? { participant_member_ids: participants.map((member) => member.id) }
            : { custom_splits: splits }),
        }),
      });
      setExpenseTitle("");
      setExpenseAmount("");
      setCustomShares({});
      setLastSplits(result.splits);
      await loadFinance();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi chia tiền nhóm.");
    } finally {
      setSavingExpense(false);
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
            Ngân sách chuyến đi
          </h2>
          {budgets && (
            <span className="font-mono-md text-on-surface-variant">
              Tổng chi: {formatVnd(budgets.total_spent_vnd)} / {formatVnd(budgets.total_limit_vnd)} (
              {budgets.overall_utilization_pct}%)
            </span>
          )}
        </div>

        <form noValidate onSubmit={handleSaveLimits} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {CATEGORIES.map((cat) => {
            const info = budgets?.categories?.find((c) => c.category === cat);
            const status = info?.alert_status ?? "OK";
            const alertStyle = BUDGET_ALERT_STYLES[status] ?? BUDGET_ALERT_STYLES.OK;
            const filledPercent = Math.min(info?.utilization_pct ?? 0, 100);
            const limitErr = limitErrors[cat];
            return (
              <div key={cat} className={`rounded-xl border p-3 ${alertStyle.card}`}>
                <div className="flex flex-wrap items-center justify-between gap-x-2 text-body-sm font-bold">
                  <span>{CATEGORY_LABELS[cat]}</span>
                  <span className="font-mono-sm">{ALERT_LABELS[status]}</span>
                </div>
                <input
                  type="number"
                  step="any"
                  inputMode="numeric"
                  aria-label={`Hạn mức ${CATEGORY_LABELS[cat]}`}
                  aria-invalid={Boolean(limitErr)}
                  aria-describedby={limitErr ? `limit-${cat}-error` : undefined}
                  value={limits[cat] ?? ""}
                  onChange={(e) => {
                    setLimits((prev) => ({ ...prev, [cat]: e.target.value }));
                    if (limitErr) setLimitErrors((prev) => ({ ...prev, [cat]: undefined }));
                  }}
                  className={`font-mono-sm mt-2 w-full rounded-lg border bg-white px-2.5 py-1.5 ${
                    limitErr ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError id={`limit-${cat}-error`} message={limitErr} className="mt-1 text-[11px] font-medium text-error" />
                {info && (
                  <>
                    <p className="mt-1 text-[11px] text-on-surface-variant">
                      Đã chi: {formatVnd(info.spent_vnd)} ({info.utilization_pct}%)
                    </p>
                    <div
                      role="progressbar"
                      aria-label={`Ngân sách ${CATEGORY_LABELS[cat]}`}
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
            className="self-end rounded-lg bg-primary px-4 py-2 text-body-sm font-semibold text-on-primary hover:bg-on-primary-fixed-variant"
          >
            Lưu hạn mức
          </button>
        </form>

        <form
          noValidate
          onSubmit={handleAddBudgetItem}
          className="mt-4 space-y-2 border-t border-outline-variant pt-4"
        >
          <div className="flex flex-wrap items-start gap-2">
            <div>
              <select
                aria-label="Danh mục khoản chi"
                value={itemCat}
                onChange={(e) => {
                  setItemCat(e.target.value);
                  if (budgetItemErrors.category) {
                    setBudgetItemErrors((prev) => ({ ...prev, category: undefined }));
                  }
                }}
                aria-invalid={Boolean(budgetItemErrors.category)}
                className="rounded-lg border border-outline-variant bg-white px-3 py-2 text-body-sm"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {CATEGORY_LABELS[c]}
                  </option>
                ))}
              </select>
              <FieldError message={budgetItemErrors.category} className="mt-1 text-[11px] font-medium text-error" />
            </div>
            <div className="min-w-[200px] flex-1">
              <input
                type="text"
                aria-label="Tên khoản chi"
                value={itemTitle}
                onChange={(e) => {
                  setItemTitle(e.target.value);
                  if (budgetItemErrors.title) {
                    setBudgetItemErrors((prev) => ({ ...prev, title: undefined }));
                  }
                }}
                aria-invalid={Boolean(budgetItemErrors.title)}
                aria-describedby={budgetItemErrors.title ? "budget-item-title-error" : undefined}
                placeholder="Tên khoản chi (vd: Bữa tối hải sản)..."
                className={`w-full rounded-lg border bg-white px-3 py-2 text-body-sm ${
                  budgetItemErrors.title ? "border-error" : "border-outline-variant"
                }`}
              />
              <FieldError
                id="budget-item-title-error"
                message={budgetItemErrors.title}
                className="mt-1 text-[11px] font-medium text-error"
              />
            </div>
            <div className="w-36">
              <input
                type="text"
                inputMode="numeric"
                aria-label="Số tiền khoản chi (VND)"
                value={itemAmount}
                onChange={(e) => {
                  setItemAmount(e.target.value);
                  if (budgetItemErrors.amount) {
                    setBudgetItemErrors((prev) => ({ ...prev, amount: undefined }));
                  }
                }}
                aria-invalid={Boolean(budgetItemErrors.amount)}
                aria-describedby={budgetItemErrors.amount ? "budget-item-amount-error" : undefined}
                placeholder="Số tiền VND"
                className={`font-mono-sm w-full rounded-lg border bg-white px-3 py-2 ${
                  budgetItemErrors.amount ? "border-error" : "border-outline-variant"
                }`}
              />
              <FieldError
                id="budget-item-amount-error"
                message={budgetItemErrors.amount}
                className="mt-1 text-[11px] font-medium text-error"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-tertiary-container px-4 py-2 text-body-sm font-semibold text-on-tertiary hover:bg-tertiary"
            >
              <Plus className="h-4 w-4" />
              Ghi chi tiêu
            </button>
          </div>
        </form>
        {Boolean(budgets?.items?.length) && (
          <ul aria-label="Khoản chi đã ghi" className="mt-4 divide-y divide-outline-variant text-body-sm">
            {budgets?.items?.map((item) => (
              <li key={item.id} className="flex justify-between gap-3 py-2">
                <span className="min-w-0 break-words">{item.title} · {CATEGORY_LABELS[item.category]}</span>
                <span className="font-mono-sm shrink-0">{formatVnd(item.amount_vnd)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* M8 Zero-Sum Group Settlement */}
      <section className="rounded-xl border border-outline-variant bg-surface-container-lowest p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-headline-sm text-on-surface">
            <Users className="h-4 w-4 text-primary" />
            Chia tiền trong nhóm
          </h2>
          {settlements && (
            <span className="font-mono-sm rounded-full bg-primary-fixed px-3 py-1 font-semibold text-on-primary-fixed-variant">
              Chênh lệch: {settlements.zero_sum_balance_vnd} ₫
            </span>
          )}
        </div>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          TripMind gợi ý các khoản thanh toán giữa thành viên. Ứng dụng không giữ hoặc chuyển tiền hộ.
        </p>

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-outline-variant bg-surface p-4">
            <h3 className="text-body-md font-bold text-on-surface">
              Thành viên ({members.length})
            </h3>
            <form noValidate onSubmit={handleAddMember} className="space-y-1">
              <div className="flex gap-2">
                <input
                  type="text"
                  aria-label="Tên thành viên"
                  value={newMemberName}
                  onChange={(e) => {
                    setNewMemberName(e.target.value);
                    if (memberError) setMemberError(undefined);
                  }}
                  aria-invalid={Boolean(memberError)}
                  aria-describedby={memberError ? "add-member-error" : undefined}
                  placeholder="Tên thành viên..."
                  className={`flex-1 rounded-lg border bg-white px-3 py-1.5 text-body-sm ${
                    memberError ? "border-error" : "border-outline-variant"
                  }`}
                />
                <button
                  type="submit"
                  className="rounded-lg bg-primary px-3 py-1.5 text-body-sm font-semibold text-on-primary"
                >
                  Thêm
                </button>
              </div>
              <FieldError id="add-member-error" message={memberError} className="text-[11px] font-medium text-error" />
            </form>
            <div className="space-y-1.5">
              {balances.map((mb) => (
                <div
                  key={mb.member_id}
                  className="space-y-1 rounded-lg border border-outline-variant/60 bg-white px-3 py-2 text-body-sm"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-on-surface">{mb.display_name}</span>
                    <span className={`font-mono-sm font-bold ${mb.net_balance_vnd < 0 ? "text-error" : "text-primary"}`}>
                      {mb.net_balance_vnd > 0 ? "Cần nhận " : mb.net_balance_vnd < 0 ? "Cần trả " : ""}
                      {formatVnd(Math.abs(mb.net_balance_vnd))}
                    </span>
                  </div>
                  {mb.net_balance_vnd !== 0 && (
                    <div className="h-1.5 overflow-hidden rounded bg-surface-container" aria-hidden="true">
                      <div className={`h-full ${mb.net_balance_vnd < 0 ? "bg-error" : "bg-primary"}`}
                        style={{ width: `${100 * (Math.abs(mb.net_balance_vnd) / maxBalance)}%` }} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-outline-variant bg-surface p-4">
            <h3 className="text-body-md font-bold text-on-surface">
              Thêm khoản chi chung
            </h3>
            <form noValidate onSubmit={handleAddGroupExpense} className="space-y-2">
              <div>
                <select
                  aria-label="Người trả tiền"
                  value={payerId}
                  onChange={(e) => {
                    setPayerId(e.target.value);
                    if (groupExpenseErrors.payerId) {
                      setGroupExpenseErrors((prev) => ({ ...prev, payerId: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(groupExpenseErrors.payerId)}
                  aria-describedby={groupExpenseErrors.payerId ? "group-payer-error" : undefined}
                  className={`w-full rounded-lg border bg-white px-3 py-1.5 text-body-sm ${
                    groupExpenseErrors.payerId ? "border-error" : "border-outline-variant"
                  }`}
                >
                  <option value="">-- Chọn người trả tiền --</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.display_name}
                    </option>
                  ))}
                </select>
                <FieldError
                  id="group-payer-error"
                  message={groupExpenseErrors.payerId}
                  className="mt-1 text-[11px] font-medium text-error"
                />
              </div>
              <div className="flex items-start gap-2">
                <div className="flex-1">
                  <input
                    type="text"
                    aria-label="Nội dung chi chung"
                    value={expenseTitle}
                    onChange={(e) => {
                      setExpenseTitle(e.target.value);
                      if (groupExpenseErrors.title) {
                        setGroupExpenseErrors((prev) => ({ ...prev, title: undefined }));
                      }
                    }}
                    aria-invalid={Boolean(groupExpenseErrors.title)}
                    aria-describedby={groupExpenseErrors.title ? "group-title-error" : undefined}
                    placeholder="Nội dung chi..."
                    className={`w-full rounded-lg border bg-white px-3 py-1.5 text-body-sm ${
                      groupExpenseErrors.title ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <FieldError
                    id="group-title-error"
                    message={groupExpenseErrors.title}
                    className="mt-1 text-[11px] font-medium text-error"
                  />
                </div>
                <div className="w-28">
                  <input
                    type="text"
                    inputMode="numeric"
                    aria-label="Số tiền chi chung (VND)"
                    value={expenseAmount}
                    onChange={(e) => {
                      setExpenseAmount(e.target.value);
                      if (groupExpenseErrors.amount) {
                        setGroupExpenseErrors((prev) => ({ ...prev, amount: undefined }));
                      }
                    }}
                    aria-invalid={Boolean(groupExpenseErrors.amount)}
                    aria-describedby={groupExpenseErrors.amount ? "group-amount-error" : undefined}
                    placeholder="VND"
                    className={`font-mono-sm w-full rounded-lg border bg-white px-2.5 py-1.5 ${
                      groupExpenseErrors.amount ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <FieldError
                    id="group-amount-error"
                    message={groupExpenseErrors.amount}
                    className="mt-1 text-[11px] font-medium text-error"
                  />
                </div>
              </div>
              <label className="grid gap-1 text-body-sm">
                Cách chia
                <select value={splitMode} onChange={(e) => {
                  setSplitMode(e.target.value === "CUSTOM" ? "CUSTOM" : "EQUAL");
                  setGroupExpenseErrors((prev) => ({ ...prev, splits: undefined }));
                }} className="rounded-lg border border-outline-variant bg-white px-3 py-1.5">
                  <option value="EQUAL">Chia đều</option>
                  <option value="CUSTOM">Chia tùy chỉnh (VND)</option>
                </select>
              </label>
              {members.length > 0 && (
                <fieldset className="space-y-2 rounded-lg border border-outline-variant p-2 text-body-sm">
                  <legend>Người tham gia chia tiền</legend>
                  {members.map((member) => (
                    <div className="flex items-center justify-between gap-2" key={member.id}>
                      <label className="inline-flex items-center gap-2">
                        <input type="checkbox" checked={!excludedMembers.includes(member.id)}
                          onChange={(e) => {
                            const selected = e.target.checked;
                            setExcludedMembers((prev) => selected ? prev.filter((id) => id !== member.id) : [...prev, member.id]);
                            setGroupExpenseErrors((prev) => ({ ...prev, participants: undefined, splits: undefined }));
                          }} />
                        {member.display_name}
                      </label>
                      {splitMode === "CUSTOM" && !excludedMembers.includes(member.id) && (
                        <input type="text" inputMode="numeric" aria-label={`Phần của ${member.display_name} (VND)`}
                          placeholder="VND" value={customShares[member.id] ?? ""}
                          onChange={(e) => {
                            setCustomShares({ ...customShares, [member.id]: e.target.value });
                            setGroupExpenseErrors((prev) => ({ ...prev, splits: undefined }));
                          }}
                          className="w-28 rounded-lg border border-outline-variant bg-white px-2 py-1" />
                      )}
                    </div>
                  ))}
                  <FieldError message={groupExpenseErrors.participants || groupExpenseErrors.splits} />
                </fieldset>
              )}
              <button
                type="submit"
                disabled={savingExpense}
                className="w-full rounded-lg bg-tertiary-container py-2 text-body-sm font-semibold text-on-tertiary hover:bg-tertiary disabled:opacity-60"
              >
                {savingExpense ? "Đang lưu…" : splitMode === "CUSTOM" ? "Lưu chia tùy chỉnh" : "Chia đều chi phí"}
              </button>
            </form>
            {lastSplits.length > 0 && (
              <ul aria-label="Phần chia đã lưu" className="list-disc pl-5 text-body-sm">
                {lastSplits.map((split) => (
                  <li key={split.member_id}>
                    {members.find((member) => member.id === split.member_id)?.display_name}: {formatVnd(split.amount_vnd)}
                  </li>
                ))}
              </ul>
            )}
            {Boolean(settlements?.expenses?.length) && (
              <ul aria-label="Chi tiêu nhóm đã ghi" className="divide-y divide-outline-variant text-body-sm">
                {settlements?.expenses?.map((expense) => (
                  <li key={expense.id} className="flex justify-between gap-3 py-2">
                    <span className="min-w-0 break-words">
                      {expense.title} · {members.find((member) => member.id === expense.payer_member_id)?.display_name ?? "Thành viên"} trả
                    </span>
                    <span className="font-mono-sm shrink-0">{formatVnd(expense.amount_vnd)}</span>
                  </li>
                ))}
              </ul>
            )}
            {settlements && [false, true].map((paid) => {
              const label = paid ? "Lịch sử đã thanh toán" : "Cần chuyển khoản";
              const rows = transfers.filter((transfer) => transfer.is_settled === paid);
              if (paid && !rows.length) return null;
              return (
                <section key={label} aria-label={label} className="space-y-1.5 pt-2">
                  <h4 className="text-body-sm font-bold text-on-surface-variant">{label}</h4>
                  {!rows.length && <p className="text-body-sm text-on-surface-variant">Không phát sinh công nợ.</p>}
                  {rows.map((s) => (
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
                      {paid ? "Hoàn tác đã trả" : "Đánh dấu đã trả"}
                    </button>
                  </div>
                  ))}
                </section>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
