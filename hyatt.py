"""
凯悦中国酒店价格爬虫

通过 undetected-chromedriver 加载凯悦搜索页面，
从 SSR（服务端渲染）的 HTML DOM 中提取酒店价格数据。
"""

import json
import os
import sys
import time
from pathlib import Path
from datetime import date, timedelta, datetime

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


def _read_bool_env(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def create_driver():
    """在本地和 GitHub Actions 中都尽量使用同一套浏览器启动逻辑。"""
    headless_default = (
        os.getenv("GITHUB_ACTIONS", "").lower() == "true"
        or _read_bool_env("CI", False)
    )
    headless = _read_bool_env("HYATT_HEADLESS", headless_default)
    version_main = os.getenv("HYATT_CHROME_VERSION")

    options = uc.ChromeOptions()
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--no-sandbox")
    if headless:
        options.add_argument("--headless=new")

    driver_kwargs = {
        "headless": headless,
        "options": options,
        "use_subprocess": True,
    }
    if version_main:
        driver_kwargs["version_main"] = int(version_main)

    return uc.Chrome(**driver_kwargs)


def should_fail_fast():
    default = os.getenv("GITHUB_ACTIONS", "").lower() == "true"
    return _read_bool_env("HYATT_FAIL_FAST", default)


def save_debug_artifacts(driver, destination):
    """保存失败现场，便于排查 CI 中的页面拦截或重定向问题。"""
    debug_dir = Path("data") / "debug"
    debug_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_destination = destination.encode("ascii", "ignore").decode("ascii") or "hyatt"
    base_path = debug_dir / f"{safe_destination}_{timestamp}"

    html_path = base_path.with_suffix(".html")
    screenshot_path = base_path.with_suffix(".png")

    html_path.write_text(driver.page_source, encoding="utf-8")
    try:
        driver.save_screenshot(str(screenshot_path))
    except Exception:
        pass

    return html_path, screenshot_path


def build_page_debug_summary(driver):
    current_url = driver.current_url
    title = driver.title
    page_source = driver.page_source
    body_text = driver.execute_script(
        "return document.body ? document.body.innerText.slice(0, 500) : '';"
    )
    return current_url, title, page_source, body_text


def get_china_hotels(checkin_date="2026-06-05", checkout_date="2026-06-06", destination="上海"):
    """获取凯悦中国酒店列表及价格（从 SSR HTML 提取）"""

    driver = create_driver()

    try:
        # ========== 1. 加载搜索页面 ==========
        search_url = (
            "https://www.hyatt.com/search/hotels/zh-CN/"
            f"{destination}?"
            f"checkinDate={checkin_date}"
            f"&checkoutDate={checkout_date}"
            "&rooms=1"
            "&adults=1"
        )

        print(f"  正在加载搜索页面...")
        driver.get(search_url)
        time.sleep(5)

        # ========== 2. 处理 Cookie 弹窗 ==========
        for _ in range(5):
            dismissed = driver.execute_script("""
                const otBtn = document.querySelector('#onetrust-accept-btn-handler');
                if (otBtn && otBtn.offsetParent) { otBtn.click(); return true; }
                if (typeof Optanon !== 'undefined' && typeof Optanon.AcceptAll === 'function') {
                    Optanon.AcceptAll();
                    return true;
                }
                return false;
            """)
            if dismissed:
                break
            time.sleep(0.5)

        # ========== 3. 等待酒店列表加载 ==========
        print("  等待酒店列表加载...")
        deadline = time.time() + 20
        hotel_count = 0

        while time.time() < deadline:
            hotel_count = driver.execute_script(
                "return document.querySelectorAll('[data-js=\"hotel-card\"]').length;"
            )
            if hotel_count > 0:
                break
            time.sleep(1)

        if hotel_count == 0:
            current_url, title, page_source, body_text = build_page_debug_summary(driver)

            if "E6020" in page_source or "Your browser did something unexpected" in page_source:
                html_path, screenshot_path = save_debug_artifacts(driver, destination)
                raise RuntimeError(
                    "Hyatt 返回防爬错误页 E6020，当前运行环境的 IP/浏览器指纹可能被拦截。"
                    f" url={current_url!r}, title={title!r}, html={html_path}, screenshot={screenshot_path}"
                )

            raise RuntimeError(
                "未找到酒店数据，请检查页面是否正常加载。"
                f" url={current_url!r}, title={title!r}, body={body_text!r}"
            )

        print(f"  找到 {hotel_count} 个酒店卡片")

        # ========== 4. 从 DOM 提取酒店数据 ==========
        hotels_json = driver.execute_script("""
            const cards = document.querySelectorAll('[data-js="hotel-card"]');
            const hotels = [];

            for (const card of cards) {
                // 基础属性
                const spiritCode = card.getAttribute('data-spirit-code') || '';
                const brand = card.getAttribute('data-brand') || '';
                const bookingStatus = card.getAttribute('data-booking-status') || '';
                const distance = card.getAttribute('data-distance-from-centerpoint') || '';

                // 酒店名称
                const nameEl = card.querySelector('[id*="map-result-card-title"]');
                const hotelName = nameEl ? nameEl.textContent.trim() : '';

                // 价格
                const priceText = (card.textContent || '').match(/¥([\\d,]+)/);
                let price = null;
                if (priceText) {
                    price = parseInt(priceText[1].replace(/,/g, ''));
                }

                // 奖励类别
                const categoryMatch = (card.textContent || '').match(/奖励类别\\s*(\\d+)/);
                const awardCategory = categoryMatch ? parseInt(categoryMatch[1]) : null;

                // 评分
                const ratingMatch = (card.textContent || '').match(/(\\d+\\.?\\d*)\\s*\\((\\d+)\\)/);
                const rating = ratingMatch ? parseFloat(ratingMatch[1]) : null;
                const reviewCount = ratingMatch ? parseInt(ratingMatch[2]) : null;

                // 经纬度
                const lat = card.getAttribute('data-latitude') || '';
                const lng = card.getAttribute('data-longitude') || '';

                // 照片数量
                const photoMatch = (card.textContent || '').match(/(\\d+)\\s*\\/\\s*(\\d+)/);
                const photoIndex = photoMatch ? parseInt(photoMatch[1]) : null;
                const photoTotal = photoMatch ? parseInt(photoMatch[2]) : null;

                // 设施数量
                const amenityMatch = (card.textContent || '').match(/\\+(\\d+)/);
                const amenityCount = amenityMatch ? parseInt(amenityMatch[1]) : null;

                // 是否为全新添加
                const isNew = (card.textContent || '').includes('全新添加');

                hotels.push({
                    hotel_id: spiritCode,
                    hotel_name: hotelName,
                    hotel_brand: brand,
                    booking_status: bookingStatus,
                    distance_km: distance,
                    price: price,
                    award_category: awardCategory,
                    rating: rating,
                    review_count: reviewCount,
                    latitude: lat,
                    longitude: lng,
                    photo_count: photoTotal,
                    amenity_count: amenityCount,
                    is_new: isNew,
                });
            }

            return hotels;
        """)

        # 过滤掉空的记录（没有 spiritCode 或没有价格的）
        valid_hotels = [h for h in hotels_json if h.get("hotel_id") and h.get("price")]

        print(f"  解析后有效酒店: {len(valid_hotels)} 家")

        return {"hotels": valid_hotels}

    finally:
        try:
            driver.quit()
        except Exception:
            pass


def parse_all_room_types(api_response):
    """将爬取的酒店数据转换为标准格式（兼容 Marriott 的数据结构）"""
    hotels_data = []
    hotel_list = api_response.get("hotels", [])

    for hotel in hotel_list:
        # 从 price 文本提取数值
        price = hotel.get("price")

        hotels_data.append({
            "hotel_id": hotel.get("hotel_id", ""),
            "hotel_name": hotel.get("hotel_name", ""),
            "hotel_name_en": hotel.get("hotel_name", ""),  # Hyatt 中文页面无英文名
            "hotel_brand": hotel.get("hotel_brand", ""),
            "opening_date": "",  # SSR 页面未提供
            "latitude": hotel.get("latitude", ""),
            "longitude": hotel.get("longitude", ""),
            "rooms": [{
                "name": "最低含税价",
                "price": price,
                "currency": "CNY",
                "rate_plan": "标准价",
            }] if price else [],
            # 额外字段
            "award_category": hotel.get("award_category"),
            "rating": hotel.get("rating"),
            "review_count": hotel.get("review_count"),
            "distance_km": hotel.get("distance_km"),
            "is_new": hotel.get("is_new"),
        })

    return hotels_data


# 凯悦仅支持城市级搜索，不支持省份级搜索
# 格式: (城市名, 省份名, 省份英文slug)
CITY_PROVINCE_MAP = [
    # === 直辖市 ===
    ("上海", "上海市", "shanghai"),
    ("北京", "北京市", "beijing"),
    ("天津", "天津市", "tianjin"),
    ("重庆", "重庆市", "chongqing"),
    # === 广东省 ===
    ("广州", "广东省", "guangdong"),
    ("深圳", "广东省", "guangdong"),
    # ("珠海", "广东省", "guangdong"),
    # ("东莞", "广东省", "guangdong"),
    ("佛山", "广东省", "guangdong"),
    ("汕头", "广东省", "guangdong"),
    # === 浙江省 ===
    ("杭州", "浙江省", "zhejiang"),
    ("宁波", "浙江省", "zhejiang"),
    ("嘉兴", "浙江省", "zhejiang"),
    # ("绍兴", "浙江省", "zhejiang"),
    ("湖州", "浙江省", "zhejiang"),
    # ("乌镇", "浙江省", "zhejiang"),
    ("衢州", "浙江省", "zhejiang"),
    # === 江苏省 ===
    ("南京", "江苏省", "jiangsu"),
    ("苏州", "江苏省", "jiangsu"),
    # ("无锡", "江苏省", "jiangsu"),
    ("徐州", "江苏省", "jiangsu"),
    # ("镇江", "江苏省", "jiangsu"),
    # ("南通", "江苏省", "jiangsu"),
    ("连云港", "江苏省", "jiangsu"),
    # === 福建省 ===
    ("福州", "福建省", "fujian"),
    ("厦门", "福建省", "fujian"),
    # === 海南省 ===
    ("三亚", "海南省", "hainan"),
    ("陵水", "海南省", "hainan"),
    # === 四川省 ===
    ("成都", "四川省", "sichuan"),
    ("南充", "四川省", "sichuan"),
    # === 云南省 ===
    ("昆明", "云南省", "yunnan"),
    ("丽江", "云南省", "yunnan"),
    ("腾冲", "云南省", "yunnan"),
    ("西双版纳", "云南省", "yunnan"),
    # === 湖南省 ===
    ("长沙", "湖南省", "hunan"),
    # ("株洲", "湖南省", "hunan"),
    # === 湖北省 ===
    ("武汉", "湖北省", "hubei"),
    # === 陕西省 ===
    ("西安", "陕西省", "shaanxi"),
    # === 甘肃省 ===
    ("兰州", "甘肃省", "gansu"),
    # === 贵州省 ===
    ("贵阳", "贵州省", "guizhou"),
    # === 吉林省 ===
    ("长春", "吉林省", "jilin"),
    ("长白山", "吉林省", "jilin"),
    # === 辽宁省 ===
    ("沈阳", "辽宁省", "liaoning"),
    ("大连", "辽宁省", "liaoning"),
    # === 山东省 ===
    ("济南", "山东省", "shandong"),
    ("青岛", "山东省", "shandong"),
    ("临沂", "山东省", "shandong"),
    ("烟台", "山东省", "shandong"),
    ("潍坊", "山东省", "shandong"),
    ("日照", "山东省", "shandong"),
    # === 安徽省 ===
    ("合肥", "安徽省", "anhui"),
    ("黄山", "安徽省", "anhui"),
    # === 山西省 ===
    ("太原", "山西省", "shanxi"),
    # === 广西壮族自治区 ===
    ("柳州", "广西壮族自治区", "guangxi"),
    # === 江西省 ===
    ("景德镇", "江西省", "jiangxi"),
    # === 河北省 ===
    ("张家口", "河北省", "hebei"),
    ("沧州", "河北省", "hebei"),
    # === 河南省 ===
    ("许昌", "河南省", "henan"),
    # === 宁夏回族自治区 ===
    ("银川", "宁夏回族自治区", "ningxia"),
    # === 黑龙江省 ===
    ("哈尔滨", "黑龙江省", "heilongjiang"),
    # === 内蒙古自治区 ===
    ("呼和浩特", "内蒙古自治区", "neimenggu"),
    ("鄂尔多斯", "内蒙古自治区", "neimenggu"),
    # === 西藏自治区 ===
    ("拉萨", "西藏自治区", "xizang"),
    # === 新疆维吾尔自治区 ===
    ("赛里木湖", "新疆维吾尔自治区", "xinjiang"),
    ("阿勒泰", "新疆维吾尔自治区", "xinjiang"),
    ("阿克苏", "新疆维吾尔自治区", "xinjiang"),
    ("喀什", "新疆维吾尔自治区", "xinjiang"),
    # === 特别行政区 / 台湾 ===
    ("香港", "香港特别行政区", "hongkong"),
    ("澳门", "澳门特别行政区", "macau"),
    ("台北", "台湾省", "taiwan"),
    ("新竹", "台湾省", "taiwan"),
]


if __name__ == "__main__":
    import os as _os
    _os.makedirs("data", exist_ok=True)

    today = date.today()
    checkin = today.isoformat()
    checkout = (today + timedelta(days=1)).isoformat()
    print(f"记录时间：{datetime.now().isoformat()}")
    print(f"入住日期：{checkin} → {checkout}")

    # 按省份累积酒店（因为同一省份多个城市可能返回相同酒店）
    province_hotels = {}  # {province_en: {hotel_id: hotel_data}}
    province_name_map = {}  # {province_en: province_cn}

    city_limit = int(os.getenv("HYATT_CITY_LIMIT", "0"))
    city_items = CITY_PROVINCE_MAP[:city_limit] if city_limit > 0 else CITY_PROVINCE_MAP

    total_cities = len(city_items)
    for i, (city, province, province_en) in enumerate(city_items):
        province_name_map[province_en] = province
        if province_en not in province_hotels:
            province_hotels[province_en] = {}

        print(f"\n{'='*50}")
        print(f"[{i+1}/{total_cities}] 正在获取凯悦 {province} {city} 各酒店最低价...")

        try:
            raw_data = get_china_hotels(checkin, checkout, city)
            hotels = parse_all_room_types(raw_data)

            # 按 hotel_id 去重，合并到省份中
            added = 0
            for h in hotels:
                hid = h["hotel_id"]
                if hid and hid not in province_hotels[province_en]:
                    province_hotels[province_en][hid] = h
                    added += 1

            print(f"  ✓ {city}: 搜到 {len(hotels)} 家，新增 {added} 家（省份累计 {len(province_hotels[province_en])} 家）")

        except Exception as e:
            print(f"  ✗ {city}: 获取失败 - {e}")
            if should_fail_fast() and ("E6020" in str(e) or "防爬错误页" in str(e)):
                raise

        # 城市间延迟，避免被限流
        if i < total_cities - 1:
            time.sleep(2)

    # 写入各省份数据文件
    print(f"\n{'='*50}")
    print("写入各省份数据文件...")
    for province_en, hotels_dict in province_hotels.items():
        province = province_name_map[province_en]
        hotels_list = list(hotels_dict.values())
        output_path = f"data/hyatt_{province_en}_hotels.json"

        record = {
            "record_time": datetime.now().isoformat(),
            "checkin_date": checkin,
            "checkout_date": checkout,
            "destination": province,
            "hotels": hotels_list,
        }

        with open(output_path, "a", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        print(f"  {province}({province_en}): {len(hotels_list)} 家酒店 → {output_path}")

    # 汇总
    total_hotels = sum(len(v) for v in province_hotels.values())
    print(f"\n总计: {total_cities} 个城市, {total_hotels} 家酒店（去重后）")
