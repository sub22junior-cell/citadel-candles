#!/usr/bin/env python3
"""
Завантажує 1-хвилинні свічки ф'ючерсів USDT за листопад 2026
для всіх пар із реєстру Citadel «СДЕЛКИ».

Нічого встановлювати не треба: лише Python 3.8+ і інтернет.
Ключі API не потрібні: використовуються публічні дані бірж.

Джерела по черзі:
  1) Binance Futures (архів data.binance.vision, денні файли)
  2) Binance Futures API (fapi.binance.com), якщо архіву ще немає
  3) Bybit API (linear), якщо пари немає на Binance

Результат: файл candles_2026-11.zip поряд зі скриптом.
Всередині — по одному CSV на пару: time_utc_ms,open,high,low,close,volume,source
"""
import csv, io, json, os, sys, time, zipfile, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

PAIRS = ["BTCUSDT", "ETHUSDT", "BIGTIMEUSDT", "BLURUSDT", "CARVUSDT",
         "CLANKERUSDT", "CYBERUSDT", "EVAAUSDT", "FIGHTUSDT", "GALAUSDT",
         "INITUSDT", "MANTRAUSDT", "ONEUSDT", "OPGUSDT", "RAVEUSDT",
         "RENDERUSDT", "RIVERUSDT", "SKRUSDT", "XTZUSDT"]

# 31.10 — запас на різницю часових поясів; до 03.12 — щоб побачити,
# чим закінчились угоди, відкриті наприкінці листопада.
START = datetime(2026, 10, 31, tzinfo=timezone.utc)
END = datetime(2026, 12, 3, tzinfo=timezone.utc)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "candles_2026-11.zip")
UA = {"User-Agent": "Mozilla/5.0 candles-downloader"}


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None


def days():
    d = START
    while d < END:
        yield d
        d += timedelta(days=1)


def ms(d):
    return int(d.timestamp() * 1000)


def binance_archive(sym, day):
    s = day.strftime("%Y-%m-%d")
    url = f"https://data.binance.vision/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{s}.zip"
    raw = get(url, tries=2)
    if not raw:
        return None
    rows = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for line in z.read(z.namelist()[0]).decode().splitlines():
            p = line.split(",")
            if not p[0].isdigit():
                continue  # рядок заголовка
            rows.append([int(p[0]), p[1], p[2], p[3], p[4], p[5], "binance"])
    return rows


def binance_api(sym, start, end):
    rows, t = [], ms(start)
    while t < ms(end):
        raw = get(f"https://fapi.binance.com/fapi/v1/klines?symbol={sym}"
                  f"&interval=1m&startTime={t}&endTime={ms(end) - 1}&limit=1500")
        if not raw:
            return rows or None
        data = json.loads(raw)
        if not isinstance(data, list) or not data:
            break
        rows += [[int(k[0]), k[1], k[2], k[3], k[4], k[5], "binance"] for k in data]
        t = int(data[-1][0]) + 60_000
        time.sleep(0.15)
    return rows or None


def bybit_api(sym, start, end):
    rows, t_end = [], ms(end) - 1
    while True:
        raw = get(f"https://api.bybit.com/v5/market/kline?category=linear"
                  f"&symbol={sym}&interval=1&start={ms(start)}&end={t_end}&limit=1000")
        if not raw:
            break
        lst = (json.loads(raw).get("result") or {}).get("list") or []
        if not lst:
            break
        rows += [[int(k[0]), k[1], k[2], k[3], k[4], k[5], "bybit"] for k in lst]
        oldest = min(int(k[0]) for k in lst)
        if oldest <= ms(start):
            break
        t_end = oldest - 1
        time.sleep(0.15)
    return rows or None


def fetch(sym):
    rows, missing = [], []
    for d in days():
        r = binance_archive(sym, d)
        if r:
            rows += r
        else:
            missing.append(d)
    if missing and rows:  # пара є на Binance, бракує окремих днів
        for d in missing:
            rows += binance_api(sym, d, d + timedelta(days=1)) or []
    if not rows:
        rows = binance_api(sym, START, END) or []
    if not rows:
        rows = bybit_api(sym, START, END) or []
    uniq = {r[0]: r for r in rows if ms(START) <= r[0] < ms(END)}
    return [uniq[k] for k in sorted(uniq)]


def main():
    report = []
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for i, sym in enumerate(PAIRS, 1):
            print(f"[{i}/{len(PAIRS)}] {sym} ...", end=" ", flush=True)
            rows = fetch(sym)
            if not rows:
                print("НЕ ЗНАЙДЕНО")
                report.append(f"{sym}: не знайдено ні на Binance, ні на Bybit")
                continue
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["time_utc_ms", "open", "high", "low", "close", "volume", "source"])
            w.writerows(rows)
            z.writestr(f"{sym}.csv", buf.getvalue())
            src = sorted({r[6] for r in rows})
            print(f"{len(rows)} свічок ({', '.join(src)})")
            report.append(f"{sym}: {len(rows)} свічок, джерело {', '.join(src)}")
        z.writestr("report.txt", "\n".join(report) + "\n")
    print("\nГотово:", OUT)


if __name__ == "__main__":
    sys.exit(main())
