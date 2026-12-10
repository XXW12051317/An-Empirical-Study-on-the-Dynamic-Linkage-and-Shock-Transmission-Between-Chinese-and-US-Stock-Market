#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate V4 raw index files and rebuild daily/weekly returns correctly.

Expected input files in --raw-dir:
  SSE_Composite.csv
  Shenzhen_Component.csv
  NASDAQ_Composite.csv
  SP500.csv

Each file must contain date and close columns. BaoStock files may contain
additional columns; these are retained only in the original raw directory.
Returns are calculated within each index's own observed trading calendar
BEFORE the four series are merged by calendar date.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

LOG = logging.getLogger("market_data_check")

SERIES = {
    "SSE_Composite": {"name": "上证综指", "source": "BaoStock", "code": "sh.000001"},
    "Shenzhen_Component": {"name": "深证成指", "source": "BaoStock", "code": "sz.399001"},
    "NASDAQ_Composite": {"name": "纳斯达克综合指数", "source": "FRED", "code": "NASDAQCOM"},
    "SP500": {"name": "标普500", "source": "FRED", "code": "SP500"},
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="校验V4原始行情并修正收益率计算")
    p.add_argument("--raw-dir", default="market_data/raw", help="V4原始CSV目录，默认 market_data/raw")
    p.add_argument("--output", default="market_data_checked", help="修正后数据输出目录")
    return p.parse_args()


def read_one(key: str, raw_dir: Path) -> tuple[pd.DataFrame, dict]:
    path = raw_dir / f"{key}.csv"
    if not path.exists():
        raise FileNotFoundError(f"找不到原始文件：{path}")

    # utf-8-sig handles V4 CSVs written with a BOM.
    df = pd.read_csv(path, encoding="utf-8-sig")
    original_rows = len(df)
    if not {"date", "close"}.issubset(df.columns):
        raise ValueError(f"{path} 必须包含 date、close 两列；实际列：{list(df.columns)}")

    code_check = "未提供代码列"
    if "code" in df.columns and key in ("SSE_Composite", "Shenzhen_Component"):
        actual = sorted(set(df["code"].dropna().astype(str)))
        expected = SERIES[key]["code"]
        code_check = "通过" if actual == [expected] else f"需核实：实际代码={actual}，预期={expected}"

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    invalid_date = int(df["date"].isna().sum())
    missing_close = int(df["close"].isna().sum())
    nonpositive = int((df["close"].notna() & (df["close"] <= 0)).sum())
    duplicate_dates = int(df["date"].duplicated(keep="last").sum())

    df = df.dropna(subset=["date", "close"]).copy()
    df = df[df["close"] > 0].copy()
    df = df.sort_values("date").drop_duplicates(subset=["date"], keep="last")
    df = df[["date", "close"]].reset_index(drop=True)
    if df.empty:
        raise ValueError(f"{key} 清理后没有有效数据")

    meta = {
        "series": key,
        "name": SERIES[key]["name"],
        "source": SERIES[key]["source"],
        "source_code": SERIES[key]["code"],
        "source_rows": original_rows,
        "valid_rows_after_cleaning": len(df),
        "first_date": df["date"].min().strftime("%Y-%m-%d"),
        "last_date": df["date"].max().strftime("%Y-%m-%d"),
        "invalid_date_rows": invalid_date,
        "missing_close_rows": missing_close,
        "nonpositive_close_rows": nonpositive,
        "duplicate_date_rows_removed": duplicate_dates,
        "source_code_check": code_check,
        "min_close": float(df["close"].min()),
        "max_close": float(df["close"].max()),
    }
    return df, meta


def build_daily_panels(data: Dict[str, pd.DataFrame]):
    close_series = {}
    return_series = {}
    for key, df in data.items():
        s = df.set_index("date")["close"].sort_index().astype(float)
        close_series[key] = s.rename(key)
        # Critical fix: calculate returns before joining different market calendars.
        r = np.log(s).diff() * 100.0
        return_series[key] = r.rename(key)
    close_outer = pd.concat(close_series.values(), axis=1, join="outer").sort_index()
    returns_outer = pd.concat(return_series.values(), axis=1, join="outer").sort_index()
    close_outer.index.name = "date"
    returns_outer.index.name = "date"
    return close_outer, returns_outer


