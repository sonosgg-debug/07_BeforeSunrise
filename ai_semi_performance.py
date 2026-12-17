# -*- coding: utf-8 -*-
"""
AI & Semi Performance - FINVIZ-Style Side-by-Side Performance Chart Generator
- Runs Tue~Sat 06:05 KST right after Morning Brief (skipped automatically on US holidays/weekends)
- Left Panel:  1 DAY PERFORMANCE  (sorted descending)
- Right Panel: 1 WEEK PERFORMANCE (5 trading days cumulative, sorted descending)
- Saves: DailyData/AI_Semi_Performance_YYYY-MM-DD.png
- Sends: Single high-resolution PNG via Telegram Bot
"""

import os
import sys
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date, timedelta, timezone
from dotenv import load_dotenv
import requests
import pytz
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

# 24 AI & Semiconductor Universe (Display Label, yfinance Ticker)
AI_SEMI_UNIVERSE = [
    ("ANT", "ANT"),
    ("NVDA", "NVDA"),
    ("META", "META"),
    ("MU", "MU"),
    ("SNDK", "SNDK"),
    ("INTC", "INTC"),
    ("AMD", "AMD"),
    ("CRWD", "CRWD"),
    ("PLTR", "PLTR"),
    ("ORCL", "ORCL"),
    ("AVGO", "AVGO"),
    ("NBIS", "NBIS"),
    ("CRWV", "CRWV"),
    ("SKHY (ADR)", "SKHY"),
    ("SOXX (ETF)", "SOXX"),
    ("SMH (ETF)", "SMH"),
    ("DRAM (ETF)", "DRAM"),
    ("CCML (ETF)", "CCML"),
    ("AIQ (ETF)", "AIQ"),
    ("BAI (ETF)", "BAI"),
    ("CHAT (ETF)", "CHAT"),
    ("ARTY (ETF)", "ARTY"),
    ("ROBT (ETF)", "ROBT"),
    ("BOTZ (ETF)", "BOTZ"),
]


# ==============================================================================
# 1. US Stock Market Holiday & Weekend Guard (identical to daily_indicators.py)
# ==============================================================================

def _nth_weekday(year, month, weekday, n):
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year, month, weekday):
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    d = nxt - timedelta(days=1)
    offset = (d.weekday() - weekday) % 7
    return d - timedelta(days=offset)


def _easter_sunday(year):
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _observed(d):
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def get_us_market_holidays(year):
    holidays = set()
    holidays.add(_observed(date(year, 1, 1)))         # New Year's Day
    if date(year + 1, 1, 1).weekday() == 5:
        holidays.add(date(year, 12, 31))
    holidays.add(_nth_weekday(year, 1, 0, 3))         # MLK Jr. Day
    holidays.add(_nth_weekday(year, 2, 0, 3))         # Presidents' Day
    holidays.add(_easter_sunday(year) - timedelta(days=2))  # Good Friday
    holidays.add(_last_weekday(year, 5, 0))           # Memorial Day
    holidays.add(_observed(date(year, 6, 19)))        # Juneteenth
    holidays.add(_observed(date(year, 7, 4)))         # Independence Day
    holidays.add(_nth_weekday(year, 9, 0, 1))         # Labor Day
    holidays.add(_nth_weekday(year, 11, 3, 4))        # Thanksgiving Day
    holidays.add(_observed(date(year, 12, 25)))       # Christmas Day
    return holidays


def check_us_market_open():
    """Verify if the US stock market was open for the just-finished session (run at 06:05 KST)."""
    ny_tz = pytz.timezone('America/New_York')
    now_ny = datetime.now(ny_tz)
    ny_date = (now_ny - timedelta(days=1)).date() if now_ny.hour < 12 else now_ny.date()
    ny_date_str = ny_date.strftime('%Y-%m-%d')

    if ny_date.weekday() >= 5:
        day_name = '토요일' if ny_date.weekday() == 5 else '일요일'
        return False, f"미국 현지 {ny_date_str} ({day_name}) 주말 휴장", ny_date_str

    holidays = get_us_market_holidays(ny_date.year)
    if ny_date in holidays:
        return False, f"미국 현지 {ny_date_str} 증시 공휴일 휴장", ny_date_str

    # Cross-check with S&P 500 latest trading date
    try:
        sp = yf.Ticker('^GSPC').history(period='5d')
        if sp is not None and not sp.empty:
            latest_sp_date = sp.index[-1].date()
            if latest_sp_date < ny_date:
                return False, f"미국 현지 {ny_date_str} 거래 데이터 부재 (최근 거래일: {latest_sp_date})", ny_date_str
    except Exception as e:
        print(f"[Market Guard] S&P 500 cross-check warning: {e}")

    return True, f"미국 현지 {ny_date_str} 정상 개장일", ny_date_str


