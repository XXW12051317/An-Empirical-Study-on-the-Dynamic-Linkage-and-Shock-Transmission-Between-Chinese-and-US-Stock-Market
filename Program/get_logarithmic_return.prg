'取上证综指对数
genr lnsse = log(sse_composite)
'计算上证综指收益率
genr dsse = lnsse - lnsse(-1)
'取深证成指对数
genr lnsz = log(shenzhen_component)
'计算深证成指收益率
genr dsz = lnsz - lnsz(-1)
'取纳斯达克综合对数
genr lnnq = log(nasdaq_composite)
'计算纳斯达克综合收益率
genr dnq = lnnq - lnnq(-1)
'取标普 500对数
genr lnsp = log(sp500)
'计算标普 500收益率
genr dsp = lnsp - lnsp(-1)
