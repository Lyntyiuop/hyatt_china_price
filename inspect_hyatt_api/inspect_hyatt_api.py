"""
加载凯悦搜索页面，拦截所有 JSON API 响应并保存到文件，
同时在终端打印每个响应的数据结构（键名、类型、嵌套层级）。

v3: 针对 Hyatt SSR 架构 — 从页面 HTML 中提取嵌入式 JSON 数据
    （__NEXT_DATA__、React 状态、script 标签中的 JSON-LD 等）
"""

import json
import sys
import time
from datetime import date, timedelta

import undetected_chromedriver as uc

# 强制 stdout 使用 UTF-8，避免 Windows GBK 编码报错
sys.stdout.reconfigure(encoding="utf-8")

# 修复 Windows 上 GC 回收 Chrome 对象时重复 quit() 导致 OSError 的问题
_del = uc.Chrome.__del__
def _patched_del(self):
    try:
        _del(self)
    except OSError:
        pass
uc.Chrome.__del__ = _patched_del


INTERCEPTOR_JS = """
    window.__captured = [];

    function _tryCapture(url, text) {
        if (!url || !text) return;
        try {
            const data = JSON.parse(text);
            window.__captured.push({url: url, data: data});
        } catch(e) {}
    }

    const _fetch = window.fetch;
    window.fetch = async function(...args) {
        const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
        const resp = await _fetch.apply(this, args);
        if (url && !url.includes('hotelads') && !url.includes('google')) {
            const clone = resp.clone();
            clone.text().then(t => _tryCapture(url, t)).catch(() => {});
        }
        return resp;
    };

    const _open = XMLHttpRequest.prototype.open;
    const _send = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function(method, url, ...rest) {
        this.__url = url;
        return _open.apply(this, [method, url, ...rest]);
    };
    XMLHttpRequest.prototype.send = function(...args) {
        this.addEventListener('load', function() {
            _tryCapture(this.__url, this.responseText);
        });
        return _send.apply(this, args);
    };
"""


def describe_structure(obj, max_depth=4, _depth=0):
    """递归描述 JSON 数据结构，返回多行字符串。"""
    if _depth >= max_depth:
        return f"({type(obj).__name__}) ..."

    indent = "  " * _depth

    if isinstance(obj, dict):
        lines = [f"{indent}{{dict}} {len(obj)} keys"]
        for k, v in obj.items():
            child = describe_structure(v, max_depth, _depth + 1)
            lines.append(f"{indent}  {k!r}: {child}")
        return "\n".join(lines)

    if isinstance(obj, list):
        lines = [f"{indent}[list] {len(obj)} items"]
        if obj:
            child = describe_structure(obj[0], max_depth, _depth + 1)
            lines.append(f"{indent}  [0]: {child}")
        return "\n".join(lines)

    val = str(obj)
    return f"({type(obj).__name__}) {val[:120]}"


def dismiss_cookie_banner(driver):
    """尝试多种策略关闭 Cookie 弹窗"""
    for _ in range(5):
        result = driver.execute_script("""
            const otBtn = document.querySelector('#onetrust-accept-btn-handler');
            if (otBtn && otBtn.offsetParent) { otBtn.click(); return 'onetrust-id'; }
            if (typeof Optanon !== 'undefined' && typeof Optanon.AcceptAll === 'function') {
                Optanon.AcceptAll();
                return 'onetrust-api';
            }
            const acceptTexts = ['Accept All', 'Accept All Cookies', 'Accept', 'I Accept'];
            for (const t of acceptTexts) {
                for (const el of document.querySelectorAll(
                    'button, a, [role="button"], [class*="cookie" i], [id*="cookie" i]'
                )) {
                    if (!el.offsetParent) continue;
                    if ((el.textContent || '').trim() === t) { el.click(); return 'text-en:' + t; }
                }
            }
            const cnTexts = ['接受所有', '接受全部', '同意', '接受', '关闭'];
            for (const t of cnTexts) {
                for (const el of document.querySelectorAll(
                    'button, a, [role="button"], [class*="cookie" i], [id*="cookie" i]'
                )) {
                    if (!el.offsetParent) continue;
                    if ((el.textContent || '').trim().includes(t)) { el.click(); return 'text-cn:' + t; }
                }
            }
            return false;
        """)
        if result:
            print(f"  已关闭 Cookie 弹窗（{result}）")
            return True
        time.sleep(0.5)
    return False