def build_weekly_panels(data: Dict[str, pd.DataFrame]):
    weekly_closes = {}
    weekly_returns = {}
    for key, df in data.items():
        s = df.set_index("date")["close"].sort_index().astype(float)
        # Label each weekly bucket by Friday; take the last actual close in that week.
        w = s.resample("W-FRI").last().dropna()
        weekly_closes[key] = w.rename(key)
        weekly_returns[key] = (np.log(w).diff() * 100.0).rename(key)
    close = pd.concat(weekly_closes.values(), axis=1, join="outer").sort_index()
    ret = pd.concat(weekly_returns.values(), axis=1, join="outer").sort_index()
    close.index.name = "week_ending"
    ret.index.name = "week_ending"
    return close, ret


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    raw_dir = Path(args.raw_dir)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    data: Dict[str, pd.DataFrame] = {}
    quality = []
    for key in SERIES:
        df, meta = read_one(key, raw_dir)
        data[key] = df
        quality.append(meta)
        LOG.info("%s：%d条有效记录，%s 至 %s", meta["name"], meta["valid_rows_after_cleaning"], meta["first_date"], meta["last_date"])

    close, ret = build_daily_panels(data)
    close_common = close.dropna(how="any")
    ret_common = ret.dropna(how="any")

    close.to_csv(out / "index_close_daily_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    ret.to_csv(out / "index_returns_daily_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    close_common.to_csv(out / "index_close_daily_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    ret_common.to_csv(out / "index_returns_daily_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")

    weekly_close, weekly_ret = build_weekly_panels(data)
    weekly_close.to_csv(out / "index_close_weekly_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_ret.to_csv(out / "index_returns_weekly_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_close.dropna(how="any").to_csv(out / "index_close_weekly_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_ret.dropna(how="any").to_csv(out / "index_returns_weekly_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")

    # Attach derived return counts to the source quality table.
    for row in quality:
        key = row["series"]
        row["daily_return_observations"] = int(ret[key].notna().sum())
        row["weekly_return_observations"] = int(weekly_ret[key].notna().sum())
        row["daily_common_sample_observations"] = int(ret_common[key].notna().sum())
    q = pd.DataFrame(quality)
    q.to_csv(out / "data_quality_report.csv", index=False, encoding="utf-8-sig")

    common_start = ret_common.index.min().strftime("%Y-%m-%d") if not ret_common.empty else "无共同样本"
    common_end = ret_common.index.max().strftime("%Y-%m-%d") if not ret_common.empty else "无共同样本"
    lines = [
        "数据质量检查与收益率重算报告",
        "=" * 40,
        "本程序读取已有 raw 文件，不重新联网下载。",
        "关键修正：每个指数先按自身交易日历计算对数收益率，再合并日期。",
        "收益率定义：100 × [ln(Close_t) - ln(Close_(t-1))]。",
        "这里的 t-1 是该指数上一个实际观测交易日，不是简单的上一行合并日期。",
        "",
        "数据质量摘要：",
    ]
    for row in quality:
        lines.append(
            f"- {row['name']}：{row['valid_rows_after_cleaning']}条；{row['first_date']} 至 {row['last_date']}；"
            f"无效日期{row['invalid_date_rows']}行；缺失收盘价{row['missing_close_rows']}行；"
            f"非正收盘价{row['nonpositive_close_rows']}行；重复日期移除{row['duplicate_date_rows_removed']}行；"
            f"代码核对：{row['source_code_check']}。"
        )
    lines += [
        "",
        f"四指数共同日度收盘价：{len(close_common)}条。",
        f"四指数共同日度收益率：{len(ret_common)}条，{common_start} 至 {common_end}。",
        "",
        "重要解释：",
        "1. 周末和节假日没有数据不等同于数据缺失；股票市场本来就不交易。",
        "2. 共同样本只保留四个指数在同一日历日期均有观测的日期，不做前向填充。",
        "3. 中美市场收盘时刻不同，同一个日历日期不代表完全同步的信息时点；正式VAR前仍需明确时区与滞后解释。",
        "4. 本报告只能检查文件结构、数值有效性、日期及代码一致性；不能仅凭CSV证明数据源授权、每个报价与原始交易所完全一致。",
        "5. 原始CSV未被覆盖；修正后的文件写入单独输出目录。",
    ]
    (out / "数据质量检查摘要.txt").write_text("\n".join(lines), encoding="utf-8")

    LOG.info("修正完成。共同日收益率样本：%d条。输出目录：%s", len(ret_common), out.resolve())
    LOG.info("优先查看：%s", (out / "数据质量检查摘要.txt").resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
