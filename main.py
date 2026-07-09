"""
凯悦酒店价格监控 — 主入口

依次执行：
  1. 生成价格趋势图（plot_trends）
  2. 发送邮件（send_email）
"""

import os
import sys
import shutil
import subprocess

import plot_trends
import send_email

# 强制 stdout 使用 UTF-8
sys.stdout.reconfigure(encoding="utf-8")

CONDA_ENV = "crawler"
DESTINATION = os.getenv("HYATT_DESTINATION", "shanghai")


def should_bootstrap_conda():
    """本地开发时保留 conda 便捷入口，CI 环境直接使用当前 Python。"""
    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        return False
    if os.environ.get("SKIP_CONDA_BOOTSTRAP") == "1":
        return False
    if os.environ.get("CONDA_DEFAULT_ENV") == CONDA_ENV:
        return False
    return shutil.which("conda") is not None


def main():
    if should_bootstrap_conda():
        print(f"当前不在 {CONDA_ENV} 环境中，通过 conda run 切换...")
        subprocess.run(
            ["conda", "run", "-n", CONDA_ENV, "python", "main.py"],
            check=True,
        )
        return

    print("=" * 50)
    print(f"目标地区: {DESTINATION}")
    print("Step 1: 生成价格趋势图")
    print("=" * 50)
    plot_trends.plot_price_trends(DESTINATION)

    print("\n" + "=" * 50)
    print("Step 2: 发送邮件")
    print("=" * 50)
    send_email.send_chart(DESTINATION)

    print("\n完成: 图表已生成并发送")


if __name__ == "__main__":
    main()
