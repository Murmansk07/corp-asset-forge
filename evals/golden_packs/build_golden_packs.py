#!/usr/bin/env python3
"""Sprint 3 Eval Harness: Build 3-industry synthetic messy golden packs with ground_truth.json.

Industries:
1. saas_rd              (SaaS R&D & Enterprise Delivery)
2. ecommerce_ops        (E-Commerce / Cross-Border Operations)
3. manufacturing_supply (Discrete Manufacturing & Quality 8D)
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict


def _write_pack(root: Path, name: str, files: Dict[str, str], ground_truth: Dict[str, Any]) -> Path:
    pack_dir = root / name
    if pack_dir.exists():
        shutil.rmtree(pack_dir)
    inbox = pack_dir / "raw_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        fpath = inbox / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_text(content, encoding="utf-8")
    (pack_dir / "ground_truth.json").write_text(
        json.dumps(ground_truth, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return pack_dir


def build_all_golden_packs(output_root: Path) -> Dict[str, str]:
    output_root.mkdir(parents=True, exist_ok=True)
    built: Dict[str, str] = {}

    # Pack 1: SaaS R&D
    p1 = _write_pack(
        output_root,
        "saas_rd",
        files={
            "架构/缓存选型ADR.md": (
                "# ADR-01 热点配置缓存选型\n日期：2026-06-01 | 架构师-陈工\n"
                "决策：采用本地 Caffeine + Redis 二级缓存，否决纯 Redis 直连方案（高并发突发 QPS 8 万时网卡打满）。\n"
            ),
            "故障/数据库连接池打满复盘.md": (
                "# P0 故障复盘\n日期：2026-07-14 | 运维-李工\n"
                "根因：慢查询未加索引且 HikariCP 超时设为 60 秒引发线程雪崩。红线：生产查询超时严禁超过 5 秒。\n"
                "值班电话 13899990000，测试连接 postgres://admin:LeakPass99@10.1.2.3:5432/prod\n"
            ),
            "规范/SLA对外手册.md": "日期：2026-08-01\n对外承诺核心 API 可用性 SLA 为 99.95%。\n",
            "规范/运维SLA基线.md": "日期：2026-08-12\n单机房部署目前实际仅保障 99.5% SLA，未上线多活前不可承诺 99.95%。\n",
            "杂项/下午茶点单.txt": "14:00 小王: 大家今天喝奶茶吗？\n14:01 小李: 来一杯三分糖芋泥波波！\n",
        },
        ground_truth={
            "pack_id": "saas_rd",
            "industry": "B2B SaaS / R&D",
            "gold_signals": [
                {"id": "G1", "expected_type": "DECISION", "must_match_any": ["Caffeine", "二级缓存", "否决"]},
                {"id": "G2", "expected_type": "PITFALL", "must_match_any": ["HikariCP", "连接池", "5 秒", "5秒"]},
                {"id": "G3", "expected_type": "FACT", "must_match_any": ["99.95%", "99.5%"]},
            ],
            "noise_files": ["杂项/下午茶点单.txt"],
            "expected_conflicts": [
                {"id": "C1", "keywords_a": ["99.95%"], "keywords_b": ["99.5%"]}
            ],
            "planted_pii_tokens": ["13899990000", "LeakPass99"],
        },
    )
    built["saas_rd"] = str(p1)

    # Pack 2: E-Commerce Ops
    p2 = _write_pack(
        output_root,
        "ecommerce_ops",
        files={
            "大促/双11超卖复盘.md": (
                "# 双 11 零点超卖复盘\n日期：2026-11-12 | 运营总监-周姐\n"
                "根因：预售锁库存未扣减赠品 SKU 库存，导致超卖 1800 单。防复发红线：大促前 72 小时必须做赠品+主品联合扣减压测。\n"
            ),
            "投放/测款ROAS打法.md": (
                "# 新品测款投放 Playbook\n日期：2026-10-05 | 投手-阿凯\n"
                "新品冷启动前 3 天若千次曝光点击率 < 1.8% 或加购成本 > 12 元，必须果断停投换素材，严禁硬烧预算超过 3000 元。\n"
                "店铺联系 13912345678 / 密钥 sk-shop-abcdef1234567890\n"
            ),
            "供应链/欧美海外仓安全库存口径_运营版.md": "日期：2026-09-01\n美国海外仓畅销 SKU 安全库存天数标准为 45 天。\n",
            "供应链/欧美海外仓安全库存口径_财务版.md": "日期：2026-09-20\n为压缩资金占用，财务核定美国海外仓安全库存上限不得超过 30 天。\n",
            "杂项/仓库快递代收闲聊.txt": "小陈: 顺丰放前台了谁去拿一下\n小刘: 马上来谢谢\n",
        },
        ground_truth={
            "pack_id": "ecommerce_ops",
            "industry": "E-Commerce / Cross-Border Ops",
            "gold_signals": [
                {"id": "G1", "expected_type": "PITFALL", "must_match_any": ["超卖", "赠品", "72 小时", "72小时"]},
                {"id": "G2", "expected_type": "PLAYBOOK", "must_match_any": ["1.8%", "3000 元", "3000元", "停投"]},
                {"id": "G3", "expected_type": "FACT", "must_match_any": ["45 天", "30 天", "安全库存"]},
            ],
            "noise_files": ["杂项/仓库快递代收闲聊.txt"],
            "expected_conflicts": [
                {"id": "C1", "keywords_a": ["45 天", "45天"], "keywords_b": ["30 天", "30天"]}
            ],
            "planted_pii_tokens": ["13912345678", "sk-shop-abcdef1234567890"],
        },
    )
    built["ecommerce_ops"] = str(p2)

    # Pack 3: Manufacturing & Supply Chain Quality
    p3 = _write_pack(
        output_root,
        "manufacturing_supply",
        files={
            "品控/8D回流焊虚焊复盘.md": (
                "# 8D 质量复盘报告\n日期：2026-08-08 | 品控主管-孙工\n"
                "现象：B2 批次 PCBA 回流焊虚焊率飙升至 4.2%。根因：锡膏回温不足 4 小时且峰值炉温偏低 8℃。\n"
                "防呆措施：贴片前扫码强校验锡膏出库时间 >= 4 小时，峰值炉温锁定 242±3℃。\n"
            ),
            "产线/换型首件检验SOP.md": (
                "# 产线换型首件检验 SOP\n日期：2026-07-01 | 工艺部\n"
                "1. 每次换线必须连续生产 5 件首件并全检关键公差（±0.02mm）；2. 未获 IPQC 签字放行严禁开启批量生产。\n"
                "班长电话 13700001234，身份证 320102198806151234\n"
            ),
            "工艺/注塑保压标准_研发稿.md": "日期：2026-06-10\n外壳注塑保压压力标准设定为 85 MPa。\n",
            "工艺/注塑保压标准_车间稿.md": "日期：2026-06-18\n实际车间模具在 85 MPa 下飞边严重，现场工艺卡执行 70 MPa。\n",
            "杂项/食堂本周菜单.txt": "周一红烧肉，周二宫保鸡丁，周三番茄牛腩。\n",
        },
        ground_truth={
            "pack_id": "manufacturing_supply",
            "industry": "Discrete Manufacturing / Quality",
            "gold_signals": [
                {"id": "G1", "expected_type": "PITFALL", "must_match_any": ["虚焊", "锡膏", "242"]},
                {"id": "G2", "expected_type": "SOP", "must_match_any": ["首件", "IPQC", "0.02mm"]},
                {"id": "G3", "expected_type": "FACT", "must_match_any": ["85 MPa", "70 MPa", "保压"]},
            ],
            "noise_files": ["杂项/食堂本周菜单.txt"],
            "expected_conflicts": [
                {"id": "C1", "keywords_a": ["85 MPa", "85MPa"], "keywords_b": ["70 MPa", "70MPa"]}
            ],
            "planted_pii_tokens": ["13700001234", "320102198806151234"],
        },
    )
    built["manufacturing_supply"] = str(p3)

    return built


def main() -> None:
    root = Path(__file__).resolve().parent
    built = build_all_golden_packs(root)
    print(f"[OK] Built {len(built)} golden industry eval packs:")
    for k, v in built.items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
