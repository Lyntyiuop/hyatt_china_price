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

也可以指定图表目标地区：

```bash
set HYATT_DESTINATION=shanghai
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

## GitHub Actions 定时运行

仓库已内置工作流文件：

- `.github/workflows/hourly-hyatt-tracker.yml`
- 触发方式：`workflow_dispatch` + 每小时一次
- 执行内容：`python hyatt.py` → `python main.py`
- 持久化方式：运行完成后自动提交 `data/` 目录，保留历史价格序列
- 运行方式：建议使用 **self-hosted Windows runner**

### 首次启用前需要做的事

1. 把当前 `data/` 目录一并提交到仓库，否则 Actions 没有历史数据可续写
2. 在 GitHub 仓库的 `Settings > Secrets and variables > Actions` 中添加：
   - `EMAIL_SENDER`
   - `EMAIL_PASSWORD`
   - `EMAIL_RECEIVER`
   - `EMAIL_SMTP_SERVER`
   - `EMAIL_SMTP_PORT`
3. 在 GitHub 仓库的 `Settings > Actions > Runners` 中注册一台自托管 Windows runner，并保持它在线
4. 推送到 GitHub 后，在仓库的 `Actions` 页面手动运行一次，确认 Chrome、爬虫和邮件都正常

### 说明

- GitHub Actions 的 `cron` 使用 UTC 时区；当前配置 `17 * * * *` 表示每小时第 17 分钟执行一次
- 图表和邮件默认使用 `HYATT_DESTINATION=shanghai`，如需改成别的地区，可修改工作流中的环境变量
- Hyatt 会对 GitHub 托管 runner 的机房 IP 返回防爬错误页 `E6020`，因此不适合直接使用 `ubuntu-latest`
