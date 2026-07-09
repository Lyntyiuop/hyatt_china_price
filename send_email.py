"""
凯悦酒店价格监控邮件发送模块

从 .env 读取 SMTP 配置，将趋势图和文本分析
通过邮件发送到指定收件人。
"""

import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage
from email.mime.text import MIMEText
from email.header import Header
from datetime import datetime

from dotenv import load_dotenv

# 强制 stdout 使用 UTF-8
sys.stdout.reconfigure(encoding="utf-8")

load_dotenv()


def _require_env(name):
    value = os.getenv(name)
    if value:
        return value
    raise RuntimeError(f"缺少环境变量: {name}")


def send_chart(destination="shanghai"):
    CHART_PATH = f"data/charts/{destination}_price_trends.png"
    LOWEST_HITS_PATH = f"data/{destination}_latest_is_lowest.txt"
    TOP5_PATH = f"data/{destination}_lowest_5_latest.txt"

    sender = _require_env('EMAIL_SENDER')
    password = _require_env('EMAIL_PASSWORD')
    receiver = _require_env('EMAIL_RECEIVER')
    smtp_server = _require_env('EMAIL_SMTP_SERVER')
    smtp_port = int(_require_env('EMAIL_SMTP_PORT'))

    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    message = MIMEMultipart()
    message['From'] = Header(sender)
    message['To'] = Header(receiver)
    message['Subject'] = Header(f"hyatt {destination} 价格趋势图 - {current_time}")

    body_lines = []

    if os.path.exists(LOWEST_HITS_PATH):
        with open(LOWEST_HITS_PATH, "r", encoding="utf-8") as f:
            body_lines.append(f.read().strip())

    if os.path.exists(TOP5_PATH):
        with open(TOP5_PATH, "r", encoding="utf-8") as f:
            body_lines.append(f.read().strip())

    body = "\n\n".join(body_lines)
    message.attach(MIMEText(body, 'plain', 'utf-8'))

    if not os.path.exists(CHART_PATH):
        raise FileNotFoundError(f"图表文件不存在: {CHART_PATH}")

    with open(CHART_PATH, 'rb') as f:
        img = MIMEImage(f.read())
        img.add_header('Content-Disposition', 'attachment', filename=os.path.basename(CHART_PATH))
        message.attach(img)

    try:
        smtp_obj = smtplib.SMTP_SSL(smtp_server, smtp_port)
        smtp_obj.login(sender, password)
        smtp_obj.sendmail(sender, [receiver], message.as_string())
        smtp_obj.quit()
        print(f"图表已成功发送到 {receiver}")
        return True
    except Exception as e:
        print(f"发送失败：{str(e)}")
        return False


if __name__ == "__main__":
    send_chart()
