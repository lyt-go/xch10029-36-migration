"""金额账换版（AM-735）专用接口。

固定路径放在通用 /api/{module} 动态路由之前注册，避免被当成 module 名匹配。
- /api/amount-ledger/version        读取/切换/回切金额账版本
- /api/amount-ledger/sheet          工程金额换版对照单（实际可用金额口径）
- /api/amount-ledger/settlements    工程结算列表，关联同一银行来款
- /api/amount-ledger/receipts/{id}  到账详情（显示原值、归期、核销状态）
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.amount_migration import AmountMigrationService
from app.services.bank_receipt import BankReceiptService
from app.store import store

router = APIRouter(prefix="/api/amount-ledger", tags=["金额账换版"])

migration_service = AmountMigrationService()
receipt_service = BankReceiptService()


class VersionPayload(BaseModel):
    version: str
    operator: str = ""
    updated_at: str = ""


class BackfillPayload(BaseModel):
    entry_id: int


@router.get("/version")
def get_version() -> dict[str, Any]:
    return migration_service.current_version()


@router.post("/version")
def set_version(payload: VersionPayload) -> dict[str, Any]:
    if payload.version == "am735":
        state = migration_service.switch_to_am735(
            operator=payload.operator, updated_at=payload.updated_at)
    elif payload.version == "legacy":
        state = migration_service.rollback_to_legacy(
            operator=payload.operator, updated_at=payload.updated_at)
    else:
        return {"ok": False, "message": f"未知金额账版本：{payload.version}"}
    return {"ok": True, "message": "金额账版本已更新并落盘", "version": state}


@router.get("/sheet")
def comparison_sheet(project: str | None = None) -> dict[str, Any]:
    """工程金额换版对照单：待核项与重复同款不成为本次核销依据。"""
    sheets = migration_service.comparison_sheet(project)
    return {
        "total": len(sheets),
        "version": migration_service.current_version(),
        "items": sheets,
    }


@router.post("/sheet/{entry_id}/backfill")
def record_backfill(entry_id: int) -> dict[str, Any]:
    entry, message = migration_service.record_backfill(entry_id)
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.get("/receipts/{receipt_id}")
def receipt_detail(receipt_id: int) -> dict[str, Any]:
    """到账详情：显示原币种、原 CSV 金额文本、原订单号与归期。"""
    receipt = receipt_service.get_entry(receipt_id)
    if receipt is None:
        return {"ok": False, "message": f"银行来款 {receipt_id} 不存在"}
    return {"ok": True, "item": receipt}


@router.get("/settlements")
def settlement_list() -> dict[str, Any]:
    """工程结算列表：每个工程关联同一银行来款，并给出可核销的实际可用金额。

    实际可用金额以「工程金额换版对照单」口径为准，避免把旧台账到账金额与
    承接同一笔款的银行来款重复计算（新旧格式同笔实到只计一次）。
    """
    sheets = {s["关联工程"]: s for s in migration_service.comparison_sheet()}
    items = []
    for treat in store.rows("engineering_treat"):
        ref = f"engineering_treat-{treat['id']}"
        funds = [f for f in store.rows("fund_allocate") if f.get("关联工程") == ref]
        legacy_arrived = sum(float(f.get("到账金额", 0) or 0) for f in funds)
        sheet = sheets.get(ref)
        if sheet is not None:
            usable = sheet["实际可用金额"]
            pending = sheet["待核金额"]
            duplicate = sheet["重复同款金额"]
            bank_rows = sheet["到账明细"]
        else:
            # 尚未建立换版对照单的工程：沿用旧台账口径，暂无银行来款。
            usable = legacy_arrived
            pending = 0.0
            duplicate = 0.0
            bank_rows = []
        items.append({
            "关联工程": ref,
            "工程名称": treat.get("工程类型"),
            "关联隐患点": treat.get("关联隐患点"),
            "工程状态": treat.get("status"),
            "旧账投资金额": treat.get("投资金额"),
            "旧账到账金额": legacy_arrived,
            "实际可用金额": usable,
            "待核金额": pending,
            "重复同款金额": duplicate,
            "银行来款": [
                {
                    "银行批次号": r.get("银行批次号"),
                    "银行凭证号": r.get("银行凭证号"),
                    "原金额文本": r.get("原金额文本"),
                    "币种": r.get("币种"),
                    "金额数值": r.get("金额数值"),
                    "状态": r.get("状态"),
                    "银行入账日期": r.get("银行入账日期"),
                    "归属账期": r.get("归属账期"),
                }
                for r in bank_rows
            ],
        })
    return {"total": len(items), "version": migration_service.current_version(), "items": items}
