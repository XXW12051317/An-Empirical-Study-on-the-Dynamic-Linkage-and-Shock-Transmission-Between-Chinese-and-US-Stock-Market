V4原始数据校验与收益率修正工具
================================

用途
----
读取此前V4程序下载并保存的四个原始CSV，不重新联网下载。
检查日期、收盘价、重复记录、非正价格及中国指数代码，并重新生成日度/周度收益率。

为什么需要这个工具
------------------
V4程序把四个市场先合并到带有不同交易日缺口的宽表，再直接执行 diff()。
这会使某一市场在其他市场单独交易的日期出现NaN时，错误地丢失下一条该市场实际交易日的收益率。
本程序修正为：先对每个指数按自身交易日历计算收益率，再合并四个指数。

文件位置
--------
假设你的项目结构为：
VAR/
  数据/
    rebuild_and_validate.py
  market_data/
    raw/
      SSE_Composite.csv
      Shenzhen_Component.csv
      NASDAQ_Composite.csv
      SP500.csv

运行方法（在 VAR 项目根目录的 PowerShell 中）
---------------------------------------------
D:/Python/python.exe ".\数据\rebuild_and_validate.py" --raw-dir ".\market_data\raw" --output ".\market_data_checked"

如脚本放在项目根目录，则改用：
D:/Python/python.exe .\rebuild_and_validate.py --raw-dir .\market_data\raw --output .\market_data_checked

输出
----
market_data_checked/
  index_close_daily_outer.csv
  index_returns_daily_outer.csv
  index_close_daily_common.csv
  index_returns_daily_common.csv
  index_close_weekly_outer.csv
  index_returns_weekly_outer.csv
  index_close_weekly_common.csv
  index_returns_weekly_common.csv
  data_quality_report.csv
  数据质量检查摘要.txt

说明
----
1. 不会修改原来的 market_data/raw 文件。
2. 不会重新访问BaoStock或FRED。
3. 该脚本的结构和数值检查不能证明每个原始报价与交易所原始记录完全一致；如需审查实际数据，还需要查看生成的raw CSV。
4. 中国和美国市场日期及收盘时刻存在差异。共同日期对齐是一个初步口径，正式建模前需进一步说明信息时点与滞后解释。
