"""业务路由汇总：金额换版固定路径先注册，通用动态模块路由其后。"""
from __future__ import annotations

from app.routers import amount_ledger, resource

ROUTERS = [amount_ledger, resource]
