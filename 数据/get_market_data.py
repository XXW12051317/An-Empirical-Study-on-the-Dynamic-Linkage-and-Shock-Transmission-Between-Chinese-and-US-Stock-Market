#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download four market indices using BaoStock (China) and FRED CSV (US).

China indices:
  sh.000001  SSE Composite Index
  sz.399001  Shenzhen Component Index
US indices:
  NASDAQCOM  Nasdaq Composite (FRED)
  SP500      S&P 500 (FRED)

BaoStock is a third-party data service, not an exchange-authorized data feed.
FRED's fredgraph.csv URL is the public CSV download endpoint used by FRED's
website; it is not the documented FRED API and may change in the future.
"""

from __future__ import annotations

import argparse
import importlib
import io
import logging
import sys
import time
from datetime import date
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import requests

try:
    bs = importlib.import_module("baostock")
except ImportError:
    bs = None


LOGGER = logging.getLogger("market_data")
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
USER_AGENT = "MarketDataAcademicStudy/1.0 (daily index data download)"

INDEX_CONFIG = {
    "SSE_Composite": {"source": "BaoStock", "code": "sh.000001", "name": "上证综指"},
    "Shenzhen_Component": {"source": "BaoStock", "code": "sz.399001", "name": "深证成指"},
    "NASDAQ_Composite": {"source": "FRED", "code": "NASDAQCOM", "name": "纳斯达克综合指数"},
    "SP500": {"source": "FRED", "code": "SP500", "name": "标普500"},
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="获取上证综指、深证成指、纳斯达克综合指数和标普500日度数据。"
    )
    parser.add_argument("--start", default="2015-01-01", help="开始日期，格式 YYYY-MM-DD（包含）")
    parser.add_argument("--end", default=date.today().isoformat(), help="结束日期，格式 YYYY-MM-DD（包含）")
    parser.add_argument("--output", default="market_data", help="输出目录，默认 ./market_data")
    parser.add_argument("--retries", type=int, default=3, help="每个数据源失败后的重试次数，默认 3")
    return parser.parse_args()


def validate_dates(start: str, end: str) -> None:
    try:
        start_dt = date.fromisoformat(start)
        end_dt = date.fromisoformat(end)
    except ValueError as exc:
        raise ValueError("日期格式必须为 YYYY-MM-DD") from exc
    if start_dt > end_dt:
        raise ValueError("开始日期不能晚于结束日期")


def request_with_retries(
    session: requests.Session,
    url: str,
    params: dict,
    retries: int,
    label: str,
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            LOGGER.info("下载 %s，第 %d/%d 次", label, attempt, retries)
            response = session.get(url, params=params, timeout=(15, 60))
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            LOGGER.warning("%s 下载失败：%s", label, exc)
            if attempt < retries:
                wait = min(3 * attempt, 12)
                LOGGER.info("%s 秒后重试", wait)
                time.sleep(wait)
    raise RuntimeError(f"{label} 下载失败，已重试 {retries} 次：{last_error}")


def download_baostock_indices(start: str, end: str, retries: int) -> Dict[str, pd.DataFrame]:
    if bs is None:
        raise RuntimeError(
            "未安装 baostock。请运行：python -m pip install baostock"
        )

    fields = "date,code,open,high,low,close,preclose,volume,amount,pctChg"
    results: Dict[str, pd.DataFrame] = {}
    login_ok = False

    for attempt in range(1, retries + 1):
        try:
            login = bs.login()
            if login.error_code != "0":
                raise RuntimeError(f"BaoStock 登录失败：{login.error_code} {login.error_msg}")
            login_ok = True
            break
        except Exception as exc:
            LOGGER.warning("BaoStock 登录第 %d/%d 次失败：%s", attempt, retries, exc)
            if attempt == retries:
                raise
            time.sleep(min(3 * attempt, 12))

    try:
        for key in ("SSE_Composite", "Shenzhen_Component"):
            config = INDEX_CONFIG[key]
            last_error: Exception | None = None
            for attempt in range(1, retries + 1):
                try:
                    LOGGER.info("BaoStock 下载 %s（%s），第 %d/%d 次", key, config["code"], attempt, retries)
                    rs = bs.query_history_k_data_plus(
                        config["code"],
                        fields,
                        start_date=start,
                        end_date=end,
                        frequency="d",
                        adjustflag="3",  # 指数不进行股票复权处理
                    )
                    if rs.error_code != "0":
                        raise RuntimeError(f"BaoStock 查询失败：{rs.error_code} {rs.error_msg}")
                    rows: List[list] = []
                    while rs.next():
                        rows.append(rs.get_row_data())
                    frame = pd.DataFrame(rows, columns=rs.fields)
                    if frame.empty:
                        raise RuntimeError(f"{config['code']} 返回空数据")
                    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
                    frame = frame.dropna(subset=["date"]).sort_values("date")
                    for col in ("open", "high", "low", "close", "preclose", "volume", "amount", "pctChg"):
                        if col in frame.columns:
                            frame[col] = pd.to_numeric(frame[col], errors="coerce")
                    frame = frame.drop_duplicates(subset=["date"], keep="last")
                    if frame["close"].notna().sum() == 0:
                        raise RuntimeError(f"{config['code']} 收盘价字段全为空")
                    results[key] = frame.reset_index(drop=True)
                    LOGGER.info("%s 获取 %d 行，日期 %s 至 %s", key, len(frame), frame.date.min().date(), frame.date.max().date())
                    break
                except Exception as exc:
                    last_error = exc
                    LOGGER.warning("%s 第 %d/%d 次失败：%s", key, attempt, retries, exc)
                    if attempt < retries:
                        time.sleep(min(3 * attempt, 12))
            else:
                raise RuntimeError(f"{key} 下载失败：{last_error}")
    finally:
        if login_ok:
            try:
                bs.logout()
            except Exception as exc:
                LOGGER.warning("BaoStock 登出时出现提示：%s", exc)

    return results


def download_fred_series(
    session: requests.Session,
    series_id: str,
    start: str,
    end: str,
    retries: int,
) -> pd.DataFrame:
    response = request_with_retries(
        session,
        FRED_CSV_URL,
        {"id": series_id, "cosd": start, "coed": end},
        retries,
        f"FRED {series_id}",
    )
    text = response.content.decode("utf-8-sig", errors="replace")
    if "<html" in text[:500].lower() or "<!doctype" in text[:500].lower():
        raise RuntimeError(f"FRED {series_id} 返回了网页而不是 CSV，内容可能是错误页")

    frame = pd.read_csv(io.StringIO(text), dtype=str)
    if frame.shape[1] < 2:
        raise RuntimeError(f"FRED {series_id} CSV 格式异常，列数不足：{list(frame.columns)}")

    date_col = frame.columns[0]
    value_col = series_id if series_id in frame.columns else frame.columns[1]
    frame = frame[[date_col, value_col]].copy()
    frame.columns = ["date", "close"]
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["close"] = pd.to_numeric(frame["close"].replace({".": np.nan, "": np.nan}), errors="coerce")
    frame = frame.dropna(subset=["date", "close"]).sort_values("date")
    frame = frame.drop_duplicates(subset=["date"], keep="last").reset_index(drop=True)
    if frame.empty:
        raise RuntimeError(f"FRED {series_id} 没有可用数值，请检查数据覆盖范围或数据源状态")
    LOGGER.info("FRED %s 获取 %d 行，日期 %s 至 %s", series_id, len(frame), frame.date.min().date(), frame.date.max().date())
    return frame


def make_wide_close(data: Dict[str, pd.DataFrame]) -> pd.DataFrame:
    series = []
    for key, frame in data.items():
        s = frame.set_index("date")["close"].rename(key)
        series.append(s)
    result = pd.concat(series, axis=1, join="outer").sort_index()
    result.index.name = "date"
    return result


def make_returns(close: pd.DataFrame) -> pd.DataFrame:
    # 每个市场先按自己的交易日历计算收益率，再合并日期；不对假日进行前向填充。
    return (np.log(close).diff() * 100.0).replace([np.inf, -np.inf], np.nan)


def make_weekly(close: pd.DataFrame) -> pd.DataFrame:
    # 每周取该市场当周最后一个实际观测值，不对休市日补值。
    weekly = close.resample("W-FRI").last().dropna(how="all")
    weekly.index.name = "week_ending"
    return weekly


def save_outputs(data: Dict[str, pd.DataFrame], output_dir: Path, start: str, end: str) -> None:
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    for key, frame in data.items():
        frame.to_csv(raw_dir / f"{key}.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")

    close = make_wide_close(data)
    returns = make_returns(close)
    close_common = close.dropna(how="any")
    returns_common = returns.dropna(how="any")

    close.to_csv(output_dir / "index_close_daily_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    returns.to_csv(output_dir / "index_returns_daily_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    close_common.to_csv(output_dir / "index_close_daily_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    returns_common.to_csv(output_dir / "index_returns_daily_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")

    weekly_close = make_weekly(close)
    weekly_returns = make_returns(weekly_close)
    weekly_close.to_csv(output_dir / "index_close_weekly_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_returns.to_csv(output_dir / "index_returns_weekly_outer.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_close.dropna(how="any").to_csv(output_dir / "index_close_weekly_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")
    weekly_returns.dropna(how="any").to_csv(output_dir / "index_returns_weekly_common.csv", encoding="utf-8-sig", date_format="%Y-%m-%d")

    summary_rows = []
    for key, frame in data.items():
        config = INDEX_CONFIG[key]
        summary_rows.append({
            "series": key,
            "name": config["name"],
            "source": config["source"],
            "source_code": config["code"],
            "rows": int(len(frame)),
            "first_date": frame["date"].min().strftime("%Y-%m-%d"),
            "last_date": frame["date"].max().strftime("%Y-%m-%d"),
            "missing_close": int(frame["close"].isna().sum()),
        })
    summary = pd.DataFrame(summary_rows)
    summary.to_csv(output_dir / "data_coverage_summary.csv", index=False, encoding="utf-8-sig")

    common_start = close_common.index.min().strftime("%Y-%m-%d") if not close_common.empty else "无共同样本"
    common_end = close_common.index.max().strftime("%Y-%m-%d") if not close_common.empty else "无共同样本"
    text_lines = [
        "中美四大指数数据下载摘要",
        "=" * 36,
        f"请求区间（包含首尾日期）：{start} 至 {end}",
        "",
        "数据来源说明：",
        "1. 上证综指、深证成指：BaoStock 第三方数据服务，不是交易所官方授权数据接口。",
        "2. 纳斯达克综合指数、标普500：FRED 网站公开 CSV 下载端点（fredgraph.csv），不需要 API Key；该端点不是 FRED 文档化 API，未来可能调整。",
        "3. FRED 上的指数数据可能受到原始指数提供方版权和使用条款限制；本工具仅用于个人学习与分析，请勿擅自再分发原始数据。",
        "",
        "各指数覆盖情况：",
    ]
    for row in summary_rows:
        text_lines.append(
            f"- {row['name']} ({row['series']}): {row['rows']} 行，{row['first_date']} 至 {row['last_date']}，缺失收盘价 {row['missing_close']} 行；来源 {row['source']}"
        )
    text_lines.extend([
        "",
        f"四指数共同收盘价样本：{len(close_common)} 行，{common_start} 至 {common_end}",
        f"四指数共同日度收益率样本：{len(returns_common)} 行",
        "",
        "时间对齐注意事项：",
        "- 各市场收益率先在各自本地交易日历上计算，然后按日期合并。",
        "- 中美市场交易时区和收盘时刻不同，同一日历日期不代表信息集完全同步。",
        "- 没有对休市日进行前向填充；共同样本仅保留四个指数都有实际观测的日期。",
        "- 标普500 的 FRED 日度历史覆盖范围可能短于其他序列，因此四指数共同样本起点由最晚开始的序列决定。",
        "",
        "输出文件：",
        "- raw/：四个指数各自的原始日线文件",
        "- index_close_daily_outer.csv：日度收盘价，外连接",
        "- index_returns_daily_outer.csv：日度对数收益率（百分数），外连接",
        "- index_close_daily_common.csv：四指数共同日期收盘价",
        "- index_returns_daily_common.csv：四指数共同日期收益率",
        "- index_close_weekly_outer.csv：周度收盘价（每周最后一个实际观测值）",
        "- index_returns_weekly_outer.csv：周度对数收益率（百分数）",
        "- index_close_weekly_common.csv：四指数共同周度收盘价",
        "- index_returns_weekly_common.csv：四指数共同周度收益率",
        "- data_coverage_summary.csv：数据覆盖摘要",
    ])
    (output_dir / "下载摘要.txt").write_text("\n".join(text_lines), encoding="utf-8")

    LOGGER.info("四指数共同日度收盘价样本：%d 行（%s 至 %s）", len(close_common), common_start, common_end)
    LOGGER.info("数据已保存到：%s", output_dir.resolve())


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    try:
        validate_dates(args.start, args.end)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return 2

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("请求样本区间（含首尾）：%s 至 %s", args.start, args.end)
    LOGGER.info("输出目录：%s", output_dir.resolve())

    try:
        china_data = download_baostock_indices(args.start, args.end, args.retries)
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT, "Accept": "text/csv,text/plain,*/*"})
        us_data: Dict[str, pd.DataFrame] = {}
        for key in ("NASDAQ_Composite", "SP500"):
            series_id = INDEX_CONFIG[key]["code"]
            us_data[key] = download_fred_series(session, series_id, args.start, args.end, args.retries)
        session.close()

        all_data = {**china_data, **us_data}
        if len(all_data) != 4:
            raise RuntimeError(f"成功下载 {len(all_data)}/4 个指数；为避免生成不完整 VAR 数据集，程序停止。")
        save_outputs(all_data, output_dir, args.start, args.end)
        LOGGER.info("全部完成。")
        return 0
    except Exception as exc:
        LOGGER.exception("数据下载或整理失败：%s", exc)
        LOGGER.error("请检查网络连接、BaoStock/FRED 服务状态及依赖安装情况。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
