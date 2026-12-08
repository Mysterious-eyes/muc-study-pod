"""天气与穿衣：按校区取实时天气、未来三天预报和空气质量，给出穿衣和出行建议。

数据来自 Open-Meteo（免费、无需密钥），请求里只有校区坐标，不带任何用户信息。
空气质量按《环境空气质量指数（AQI）技术规定》HJ 633-2012 的分段把各污染物浓度折算成国标 AQI；
与国家实时发布口径一致，PM2.5、PM10 用过去 24 小时的滑动平均，其余污染物用当前小时值。
结果按校区缓存 20 分钟；外网不通时返回 ok=false，首页只显示提示，不影响其他模块。
"""
from __future__ import annotations

import asyncio
import time
import httpx
from fastapi import APIRouter, Request

from server.kernel.module import AgentTool, Module

router = APIRouter(prefix='/api/weather')

# 校区坐标（近似即可，天气格点约 1-10 公里）
CAMPUSES = {
    '海淀': (39.9496, 116.3208, '海淀校区'),
    '丰台': (39.8150, 116.2860, '丰台校区'),
    '海南': (18.4100, 110.0300, '海南国际学院（陵水）'),
}
FORECAST = 'https://api.open-meteo.com/v1/forecast'
AIR = 'https://air-quality-api.open-meteo.com/v1/air-quality'
CACHE_SECONDS = 20 * 60
_cache: dict[str, tuple[float, dict]] = {}
_lock = asyncio.Lock()

WMO = {
    0: ('晴', 'sun'), 1: ('晴间多云', 'sun-cloud'), 2: ('多云', 'cloud-sun'), 3: ('阴', 'cloud'),
    45: ('雾', 'fog'), 48: ('雾凇', 'fog'),
    51: ('小毛毛雨', 'drizzle'), 53: ('毛毛雨', 'drizzle'), 55: ('较强毛毛雨', 'drizzle'),
    56: ('冻毛毛雨', 'drizzle'), 57: ('冻毛毛雨', 'drizzle'),
    61: ('小雨', 'rain'), 63: ('中雨', 'rain'), 65: ('大雨', 'rain'), 66: ('冻雨', 'rain'), 67: ('冻雨', 'rain'),
    71: ('小雪', 'snow'), 73: ('中雪', 'snow'), 75: ('大雪', 'snow'), 77: ('雪粒', 'snow'),
    80: ('阵雨', 'rain'), 81: ('阵雨', 'rain'), 82: ('强阵雨', 'rain'), 85: ('阵雪', 'snow'), 86: ('强阵雪', 'snow'),
    95: ('雷阵雨', 'storm'), 96: ('雷阵雨伴冰雹', 'storm'), 99: ('强雷阵雨伴冰雹', 'storm'),
}

# HJ 633-2012：IAQI 分段与各污染物浓度限值（PM 用 24 小时均值限值，其余用 1 小时限值）
IAQI = [0, 50, 100, 150, 200, 300, 400, 500]
LIMITS = {
    'pm2_5': ('PM2.5', [0, 35, 75, 115, 150, 250, 350, 500]),
    'pm10': ('PM10', [0, 50, 150, 250, 350, 420, 500, 600]),
    'ozone': ('O₃', [0, 160, 200, 300, 400, 800, 1000, 1200]),
    'nitrogen_dioxide': ('NO₂', [0, 100, 200, 700, 1200, 2340, 3090, 3840]),
    'sulphur_dioxide': ('SO₂', [0, 150, 500, 650, 800, 1600, 2100, 2620]),
    'carbon_monoxide': ('CO', [0, 5, 10, 35, 60, 90, 120, 150]),  # mg/m³
}
AQI_LEVELS = [
    (50, '优', 'good', '空气很好，适合户外活动'),
    (100, '良', 'fair', '极少数敏感人群减少户外活动'),
    (150, '轻度污染', 'light', '儿童、老人及心脏病、呼吸系统疾病患者减少长时间户外活动'),
    (200, '中度污染', 'moderate', '减少户外运动，外出建议戴口罩'),
    (300, '重度污染', 'heavy', '停止户外运动，外出戴 N95 口罩，关好门窗'),
    (10_000, '严重污染', 'severe', '尽量留在室内，外出务必戴 N95 口罩'),
]


