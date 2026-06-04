# Hyatt 中国酒店价格监控

定时抓取凯悦（Hyatt）中国各省级行政区酒店最低价，生成价格趋势图并邮件推送。

## 项目结构

```
hyatt_price_track/
  main.py                 # 入口：生成趋势图 → 发送邮件
  hyatt.py                # 核心爬虫：undetected-chromedriver + SSR HTML 提取
  plot_trends.py          # matplotlib 价格趋势图 + 文本分析
  send_email.py           # SMTP 邮件发送（附件 + 正文）
  requirements.txt        # Python 依赖
  .env                    # 邮箱 SMTP 配置（不入版本控制）
  inspect_hyatt_api/      # API 逆向工程工具
    inspect_hyatt_api.py  # 页面数据提取分析脚本
  data/                   # 运行时数据（不入版本控制）
    hyatt_{省份}_hotels.json
    charts/{省份}_price_trends.png
    {省份}_latest_is_lowest.txt
    {省份}_lowest_5_latest.txt
```

## 技术方案

- **爬虫引擎**: undetected-chromedriver (规避反爬检测)
- **数据来源**: 凯悦中文官网 (hyatt.com/zh-CN/) SSR 页面
- **提取方式**: 从服务端渲染的 HTML DOM 中提取酒店卡片数据
- **可视化**: matplotlib 时间序列折线图
- **通知**: SMTP 邮件

## 使用方法

### 环境准备

```bash
conda create -n crawler python=3.12
conda activate crawler
pip install -r requirements.txt
```

### 数据采集（高频，如每小时）

```bash
conda activate crawler
python hyatt.py
```

### 图表生成 + 邮件推送（低频，如每日）

```bash
conda activate crawler
python main.py
```

### API 结构分析（首次使用或网站更新后）

```bash
python inspect_hyatt_api/inspect_hyatt_api.py 上海
```

## 与 Marriott 项目的差异

| 维度 | Marriott | Hyatt |
|------|----------|-------|
| 数据获取 | GraphQL API 拦截 | SSR HTML DOM 提取 |
| 响应格式 | JSON (GraphQL edges) | 服务端渲染 HTML |
| 爬虫策略 | JS 注入拦截 fetch/XHR | 直接读取 DOM 元素 |
| 酒店定位 | 品牌代码过滤 URL 参数 | 目的地路径参数 |
| 价格精度 | API 精确价格 | 页面显示价格（整数） |

## 定时任务配置

使用 Windows 任务计划程序：
- 任务 1: 高频执行 `python hyatt.py`（建议每小时）
- 任务 2: 低频执行 `python main.py`（建议每日）
