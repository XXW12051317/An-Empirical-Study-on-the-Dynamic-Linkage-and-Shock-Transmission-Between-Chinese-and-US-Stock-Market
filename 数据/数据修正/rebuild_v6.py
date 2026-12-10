#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build aligned daily, weekly and monthly market-index datasets from a daily close panel.

Dependencies: Python standard library only.

The script does not download data and does not overwrite its input.
"""
from __future__ import annotations
import argparse
import csv
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

SERIES = [
    "SSE_Composite",
    "Shenzhen_Component",
    "NASDAQ_Composite",
    "SP500",
]


def parse_date(value: str) -> date:
    return datetime.strptime(value.strip()[:10], "%Y-%m-%d").date()


def parse_float(value: str):
    value = (value or "").strip()
    if value == "":
        return None
    x = float(value)
    if not math.isfinite(x):
        return None
    return x


def read_panel(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        expected = {"date", *SERIES}
        if not expected.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"输入文件必须包含列：{', '.join(['date'] + SERIES)}")
        rows = {}
        duplicate_count = 0
        invalid_date_count = 0
        for row in reader:
            try:
                d = parse_date(row["date"])
            except Exception:
                invalid_date_count += 1
                continue
            if d in rows:
                duplicate_count += 1
                # Keep the later row in the file; record this behavior in report.
            values = {s: parse_float(row.get(s, "")) for s in SERIES}
            rows[d] = values
    if not rows:
        raise ValueError("没有读取到有效日期数据。")
    dates = sorted(rows)
    return dates, rows, duplicate_count, invalid_date_count


def write_csv(path: Path, headers, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def log_return(current, previous):
    if current is None or previous is None or current <= 0 or previous <= 0:
        return None
    return 100.0 * math.log(current / previous)


def fmt(x):
    if x is None:
        return ""
    if isinstance(x, float):
        return f"{x:.12g}"
    return x


def last_friday_on_or_before(d: date) -> date:
    return d - timedelta(days=(d.weekday() - 4) % 7)


def month_end(y: int, m: int) -> date:
    if m == 12:
        return date(y + 1, 1, 1) - timedelta(days=1)
    return date(y, m + 1, 1) - timedelta(days=1)


def previous_month(y: int, m: int):
    return (y - 1, 12) if m == 1 else (y, m - 1)


def month_key(d: date):
    return d.year, d.month


def build(input_path: Path, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    dates, panel, dup_count, invalid_date_count = read_panel(input_path)

    # Original quality checks.
    quality = []
    for s in SERIES:
        valid = [(d, panel[d][s]) for d in dates if panel[d][s] is not None]
        bad_nonpositive = sum(v is not None and v <= 0 for d in dates for v in [panel[d][s]])
        quality.append((s, len(valid), valid[0][0] if valid else "", valid[-1][0] if valid else "", bad_nonpositive))

    # Common daily close panel.
    common_dates = [d for d in dates if all(panel[d][s] is not None for s in SERIES)]
    if len(common_dates) < 2:
        raise ValueError("四指数共同交易日不足，无法计算收益率。")
    close_headers = ["date"] + SERIES
    write_csv(
        output_dir / "daily_close_common_eviews.csv",
        close_headers,
        [[d.isoformat()] + [fmt(panel[d][s]) for s in SERIES] for d in common_dates],
    )

    # Aligned common-endpoint daily returns. Returns use the same pair of common dates
    # as endpoints for all four indices, rather than each market's previous local session.
    daily_ret_rows = []
    daily_audit_rows = []
    strict_daily_rows = []
    strict_interval_count = 0
    for i in range(1, len(common_dates)):
        prev_d, cur_d = common_dates[i - 1], common_dates[i]
        rets = [log_return(panel[cur_d][s], panel[prev_d][s]) for s in SERIES]
        session_counts = []
        for s in SERIES:
            n = sum(1 for d in dates if prev_d < d <= cur_d and panel[d][s] is not None)
            session_counts.append(n)
        strict = all(n == 1 for n in session_counts)
        if strict:
            strict_interval_count += 1
            strict_daily_rows.append([cur_d.isoformat()] + [fmt(x) for x in rets])
        daily_ret_rows.append([cur_d.isoformat()] + [fmt(x) for x in rets])
        daily_audit_rows.append([
            cur_d.isoformat(), prev_d.isoformat(), (cur_d - prev_d).days,
            *session_counts, int(strict)
        ])
    write_csv(output_dir / "daily_returns_common_endpoints_eviews.csv", close_headers, daily_ret_rows)
    write_csv(
        output_dir / "daily_interval_alignment_audit.csv",
        ["date", "previous_common_date", "calendar_days_between_common_dates",
         *[f"{s}_sessions_in_interval" for s in SERIES], "all_four_exactly_one_session"],
        daily_audit_rows,
    )
    write_csv(output_dir / "daily_returns_strict_one_session_check.csv", close_headers, strict_daily_rows)

    # Weekly closes: last observed close in each Friday-ending calendar week.
    by_week = defaultdict(dict)
    for d in dates:
        friday = d + timedelta(days=(4 - d.weekday()) % 7)
        for s in SERIES:
            val = panel[d][s]
            if val is not None:
                by_week[friday][s] = (val, d)

    # Start at the first Friday at which all four have an actual weekly observation.
    all_weeks = sorted(by_week)
    first_common_week = next((w for w in all_weeks if all(s in by_week[w] for s in SERIES)), None)
    if first_common_week is None:
        raise ValueError("找不到四个指数都有观测的共同周。")
    last_raw_date = max(dates)
    last_complete_week = last_friday_on_or_before(last_raw_date)
    # The most recent Friday on or before the latest raw date is the latest completed
    # weekly anchor. If latest data are Tuesday (as in this file), this is the prior Friday.

    weekly_dates = []
    w = first_common_week
    while w <= last_complete_week:
        weekly_dates.append(w)
        w += timedelta(days=7)

    # Calendar weekly series. For a week with no trading in a market, carry the last
    # observed close forward and flag it. This keeps a continuous weekly date index.
    weekly_state = {s: {"price": None, "obs_date": None} for s in SERIES}
    weekly_close_rows = []
    weekly_audit_state = []
    for w in weekly_dates:
        row = [w.isoformat()]
        audit = {"week_ending": w}
        for s in SERIES:
            actual = by_week.get(w, {}).get(s)
            carried = 0
            if actual is not None:
                price, obs_date = actual
                weekly_state[s]["price"] = price
                weekly_state[s]["obs_date"] = obs_date
            else:
                price = weekly_state[s]["price"]
                obs_date = weekly_state[s]["obs_date"]
                carried = 1
            row.append(fmt(price))
            audit[f"{s}_actual_observation_date"] = obs_date.isoformat() if obs_date else ""
            audit[f"{s}_carried_forward"] = carried
            audit[f"{s}_actual_trade_this_week"] = 0 if carried else 1
        weekly_close_rows.append(row)
        weekly_audit_state.append(audit)

    weekly_close_headers = ["week_ending"] + SERIES
    write_csv(output_dir / "weekly_close_calendar_eviews.csv", weekly_close_headers, weekly_close_rows)

    weekly_ret_rows = []
    weekly_audit_rows = []
    strict_weekly_rows = []
    calendar_dummy_rows = []
    for i in range(1, len(weekly_dates)):
        cur_a = weekly_audit_state[i]
        prev_a = weekly_audit_state[i - 1]
        vals_cur = {s: float(weekly_close_rows[i][1 + j]) for j, s in enumerate(SERIES)}
        vals_prev = {s: float(weekly_close_rows[i - 1][1 + j]) for j, s in enumerate(SERIES)}
        rets = [log_return(vals_cur[s], vals_prev[s]) for s in SERIES]
        date_key = weekly_dates[i]
        weekly_ret_rows.append([date_key.isoformat()] + [fmt(x) for x in rets])

        current_carried = [cur_a[f"{s}_carried_forward"] for s in SERIES]
        previous_carried = [prev_a[f"{s}_carried_forward"] for s in SERIES]
        all_actual_both_weeks = not any(current_carried) and not any(previous_carried)
        if all_actual_both_weeks:
            strict_weekly_rows.append([date_key.isoformat()] + [fmt(x) for x in rets])

        audit_row = [date_key.isoformat(), weekly_dates[i - 1].isoformat()]
        dummy_row = [date_key.isoformat()]
        for s in SERIES:
            cur_obs = cur_a[f"{s}_actual_observation_date"]
            prev_obs = prev_a[f"{s}_actual_observation_date"]
            cur_c = cur_a[f"{s}_carried_forward"]
            prev_c = prev_a[f"{s}_carried_forward"]
            elapsed = (parse_date(cur_obs) - parse_date(prev_obs)).days if cur_obs and prev_obs else ""
            audit_row += [cur_obs, cur_c, prev_obs, prev_c, elapsed]
            dummy_row.append(cur_c)
        dummy_row += [int(any(current_carried)), int(any(previous_carried))]
        weekly_audit_rows.append(audit_row)
        calendar_dummy_rows.append(dummy_row)

    write_csv(output_dir / "weekly_returns_calendar_eviews.csv", weekly_close_headers, weekly_ret_rows)
    strict_headers = ["week_ending"] + SERIES
    write_csv(output_dir / "weekly_returns_strict_active_weeks_check.csv", strict_headers, strict_weekly_rows)
    audit_headers = ["week_ending", "previous_week_ending"]
    for s in SERIES:
        audit_headers += [f"{s}_current_actual_date", f"{s}_current_carried_forward",
                          f"{s}_previous_actual_date", f"{s}_previous_carried_forward",
                          f"{s}_effective_return_calendar_days"]
    write_csv(output_dir / "weekly_alignment_audit.csv", audit_headers, weekly_audit_rows)
    dummy_headers = ["week_ending"] + [f"{s}_closed_week_flag" for s in SERIES] + ["any_index_closed_current_week", "any_index_closed_previous_week"]
    write_csv(output_dir / "weekly_holiday_flags.csv", dummy_headers, calendar_dummy_rows)

    # Monthly closes and returns: last actual close in each completed calendar month.
    month_data = defaultdict(dict)
    for d in dates:
        for s in SERIES:
            val = panel[d][s]
            if val is not None:
                month_data[month_key(d)][s] = (val, d)
    # Exclude the latest month if it is incomplete as of latest raw date.
    last_month_key = month_key(last_raw_date)
    if last_raw_date < month_end(*last_month_key):
        last_month_key = previous_month(*last_month_key)
    month_keys = sorted(k for k in month_data if k <= last_month_key and all(s in month_data[k] for s in SERIES))
    if month_keys:
        month_close_rows = []
        month_audit_rows = []
        for key in month_keys:
            end = month_end(*key)
            month_close_rows.append([end.isoformat()] + [fmt(month_data[key][s][0]) for s in SERIES])
            month_audit_rows.append([end.isoformat()] + [month_data[key][s][1].isoformat() for s in SERIES])
        write_csv(output_dir / "monthly_close_common_eviews.csv", ["month_end"] + SERIES, month_close_rows)
        write_csv(output_dir / "monthly_alignment_audit.csv", ["month_end"] + [f"{s}_actual_close_date" for s in SERIES], month_audit_rows)
        monthly_ret_rows = []
        for i in range(1, len(month_keys)):
            key = month_keys[i]
            end = month_end(*key)
            prev_key = month_keys[i - 1]
            vals = [log_return(month_data[key][s][0], month_data[prev_key][s][0]) for s in SERIES]
            monthly_ret_rows.append([end.isoformat()] + [fmt(x) for x in vals])
        write_csv(output_dir / "monthly_returns_common_eviews.csv", ["month_end"] + SERIES, monthly_ret_rows)
    else:
        month_close_rows, monthly_ret_rows, month_audit_rows = [], [], []

    # Compact quality report and methodology note.
    summary_rows = []
    for s, count, first, last, nonpos in quality:
        summary_rows.append([s, count, first.isoformat() if first else "", last.isoformat() if last else "", nonpos])
    write_csv(output_dir / "v6_input_quality_summary.csv",
              ["series", "valid_close_count", "first_observation", "last_observation", "nonpositive_close_count"], summary_rows)

    # Counts for weekly flags.
    closed_current_weeks = sum(1 for row in weekly_audit_state if any(row[f"{s}_carried_forward"] for s in SERIES))
    reopen_or_carry_intervals = sum(1 for row in weekly_audit_rows if any(
        row[ audit_headers.index(f"{s}_previous_carried_forward") ] == 1 for s in SERIES
    ))
    report = [
        "V6 数据重建与时间对齐报告",
        "=" * 38,
        f"输入文件：{input_path.name}",
        f"原始日期范围：{dates[0].isoformat()} 至 {dates[-1].isoformat()}",
        f"无效日期行：{invalid_date_count}；重复日期行：{dup_count}",
        "",
        "一、输入收盘价检查",
    ]
    for s, count, first, last, nonpos in quality:
        report.append(f"- {s}: 有效收盘价 {count} 条；{first} 至 {last}；非正收盘价 {nonpos} 条")
    report += [
        "",
        "二、日度共同端点收益率",
        f"- 四指数共同收盘日期：{len(common_dates)} 个；{common_dates[0]} 至 {common_dates[-1]}",
        f"- 共同端点收益率：{len(daily_ret_rows)} 条；每个指数都使用同一对共同日期计算收益率。",
        f"- 四个市场均恰有一个本地交易观测的区间：{strict_interval_count} 条；其余 {len(daily_ret_rows)-strict_interval_count} 条含有至少一个市场的额外中间交易日。",
        "- 严格单交易日文件仅作敏感性/对照；过滤后日期会有不规则间隔，不应不加处理地当作规则日度 VAR 样本。",
        "- daily_interval_alignment_audit.csv 记录每段区间的日历天数及四个市场实际交易观测次数。",
        "- 注意：共同日期端点相同，但区间可能跨多个日历日；中美市场收盘时刻也不相同。",
        "",
        "三、周度日历序列",
        f"- 周度锚点：每周五；{weekly_dates[0] if weekly_dates else ''} 至 {weekly_dates[-1] if weekly_dates else ''}。",
        f"- 连续周度收盘价行数：{len(weekly_close_rows)}；完整周度收益率行数：{len(weekly_ret_rows)}。",
        f"- 从共同起始周之后，整周没有交易的周度观测会沿用上次收盘价，并在 weekly_alignment_audit.csv 与 weekly_holiday_flags.csv 标记。",
        f"- 当前样本中，至少一个指数整周无交易/使用沿用价格的周：{closed_current_weeks} 周。",
        "- 休市周收益率可能为 0；重新开市周收益率可能累计休市期间的价格变化。这是明确的日历周处理口径，不代表休市期间真实发生了交易。",
        f"- 另提供严格周度样本 {len(strict_weekly_rows)} 条，仅保留当前周和前一周四个市场都有实际观测的区间；因为节假日会造成周序列缺口，不建议不处理日期就直接当作连续周度 VAR 样本。",
        "- 2026-12-11 所在周尚未结束，因此已从周度样本中排除；最后一周为最新完整周。",
        "",
        "四、月度备用数据",
        f"- 完整月末收盘价：{len(month_close_rows)} 期；月度收益率：{len(monthly_ret_rows)} 期。",
        "- 月度按每个市场当月最后一个实际交易日收盘价构造，使用自然月末作为共同时间标签；排除当前未完成月份。",
        "",
        "五、重要限制",
        "1. 本次只重建用户提供的 CSV，不重新下载、不验证供应商授权，也没有逐笔对照交易所原始行情。",
        "2. 收益率定义：100 × ln(本期收盘价 / 上期收盘价)。",
        "3. 日度共同端点法确保四个指数用相同日历端点，但每段区间未必仅包含一个本地交易日；应结合审计文件解释。",
        "4. 周度沿用价格法可得到连续周频序列，但会产生休市周零收益率及复市周累计收益率。研究中应报告该口径，并可用月度或严格样本作稳健性比较。",
        "5. 同一日历日期的中美收盘时点并不同步，VAR/格兰杰检验结果不应直接解释为严格结构性因果关系。",
        "",
        "建议：首次在 EViews 中试跑时优先使用 weekly_returns_calendar_eviews.csv，并同时保留 weekly_holiday_flags.csv 作为假期识别依据；将 monthly_returns_common_eviews.csv 作为低频稳健性对照。日度数据先用于描述性统计及进一步的时区/交易日处理。",
    ]
    (output_dir / "V6数据重建报告.txt").write_text("\n".join(report), encoding="utf-8")

    return {
        "common_dates": len(common_dates),
        "daily_returns": len(daily_ret_rows),
        "strict_daily": strict_interval_count,
        "weekly_closes": len(weekly_close_rows),
        "weekly_returns": len(weekly_ret_rows),
        "strict_weekly": len(strict_weekly_rows),
        "monthly_closes": len(month_close_rows),
        "monthly_returns": len(monthly_ret_rows),
        "weekly_start": weekly_dates[0] if weekly_dates else None,
        "weekly_end": weekly_dates[-1] if weekly_dates else None,
        "monthly_start": month_end(*month_keys[0]) if month_keys else None,
        "monthly_end": month_end(*month_keys[-1]) if month_keys else None,
    }


def main():
    ap = argparse.ArgumentParser(description="重建四指数日度/周度/月度对齐数据（标准库版本）")
    ap.add_argument("--input", default="index_close_daily_outer.csv", help="输入日度收盘价 outer CSV")
    ap.add_argument("--output", default="market_data_v6", help="输出目录")
    args = ap.parse_args()
    result = build(Path(args.input), Path(args.output))
    print("V6 数据构建完成：")
    for k, v in result.items():
        print(f"  {k}: {v}")
    print(f"输出目录：{Path(args.output).resolve()}")


if __name__ == "__main__":
    main()