def iaqi(value: float, limits: list[float]) -> int:
    if value <= 0:
        return 0
    for i in range(1, len(limits)):
        if value <= limits[i]:
            lo, hi = limits[i - 1], limits[i]
            return round((IAQI[i] - IAQI[i - 1]) / (hi - lo) * (value - lo) + IAQI[i - 1])
    return 500


def china_aqi(current: dict) -> dict | None:
    parts = {}
    for key, (label, limits) in LIMITS.items():
        v = current.get(key)
        if v is None:
            continue
        v = float(v) / 1000 if key == 'carbon_monoxide' else float(v)
        parts[label] = iaqi(v, limits)
    if not parts:
        return None
    value = max(parts.values())
    level, slug, advice = next((n, s, a) for top, n, s, a in AQI_LEVELS if value <= top)
    primary = [k for k, v in parts.items() if v == value and value > 50]
    return {'value': value, 'level': level, 'slug': slug, 'advice': advice, 'primary': '、'.join(primary),
            'pm25': round(float(current.get('pm2_5') or 0)), 'pm10': round(float(current.get('pm10') or 0))}


def pm_24h(air: dict) -> dict:
    """把当前值里的 PM2.5、PM10 换成截至当前小时的 24 小时滑动平均（国标实时 AQI 的口径）。"""
    cur = dict(air.get('current') or {})
    hourly = air.get('hourly') or {}
    times = hourly.get('time') or []
    end = times.index(cur['time']) if cur.get('time') in times else len(times) - 1
    for key in ('pm2_5', 'pm10'):
        window = [v for v in (hourly.get(key) or [])[max(0, end - 23): end + 1] if v is not None]
        if window:
            cur[key] = sum(window) / len(window)
    return cur


def wind_level(kmh: float) -> int:
    for lvl, top in enumerate((1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118)):
        if kmh < top:
            return lvl
    return 12


# 体感温度分档：(下限, 档名, 主要穿着)
DRESS = [
    (28, '炎热', '短袖、短裤或裙装，选透气浅色衣物'),
    (23, '热', '短袖、薄长裤'),
    (18, '舒适', '长袖 T 恤、衬衫，备一件薄外套'),
    (12, '微凉', '卫衣、夹克或薄风衣'),
    (5, '凉', '毛衣加外套，或风衣、薄棉服'),
    (-5, '冷', '棉服或厚外套，内搭毛衣，戴帽子围巾'),
    (-100, '寒冷', '羽绒服、保暖内衣，戴手套、围巾和帽子'),
]


def dress_advice(feels: float, today: dict, aqi: dict | None, wind_kmh: float, code: int) -> dict:
    name, wear = next((n, w) for low, n, w in DRESS if feels >= low)
    tips: list[str] = []
    text = WMO.get(code, ('', ''))[0]
    rainy = '雨' in text or (today.get('rain_prob') or 0) >= 40
    snowy = '雪' in text or today.get('snow')
    if rainy:
        tips.append('今天可能下雨，出门带伞')
    if snowy:
        tips.append('有降雪，穿防滑的鞋，骑车慢一点')
    spread = (today.get('max') or 0) - (today.get('min') or 0)
    if spread >= 10:
        tips.append(f'早晚温差 {spread:.0f}°C，多带一件外套')
    lvl = wind_level(wind_kmh)
    if lvl >= 5:
        tips.append(f'风力约 {lvl} 级，注意防风，少走楼间风口')
    if (today.get('uv') or 0) >= 6:
        tips.append('紫外线强，注意防晒')
    if aqi and aqi['value'] > 100:
        tips.append(aqi['advice'])
    if feels < -5:
        tips.append('天冷路滑，早八出门提前几分钟')
    return {'level': name, 'wear': wear, 'tips': tips}


