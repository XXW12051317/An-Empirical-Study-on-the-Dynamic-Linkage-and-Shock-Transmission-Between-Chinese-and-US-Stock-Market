中美四大指数免费数据获取工具 V4
================================

一、数据来源

中国指数：BaoStock（第三方数据服务，不是交易所官方授权数据接口）
- 上证综指：sh.000001
- 深证成指：sz.399001

美国指数：FRED 网站公开 CSV 下载端点（fredgraph.csv，无需 API Key）
- 纳斯达克综合指数：NASDAQCOM
- 标普500：SP500

提醒：FRED 的 fredgraph.csv 是网站公开 CSV 下载端点，不是文档化的 FRED API，未来可能调整。FRED 上的指数数据仍可能受到原始指数提供方版权和使用条款限制。请勿擅自再分发原始行情文件。

二、安装

在 VS Code PowerShell 终端运行：

    D:/Python/python.exe -m pip install -r requirements.txt

三、运行

默认下载 2015-01-01 至运行当天（含首尾日期）：

    D:/Python/python.exe .\get_market_data.py

指定日期范围：

    D:/Python/python.exe .\get_market_data.py --start 2015-01-01 --end 2026-12-08

指定输出目录：

    D:/Python/python.exe .\get_market_data.py --output .\market_data

四、输出

market_data/
  raw/                              四个指数各自的原始日线文件
  index_close_daily_outer.csv       日度收盘价（外连接）
  index_returns_daily_outer.csv     日度对数收益率（百分数，外连接）
  index_close_daily_common.csv      四指数共同交易日期收盘价
  index_returns_daily_common.csv    四指数共同交易日期收益率
  index_close_weekly_outer.csv      周度收盘价（周内最后一个实际观测值）
  index_returns_weekly_outer.csv    周度对数收益率（百分数）
  index_close_weekly_common.csv     四指数共同周度收盘价
  index_returns_weekly_common.csv   四指数共同周度收益率
  data_coverage_summary.csv         覆盖范围和样本量
  下载摘要.txt                     数据口径、覆盖范围和注意事项

五、研究口径注意事项

1. 指数数据采用不复权收盘价；指数无需像个股一样进行前复权/后复权。
2. 收益率在各自市场的实际交易日历内计算，然后按日历日期合并；没有对休市日进行前向填充。
3. 中美市场的时区和收盘时刻不同，同一个日历日期并不代表信息集完全同步。正式建模前应在论文方法部分说明日期匹配方式，并做合理性检查。
4. FRED 的标普500序列可能只有最近十年左右的日度数据，因此共同样本的起点由最晚开始的指数决定。以脚本实际输出的摘要为准。
5. 运行成功不代表获得了原始数据的再分发许可。引用数据源并遵守相应使用条款。
6. 如果 Python 3.14 下安装 baostock 遇到依赖兼容问题，建议新建 Python 3.12/3.13 环境运行，不必改动系统 Python。
