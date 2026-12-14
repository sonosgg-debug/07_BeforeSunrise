# -*- coding: utf-8 -*-
"""
Hyperliquid Semiconductor Pre-Market / Evening Report Generator
- Morning Run: Mon~Fri 07:05 KST (Before KRX 09:00 open) -> Hyperliquid_YYYY-MM-DD.png
    * Weekday Edition (Tue~Fri): 전일 15:30 -> 오늘 07:00
    * Weekend Edition (Mon / post-holiday >=3d gap): 금 15:30 -> 토 06:00 -> 월 07:00
- Evening Run: Mon~Fri 19:00 KST (1h before NXT after-market close) -> Hyperliquid_YYYY-MM-DD_1900.png
    * Evening Edition (Mon~Fri): 오늘 15:30 -> 오늘 19:00 (KRX 당일 정규장 종가 기준)
- Data sources:
    * Hyperliquid Info API (xyz:SMSN, xyz:SKHX)
    * yfinance KRW=X (USD/KRW FX, fallback to Naver Finance FX_USDKRW)
    * yfinance 005930.KS & 000660.KS (KRX regular close, fallback to KIS KRX 'J' API)
"""

import os
import sys
import time
from datetime import datetime, date, timedelta, timezone
from dotenv import load_dotenv
import requests
import pytz
import pandas as pd
import yfinance as yf
from PIL import Image, ImageDraw, ImageFont

# Load environment variables from .env located in the same directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

OUTPUT_DIR = os.path.join(BASE_DIR, "DailyData")
os.makedirs(OUTPUT_DIR, exist_ok=True)
FONTS_DIR = os.path.join(BASE_DIR, "fonts")
os.makedirs(FONTS_DIR, exist_ok=True)

KST = timezone(timedelta(hours=9))
KST_TZ = pytz.timezone("Asia/Seoul")
WEEKDAY_KR = ['월', '화', '수', '목', '금', '토', '일']

# KRX (한국거래소) 주요 공휴일 및 휴장일 (2026~2027)
KRX_HOLIDAYS = {
    # 2026
    "2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18",
    "2026-03-02", "2026-05-01", "2026-05-05", "2026-05-25",
    "2026-06-03", "2026-08-17", "2026-09-24", "2026-09-25",
    "2026-10-05", "2026-10-09", "2026-12-25", "2026-12-31",
    # 2027
    "2027-01-01", "2027-02-08", "2027-02-09", "2027-03-01",
    "2027-05-05", "2027-05-13", "2027-08-16",
    "2027-09-14", "2027-09-15", "2027-09-16",
    "2027-10-04", "2027-10-11", "2027-12-27", "2027-12-31",
}


# ==============================================================================
# 1. KRX Market Calendar Guard
# ==============================================================================

def check_krx_market_open(target_date: date):
    """Verify if KRX is open on target_date (skip Sat/Sun and Korean holidays)."""
    wd = target_date.weekday()
    date_str = target_date.strftime("%Y-%m-%d")
    if wd >= 5:
        return False, f"주말({WEEKDAY_KR[wd]}요일, {date_str})"
    if date_str in KRX_HOLIDAYS:
        return False, f"한국거래소 휴장일/공휴일({date_str})"
    return True, f"KRX 정상 개장일({date_str}, {WEEKDAY_KR[wd]}요일)"


# ==============================================================================
# 2. Data Fetching Functions
# ==============================================================================