async def _fetch(campus: str) -> dict:
    lat, lon, label = CAMPUSES[campus]
    common = {'latitude': lat, 'longitude': lon, 'timezone': 'Asia/Shanghai'}
    async with httpx.AsyncClient(timeout=12, headers={'User-Agent': 'campus-hub/1.0'}) as c:
        f, a = await asyncio.gather(
            c.get(FORECAST, params={**common, 'forecast_days': 4,
                                    'current': 'temperature_2m,apparent_temperature,relative_humidity_2m,'
                                               'precipitation,weather_code,wind_speed_10m,is_day',
                                    'daily': 'weather_code,temperature_2m_max,temperature_2m_min,'
                                             'precipitation_probability_max,snowfall_sum,uv_index_max'}),
            c.get(AIR, params={**common, 'current': 'pm2_5,pm10,ozone,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide',
                               'hourly': 'pm2_5,pm10', 'past_days': 1, 'forecast_days': 1}),
            return_exceptions=True)
    if isinstance(f, Exception) or f.status_code != 200:
        raise RuntimeError('天气服务暂时连不上')
    fj = f.json()
    cur, daily = fj['current'], fj['daily']
    days = []
    for i, d in enumerate(daily['time']):
        code = int(daily['weather_code'][i] or 0)
        days.append({'date': d, 'code': code, 'text': WMO.get(code, ('未知', 'cloud'))[0],
                     'icon': WMO.get(code, ('', 'cloud'))[1],
                     'max': daily['temperature_2m_max'][i], 'min': daily['temperature_2m_min'][i],
                     'rain_prob': daily['precipitation_probability_max'][i] or 0,
                     'snow': (daily.get('snowfall_sum') or [0] * 9)[i] or 0,
                     'uv': daily['uv_index_max'][i] or 0})
    aqi = None
    if not isinstance(a, Exception) and a.status_code == 200:
        aqi = china_aqi(pm_24h(a.json()))
    code = int(cur.get('weather_code') or 0)
    feels = float(cur.get('apparent_temperature') if cur.get('apparent_temperature') is not None else cur['temperature_2m'])
    return {
        'ok': True, 'campus': campus, 'place': label, 'updated': cur.get('time', ''),
        'now': {'temp': round(cur['temperature_2m']), 'feels': round(feels), 'humidity': cur.get('relative_humidity_2m'),
                'wind_level': wind_level(cur.get('wind_speed_10m') or 0), 'code': code,
                'text': WMO.get(code, ('未知', 'cloud'))[0], 'icon': WMO.get(code, ('', 'cloud'))[1],
                'is_day': bool(cur.get('is_day', 1))},
        'days': days, 'aqi': aqi,
        'dress': dress_advice(feels, days[0] if days else {}, aqi, cur.get('wind_speed_10m') or 0, code),
        'source': 'Open-Meteo',
    }


async def get(campus: str) -> dict:
    campus = campus if campus in CAMPUSES else '海淀'
    hit = _cache.get(campus)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    async with _lock:
        hit = _cache.get(campus)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        try:
            data = await _fetch(campus)
        except Exception as e:  # 外网不通不影响平台
            if hit:
                return {**hit[1], 'stale': True}
            return {'ok': False, 'campus': campus, 'message': str(e) if isinstance(e, RuntimeError) else '天气服务暂时连不上'}
        _cache[campus] = (time.time(), data)
        return data


def summary(w: dict) -> str:
    if not w.get('ok'):
        return w.get('message', '暂时取不到天气')
    n, d = w['now'], w['days'][0] if w['days'] else {}
    parts = [f"{w['place']}现在 {n['temp']}°C（体感 {n['feels']}°C），{n['text']}"]
    if d:
        parts.append(f"今天 {d['min']:.0f}~{d['max']:.0f}°C")
    if w.get('aqi'):
        parts.append(f"空气{w['aqi']['level']}（AQI {w['aqi']['value']}）")
    parts.append(f"穿衣：{w['dress']['wear']}")
    return '，'.join(parts) + ('。' + '；'.join(w['dress']['tips']) if w['dress']['tips'] else '。')


def _campus_of(user: dict | None, campus: str = '') -> str:
    return campus or ((user or {}).get('profile') or {}).get('campus') or '海淀'


@router.get('')
async def weather(request: Request, campus: str = ''):
    return await get(_campus_of(request.state.user, campus))


async def _tool_weather(user: dict, campus: str = '') -> dict:
    w = await get(_campus_of(user, campus))
    return {'summary': summary(w), **({k: w[k] for k in ('now', 'aqi', 'dress', 'days')} if w.get('ok') else {})}


async def _brief(user: dict) -> dict:
    w = await get(_campus_of(user))
    return {'text': summary(w), 'ok': w.get('ok', False)}


def create() -> Module:
    return Module(
        id='weather', name='天气穿衣', icon='cloud-sun', order=5,
        description='校区实时天气、空气质量（国标 AQI）与穿衣出行建议',
        router=router, brief=_brief,
        tools=[AgentTool('weather', '查询校区今天的天气、空气质量和穿衣建议',
                         {'type': 'object', 'properties': {'campus': {'type': 'string', 'enum': list(CAMPUSES)}}},
                         _tool_weather)],
    )