# ==============================================================================
# 2. Data Fetching with Corporate Action Guard
# ==============================================================================

def fetch_single_ticker_perf(label: str, ticker: str):
    """
    Fetch 1D and 1W (5 trading days) performance for a single ticker via yfinance.
    Includes Corporate Action Guard (ex-dividend / capital gains / split adjustment).
    """
    for attempt in range(3):
        try:
            t = yf.Ticker(ticker)
            hist = t.history(period='1mo', interval='1d')
            if hist is None or hist.empty or len(hist) < 2:
                time.sleep(1)
                continue

            closes = hist['Close'].dropna()
            if len(closes) < 2:
                time.sleep(1)
                continue

            c_now = float(closes.iloc[-1])
            c_1d = float(closes.iloc[-2])
            c_1w = float(closes.iloc[-6]) if len(closes) >= 6 else float(closes.iloc[0])

            # Corporate Action Guard (Ex-Dividend / Capital Gains Distribution / Split)
            try:
                info = t.info or {}
                qtype = info.get('quoteType', '')
                info_prev = info.get('regularMarketPreviousClose')
                info_cur = info.get('regularMarketPrice')
                if (
                    qtype in ('EQUITY', 'ETF')
                    and info_prev and info_cur
                    and float(info_prev) > 0 and float(info_cur) > 0
                ):
                    info_prev = float(info_prev)
                    info_cur = float(info_cur)
                    same_session = abs(c_now - info_cur) / info_cur < 0.015
                    has_ca_gap = abs(c_1d - info_prev) / c_1d > 0.005
                    if same_session and has_ca_gap:
                        adj_ratio = info_prev / c_1d
                        print(
                            f"[Corporate Action Guard] {ticker}: "
                            f"hist prev={c_1d:.4f} -> info prev={info_prev:.4f} (ratio={adj_ratio:.6f})"
                        )
                        c_1d = info_prev
                        c_1w = c_1w * adj_ratio
            except Exception:
                pass

            perf_1d = round(((c_now - c_1d) / c_1d) * 100.0, 2) if c_1d else 0.0
            perf_1w = round(((c_now - c_1w) / c_1w) * 100.0, 2) if c_1w else 0.0
            last_date = closes.index[-1].strftime("%Y-%m-%d")

            return {
                "label": label,
                "ticker": ticker,
                "close": round(c_now, 2),
                "perf_1d": perf_1d,
                "perf_1w": perf_1w,
                "last_date": last_date,
            }
        except Exception as e:
            print(f"[Fetch] Attempt {attempt+1} failed for {ticker}: {e}")
            time.sleep(1)

    return None


def fetch_all_performance():
    """Fetch all 23 AI & Semi tickers in parallel."""
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {ex.submit(fetch_single_ticker_perf, lbl, sym): (lbl, sym) for lbl, sym in AI_SEMI_UNIVERSE}
        for fut in as_completed(futures):
            lbl, sym = futures[fut]
            res = fut.result()
            if res is not None:
                results.append(res)
            else:
                print(f"[WARN] Failed to fetch data for {lbl} ({sym})")
    return results


# ==============================================================================
# 3. FINVIZ-Style High-Resolution Dark Chart Renderer (2x Supersampled PIL)
# ==============================================================================