def _get_kis_krx_close_fallback(code: str):
    """Optional KIS Open API ('J' KRX regular session) fallback for today's KRX close."""
    import json
    app_key = os.getenv('KIS_APP_KEY')
    app_secret = os.getenv('KIS_APP_SECRET')
    if not app_key or not app_secret:
        return None
    token = None
    for cand in [
        os.getenv("KIS_TOKEN_FILE"),
        "/home/ubuntu/apps/kis_token.json",
        os.path.join(os.path.dirname(BASE_DIR), "00 API Key", "kis_token.json"),
    ]:
        if cand and os.path.exists(cand):
            try:
                with open(cand, "r", encoding="utf-8") as f:
                    token = json.load(f).get("access_token")
                if token:
                    break
            except Exception:
                continue
    if not token:
        return None
    try:
        headers = {
            'content-type': 'application/json; charset=utf-8',
            'authorization': f'Bearer {token}',
            'appkey': app_key,
            'appsecret': app_secret,
            'tr_id': 'FHKST01010100'
        }
        r = requests.get(
            'https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/inquire-price',
            headers=headers,
            params={'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code},
            timeout=8
        )
        out = r.json().get('output', {})
        prpr = out.get('stck_prpr')
        if prpr and float(prpr) > 0:
            return round(float(prpr))
    except Exception as e:
        print(f"[KRX] KIS fallback error for {code}: {e}")
    return None


def get_krx_closes(target_date: date, include_today: bool = False):
    """
    Fetch most recent KRX regular session (15:30) closing prices
    for Samsung Electronics (005930.KS) and SK Hynix (000660.KS).
    - include_today=False (morning): strictly prior to target_date (row_date < target_date)
    - include_today=True  (evening): up to and including target_date (row_date <= target_date)
    Returns: (krx_date, samsung_close, hynix_close)
    """
    results = {}
    dates = {}
    for key, symbol, kis_code in [('samsung', '005930.KS', '005930'), ('hynix', '000660.KS', '000660')]:
        for attempt in range(3):
            try:
                hist = yf.Ticker(symbol).history(period='15d', interval='1d')
                if hist is None or hist.empty:
                    time.sleep(1)
                    continue
                valid_rows = []
                for idx, row in hist.iterrows():
                    row_date = idx.date() if hasattr(idx, 'date') else pd.Timestamp(idx).date()
                    cond = (row_date <= target_date) if include_today else (row_date < target_date)
                    if cond and pd.notna(row['Close']):
                        valid_rows.append((row_date, float(row['Close'])))
                if valid_rows:
                    valid_rows.sort(key=lambda x: x[0])
                    dates[key], results[key] = valid_rows[-1]
                    break
            except Exception as e:
                print(f"[KRX] Attempt {attempt+1} failed for {symbol}: {e}")
                time.sleep(1)

        # Evening mode: if yfinance daily bar for today hasn't posted yet, fallback to KIS KRX 'J'
        if include_today and dates.get(key) != target_date:
            kis_px = _get_kis_krx_close_fallback(kis_code)
            if kis_px is not None:
                print(f"[KRX] Using KIS 'J' KRX regular close for {key} ({target_date}): {kis_px:,}원")
                dates[key] = target_date
                results[key] = float(kis_px)

    if 'samsung' not in results or 'hynix' not in results:
        raise RuntimeError(f"Failed to fetch KRX close prices (got: {results})")

    krx_date = max(dates['samsung'], dates['hynix'])
    return krx_date, round(results['samsung']), round(results['hynix'])


def get_krx_prev_closes(target_date: date):
    """Backward-compatible wrapper for morning previous KRX close lookup."""
    return get_krx_closes(target_date, include_today=False)


def get_hl_live_mark_price(coin: str):
    """Fetch current live markPx from Hyperliquid xyz DEX."""
    url = 'https://api.hyperliquid.xyz/info'
    try:
        r = requests.post(url, json={'type': 'metaAndAssetCtxs', 'dex': 'xyz'}, timeout=10)
        r.raise_for_status()
        data = r.json()
        universe = data[0]['universe']
        ctxs = data[1]
        for idx, asset in enumerate(universe):
            if asset['name'] == coin:
                mark_px = ctxs[idx].get('markPx') or ctxs[idx].get('midPx')
                if mark_px is not None:
                    return float(mark_px)
    except Exception as e:
        print(f"[Hyperliquid] Live markPx error for {coin}: {e}")
    return None


def get_hl_price_at(coin: str, target_dt: datetime):
    """
    Fetch Hyperliquid price at exact target_dt (KST aware).
    Uses 1m candle closing at target_dt (i.e., candle starting at target_dt - 1 min),
    with automatic fallback to 5m / 15m / 1h candles (for long holidays) and live markPx.
    """
    url = 'https://api.hyperliquid.xyz/info'
    target_ms = int(target_dt.timestamp() * 1000)

    # Try progressively coarser intervals if needed (1m holds ~83h = 5000 candles)
    interval_configs = [
        ('1m', 60_000, 300_000),
        ('5m', 300_000, 900_000),
        ('15m', 900_000, 1_800_000),
        ('1h', 3_600_000, 7_200_000),
    ]

    for interval, step_ms, pad_ms in interval_configs:
        payload = {
            'type': 'candleSnapshot',
            'req': {
                'coin': coin,
                'interval': interval,
                'startTime': target_ms - pad_ms,
                'endTime': target_ms + pad_ms
            }
        }
        try:
            r = requests.post(url, json=payload, timeout=10)
            r.raise_for_status()
            candles = r.json()
            if candles:
                # Prefer candle whose close time T+1ms == target_ms (i.e. start time t == target_ms - step_ms)
                # That gives the exact closing price at target_dt (e.g., 15:29:00~15:29:59.999 close = 15:30:00 price)
                ideal_start = target_ms - step_ms
                candidates = [c for c in candles if c['t'] <= target_ms]
                if not candidates:
                    candidates = candles
                best = min(candidates, key=lambda c: abs(c['t'] - ideal_start))
                px = float(best['c'])
                actual_end_dt = datetime.fromtimestamp((best['T'] + 1) / 1000.0, KST)
                print(f"[Hyperliquid] {coin} @ {target_dt.strftime('%Y-%m-%d %H:%M')} -> ${px:.2f} "
                      f"(interval={interval}, candle_end={actual_end_dt.strftime('%Y-%m-%d %H:%M')})")
                return px
        except Exception as e:
            print(f"[Hyperliquid] {coin} {interval} fetch error: {e}")

    # Final fallback: if target_dt is close to now, use live markPx
    now_kst = datetime.now(KST)
    if abs((now_kst - target_dt).total_seconds()) < 1800:
        px = get_hl_live_mark_price(coin)
        if px is not None:
            print(f"[Hyperliquid] {coin} fallback to live markPx: ${px:.2f}")
            return px

    raise RuntimeError(f"Failed to fetch Hyperliquid price for {coin} at {target_dt}")


def load_fx_series():
    """Load USD/KRW intraday FX series from yfinance KRW=X (5m + 1h fallback)."""
    df_5m = pd.DataFrame()
    df_1h = pd.DataFrame()
    for attempt in range(3):
        try:
            t = yf.Ticker('KRW=X')
            h5 = t.history(period='10d', interval='5m')
            if h5 is not None and not h5.empty:
                h5.index = h5.index.tz_convert(KST_TZ)
                df_5m = h5[['Close']].dropna()
            h1 = t.history(period='1mo', interval='1h')
            if h1 is not None and not h1.empty:
                h1.index = h1.index.tz_convert(KST_TZ)
                df_1h = h1[['Close']].dropna()
            if not df_5m.empty or not df_1h.empty:
                break
        except Exception as e:
            print(f"[FX] yfinance attempt {attempt+1} failed: {e}")
            time.sleep(1)
    return df_5m, df_1h


def get_naver_fx_fallback():
    """Fallback to Naver Finance Hana Bank USD/KRW rate if yfinance fails."""
    try:
        url = 'https://m.stock.naver.com/front-api/marketIndex/productDetail?category=exchange&reutersCode=FX_USDKRW'
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=8)
        if r.status_code == 200:
            res = r.json().get('result', {})
            px_str = str(res.get('closePrice', '')).replace(',', '')
            if px_str:
                return float(px_str)
    except Exception as e:
        print(f"[FX] Naver fallback error: {e}")
    return None


