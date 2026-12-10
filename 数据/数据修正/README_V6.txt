中美四大指数 V6 数据包
====================

这版只使用已经下载的 index_close_daily_outer.csv 重新整理，不会联网，也不需要 API Key、企业认证或额外 Python 库。

【先做什么】
如果准备先在 EViews 里试跑周度 VAR，请优先导入：
  output/weekly_returns_calendar_eviews.csv

该文件有 521 条连续周度收益率，日期范围 2016-12-16 至 2026-12-04，四列依次是：
  SSE_Composite       上证综指收益率
  Shenzhen_Component  深证成指收益率
  NASDAQ_Composite    纳斯达克综合指数收益率
  SP500               标普500收益率

收益率单位为百分比，公式为：100 × ln(本周收盘价 / 上周收盘价)。

【周度休市是怎么处理的】
每周以星期五作为周度时间标签，取该市场本周最后一个实际交易日的收盘价。
如果某指数整周都没有交易，就沿用上一周最后一个可用收盘价，并在以下文件中明确标记：
  output/weekly_alignment_audit.csv
  output/weekly_holiday_flags.csv

因此，中国市场整周休市时，该周收益率会记为 0；重新开市周的收益率会累计休市期间的变化。这是为了构造连续的日历周序列，并非声称休市期间发生了交易。当前样本中有 10 个整周沿用价格的周。

还提供严格周度对照文件：
  output/weekly_returns_strict_active_weeks_check.csv
仅保留本周与上周四个市场都有实际周度收盘的区间，共 501 条。由于过滤后日期会出现周度缺口，不应不加处理地直接作为规则周度 VAR 数据。

【日度文件】
  output/daily_returns_common_endpoints_eviews.csv
按四个指数共同有收盘价的日期排列，相邻两条共同日期作为同一组收益率的起止端点。因此四个指数使用相同的日历起止日期。
  output/daily_interval_alignment_audit.csv
记录每个共同日期区间的日历天数，以及各市场在区间内实际有几个交易观测。
  output/daily_returns_strict_one_session_check.csv
仅保留四个市场在该区间都恰好有一个本地交易观测的对照样本，共 2,207 条；筛选后日期不规则，不建议直接作为常规日度 VAR 样本。

日度数据虽然有共同日期端点，但区间可能跨多个交易日；而且中国市场通常先于美国市场收盘。同一个日历日期不代表两个市场在完全相同的信息时点收盘。

【月度备用文件】
  output/monthly_returns_common_eviews.csv
每个月取各市场当月最后一个实际交易日收盘价，再计算相邻月份收益率。共有 119 期，2017-01-31 至 2026-11-30。当前未完成的 2026 年 12 月没有纳入。

【完整文件说明】
output/V6数据重建报告.txt             本次数据处理口径和数量报告
output/v6_input_quality_summary.csv   各指数原始收盘价覆盖范围
output/daily_close_common_eviews.csv 四指数共同日期收盘价
output/daily_returns_common_endpoints_eviews.csv 日度共同端点收益率
output/daily_interval_alignment_audit.csv 日度区间和交易次数核对
output/daily_returns_strict_one_session_check.csv 严格日度对照样本
output/weekly_close_calendar_eviews.csv 连续周度收盘价（含休市沿用）
output/weekly_returns_calendar_eviews.csv 连续周度收益率（建议先用）
output/weekly_alignment_audit.csv 周度实际观测日期及沿用标记
output/weekly_holiday_flags.csv 周度休市标记
output/weekly_returns_strict_active_weeks_check.csv 严格周度对照样本
output/monthly_close_common_eviews.csv 月度收盘价
output/monthly_returns_common_eviews.csv 月度收益率
output/monthly_alignment_audit.csv 月末实际收盘日期核对

【如果重新运行】
在本文件所在文件夹打开 PowerShell：
  D:/Python/python.exe .\rebuild_v6.py --input .\index_close_daily_outer.csv --output .\output_new

程序仅使用 Python 标准库，不需要 pip install。

【重要限制】
本程序检查和重建用户已经提供的 CSV；它不重新下载行情，不验证数据供应商的版权授权，也没有逐日与交易所原始行情核对。正式 VAR 前仍需在论文中交代周度休市填充口径、市场收盘时差和数据来源。
