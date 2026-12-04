"""银行来款领域服务：金额账换版（AM-735）后的银行入账记录。

设计要点（对应换版口径）：
- 金额同时保存原 CSV 金额文本、原订单号、银行凭证号，以及可核验的数值与币种；
- 同一笔实到（同一银行凭证号）新旧格式只计一次，重复同款只能标记、不能再确认；
- 单位无法证明的款项保持「待核」，重启后依旧待核，绝不写成实到；
- 旧期补记按银行实际入账日期归期（归属账期由入账日期推导）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


# 可成为工程核销依据的状态：仅已确认且金额单位可证、非重复的款项。
CONFIRMED_STATUS = "已确认"
PENDING_STATUS = "待核"
DUP_STATUS = "重复同款"


def period_of(post_date: str) -> str:
    """按银行实际入账日期推导归属账期（YYYY-MM）。"""
    return (post_date or "")[:7]


class BankReceiptService(BaseModuleService):
    MODULE = "bank_receipt"
    ENTITY = "银行来款记录"
    OPERATION_TERM = "登记来款"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "关联工程", "工程名称", "银行批次号", "原订单号", "银行凭证号",
        "原金额文本", "金额数值", "币种", "金额单位可证",
        "银行入账日期", "归属账期", "登记来源", "重复标记", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联工程", "银行批次号", "银行凭证号", "原金额文本", "银行入账日期"]
    STATUS_ORDER = ["待核", "已确认", "重复同款"]
    ACTION_RULES = {
        "单位核验通过": "待核",
        "确认到账": "已确认",
        "标记重复": "重复同款",
        "退回待核": "待核",
    }
    NEGATIVE_ACTIONS = ["标记重复"]

    # ── 登记 ──────────────────────────────────────────────────────────
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        rows = store.rows(self.MODULE)
        receipt = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}

        # 原 CSV 金额文本与原订单号原样保存，金额数值与币种分开存证。
        text = str(values.get("原金额文本", "")).strip()
        amount, currency, provable = self._parse_amount(values, text)
        post_date = str(values.get("银行入账日期", "")).strip()
        voucher = str(values.get("银行凭证号", "")).strip()

        receipt.update({
            "关联工程": values.get("关联工程", ""),
            "工程名称": values.get("工程名称", ""),
            "银行批次号": values.get("银行批次号", ""),
            "原订单号": values.get("原订单号", ""),
            "银行凭证号": voucher,
            "原金额文本": text,
            "金额数值": amount,
            "币种": currency,
            "金额单位可证": provable,
            "银行入账日期": post_date,
            # 旧期补记按银行实际入账日期归期。
            "归属账期": period_of(post_date),
            "登记来源": values.get("登记来源", "银行来款登记"),
            "确认凭证号": "",
            "备注说明": values.get("备注说明", ""),
        })

        # 同凭证号已存在确认款项 → 本笔即重复同款；否则单位不可证则待核。
        duplicate = self._find_duplicate(voucher, exclude_id=None)
        if duplicate is not None:
            receipt["status"] = DUP_STATUS
            receipt["重复标记"] = True
            receipt["abnormal"] = True
            receipt["pending"] = True
            receipt["备注说明"] = (
                receipt["备注说明"] or f"与批次 {duplicate.get('银行批次号')} 同凭证号的重复来款"
            )
        elif not provable:
            receipt["status"] = PENDING_STATUS
            receipt["重复标记"] = False
            receipt["abnormal"] = False
            receipt["pending"] = True
        else:
            receipt["status"] = PENDING_STATUS
            receipt["重复标记"] = False
            receipt["abnormal"] = False
            receipt["pending"] = True

        rows.append(receipt)
        return receipt, []

    @staticmethod
    def _as_bool(value: Any) -> bool:
        """兼容表单字符串与 JSON 布尔。"""
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() in ("true", "1", "yes", "是", "可证")

    @staticmethod
    def _parse_amount(values: dict[str, Any], text: str) -> tuple[float, str, bool]:
        """从登记值与原文本中解析可核验金额、币种和单位可证性。"""
        raw_amount = values.get("金额数值")
        provable = BankReceiptService._as_bool(values.get("金额单位可证"))
        currency = str(values.get("币种") or "").strip() or "CNY"
        try:
            amount = float(raw_amount) if raw_amount not in (None, "") else float(
                "".join(ch for ch in text if ch.isdigit() or ch in ".-")
            )
        except (TypeError, ValueError):
            amount = 0.0
            provable = False
        # 文本里带明确币种符号/代码时可佐证单位；纯数字无单位则不可证。
        if any(token in text.upper() for token in ("￥", "¥", "RMB", "CNY", "$", "USD", "EUR")):
            provable = provable or True
        elif not str(raw_amount or "").strip():
            provable = False
        return amount, currency, bool(provable)

    def _find_duplicate(self, voucher: str, exclude_id: int | None) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if exclude_id is not None and row.get("id") == exclude_id:
                continue
            if str(row.get("银行凭证号", "")) == voucher and row.get("status") == CONFIRMED_STATUS:
                return row
        return None

    # ── 动作：确认到账要做凭证幂等与单位核验 ───────────────────────────
    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "单位核验通过":
            # 单位补齐证明后仍先停留待核，由「确认到账」才计入实到；
            # 重复同款不得通过核验翻盘。
            if entry.get("status") == DUP_STATUS or entry.get("重复标记"):
                return None, "重复同款不能通过单位核验，不能成为核销依据"
            entry["金额单位可证"] = True
            entry["status"] = PENDING_STATUS
            entry["pending"] = True
            return entry, f"{self.ENTITY} {entry.get('银行批次号')} 单位已核验，可再确认到账"

        if action == "确认到账":
            if not entry.get("金额单位可证"):
                return None, "金额单位无法证明，留待核，不能确认为实到"
            dup = self._find_duplicate(entry.get("银行凭证号", ""), exclude_id=entry_id)
            if dup is not None:
                return None, (
                    f"凭证号 {entry.get('银行凭证号')} 已由批次 "
                    f"{dup.get('银行批次号')} 确认，同一笔实到只计一次"
                )
            entry["status"] = CONFIRMED_STATUS
            entry["pending"] = False
            entry["abnormal"] = False
            entry["重复标记"] = False
            entry["确认凭证号"] = entry.get("银行凭证号", "")
            return entry, f"{self.ENTITY} {entry.get('银行批次号')} 已确认实到"

        if action == "标记重复":
            entry["status"] = DUP_STATUS
            entry["pending"] = True
            entry["abnormal"] = True
            entry["重复标记"] = True
            return entry, f"{self.ENTITY} {entry.get('银行批次号')} 已标记为重复同款"

        # 退回待核：重启后仍读回为待核，且不计入实到。
        entry["status"] = PENDING_STATUS
        entry["pending"] = True
        entry["abnormal"] = False
        entry["重复标记"] = False
        entry["确认凭证号"] = ""
        return entry, f"{self.ENTITY} {entry.get('银行批次号')} 已退回待核"

    # ── 汇总口径 ──────────────────────────────────────────────────────
    def receipts_for_project(self, project_ref: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if str(row.get("关联工程", "")) == str(project_ref)
        ]

    def confirmed_amount(self, project_ref: str) -> float:
        """换版后银行来款中已确认、单位可证、非重复的金额（待核/重复不计）。"""
        return sum(
            float(row.get("金额数值", 0) or 0)
            for row in self.receipts_for_project(project_ref)
            if row.get("status") == CONFIRMED_STATUS
            and row.get("金额单位可证")
            and not row.get("重复标记")
        )

    def usable_amount(self, project_ref: str, legacy_booked: float = 0.0) -> float:
        """实际可用金额：旧账已办金额 + 换版后有效确认来款。

        旧账金额来自换版前已核销的资金台账，银行来款表只承接换版后的新增到账，
        二者不重叠；待核项与重复同款一律不计入。
        """
        return float(legacy_booked or 0.0) + self.confirmed_amount(project_ref)

    def pending_amount(self, project_ref: str) -> float:
        return sum(
            float(row.get("金额数值", 0) or 0)
            for row in self.receipts_for_project(project_ref)
            if row.get("status") == PENDING_STATUS
        )

    def duplicate_amount(self, project_ref: str) -> float:
        return sum(
            float(row.get("金额数值", 0) or 0)
            for row in self.receipts_for_project(project_ref)
            if row.get("status") == DUP_STATUS or row.get("重复标记")
        )