def get_fx_rate_at(df_5m: pd.DataFrame, df_1h: pd.DataFrame, target_dt: datetime):
    """
    Get USD/KRW exchange rate at or immediately before target_dt.
    Returns: (rate_float, actual_dt_kst, is_stale_weekend_carryover)
    """
    target_ts = pd.Timestamp(target_dt).tz_convert(KST_TZ)

    for label, df in [('5m', df_5m), ('1h', df_1h)]:
        if df is not None and not df.empty:
            sub = df[df.index <= target_ts]
            if not sub.empty:
                actual_ts = sub.index[-1]
                rate = float(sub['Close'].iloc[-1])
                gap_hours = (target_ts - actual_ts).total_seconds() / 3600.0
                is_stale = gap_hours > 12.0
                print(f"[FX] USD/KRW @ {target_dt.strftime('%Y-%m-%d %H:%M')} -> {rate:,.2f} "
                      f"(src=KRW=X {label}, actual={actual_ts.strftime('%Y-%m-%d %H:%M')}, gap={gap_hours:.1f}h)")
                return round(rate, 2), actual_ts.to_pydatetime(), is_stale

    # Fallback to Naver Finance
    naver_fx = get_naver_fx_fallback()
    if naver_fx is not None:
        print(f"[FX] Fallback to Naver FX_USDKRW: {naver_fx:,.2f}")
        return round(naver_fx, 2), target_dt, True

    raise RuntimeError(f"Failed to fetch USD/KRW FX rate at {target_dt}")


# ==============================================================================
# 3. Calculation & Image Rendering
# ==============================================================================

