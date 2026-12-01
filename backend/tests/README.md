# 改跟随 × 历史戳 验收

口径是互斥的，由钟规 `stamp_history` 单选，与 `stamp_follow` 在同一次 PATCH 里拍定：

| 口径 | 改跟随对本单窗内已落库 stamp_ms | 对之后新戳 |
|------|--------------------------------|-----------|
| 只向后（默认） | 冻结，一笔不动 | 按新跟随 |
| 回刷 | 同事务按新跟随整批回刷 | 按新跟随 |

本单窗 = 该设备当前 `status='在途'` 的校时单。已收口/已回滚单、无单戳、他设备戳都不动。

## 挂接点

- 改跟随：`PATCH /api/钟规`（`stamp_follow`，可同带 `stamp_history`）。服务层 `app/services/stamps.py::apply_follow_change`，
  与回刷同一 `db()` 事务；任一步抛错整事务 ROLLBACK，钟规连同历史戳回到改规前。
- 写戳：`POST /api/写戳` → `attach_ticket_stamp`，在 `BEGIN IMMEDIATE` 事务内读钟规再落值，
  与改跟随互斥串行，不会「读旧规则写新戳」。
- 复核：`GET /api/写戳/复核`、`GET /api/对读`（含 `不自洽` 列表）、`GET /api/钟规/跟随预演?new_follow=...`。
  每笔戳保留 `original_stamp_ms / old_clock_ms / new_clock_ms / rewrite_count`。

## 复现脚本

```bash
cd backend
../.venv/bin/python -m pytest tests -q          # 13 条断言
../.venv/bin/python tests/walkthrough.py        # 人工逐句看数字跳变
```

覆盖：

- `test_forward_policy_freezes_history` / `test_backfill_policy_rewrites_history_in_place`：同一夹具两臂结论相反。
- `test_two_arms_diverge_on_same_fixture`：两臂直接对照。
- `test_write_then_flip_forward_only_second_sees_new`：只向后连续两笔，仅第二笔吃新跟随。
- `test_backfill_two_old_stamps_jump_same_batch`：回刷两笔旧戳同批跳值。
- `test_backfill_read_side_old_rows_jump`：对读旧行跳到新值，原值可核。
- `test_half_backfill_failure_rolls_back_rule_and_stamps`：半截脏戳 + 钟规一起回滚。
- `test_concurrent_flip_and_write_serialized`：并发改跟随/写戳自洽。
- `test_idle_flip_does_not_touch_other_ticket_history` / `test_rolled_back_ticket_history_not_touched` /
  `test_idle_device_flip_spares_open_ticket_other_device`：空闲改跟随不误伤他单/他设备/已收口历史。
- `test_ticket_detail_exposes_follow_and_device_local`：校时单详情跟随字段与设备 local 同屏。

## 页面

- 钟规页：口径、预演、切换跟随。
- 写戳页：戳值 / 原值 / 旧钟 / 新钟 / 回刷次数同屏。
- 对读页：钟规跟随 + 历史口径 + 回刷标记 + 不自洽提示。
- 校时单页：详情行同屏跟随、口径、设备 local 与逐笔戳。
