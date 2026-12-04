"""工程金额换版领域服务：管理 AM-735 金额账版本切换与「工程金额换版对照单」。

职责：
- 维护金额账版本（legacy 旧账 / am735 换版后），切换与回切都持久化，重启可恢复；
- 按工程生成换版对照单：旧账已办金额、待核金额、重复同款、实际可用金额；
- 实际可用金额只取银行来款中已确认、可证、非重复的款项，待核项和重复同款不得核销；
- 记录历史补记日期（按银行实际入账日期归期），回切后仍能按原凭证回查一次有效确认。
"""
from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.bank_receipt import BankReceiptService
from app.store import store

VERSION_KEY = "amount_ledger_version"
LEGACY = "legacy"
AM735 = "am735"


class AmountMigrationService(BaseModuleService):
    MODULE = "amount_migration"
    ENTITY = "工程金额换版对照单"
    OPERATION_TERM = "建立对照单"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "换版批次", "关联工程", "工程名称", "旧账已办金额", "旧账金额文本",
        "待核金额", "重复同款金额", "实际可用金额", "历史补记日期",
        "原凭证号", "操作人", "备注说明",
    ]
    REQUIRED_FIELDS = ["换版批次", "关联工程", "工程名称"]
    STATUS_ORDER = ["待切换", "已切换", "已回切"]
    ACTION_RULES = {"执行切换": "已切换", "执行回切": "已回切"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.bank = BankReceiptService()

    # ── 版本管理（落盘，重启读回）──────────────────────────────────────
    def current_version(self) -> dict[str, Any]:
        return dict(store.get_config(VERSION_KEY, {
            "version": LEGACY, "switch_no": "AM-735", "updated_at": "", "remark": "",
        }))

    def _write_tx(self):
        """已有模块写事务则复用，否则新开一个，保证版本配置与对照单同事务落盘。"""
        return nullcontext() if store.active.get() is not None else store.edit(self.MODULE)

    def switch_to_am735(self, *, operator: str = "", updated_at: str = "") -> dict[str, Any]:
        with self._write_tx():
            state = self.current_version()
            state["version"] = AM735
            state["switch_no"] = "AM-735"
            state["updated_at"] = updated_at or state.get("updated_at", "")
            state["operator"] = operator
            store.set_config(VERSION_KEY, state)
            for row in store.rows(self.MODULE):
                if row.get("status") == "待切换":
                    row["status"] = "已切换"
                    row["pending"] = False
            return state

    def rollback_to_legacy(self, *, operator: str = "", updated_at: str = "") -> dict[str, Any]:
        with self._write_tx():
            state = self.current_version()
            state["version"] = LEGACY
            state["updated_at"] = updated_at or state.get("updated_at", "")
            state["rollback_operator"] = operator
            store.set_config(VERSION_KEY, state)
            for row in store.rows(self.MODULE):
                if row.get("status") == "已切换":
                    row["status"] = "已回切"
                    row["pending"] = True
            return state

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """通用工作台上的切换/回切按钮也走统一版本口径，保证配置与对照单同事务落盘。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        if action == "执行切换":
            self.switch_to_am735(operator=entry.get("操作人", ""), updated_at=now)
        else:
            self.rollback_to_legacy(operator=entry.get("操作人", ""), updated_at=now)
        return store.find(self.MODULE, entry_id), f"{self.ENTITY}已{action}"

    # ── 对照单：以银行来款实时汇总，待核与重复不进可用金额 ──────────────
    def comparison_sheet(self, project_ref: str | None = None) -> list[dict[str, Any]]:
        sheets: list[dict[str, Any]] = []
        rows = store.rows(self.MODULE)
        if project_ref:
            rows = [r for r in rows if str(r.get("关联工程")) == str(project_ref)]
        for row in rows:
            ref = row.get("关联工程", "")
            receipts = self.bank.receipts_for_project(ref)
            confirmed = [
                r for r in receipts
                if r.get("status") == "已确认" and r.get("金额单位可证") and not r.get("重复标记")
            ]
            pending = [r for r in receipts if r.get("status") == "待核"]
            duplicates = [r for r in receipts if r.get("status") == "重复同款" or r.get("重复标记")]
            # 历史补记日期取迟到批次最早的银行实际入账日期。
            backfill_dates = sorted(
                r.get("银行入账日期", "") for r in receipts
                if "补报" in str(r.get("登记来源", "")) or "迟到" in str(r.get("登记来源", ""))
            )
            sheet = dict(row)
            legacy_booked = float(row.get("旧账已办金额", 0) or 0)
            sheet["待核金额"] = self.bank.pending_amount(ref)
            sheet["重复同款金额"] = self.bank.duplicate_amount(ref)
            sheet["实际可用金额"] = self.bank.usable_amount(ref, legacy_booked)
            sheet["历史补记日期"] = backfill_dates[0] if backfill_dates else row.get("历史补记日期", "")
            sheet["到账明细"] = [
                {
                    "银行批次号": r.get("银行批次号"),
                    "银行凭证号": r.get("银行凭证号"),
                    "原订单号": r.get("原订单号"),
                    "原金额文本": r.get("原金额文本"),
                    "金额数值": r.get("金额数值"),
                    "币种": r.get("币种"),
                    "状态": r.get("status"),
                    "银行入账日期": r.get("银行入账日期"),
                    "归属账期": r.get("归属账期"),
                    "重复标记": r.get("重复标记"),
                }
                for r in receipts
            ]
            sheet["核销依据凭证号"] = [r.get("银行凭证号") for r in confirmed]
            sheets.append(sheet)
        return sheets

    def record_backfill(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        """补记到对照单：刷新待核/可用金额与历史补记日期，不改变待核状态。"""
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            ref = entry.get("关联工程", "")
            legacy_booked = float(entry.get("旧账已办金额", 0) or 0)
            entry["待核金额"] = self.bank.pending_amount(ref)
            entry["重复同款金额"] = self.bank.duplicate_amount(ref)
            entry["实际可用金额"] = self.bank.usable_amount(ref, legacy_booked)
            sheet = next((s for s in self.comparison_sheet(ref) if s.get("id") == entry_id), None)
            if sheet and sheet.get("历史补记日期"):
                entry["历史补记日期"] = sheet["历史补记日期"]
            return entry, "对照单已按银行实际入账日期补记，待核项未计入实到"