def get_font(size, bold=False):
    """Retrieve font with cross-platform fallback (identical to daily_indicators.py)."""
    candidate_fonts = []
    if bold:
        candidate_fonts.append(os.path.join(FONTS_DIR, "NanumGothicBold.ttf"))
        candidate_fonts.append("C:/Windows/Fonts/malgunbd.ttf")
        candidate_fonts.append("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf")
    else:
        candidate_fonts.append(os.path.join(FONTS_DIR, "NanumGothic.ttf"))
        candidate_fonts.append("C:/Windows/Fonts/malgun.ttf")
        candidate_fonts.append("/usr/share/fonts/truetype/nanum/NanumGothic.ttf")

    for fp in candidate_fonts:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def get_pct_bg_color(val):
    """3-tier green/red shading matching BeforeSunrise [방안 A]."""
    if not isinstance(val, (int, float)) or abs(val) < 0.005:
        return '#FFFFFF'
    is_pos = val > 0
    abs_v = abs(val)
    if abs_v <= 1.0:
        return '#D5F5E3' if is_pos else '#FADBD8'
    elif abs_v < 3.0:
        return '#A9DFBF' if is_pos else '#F5B7B1'
    else:
        return '#52BE80' if is_pos else '#FF5733'


def fmt_signed_pct(val, suffix='%'):
    if val is None:
        return 'N/A'
    if abs(val) < 0.005:
        return f"0.00{suffix}"
    sign = '+' if val > 0 else ''
    return f"{sign}{val:.2f}{suffix}"


def draw_text_centered(draw, text, x1, x2, y1, y2, font, fill='#000000'):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = x1 + (x2 - x1 - tw) // 2
    ty = y1 + (y2 - y1 - th) // 2 - 1
    draw.text((tx, ty), text, fill=fill, font=font)


def draw_text_left(draw, text, x1, y1, y2, font, fill='#000000', pad=10):
    bbox = draw.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    ty = y1 + (y2 - y1 - th) // 2 - 1
    draw.text((x1 + pad, ty), text, fill=fill, font=font)


def draw_text_right(draw, text, x2, y1, y2, font, fill='#000000', pad=10):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = x2 - pad - tw
    ty = y1 + (y2 - y1 - th) // 2 - 1
    draw.text((tx, ty), text, fill=fill, font=font)


