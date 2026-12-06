"""Configurable asset universe: five liquid large caps per exchange.

``ticker`` is the Yahoo Finance symbol (the documented market-data provider).
``aliases`` drive ticker matching for social posts and news; they include the
local-language names used on LIHKG / Telegram (Traditional Chinese) and Naver
(Korean). Override by editing this file or setting UNIVERSE_FILE (JSON with the
same shape).
"""
from __future__ import annotations

import json
import os

EXCHANGES = [
    {
        "code": "HKEX",
        "name": "Hong Kong Exchanges and Clearing",
        "country": "Hong Kong",
        "currency": "HKD",
        "timezone": "Asia/Hong_Kong",
        "close_time_utc": "08:00",  # 16:00 HKT
    },
    {
        "code": "KRX",
        "name": "Korea Exchange",
        "country": "South Korea",
        "currency": "KRW",
        "timezone": "Asia/Seoul",
        "close_time_utc": "06:30",  # 15:30 KST
    },
]

ASSETS = [
    # --- HKEX ---
    {"exchange": "HKEX", "ticker": "0700.HK", "local_code": "00700", "name": "Tencent Holdings",
     "name_local": "騰訊控股", "sector": "Communication Services",
     "aliases": ["Tencent", "騰訊", "腾讯", "00700", "0700.HK", "700.HK", "鵝廠"]},
    {"exchange": "HKEX", "ticker": "9988.HK", "local_code": "09988", "name": "Alibaba Group",
     "name_local": "阿里巴巴", "sector": "Consumer Discretionary",
     "aliases": ["Alibaba", "阿里巴巴", "阿里", "09988", "9988.HK", "BABA"]},
    {"exchange": "HKEX", "ticker": "0005.HK", "local_code": "00005", "name": "HSBC Holdings",
     "name_local": "滙豐控股", "sector": "Financials",
     "aliases": ["HSBC", "滙豐", "汇丰", "匯豐", "00005", "0005.HK"]},
    {"exchange": "HKEX", "ticker": "1299.HK", "local_code": "01299", "name": "AIA Group",
     "name_local": "友邦保險", "sector": "Financials",
     "aliases": ["AIA Group", "AIA", "友邦", "01299", "1299.HK"]},
    {"exchange": "HKEX", "ticker": "3690.HK", "local_code": "03690", "name": "Meituan",
     "name_local": "美團", "sector": "Consumer Discretionary",
     "aliases": ["Meituan", "美團", "美团", "03690", "3690.HK"]},
    # --- KRX ---
    {"exchange": "KRX", "ticker": "005930.KS", "local_code": "005930", "name": "Samsung Electronics",
     "name_local": "삼성전자", "sector": "Information Technology",
     "aliases": ["Samsung Electronics", "Samsung Elec", "삼성전자", "삼전", "005930"]},
    {"exchange": "KRX", "ticker": "000660.KS", "local_code": "000660", "name": "SK Hynix",
     "name_local": "SK하이닉스", "sector": "Information Technology",
     "aliases": ["SK Hynix", "SK hynix", "Hynix", "SK하이닉스", "하이닉스", "000660"]},
    {"exchange": "KRX", "ticker": "035420.KS", "local_code": "035420", "name": "NAVER Corp",
     "name_local": "네이버", "sector": "Communication Services",
     "aliases": ["NAVER Corp", "Naver Corp", "네이버", "035420"]},
    {"exchange": "KRX", "ticker": "005380.KS", "local_code": "005380", "name": "Hyundai Motor",
     "name_local": "현대차", "sector": "Consumer Discretionary",
     "aliases": ["Hyundai Motor", "현대차", "현대자동차", "005380"]},
    {"exchange": "KRX", "ticker": "035720.KS", "local_code": "035720", "name": "Kakao Corp",
     "name_local": "카카오", "sector": "Communication Services",
     "aliases": ["Kakao", "카카오", "035720"]},
]


def load_universe() -> tuple[list[dict], list[dict]]:
    path = os.getenv("UNIVERSE_FILE")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data["exchanges"], data["assets"]
    return EXCHANGES, ASSETS
