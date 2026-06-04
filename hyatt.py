"""
凯悦中国酒店价格爬虫

通过 undetected-chromedriver 加载凯悦搜索页面，
从 SSR（服务端渲染）的 HTML DOM 中提取酒店价格数据。
"""

import json
import re
import sys
import time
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


def get_china_hotels(checkin_date="2026-06-05", checkout_date="2026-06-06", destination="上海"):
    """获取凯悦中国酒店列表及价格（从 SSR HTML 提取）"""

    driver = uc.Chrome(headless=False, use_subprocess=True, version_main=148)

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
            raise RuntimeError("未找到酒店数据，请检查页面是否正常加载")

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


PROVINCES = [
    ("上海市", "shanghai"),
    ("北京市", "beijing"),
    ("天津市", "tianjin"),
    ("重庆市", "chongqing"),
    ("河北省", "hebei"),
    ("山西省", "shanxi"),
    ("内蒙古自治区", "neimenggu"),
    ("辽宁省", "liaoning"),
    ("吉林省", "jilin"),
    ("黑龙江省", "heilongjiang"),
    ("江苏省", "jiangsu"),
    ("浙江省", "zhejiang"),
    ("安徽省", "anhui"),
    ("福建省", "fujian"),
    ("江西省", "jiangxi"),
    ("山东省", "shandong"),
    ("河南省", "henan"),
    ("湖北省", "hubei"),
    ("湖南省", "hunan"),
    ("广东省", "guangdong"),
    ("广西壮族自治区", "guangxi"),
    ("海南省", "hainan"),
    ("四川省", "sichuan"),
    ("贵州省", "guizhou"),
    ("云南省", "yunnan"),
    ("西藏自治区", "xizang"),
    ("陕西省", "shaanxi"),
    ("甘肃省", "gansu"),
    ("青海省", "qinghai"),
    ("宁夏回族自治区", "ningxia"),
    ("新疆维吾尔自治区", "xinjiang"),
    ("香港特别行政区", "hongkong"),
    ("澳门特别行政区", "macau"),
    ("台湾省", "taiwan"),
]


if __name__ == "__main__":
    today = date.today()
    checkin = today.isoformat()
    checkout = (today + timedelta(days=1)).isoformat()
    print(f"记录时间：{datetime.now().isoformat()}")
    print(f"入住日期：{checkin} → {checkout}")

    for destination, destination_en in PROVINCES:
        output_path = f"data/hyatt_{destination_en}_hotels.json"
        print(f"\n{'='*50}")
        print(f"正在获取凯悦{destination}各酒店最低价...")

        try:
            raw_data = get_china_hotels(checkin, checkout, destination)
            hotels_with_rooms = parse_all_room_types(raw_data)

            record = {
                "record_time": datetime.now().isoformat(),
                "checkin_date": checkin,
                "checkout_date": checkout,
                "destination": destination,
                "hotels": hotels_with_rooms,
            }

            # 确保目录存在
            import os
            os.makedirs("data", exist_ok=True)

            with open(output_path, "a", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            print(f"  ✓ {destination}: {len(hotels_with_rooms)} 家酒店，已保存到 {output_path}")

        except Exception as e:
            print(f"  ✗ {destination}: 获取失败 - {e}")