def render_hyperliquid_image(payload: dict, output_path: str):
    """
    Render Hyperliquid Pre-Market Report PNG matching the exact approved layout.
    Supports both Weekday (4 cols) and Weekend (6 cols) modes seamlessly.
    """
    mode = payload['mode']  # 'weekday' or 'weekend'
    date_str = payload['date_str']
    update_str = payload['update_str']
    time_headers = payload['time_headers']      # 2 items (weekday) or 3 items (weekend)
    change_headers = payload['change_headers']  # 1 item (weekday) or 2 items (weekend)
    footnote = payload.get('footnote', '')

    if mode in ('weekday', 'evening'):
        col_widths = [245, 118, 118, 118]
    else:
        col_widths = [245, 112, 112, 112, 118, 118]

    total_w = sum(col_widths)
    col_x = [0]
    for w in col_widths:
        col_x.append(col_x[-1] + w)

    title_h = 44
    header_h = 30
    row_h = 30
    spacer_h = 14
    fx_h = 32
    footer_h = 36 if footnote else 24

    # Vertical layout:
    # Title -> Samsung (1 header + 4 rows) -> Spacer -> SK Hynix (1 header + 4 rows) -> Spacer -> FX (1 row) -> Spacer(small) -> Footer
    y_sam_start = title_h
    y_sam_end = y_sam_start + header_h + 4 * row_h

    y_skh_start = y_sam_end + spacer_h
    y_skh_end = y_skh_start + header_h + 4 * row_h

    y_fx_start = y_skh_end + spacer_h
    y_fx_end = y_fx_start + fx_h

    y_foot_start = y_fx_end + 8
    total_h = y_foot_start + footer_h

    im = Image.new('RGB', (total_w, total_h), '#FFFFFF')
    draw = ImageDraw.Draw(im)

    font_title = get_font(16, bold=True)
    font_header = get_font(13, bold=True)
    font_label = get_font(12, bold=False)
    font_label_bold = get_font(12, bold=True)
    font_val = get_font(12, bold=False)
    font_val_bold = get_font(12, bold=True)
    font_footer = get_font(10, bold=False)

    # 0. Title Bar
    if mode == 'weekend':
        title_text = f"[{date_str}] Hyperliquid 주말(금-월) 거래 가격 동향 (SMSN, SKHX)"
    else:
        title_text = f"[{date_str}] Hyperliquid 거래 가격 동향 (SMSN, SKHX)"
    draw_text_centered(draw, title_text, 0, total_w, 0, title_h, font_title, fill='#000000')

    headers = [''] + time_headers + change_headers
    n_time = len(time_headers)
    n_chg = len(change_headers)
    n_cols = len(col_widths)

    def draw_stock_block(y_start, header_bg, block_data):
        # Header row
        hy1, hy2 = y_start, y_start + header_h
        draw.rectangle([(0, hy1), (total_w - 1, hy2 - 1)], fill=header_bg)
        for ci in range(n_cols):
            if headers[ci]:
                draw_text_centered(draw, headers[ci], col_x[ci], col_x[ci + 1], hy1, hy2, font_header, fill='#000000')

        rows_spec = [
            ('usdc', block_data['usdc_label']),
            ('krw', block_data['krw_label']),
            ('krx', block_data['krx_label']),
            ('disp', '괴리율((A-B)/B, %)'),
        ]

        for ri, (rtype, rlabel) in enumerate(rows_spec):
            ry1 = hy2 + ri * row_h
            ry2 = ry1 + row_h

            # Default white row
            draw.rectangle([(0, ry1), (total_w - 1, ry2 - 1)], fill='#FFFFFF')

            # Left label
            lbl_font = font_label_bold if rtype in ('krw', 'disp') else font_label
            draw_text_left(draw, rlabel, col_x[0], ry1, ry2, lbl_font, fill='#000000', pad=10)

            # Time columns
            for ti in range(n_time):
                ci = 1 + ti
                if rtype == 'usdc':
                    txt = f"${block_data['usdc'][ti]:,.2f}"
                    draw_text_right(draw, txt, col_x[ci + 1], ry1, ry2, font_val, fill='#000000')
                elif rtype == 'krw':
                    txt = f"{block_data['krw'][ti]:,.0f}"
                    draw_text_right(draw, txt, col_x[ci + 1], ry1, ry2, font_val_bold, fill='#000000')
                elif rtype == 'krx':
                    txt = f"{block_data['krx']:,.0f}"
                    # Highlight first reference point in black, carried-over points in subtle gray
                    txt_color = '#000000' if ti == 0 else '#777777'
                    draw_text_right(draw, txt, col_x[ci + 1], ry1, ry2, font_val, fill=txt_color)
                elif rtype == 'disp':
                    val = block_data['disp'][ti]
                    txt = fmt_signed_pct(val, '%')
                    draw_text_right(draw, txt, col_x[ci + 1], ry1, ry2, font_val, fill='#000000')

            # Change columns
            for ki in range(n_chg):
                ci = 1 + n_time + ki
                if rtype == 'krx':
                    # Grayed out (market closed)
                    draw.rectangle([(col_x[ci], ry1), (col_x[ci + 1] - 1, ry2 - 1)], fill='#D9D9D9')
                elif rtype == 'usdc':
                    val = block_data['usdc_chg'][ki]
                    bg = get_pct_bg_color(val)
                    draw.rectangle([(col_x[ci], ry1), (col_x[ci + 1] - 1, ry2 - 1)], fill=bg)
                    draw_text_right(draw, fmt_signed_pct(val, '%'), col_x[ci + 1], ry1, ry2, font_val, fill='#000000')
                elif rtype == 'krw':
                    val = block_data['krw_chg'][ki]
                    bg = get_pct_bg_color(val)
                    draw.rectangle([(col_x[ci], ry1), (col_x[ci + 1] - 1, ry2 - 1)], fill=bg)
                    draw_text_right(draw, fmt_signed_pct(val, '%'), col_x[ci + 1], ry1, ry2, font_val_bold, fill='#000000')
                elif rtype == 'disp':
                    val = block_data['disp_chg'][ki]
                    bg = get_pct_bg_color(val)
                    draw.rectangle([(col_x[ci], ry1), (col_x[ci + 1] - 1, ry2 - 1)], fill=bg)
                    draw_text_right(draw, fmt_signed_pct(val, '%p'), col_x[ci + 1], ry1, ry2, font_val_bold, fill='#000000')

        # Grid lines for this block
        y_end = hy2 + 4 * row_h
        for ci in range(n_cols + 1):
            x = col_x[ci] if ci < n_cols else total_w - 1
            draw.line([(x, y_start), (x, y_end)], fill='#000000', width=1)
        draw.line([(0, y_start), (total_w - 1, y_start)], fill='#000000', width=1)
        draw.line([(0, hy2), (total_w - 1, hy2)], fill='#000000', width=1)
        for ri in range(1, 5):
            y = hy2 + ri * row_h
            draw.line([(0, y), (total_w - 1, y)], fill='#000000', width=1)

    # Draw Samsung (Amber #FFC000) & SK Hynix (Soft Gold #FFDC6D)
    draw_stock_block(y_sam_start, '#FFC000', payload['samsung'])
    draw_stock_block(y_skh_start, '#FFDC6D', payload['hynix'])

    # Draw FX Row (Beige #DDD9C4)
    fx_data = payload['fx']
    draw.rectangle([(0, y_fx_start), (total_w - 1, y_fx_end)], fill='#DDD9C4')
    draw_text_left(draw, '환율 (USD/KRW)', col_x[0], y_fx_start, y_fx_end, font_label_bold, fill='#000000', pad=10)
    for ti in range(n_time):
        ci = 1 + ti
        txt = f"{fx_data['rates'][ti]:,.2f}"
        draw_text_right(draw, txt, col_x[ci + 1], y_fx_start, y_fx_end, font_val, fill='#000000')
    for ki in range(n_chg):
        ci = 1 + n_time + ki
        val = fx_data['chg'][ki]
        txt = fmt_signed_pct(val, '%')
        draw_text_right(draw, txt, col_x[ci + 1], y_fx_start, y_fx_end, font_val_bold, fill='#000000')

    # FX row borders
    for ci in range(n_cols + 1):
        x = col_x[ci] if ci < n_cols else total_w - 1
        draw.line([(x, y_fx_start), (x, y_fx_end)], fill='#000000', width=1)
    draw.line([(0, y_fx_start), (total_w - 1, y_fx_start)], fill='#000000', width=1)
    draw.line([(0, y_fx_end), (total_w - 1, y_fx_end)], fill='#000000', width=1)

    # Footer area
    draw.rectangle([(0, y_foot_start), (total_w - 1, total_h - 1)], fill='#F8F9FA')
    draw.line([(0, y_foot_start), (total_w - 1, y_foot_start)], fill='#D9D9D9', width=1)

    krx_ref_kind = "당일" if mode == 'evening' else "전일"
    if footnote:
        # 2-line clean footer: footnote on top left, meta & updated on bottom
        draw.text((10, y_foot_start + 4), footnote, fill='#555555', font=font_footer)
        meta_left = f"* KRX {krx_ref_kind} 종가 기준일: {payload['prev_krx_date_str']}  |  단위: USDC($), KRW(원)"
        draw.text((10, y_foot_start + 19), meta_left, fill='#666666', font=font_footer)
        upd_txt = f"updated : {update_str}"
        bbox = draw.textbbox((0, 0), upd_txt, font=font_footer)
        draw.text((total_w - 10 - (bbox[2] - bbox[0]), y_foot_start + 19), upd_txt, fill='#555555', font=font_footer)
    else:
        meta_left = f"* KRX {krx_ref_kind} 종가 기준일: {payload['prev_krx_date_str']}  |  단위: USDC($), KRW(원)"
        draw_text_left(draw, meta_left, 0, y_foot_start, total_h, font_footer, fill='#666666', pad=10)
        draw_text_right(draw, f"updated : {update_str}", total_w, y_foot_start, total_h, font_footer, fill='#555555', pad=10)

    # Outer border
    draw.rectangle([(0, 0), (total_w - 1, total_h - 1)], outline='#000000', width=1)

    im.save(output_path, 'PNG')
    print(f"[Render] Saved Hyperliquid report image: {output_path}")