def inspect(checkin_date=None, checkout_date=None, destination="上海", wait_seconds=30):
    """打开凯悦搜索页面，从 SSR HTML 中提取嵌入式酒店数据。"""
    if checkin_date is None:
        checkin_date = date.today().isoformat()
    if checkout_date is None:
        checkout_date = (date.today() + timedelta(days=1)).isoformat()

    driver = uc.Chrome(headless=False, use_subprocess=True, version_main=148)

    try:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": INTERCEPTOR_JS
        })

        # ========== 1. 加载搜索页面 ==========
        search_url = (
            "https://www.hyatt.com/search/hotels/zh-CN/"
            f"{destination}?"
            f"checkinDate={checkin_date}"
            f"&checkoutDate={checkout_date}"
            "&rooms=1"
            "&adults=1"
        )

        print(f"正在加载: {search_url}")
        driver.get(search_url)
        time.sleep(5)

        # ========== 2. 处理 Cookie 弹窗 ==========
        dismiss_cookie_banner(driver)
        time.sleep(1)

        print(f"当前页面标题: {driver.title}")
        print(f"当前 URL: {driver.current_url}")

        # ========== 3. 提取页面中的嵌入式数据 ==========
        print("\n========== 提取页面嵌入式数据 ==========")

        # A) __NEXT_DATA__ (Next.js SSR 数据)
        next_data = driver.execute_script("return window.__NEXT_DATA__ || null;")
        if next_data:
            print(f"\n✓ 找到 __NEXT_DATA__ (Next.js)")
            print(f"  顶层 keys: {list(next_data.keys())}")
            if 'props' in next_data:
                props = next_data['props']
                print(f"  props keys: {list(props.keys()) if isinstance(props, dict) else type(props).__name__}")
        else:
            print("\n✗ 未找到 __NEXT_DATA__")

        # B) 查找所有包含酒店数据的 script 标签
        print("\n--- 搜索 script 标签中的 JSON 数据 ---")
        script_data = driver.execute_script("""
            const results = [];
            const scripts = document.querySelectorAll('script[type="application/json"], script[type="application/ld+json"], script[id]');
            for (const s of scripts) {
                try {
                    const data = JSON.parse(s.textContent);
                    results.push({id: s.id, type: s.type, keys: Object.keys(data), data: data});
                } catch(e) {}
            }
            return results;
        """)

        if script_data:
            for sd in script_data:
                print(f"\n  Script id='{sd['id']}' type='{sd['type']}':")
                print(f"    keys: {sd['keys']}")
        else:
            print("  未找到包含 JSON 的 script 标签")

        # C) 从 DOM 中提取酒店列表
        print("\n--- 从 DOM 提取酒店列表 ---")
        hotel_dom = driver.execute_script("""
            const hotels = [];

            // 尝试多种可能的酒店卡片选择器
            const selectors = [
                '[class*="HotelCard" i]',
                '[class*="hotel-card" i]',
                '[class*="property-card" i]',
                '[class*="PropertyCard" i]',
                '[class*="search-result" i]',
                '[class*="SearchResult" i]',
                'article',
                '[data-testid*="hotel" i]',
                '[data-testid*="property" i]',
                'li[class*="hotel" i]',
            ];

            for (const sel of selectors) {
                const cards = document.querySelectorAll(sel);
                if (cards.length > 0) {
                    for (const card of cards) {
                        const text = (card.textContent || '').trim().substring(0, 200);
                        if (text.length > 20) {
                            hotels.push({
                                selector: sel,
                                text: text,
                                html: card.outerHTML.substring(0, 500),
                            });
                        }
                    }
                    if (hotels.length > 0) break;
                }
            }

            return {
                count: hotels.length,
                samples: hotels.slice(0, 3),
                pageText: (document.body ? document.body.innerText : '').substring(0, 2000),
            };
        """)

        print(f"  酒店卡片数量: {hotel_dom.get('count', 0)}")
        for i, sample in enumerate(hotel_dom.get('samples', [])):
            print(f"\n  示例 {i+1}:")
            print(f"    选择器: {sample['selector']}")
            print(f"    文本: {sample['text'][:200]}...")
            print(f"    HTML: {sample['html'][:300]}...")

        # 打印页面文本片段，帮助理解内容
        page_text = hotel_dom.get('pageText', '')
        print(f"\n--- 页面文本前 2000 字符 ---")
        print(page_text[:2000])

        # D) 提取页面 HTML 中的具体酒店信息
        print("\n--- 搜索页面文本中的酒店名称和价格 ---")
        hotel_text_info = driver.execute_script("""
            const body = document.body;
            if (!body) return 'no body';
            const text = body.innerText || '';
            const lines = text.split('\\n').filter(l => l.trim());

            // 找包含 CNY / 价格的行
            const priceLines = [];
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i].trim();
                if (line.match(/CNY|¥|￥|\\d+[,\\d]*(\\.\\d{2})?/) && line.length < 100) {
                    priceLines.push({index: i, line: line, context: lines.slice(Math.max(0,i-3), i+2).join(' | ')});
                }
            }
            return {
                totalLines: lines.length,
                priceLines: priceLines.slice(0, 20),
                first100Lines: lines.slice(0, 100),
            };
        """)

        print(f"  页面总行数: {hotel_text_info.get('totalLines', 0)}")
        print(f"  价格相关行数: {len(hotel_text_info.get('priceLines', []))}")
        for pl in hotel_text_info.get('priceLines', [])[:10]:
            print(f"    [{pl['index']}] {pl['line'][:100]}")

        # 前100行
        for line in hotel_text_info.get('first100Lines', [])[:50]:
            if line.strip():
                print(f"    {line.strip()[:120]}")

        # ========== 4. 保存 API 响应（如果有的话） ==========
        captured = driver.execute_script("return window.__captured || [];")

        if captured:
            dump_path = "inspect_hyatt_api/hyatt_api_dump.json"
            with open(dump_path, "w", encoding="utf-8") as f:
                json.dump(captured, f, ensure_ascii=False, indent=2)
            print(f"\nAPI 原始数据已保存到 {dump_path}（{len(captured)} 个响应）")

        # ========== 5. 保存所有提取到的数据 ==========
        all_data = {
            "next_data": next_data,
            "script_data": script_data,
            "hotel_dom_samples": [
                {"selector": s["selector"], "text": s["text"], "html": s["html"]}
                for s in hotel_dom.get("samples", [])
            ],
            "pageText": page_text,
            "priceLines": hotel_text_info.get("priceLines", [])[:10],
        }

        all_data_path = "inspect_hyatt_api/hyatt_page_data.json"
        with open(all_data_path, "w", encoding="utf-8") as f:
            json.dump(all_data, f, ensure_ascii=False, indent=2)
        print(f"页面提取数据已保存到 {all_data_path}")

    finally:
        try:
            driver.close()
        except Exception:
            pass
        try:
            driver.quit()
        except Exception:
            pass


if __name__ == "__main__":
    import sys

    destination = sys.argv[1] if len(sys.argv) > 1 else "上海"
    print(f"目的地: {destination}")
    inspect(destination=destination)