def get_font(size, bold=False):
    """Cross-platform crisp font loader."""
    candidates = []
    if bold:
        candidates.extend([
            os.path.join(FONTS_DIR, "NanumGothicBold.ttf"),
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/malgunbd.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ])
    else:
        candidates.extend([
            os.path.join(FONTS_DIR, "NanumGothic.ttf"),
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/malgun.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    r = int(round(c1[0] + (c2[0] - c1[0]) * t))
    g = int(round(c1[1] + (c2[1] - c1[1]) * t))
    b = int(round(c1[2] + (c2[2] - c1[2]) * t))
    return (r, g, b)


def get_finviz_bar_color(val: float, max_abs: float):
    """
    Smooth FINVIZ-authentic bar color gradient:
    - Positive: muted gray-green -> vibrant FINVIZ bright green
    - Negative: muted gray-red   -> vibrant FINVIZ bright red
    """
    if abs(val) < 0.005:
        return (85, 92, 104)

    scale = max(3.5, max_abs)
    ratio = min(1.0, abs(val) / scale)
    # Non-linear lift so moderate moves look rich while tiny moves stay subtle
    t = ratio ** 0.65

    if val > 0:
        low_c = (56, 94, 72)      # muted slate-green (near 0%)
        mid_c = (37, 174, 78)     # mid green
        high_c = (42, 224, 92)    # bright FINVIZ green
    else:
        low_c = (98, 66, 74)      # muted slate-red (near 0%)
        mid_c = (205, 62, 56)     # mid red
        high_c = (255, 62, 52)    # bright FINVIZ red

    if t < 0.5:
        return _lerp_color(low_c, mid_c, t * 2.0)
    return _lerp_color(mid_c, high_c, (t - 0.5) * 2.0)


def compute_axis_ticks(max_val: float):
    """
    Compute clean evenly spaced integer % ticks with right headroom
    so the longest bar + value label fits comfortably inside the chart frame.
    """
    # Reserve ~18% right headroom for the bar-end value text (e.g. "+23.96%")
    needed = max(1.0, max_val * 1.18)

    # Choose a nice step so we get ~5 to 7 ticks
    candidate_steps = [0.5, 1, 2, 3, 4, 5, 10, 15, 20]
    step = 5
    for s in candidate_steps:
        n_ticks = math.ceil(needed / s)
        if 4 <= n_ticks <= 7:
            step = s
            break
    else:
        step = max(1, math.ceil(needed / 6))

    x_max = math.ceil(needed / step) * step
    ticks = []
    cur = 0.0
    while cur <= x_max + 1e-6:
        ticks.append(cur)
        cur += step
    return x_max, ticks


def draw_dashed_line(draw, x1, y1, x2, y2, fill, width=2, dash=6, gap=6):
    """Draw a crisp horizontal or vertical dashed line."""
    if x1 == x2:
        y = y1
        while y < y2:
            y_end = min(y + dash, y2)
            draw.line([(x1, y), (x1, y_end)], fill=fill, width=width)
            y += dash + gap
    else:
        x = x1
        while x < x2:
            x_end = min(x + dash, x2)
            draw.line([(x, y1), (x_end, y1)], fill=fill, width=width)
            x += dash + gap


def render_ai_semi_chart(items: list, date_str: str, update_str: str, us_date_str: str, output_path: str):
    """
    Render side-by-side FINVIZ-style 1 DAY & 1 WEEK PERFORMANCE chart at 2x supersampling.
    Final output resolution: 1280 x 776 px (clean crisp PNG).
    """
    S = 2  # 2x supersampling factor for razor-sharp rounded corners & text

    # Base 1x layout dimensions
    W1 = 1280
    n_rows = len(items)
    row_pitch = 26
    bar_h = 20
    bar_radius = 4

    top_title_h = 54
    panel_title_h = 34
    chart_h = n_rows * row_pitch + 8   # top/bottom inner padding
    xaxis_h = 28
    footer_h = 34
    H1 = top_title_h + panel_title_h + chart_h + xaxis_h + footer_h

    W, H = W1 * S, H1 * S

    # Colors (FINVIZ Dark Palette)
    BG = (31, 35, 42)              # #1F232A
    HEADER_DIVIDER = (52, 58, 70)  # #343A46
    GRID_COLOR = (56, 63, 76)      # #383F4C
    TITLE_COLOR = (241, 245, 249)  # #F1F5F9
    SUBTITLE_COLOR = (226, 232, 240)
    LABEL_COLOR = (196, 204, 216)  # #C4CCD8
    TICK_COLOR = (148, 160, 178)   # #94A0B2
    VAL_COLOR = (232, 238, 245)    # #E8EEF5
    FOOTER_COLOR = (130, 142, 160)

    im = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(im)

    # Fonts (scaled by S)
    f_main_title = get_font(20 * S, bold=True)
    f_panel_title = get_font(15 * S, bold=True)
    f_label = get_font(12 * S, bold=True)
    f_val = get_font(12 * S, bold=True)
    f_tick = get_font(11 * S, bold=False)
    f_footer = get_font(10 * S, bold=False)

    # 1. Main Title Bar
    main_title = f"[{date_str}] AI & Semi Performance"
    tb = draw.textbbox((0, 0), main_title, font=f_main_title)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.text(((W - tw) // 2, (top_title_h * S - th) // 2 - 2 * S), main_title, fill=TITLE_COLOR, font=f_main_title)
    draw.line([(24 * S, top_title_h * S), (W - 24 * S, top_title_h * S)], fill=HEADER_DIVIDER, width=1 * S)

    # Panel horizontal geometry (1x coordinates)
    left_margin = 22
    panel_gap = 34
    right_margin = 26
    label_w = 104
    label_gap = 10

    avail_w = W1 - left_margin - right_margin - panel_gap
    panel_w = avail_w // 2              # ~599 px each
    plot_w = panel_w - label_w - label_gap  # ~485 px bar plot width each

    left_panel_x = left_margin
    right_panel_x = left_margin + panel_w + panel_gap

    panel_title_y = top_title_h + 6
    chart_top_y = top_title_h + panel_title_h
    chart_bot_y = chart_top_y + chart_h

    # Subtle vertical divider between Left (1D) and Right (1W) panels
    mid_x = (left_panel_x + panel_w + right_panel_x) // 2
    draw.line(
        [(mid_x * S, (panel_title_y + 2) * S), (mid_x * S, (chart_bot_y + xaxis_h - 6) * S)],
        fill=HEADER_DIVIDER, width=1 * S
    )

    def draw_panel(panel_x1: int, panel_title: str, sorted_items: list, key: str):
        plot_x1 = panel_x1 + label_w + label_gap
        plot_x2 = plot_x1 + plot_w

        # Panel Title (left-aligned directly above bar area, just like FINVIZ!)
        draw.text((plot_x1 * S, panel_title_y * S), panel_title, fill=SUBTITLE_COLOR, font=f_panel_title)

        vals = [it[key] for it in sorted_items]
        max_abs = max((abs(v) for v in vals), default=1.0)
        x_max, ticks = compute_axis_ticks(max_abs)

        # Dashed outer frame of plot area
        draw_dashed_line(draw, plot_x1 * S, chart_top_y * S, plot_x2 * S, chart_top_y * S, GRID_COLOR, width=S, dash=4 * S, gap=4 * S)
        draw_dashed_line(draw, plot_x1 * S, chart_bot_y * S, plot_x2 * S, chart_bot_y * S, GRID_COLOR, width=S, dash=4 * S, gap=4 * S)

        # Vertical dashed gridlines + X-axis tick labels
        for tk in ticks:
            frac = tk / x_max if x_max > 0 else 0.0
            tx = int(round((plot_x1 + frac * plot_w) * S))
            draw_dashed_line(draw, tx, chart_top_y * S, tx, chart_bot_y * S, GRID_COLOR, width=S, dash=4 * S, gap=4 * S)

            tk_str = f"{int(tk)}%" if float(tk).is_integer() else f"{tk:.1f}%"
            bb = draw.textbbox((0, 0), tk_str, font=f_tick)
            tk_w = bb[2] - bb[0]
            draw.text((tx - tk_w // 2, (chart_bot_y + 6) * S), tk_str, fill=TICK_COLOR, font=f_tick)

        # Draw each horizontal bar row
        for idx, it in enumerate(sorted_items):
            val = it[key]
            lbl = it["label"]

            row_center_y = chart_top_y + 4 + idx * row_pitch + row_pitch // 2
            by1 = (row_center_y - bar_h // 2) * S
            by2 = (row_center_y + bar_h // 2) * S

            # Right-aligned ticker label to the left of 0% axis
            lbb = draw.textbbox((0, 0), lbl, font=f_label)
            lw, lh = lbb[2] - lbb[0], lbb[3] - lbb[1]
            lx = (plot_x1 - label_gap) * S - lw
            ly = row_center_y * S - lh // 2 - 1 * S
            draw.text((lx, ly), lbl, fill=LABEL_COLOR, font=f_label)

            # Horizontal bar from 0% axis to |val|
            bar_len_px = (abs(val) / x_max) * plot_w if x_max > 0 else 0.0
            bar_len_px = max(bar_len_px, 4.0)  # minimum visible nub even near 0.00%
            bx1 = plot_x1 * S
            bx2 = int(round((plot_x1 + bar_len_px) * S))

            bar_color = get_finviz_bar_color(val, max_abs)
            draw.rounded_rectangle([(bx1, by1), (bx2, by2)], radius=bar_radius * S, fill=bar_color)

            # Bar-end numeric percentage label (e.g. "+11.86%", "-3.42%")
            sign = "+" if val > 0 else ""
            val_str = f"{sign}{val:.2f}%"
            vbb = draw.textbbox((0, 0), val_str, font=f_val)
            vh = vbb[3] - vbb[1]
            vx = bx2 + 6 * S
            vy = row_center_y * S - vh // 2 - 1 * S
            draw.text((vx, vy), val_str, fill=VAL_COLOR, font=f_val)

    # Sort descending independently for 1D (Left) and 1W (Right) — FINVIZ standard
    sorted_1d = sorted(items, key=lambda x: x["perf_1d"], reverse=True)
    sorted_1w = sorted(items, key=lambda x: x["perf_1w"], reverse=True)

    draw_panel(left_panel_x, "1 DAY PERFORMANCE", sorted_1d, "perf_1d")
    draw_panel(right_panel_x, "1 WEEK PERFORMANCE", sorted_1w, "perf_1w")

    # 4. Footer Bar
    foot_y = H1 - footer_h
    draw.line([(24 * S, foot_y * S), (W - 24 * S, foot_y * S)], fill=HEADER_DIVIDER, width=1 * S)
    foot_left = f"* 미국 기준일: {us_date_str}  |  1D: 전일 대비  |  1W: 5거래일 누적  |  정렬: 수익률 내림차순"
    foot_right = f"updated : {update_str} KST"

    flb = draw.textbbox((0, 0), foot_left, font=f_footer)
    frb = draw.textbbox((0, 0), foot_right, font=f_footer)
    fy_text = foot_y * S + ((footer_h * S) - (flb[3] - flb[1])) // 2 - 1 * S
    draw.text((24 * S, fy_text), foot_left, fill=FOOTER_COLOR, font=f_footer)
    draw.text((W - 24 * S - (frb[2] - frb[0]), fy_text), foot_right, fill=FOOTER_COLOR, font=f_footer)

    # Downsample 2x -> 1x with LANCZOS for crisp anti-aliased finish
    im_final = im.resize((W1, H1), Image.Resampling.LANCZOS)
    im_final.save(output_path, "PNG", optimize=True)
    print(f"[Render] Saved AI & Semi Performance chart: {output_path} ({W1}x{H1})")


# ==============================================================================
# 4. Telegram Notification
# ==============================================================================

def send_telegram_photo(image_path: str, caption: str = None):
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
            print(f"[Telegram] API returned error: {res}")
            return False
    except Exception as e:
        print(f"[Telegram] Failed to send photo: {e}")
        return False


# ==============================================================================
# 5. Main Execution Flow
# ==============================================================================

def main():
    force_run = '--force' in sys.argv
    no_telegram = '--no-telegram' in sys.argv

    if not force_run:
        is_open, reason, _ = check_us_market_open()
        if not is_open:
            print(f"[Market Holiday Guard] {reason} -> 미국 시장 휴장으로 AI & Semi Performance 발송을 건너뜁니다.")
            return
    else:
        print("[Notice] --force 옵션 감지 -> 휴장 여부와 관계없이 강제 실행합니다.")

    print(f"[AI & Semi] Fetching performance for {len(AI_SEMI_UNIVERSE)} tickers in parallel...")
    items = fetch_all_performance()
    if not items:
        print("[ERROR] No ticker data collected. Aborting.")
        sys.exit(1)

    now_kst = datetime.now(KST)
    date_str = now_kst.strftime("%Y-%m-%d")
    update_str = now_kst.strftime("%Y-%m-%d %H:%M")
    # Most common latest US market date across tickers
    us_dates = [it["last_date"] for it in items if it.get("last_date")]
    us_date_str = max(set(us_dates), key=us_dates.count) if us_dates else date_str

    img_filename = os.path.join(OUTPUT_DIR, f"AI_Semi_Performance_{date_str}.png")
    render_ai_semi_chart(items, date_str, update_str, us_date_str, img_filename)

    if no_telegram:
        print(f"[Notice] --no-telegram 옵션 감지 -> 텔레그램 발송 생략 ({img_filename})")
    else:
        caption = f"[{date_str}] AI & Semi Performance"
        send_telegram_photo(img_filename, caption=caption)


if __name__ == '__main__':
    main()