# ==============================================================================
# 4. Telegram Notification
# ==============================================================================

def send_telegram_photo(image_path, caption=None):
    """Send generated image via Telegram bot."""
    bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
    chat_id = os.getenv('TELEGRAM_CHAT_ID')

    if not bot_token or not chat_id:
        print("[Telegram] Bot token or chat ID not found in .env. Skipping.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    try:
        with open(image_path, 'rb') as f:
            files = {'photo': f}
            data = {'chat_id': chat_id}
            if caption:
                data['caption'] = caption
            r = requests.post(url, data=data, files=files, timeout=30)
            r.raise_for_status()
            res = r.json()
            if res.get('ok'):
                print(f"[Telegram] Photo successfully sent to chat {chat_id}")
                return True
            else:
                print(f"[Telegram] API returned error: {res}")
                return False
    except Exception as e:
        print(f"[Telegram] Failed to send photo: {e}")
        return False


# ==============================================================================
# 5. Main Execution Flow
# ==============================================================================

def parse_args():
    args = {
        'force': '--force' in sys.argv,
        'no_telegram': '--no-telegram' in sys.argv,
        'mode': None,
        'date': None,
    }
    for i, a in enumerate(sys.argv):
        if a == '--mode' and i + 1 < len(sys.argv):
            args['mode'] = sys.argv[i + 1].lower()
        elif a == '--date' and i + 1 < len(sys.argv):
            args['date'] = sys.argv[i + 1]
    return args


def build_stock_block(usdc_label, krw_label, krx_label, usdc_prices, fx_rates, krx_close, mode):
    krw_prices = [round(p * fx) for p, fx in zip(usdc_prices, fx_rates)]
    disparities = [round(((a - krx_close) / krx_close) * 100.0, 2) for a in krw_prices]

    if mode in ('weekday', 'evening'):
        # 2 points: [0] 15:30 -> [1] 07:00 (morning) or 19:00 (evening)
        usdc_chg = [round(((usdc_prices[1] - usdc_prices[0]) / usdc_prices[0]) * 100.0, 2)]
        krw_chg = [round(((krw_prices[1] - krw_prices[0]) / krw_prices[0]) * 100.0, 2)]
        disp_chg = [round(disparities[1] - disparities[0], 2)]
    else:
        # 3 points: [0] 금 15:30 (a), [1] 토 06:00 (b), [2] 월 07:00 (c)
        # Changes: [0] 토->월 (b->c), [1] 금->월 (a->c)
        usdc_chg = [
            round(((usdc_prices[2] - usdc_prices[1]) / usdc_prices[1]) * 100.0, 2),
            round(((usdc_prices[2] - usdc_prices[0]) / usdc_prices[0]) * 100.0, 2),
        ]
        krw_chg = [
            round(((krw_prices[2] - krw_prices[1]) / krw_prices[1]) * 100.0, 2),
            round(((krw_prices[2] - krw_prices[0]) / krw_prices[0]) * 100.0, 2),
        ]
        disp_chg = [
            round(disparities[2] - disparities[1], 2),
            round(disparities[2] - disparities[0], 2),
        ]

    return {
        'usdc_label': usdc_label,
        'krw_label': krw_label,
        'krx_label': krx_label,
        'usdc': usdc_prices,
        'krw': krw_prices,
        'krx': krx_close,
        'disp': disparities,
        'usdc_chg': usdc_chg,
        'krw_chg': krw_chg,
        'disp_chg': disp_chg,
    }


def main():
    args = parse_args()
    now_kst = datetime.now(KST)

    if args['date']:
        target_date = datetime.strptime(args['date'], "%Y-%m-%d").date()
    else:
        target_date = now_kst.date()

    date_str = target_date.strftime("%Y-%m-%d")

    # 1. KRX Open Day Guard
    if not args['force']:
        is_open, reason = check_krx_market_open(target_date)
        if not is_open:
            print(f"[KRX Holiday Guard] {reason} -> 한국 증시 휴장일로 실행 및 발송을 건너뜁니다.")
            return
    else:
        print(f"[Notice] --force 옵션 감지 -> 강제 실행 ({date_str})")

    # 2. Pre-determine if evening mode is requested (or auto-detected after 16:00 KST on today)
    explicit_mode = args['mode'] if args['mode'] in ('weekday', 'weekend', 'evening') else None
    is_evening = (explicit_mode == 'evening') or (explicit_mode is None and args['date'] is None and now_kst.hour >= 16)

    # 3. Fetch KRX regular close (today's 15:30 close for evening; previous trading day close for morning)
    ref_krx_date, sam_krx, skh_krx = get_krx_closes(target_date, include_today=is_evening)
    prev_krx_date_str = ref_krx_date.strftime("%Y-%m-%d")
    gap_days = (target_date - ref_krx_date).days
    ref_label = "Today" if is_evening else "Prev"
    print(f"[KRX] {ref_label} trading date: {prev_krx_date_str} (gap={gap_days}d) | 삼성전자={sam_krx:,}원, SK하이닉스={skh_krx:,}원")

    # 4. Finalize Mode: evening / weekday / weekend
    if is_evening:
        mode = 'evening'
    elif explicit_mode in ('weekday', 'weekend'):
        mode = explicit_mode
    else:
        mode = 'weekend' if (target_date.weekday() == 0 or gap_days >= 3) else 'weekday'
    print(f"[Mode] Selected edition: {mode.upper()} for {date_str}")

    # 5. Build target timestamps & headers
    if mode == 'evening':
        dt_a = datetime(target_date.year, target_date.month, target_date.day, 15, 30, tzinfo=KST)
        dt_b = datetime(target_date.year, target_date.month, target_date.day, 19, 0, tzinfo=KST)
        time_points = [dt_a, dt_b]
        time_headers = ['오늘 15:30', '오늘 19:00']
        change_headers = ['등락률(%)']
    elif mode == 'weekday':
        dt_a = datetime(ref_krx_date.year, ref_krx_date.month, ref_krx_date.day, 15, 30, tzinfo=KST)
        dt_b = datetime(target_date.year, target_date.month, target_date.day, 7, 0, tzinfo=KST)
        time_points = [dt_a, dt_b]
        time_headers = ['전일 15:30', '오늘 07:00']
        change_headers = ['등락률(%)']
    else:
        # Weekend edition: prev KRX close 15:30 (normally Fri) -> Sat 06:00 -> target_date 07:00 (normally Mon)
        dt_a = datetime(ref_krx_date.year, ref_krx_date.month, ref_krx_date.day, 15, 30, tzinfo=KST)
        # Find Saturday between ref_krx_date and target_date (default: ref_krx_date + 1 day if Friday)
        days_until_sat = (5 - ref_krx_date.weekday()) % 7
        if days_until_sat == 0:
            days_until_sat = 1
        sat_date = ref_krx_date + timedelta(days=days_until_sat)
        if sat_date >= target_date:
            sat_date = target_date - timedelta(days=1)
        dt_b = datetime(sat_date.year, sat_date.month, sat_date.day, 6, 0, tzinfo=KST)
        dt_c = datetime(target_date.year, target_date.month, target_date.day, 7, 0, tzinfo=KST)
        time_points = [dt_a, dt_b, dt_c]

        wd_a = WEEKDAY_KR[ref_krx_date.weekday()]
        wd_b = WEEKDAY_KR[sat_date.weekday()]
        wd_c = WEEKDAY_KR[target_date.weekday()]
        time_headers = [f"{wd_a} 15:30", f"{wd_b} 06:00", f"{wd_c} 07:00"]
        change_headers = [f"등락률 ({wd_b}→{wd_c})", f"등락률 ({wd_a}→{wd_c})"]

    # 6. Fetch Hyperliquid prices & FX rates for all time points
    df_5m, df_1h = load_fx_series()

    smsn_prices = [get_hl_price_at('xyz:SMSN', dt) for dt in time_points]
    skhx_prices = [get_hl_price_at('xyz:SKHX', dt) for dt in time_points]

    fx_rates = []
    fx_stale_last = False
    fx_last_actual = None
    for idx_t, dt in enumerate(time_points):
        rate, actual_dt, is_stale = get_fx_rate_at(df_5m, df_1h, dt)
        fx_rates.append(rate)
        if idx_t == len(time_points) - 1:
            fx_stale_last = is_stale
            fx_last_actual = actual_dt

    # FX changes
    if mode in ('weekday', 'evening'):
        fx_chg = [round(((fx_rates[1] - fx_rates[0]) / fx_rates[0]) * 100.0, 2)]
    else:
        fx_chg = [
            round(((fx_rates[2] - fx_rates[1]) / fx_rates[1]) * 100.0, 2),
            round(((fx_rates[2] - fx_rates[0]) / fx_rates[0]) * 100.0, 2),
        ]

    # Footnote for weekend Monday FX feed timing transparency
    footnote = ""
    if fx_stale_last and fx_last_actual is not None and mode != 'evening':
        wd_c = WEEKDAY_KR[target_date.weekday()]
        actual_wd = WEEKDAY_KR[fx_last_actual.weekday()]
        footnote = f"* {wd_c} 07:00 환율은 외환 피드 개시 전으로 {actual_wd}요일 마감가({fx_last_actual.strftime('%m/%d %H:%M')}) 기준"

    # 7. Build structured blocks
    samsung_block = build_stock_block(
        'SAMSUNG-USDC (SMSN)',
        'SAMSUNG-USDC (KRW 환산) (A)',
        '삼성전자 주가 (KRX) (B)',
        smsn_prices, fx_rates, sam_krx, mode
    )
    hynix_block = build_stock_block(
        'SKHYNIX-USDC (SKHX)',
        'SKHYNIX-USDC (KRW 환산) (A)',
        'SK하이닉스 주가 (KRX) (B)',
        skhx_prices, fx_rates, skh_krx, mode
    )

    payload = {
        'mode': mode,
        'date_str': date_str,
        'prev_krx_date_str': prev_krx_date_str,
        'update_str': now_kst.strftime("%Y-%m-%d %H:%M"),
        'time_headers': time_headers,
        'change_headers': change_headers,
        'samsung': samsung_block,
        'hynix': hynix_block,
        'fx': {'rates': fx_rates, 'chg': fx_chg},
        'footnote': footnote,
    }

    # 8. Render PNG (evening uses _1900 suffix so morning PNG is preserved)
    suffix = "_1900" if mode == 'evening' else ""
    img_filename = os.path.join(OUTPUT_DIR, f"Hyperliquid_{date_str}{suffix}.png")
    render_hyperliquid_image(payload, img_filename)

    # 8. Send Telegram Notification
    if args['no_telegram']:
        print(f"[Notice] --no-telegram 옵션 감지 -> 텔레그램 발송 생략 ({img_filename})")
    else:
        if mode == 'weekend':
            caption = f"[{date_str}] Hyperliquid 주말(금-월) 거래 가격 동향 (SMSN, SKHX)"
        else:
            caption = f"[{date_str}] Hyperliquid 거래 가격 동향 (SMSN, SKHX)"
        send_telegram_photo(img_filename, caption=caption)


if __name__ == '__main__':
    main()
