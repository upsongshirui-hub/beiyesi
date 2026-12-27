"""共享演示时钟：从春季第一天早晨开始，每三个现实分钟推进一天。"""
from __future__ import annotations

import datetime as dt
import random

import time

DAY_SECONDS = 180
EPOCH = dt.datetime(2024, 3, 4)  # 虚拟日历的周一
SEASONS = ("spring", "summer", "autumn", "winter")
SEASON_CN = {"spring": "春", "summer": "夏", "autumn": "秋", "winter": "冬"}
WEATHER_TABLE = {   # 季节 → [(天气, 权重)]
    "spring": [("晴", 5), ("多云", 3), ("小雨", 3), ("花瓣风", 1)],
    "summer": [("晴", 6), ("多云", 2), ("雷阵雨", 2), ("沙尘", 1)],
    "autumn": [("晴", 5), ("多云", 3), ("小雨", 2), ("落叶风", 2)],
    "winter": [("晴", 3), ("多云", 3), ("小雪", 4), ("大雪", 1)],
}


def phase_of(h: float) -> str:
    if 5 <= h < 7:
        return "黎明"
    if 7 <= h < 11:
        return "上午"
    if 11 <= h < 14:
        return "中午"
    if 14 <= h < 17:
        return "下午"
    if 17 <= h < 19.5:
        return "傍晚"
    return "夜晚"


class Clock:
    def __init__(self):
        self.season_lock: str | None = None
        self.started = time.monotonic()
        self.hour_offset = 0.0          # 调试：时间偏移（小时）
        self.weather_lock: str | None = None
        self._weather_day = None
        self._weather = "晴"

    def now(self) -> dt.datetime:
        elapsed = (time.monotonic() - self.started) * 24 / DAY_SECONDS
        return EPOCH + dt.timedelta(hours=7 + elapsed + self.hour_offset)

    def set_hour(self, hour):
        self.hour_offset += hour - self.hour()

    def hour(self) -> float:
        n = self.now()
        return n.hour + n.minute / 60 + n.second / 3600

    def season(self) -> str:
        return self.season_lock or SEASONS[(self.now() - EPOCH).days % 4]

    def weather(self) -> str:
        if self.weather_lock:
            return self.weather_lock
        n = self.now()
        key = (n.date(), n.hour // 4, self.season())
        if key != self._weather_day:
            rng = random.Random(hash(key))
            opts = WEATHER_TABLE[self.season()]
            self._weather = rng.choices([o for o, _ in opts], [w for _, w in opts])[0]
            self._weather_day = key
        return self._weather

    def rainy(self) -> bool:
        return self.weather() in ("小雨", "雷阵雨", "小雪", "大雪", "沙尘")

    def snapshot(self) -> dict:
        n = self.now()
        h = self.hour()
        return dict(iso=n.isoformat(timespec="seconds"), hour=round(h, 3), hhmm=n.strftime("%H:%M"),
                    weekday=n.weekday(), weekend=n.weekday() >= 5, date=f"第{(n - EPOCH).days + 1}天",
                    weekday_cn="一二三四五六日"[n.weekday()], phase=phase_of(h), season=self.season(),
                    season_cn=SEASON_CN[self.season()], weather=self.weather(),
                    season_locked=bool(self.season_lock), hour_offset=self.hour_offset)
