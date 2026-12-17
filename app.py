# -*- coding: utf-8 -*-
"""
🌅 Morning Brief - 글로벌 20대 지표 · AI & Semi · Hyperliquid 통합 대시보드
Streamlit Web Application (Port 8507)
- 00 App_AI_Template 공통 디자인 및 UI/UX 표준 가이드 (01, 02, 03) 100% 준수
- KIS(한국투자증권) 공용 토큰 연동을 통한 KOSPI200 야간선물 실시간/일별 데이터 조회
- 3대 일일 리포트 통합 열람: Morning Brief / AI & Semi Performance / Hyperliquid (아침·저녁)
"""

import os
import re
import sys
import glob
import json
import time
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st

from daily_indicators import get_kis_token_status, get_krx_db_path

# Base paths
CURRENT_DIR = Path(__file__).resolve().parent
DAILY_DATA_DIR = CURRENT_DIR / "DailyData"
DAILY_DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_JSON = DAILY_DATA_DIR / "kospif_ngt_history.json"
FAVICON_PATH = CURRENT_DIR / "favicon.png"

# 1. Page Config (가이드 01 - 2: 파비콘 3단계 우선순위 준수)
st.set_page_config(
    page_title="Morning Brief",
    page_icon="🌅",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 2. Standard CSS Theme System (가이드 01, 02 준수)
CUSTOM_CSS = """
<style>
    /* 상단 고정 헤더 배경 투명화 */
    header[data-testid="stHeader"] {
        background: transparent !important;
    }

    /* 화면 상단 패딩 표준화 (2.0rem) */
    .main .block-container,
    [data-testid="stMainBlockContainer"] {
        padding-top: 2.0rem !important;
        padding-bottom: 3.5rem !important;
        max-width: 100% !important;
    }

    /* 사이드바 다크 네이비 테마 & 테두리 */
    section[data-testid="stSidebar"], [data-testid="stSidebar"] {
        background-color: #1e293b !important;
        border-right: 1px solid #334155 !important;
    }

    /* 사이드바 텍스트 Pure White 강제 */
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3 {
        color: #f8fafc !important;
        -webkit-text-fill-color: #f8fafc !important;
    }

    /* 사이드바 접기/열기 버튼 시인성 보강 */
    [data-testid="stSidebarCollapseButton"] button,
    [data-testid="stSidebarCollapsedControl"] button {
        background-color: #1e293b !important;
        border: 1.5px solid #38bdf8 !important;
        border-radius: 8px !important;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4), 0 0 6px rgba(56, 189, 248, 0.2) !important;
    }
    [data-testid="stSidebarCollapseButton"] button *,
    [data-testid="stSidebarCollapsedControl"] button * {
        color: #38bdf8 !important;
        fill: #38bdf8 !important;
    }

    /* 공통 파일 다운로드 버튼 규격 */
    div[data-testid="stDownloadButton"] > button,
    .stDownloadButton > button {
        background-color: #334155 !important;
        color: #f8fafc !important;
        border: 1px solid #475569 !important;
        border-radius: 6px !important;
        font-size: 0.875rem !important;
        font-weight: 500 !important;
        height: 38px !important;
        padding: 0 16px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        transition: all 0.2s ease-in-out !important;
    }
    div[data-testid="stDownloadButton"] > button:hover,
    .stDownloadButton > button:hover {
        background-color: #475569 !important;
        border-color: #38bdf8 !important;
        color: #ffffff !important;
        box-shadow: 0 0 10px rgba(56, 189, 248, 0.25) !important;
    }

    /* 프라이머리 버튼 (파란색 표준: 가이드 01 - 4(1)) */
    div.stButton > button[kind="primary"],
    div[data-testid="stSidebar"] button[kind="primary"],
    button[data-testid="baseButton-primary"] {
        background-color: #2563eb !important;
        border: 1px solid #1d4ed8 !important;
        color: #ffffff !important;
        font-weight: 600 !important;
        border-radius: 6px !important;
        box-shadow: 0 2px 4px rgba(37, 99, 235, 0.2) !important;
    }
    div.stButton > button[kind="primary"]:hover,
    div[data-testid="stSidebar"] button[kind="primary"]:hover,
    button[data-testid="baseButton-primary"]:hover {
        background-color: #1d4ed8 !important;
        border-color: #38bdf8 !important;
        color: #ffffff !important;
    }

    /* 세컨더리 버튼 (가이드 02 - 5 Type A) */
    div.stButton > button[kind="secondary"],
    div[data-testid="stSidebar"] button[kind="secondary"],
    button[data-testid="baseButton-secondary"] {
        background-color: #334155 !important;
        border: 1px solid #475569 !important;
        color: #f8fafc !important;
        font-weight: 600 !important;
        border-radius: 6px !important;
    }
    div.stButton > button[kind="secondary"]:hover,
    div[data-testid="stSidebar"] button[kind="secondary"]:hover,
    button[data-testid="baseButton-secondary"]:hover {
        background-color: #475569 !important;
        border-color: #94a3b8 !important;
        color: #ffffff !important;
    }

    /* 지표 메트릭 카드 스타일 */
    .metric-card {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 16px;
        margin-bottom: 12px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
    }
    .metric-title {
        color: #94a3b8;
        font-size: 0.85rem;
        font-weight: 600;
        margin-bottom: 4px;
    }
    .metric-val {
        font-size: 1.5rem;
        font-weight: 700;
        color: #f8fafc;
    }
    .metric-change-up {
        color: #f43f5e;
        font-size: 0.9rem;
        font-weight: 600;
    }
    .metric-change-down {
        color: #38bdf8;
        font-size: 0.9rem;
        font-weight: 600;
    }

    /* 리포트 상태 배지 칩 */
    .status-chip-ok {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        background-color: rgba(16, 185, 129, 0.15);
        border: 1px solid rgba(16, 185, 129, 0.45);
        color: #34d399;
        font-size: 0.74rem;
        font-weight: 600;
        margin: 2px 3px 2px 0;
    }
    .status-chip-none {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        background-color: rgba(148, 163, 184, 0.12);
        border: 1px solid rgba(148, 163, 184, 0.3);
        color: #94a3b8;
        font-size: 0.74rem;
        font-weight: 500;
        margin: 2px 3px 2px 0;
    }

    /* 탭 헤더 스타일링 */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        flex-wrap: wrap;
    }
    .stTabs [data-baseweb="tab"] {
        height: 44px;
        border-radius: 8px 8px 0px 0px;
        background-color: #1e293b;
        color: #94a3b8;
        font-weight: 600;
        padding: 0 18px;
    }
    .stTabs [aria-selected="true"] {
        background-color: #3b82f6 !important;
        color: #ffffff !important;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# Plotly Chart Theme Constants (가이드 03 준수)
STANDARD_CHART_THEME = {
    'paper_bgcolor': '#1E293B',    # Slate-800 (외곽 카드 배경)
    'plot_bgcolor': '#0F172A',     # Slate-900 (내부 딥 블랙 플롯)
    'text_main': '#F8FAFC',        # 타이틀/헤더 텍스트 (순백색)
    'text_body': '#E2E8F0',        # 본문 및 축 라벨
    'text_muted': '#CBD5E1',       # 눈금 수치 (Slate-300)
    'grid_color': '#334155',       # 그리드 격자선
    'border_color': '#475569',     # 축 기준선
    'legend_bg': 'rgba(30, 41, 59, 0.85)',
    'legend_border': '#334155',
    'hover_bg': 'rgba(15, 23, 42, 0.9)',
    'hover_border': '#334155'
}


# ---------------------------------------------------------
# Data Scanners for All 3 Reports
# ---------------------------------------------------------

def scan_all_reports():
    """
    Scan DailyData for all 3 report families:
      - morning_brief: MorningBrief_YYYY-MM-DD.png (overrides legacy BeforeSunrise_YYYY-MM-DD.png)
      - ai_semi:       AI_Semi_Performance_YYYY-MM-DD.png
      - hl_morning:    Hyperliquid_YYYY-MM-DD.png
      - hl_evening:    Hyperliquid_YYYY-MM-DD_1900.png
    Returns dict of date->path maps and unified sorted date list (newest first).
    """
    morning_brief = {}
    ai_semi = {}
    hl_morning = {}
    hl_evening = {}

    re_legacy = re.compile(r"^BeforeSunrise_(\d{4}-\d{2}-\d{2})$")
    re_mb = re.compile(r"^MorningBrief_(\d{4}-\d{2}-\d{2})$")
    re_ai = re.compile(r"^AI_Semi_Performance_(\d{4}-\d{2}-\d{2})$")
    re_hl_am = re.compile(r"^Hyperliquid_(\d{4}-\d{2}-\d{2})$")
    re_hl_pm = re.compile(r"^Hyperliquid_(\d{4}-\d{2}-\d{2})_1900$")

    all_pngs = glob.glob(str(DAILY_DATA_DIR / "*.png"))

    # Pass 1: legacy BeforeSunrise first so MorningBrief overrides on same date
    for p in all_pngs:
        stem = Path(p).stem
        m = re_legacy.match(stem)
        if m:
            morning_brief[m.group(1)] = p

    # Pass 2: current report families
    for p in all_pngs:
        stem = Path(p).stem
        if (m := re_mb.match(stem)):
            morning_brief[m.group(1)] = p
        elif (m := re_ai.match(stem)):
            ai_semi[m.group(1)] = p
        elif (m := re_hl_am.match(stem)):
            hl_morning[m.group(1)] = p
        elif (m := re_hl_pm.match(stem)):
            hl_evening[m.group(1)] = p

    all_dates = sorted(
        set(morning_brief.keys()) | set(ai_semi.keys()) | set(hl_morning.keys()) | set(hl_evening.keys()),
        reverse=True
    )

    return {
        "morning_brief": morning_brief,
        "ai_semi": ai_semi,
        "hl_morning": hl_morning,
        "hl_evening": hl_evening,
        "all_dates": all_dates,
    }


def get_latest_entry(report_map: dict):
    """Return (latest_date, path) from a date->path dict, or (None, None)."""
    if not report_map:
        return None, None
    latest_d = max(report_map.keys())
    return latest_d, report_map[latest_d]


def load_kospi_night_history():
    """Load KOSPI200 night futures finalized history from Central SQLite DB (fallback: JSON)."""
    db_path = get_krx_db_path()
    if db_path and db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            cur = conn.execute(
                "SELECT trade_date AS date, close AS price FROM kospi200_night_futures "
                "WHERE is_final = 1 ORDER BY trade_date ASC"
            )
            rows = cur.fetchall()
            if not rows:
                cur = conn.execute(
                    "SELECT trade_date AS date, close AS price FROM kospi200_night_futures "
                    "ORDER BY trade_date ASC"
                )
                rows = cur.fetchall()
            conn.close()
            if rows:
                df = pd.DataFrame(rows, columns=["date", "price"])
                df["date"] = pd.to_datetime(df["date"])
                df = df.sort_values("date")
                return df
        except Exception:
            pass

    if not HISTORY_JSON.exists():
        return pd.DataFrame()
    try:
        with open(HISTORY_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            df = pd.DataFrame(data)
            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"])
                df = df.sort_values("date")
            return df
    except Exception as e:
        st.warning(f"야간선물 이력 로드 실패: {e}")
    return pd.DataFrame()


def _get_python_bin():
    if os.path.exists("/home/ubuntu/venv_apps/bin/python3"):
        return "/home/ubuntu/venv_apps/bin/python3"
    return sys.executable


def run_report_scripts(target_choice: str, send_telegram: bool = False):
    """Execute selected report script(s) in force mode."""
    py_bin = _get_python_bin()
    extra = ["--force"] if send_telegram else ["--force", "--no-telegram"]

    jobs = []
    if target_choice == "전체 (3종)":
        jobs = [
            ("Morning Brief", [py_bin, str(CURRENT_DIR / "daily_indicators.py")] + extra),
            ("AI & Semi Performance", [py_bin, str(CURRENT_DIR / "ai_semi_performance.py")] + extra),
            ("Hyperliquid", [py_bin, str(CURRENT_DIR / "hyperliquid_daily.py")] + extra),
        ]
    elif target_choice == "Morning Brief":
        jobs = [("Morning Brief", [py_bin, str(CURRENT_DIR / "daily_indicators.py")] + extra)]
    elif target_choice == "AI & Semi Performance":
        jobs = [("AI & Semi Performance", [py_bin, str(CURRENT_DIR / "ai_semi_performance.py")] + extra)]
    elif target_choice == "Hyperliquid (아침판)":
        now_wd = datetime.now().weekday()
        m_arg = "weekend" if now_wd == 0 else "weekday"
        jobs = [("Hyperliquid (아침판)", [py_bin, str(CURRENT_DIR / "hyperliquid_daily.py"), "--mode", m_arg] + extra)]
    elif target_choice == "Hyperliquid (19:00 저녁판)":
        jobs = [("Hyperliquid (저녁판)", [py_bin, str(CURRENT_DIR / "hyperliquid_daily.py"), "--mode", "evening"] + extra)]

    errors = []
    for label, cmd in jobs:
        res = subprocess.run(cmd, cwd=str(CURRENT_DIR), capture_output=True, text=True)
        if res.returncode != 0:
            errors.append(f"[{label}] {(res.stderr or res.stdout)[-400:]}")
    return len(errors) == 0, "\n".join(errors)


def render_image_card(img_path: str, caption: str, download_name: str, key_suffix: str):
    """Render report PNG cleanly with full-width download button."""
    st.image(img_path, use_container_width=True, caption=caption)
    with open(img_path, "rb") as file:
        st.download_button(
            label=f"📥 원본 이미지 다운로드 ({download_name})",
            data=file,
            file_name=download_name,
            mime="image/png",
            use_container_width=True,
            key=f"dl_{key_suffix}"
        )


# Scan all reports once per render
reports = scan_all_reports()
all_dates = reports["all_dates"]
today_str = datetime.now().strftime("%Y-%m-%d")

# ---------------------------------------------------------
# 3. Sidebar (가이드 02: 단일 블록 & 표준 헤더 카드 적용)
# ---------------------------------------------------------
with st.sidebar:
    # (1) 최상단 표준 헤더 카드
    st.markdown(
        """
        <div style='padding: 2px 0 12px 0;'>
            <div style='font-size: 1.25rem; font-weight: 700; color: #f8fafc; letter-spacing: -0.01em; display: flex; align-items: center; gap: 8px;'>
                <span>🌅</span> Morning Brief
            </div>
            <div style='font-size: 0.80rem; color: #94a3b8; margin-top: 4px; line-height: 1.45;'>
                Morning Brief · AI &amp; Semi · Hyperliquid<br>통합 글로벌 마켓 리포트 대시보드
            </div>
        </div>
        <hr style='border: 0; height: 1px; background-color: #334155; margin: 10px 0 16px 0;'>
        """,
        unsafe_allow_html=True
    )

    # (2) Dynamic Unified KIS Badge Card
    token_status = get_kis_token_status()
    if token_status.get("connected"):
        iss_date = token_status.get("issued_at", "").split()[0] if token_status.get("issued_at") else today_str
        exp_time = token_status.get("expires_at", "").split()[1] if " " in token_status.get("expires_at", "") else ""
        sub_text = f"🔑 공용 토큰 정상 활성 (만료: {exp_time})" if exp_time else "🔑 공용 토큰 정상 활성"
        badge_html = f"""
        <div style="background-color: #1e293b; padding: 12px; border-radius: 8px; border: 1px solid #334155; margin-bottom: 16px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <span style="color: #10b981; font-weight: 600; font-size: 0.88rem;">🟢 KIS 공용 토큰 연동</span>
                <span style="color: #94a3b8; font-size: 0.78rem;">{iss_date}</span>
            </div>
            <div style="color: #38bdf8; font-size: 0.82rem; display: flex; align-items: center; gap: 4px;">
                {sub_text}
            </div>
        </div>
        """
    else:
        badge_html = f"""
        <div style="background-color: #1e293b; padding: 12px; border-radius: 8px; border: 1px solid #ef4444; margin-bottom: 16px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <span style="color: #ef4444; font-weight: 600; font-size: 0.88rem;">🔴 KIS 공용 토큰 미연결</span>
                <span style="color: #94a3b8; font-size: 0.78rem;">{today_str}</span>
            </div>
            <div style="color: #fca5a5; font-size: 0.82rem; display: flex; align-items: center; gap: 4px;">
                ⚠️ 공용 토큰 파일(kis_token.json) 확인 필요
            </div>
        </div>
        """
    st.markdown(badge_html, unsafe_allow_html=True)

    # (3) 통합 리포트 일자 선택
    st.markdown(
        "<div style='font-size: 0.95rem; font-weight: 700; color: #e2e8f0; margin-bottom: 6px;'>📅 리포트 일자 선택</div>",
        unsafe_allow_html=True
    )
    selected_date = None
    if all_dates:
        selected_date = st.selectbox(
            "리포트 일자",
            options=all_dates,
            index=0,
            label_visibility="collapsed",
            help="선택한 날짜의 Morning Brief, AI & Semi Performance, Hyperliquid 리포트를 함께 조회합니다."
        )
        # Compact availability chips for selected date
        has_mb = selected_date in reports["morning_brief"]
        has_ai = selected_date in reports["ai_semi"]
        has_hl_am = selected_date in reports["hl_morning"]
        has_hl_pm = selected_date in reports["hl_evening"]
        chips_html = (
            f"<div style='margin-top: 6px;'>"
            f"<span class='{'status-chip-ok' if has_mb else 'status-chip-none'}'>{'✓' if has_mb else '·'} Morning Brief</span>"
            f"<span class='{'status-chip-ok' if has_ai else 'status-chip-none'}'>{'✓' if has_ai else '·'} AI &amp; Semi</span>"
            f"<span class='{'status-chip-ok' if has_hl_am else 'status-chip-none'}'>{'✓' if has_hl_am else '·'} HL 07:05</span>"
            f"<span class='{'status-chip-ok' if has_hl_pm else 'status-chip-none'}'>{'✓' if has_hl_pm else '·'} HL 19:00</span>"
            f"</div>"
        )
        st.markdown(chips_html, unsafe_allow_html=True)
    else:
        st.info("아직 생성된 일일 리포트 이미지가 없습니다.")

    # (4) 구분선 & 수동 업데이트 컨트롤
    st.markdown("<hr style='border: 0; height: 1px; background-color: #334155; margin: 16px 0 12px 0;'>", unsafe_allow_html=True)
    st.markdown(
        "<div style='font-size: 0.88rem; font-weight: 700; color: #cbd5e1; margin-bottom: 6px;'>⚡ 실시간 수동 업데이트</div>",
        unsafe_allow_html=True
    )
    update_target = st.selectbox(
        "업데이트 대상",
        options=[
            "전체 (3종)",
            "Morning Brief",
            "AI & Semi Performance",
            "Hyperliquid (아침판)",
            "Hyperliquid (19:00 저녁판)",
        ],
        index=0,
        label_visibility="collapsed",
    )
    send_tg_opt = st.checkbox("텔레그램 동시 발송", value=False, help="체크하면 이미지 갱신과 함께 텔레그램으로도 즉시 발송합니다.")

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("🔄 Update", use_container_width=True, help="선택한 리포트를 실시간으로 재수집·생성합니다."):
            with st.spinner(f"{update_target} 데이터 수집 및 차트 생성 중..."):
                ok, err_msg = run_report_scripts(update_target, send_telegram=send_tg_opt)
                if ok:
                    msg = f"{update_target} 갱신" + (" 및 텔레그램 발송 완료!" if send_tg_opt else " 완료!")
                    st.toast(msg, icon="✅")
                    time.sleep(1)
                    st.rerun()
                else:
                    st.error("데이터 수집 중 오류가 발생했습니다.")
                    if err_msg:
                        st.code(err_msg)

    with col_btn2:
        if st.button("🔍 조회", type="primary", use_container_width=True, help="선택한 일자의 대시보드를 새로고침합니다."):
            st.rerun()

    # (5) 자동 발송 스케줄 안내 카드 (3대 리포트 최신화)
    st.markdown("<hr style='border: 0; height: 1px; background-color: #334155; margin: 16px 0;'>", unsafe_allow_html=True)
    st.markdown(
        """
        <div style="background-color: #0f172a; padding: 12px; border-radius: 8px; border: 1px solid #334155; margin-bottom: 12px;">
            <div style="font-size: 0.85rem; font-weight: 700; color: #38bdf8; margin-bottom: 6px;">
                ⏰ 텔레그램 자동 발송 스케줄
            </div>
            <div style="font-size: 0.77rem; color: #94a3b8; line-height: 1.55;">
                • <b>06:05 (화~토)</b> : Morning Brief + AI &amp; Semi<br>
                • <b>07:05 (월~금)</b> : Hyperliquid 아침판 (월=주말판)<br>
                • <b>19:00 (월~금)</b> : Hyperliquid 저녁판 (15:30→19:00)<br>
                • <b>휴장 감지</b> : 미국·한국 공휴일 자동 스킵<br>
                <span style="color: #10b981;">• 오라클 앱 서버(168.110.38.90) 크론 가동 중</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


# ---------------------------------------------------------
# 4. Main Content View (가이드 01 - 3: 메인 타이틀 H1 표준)
# ---------------------------------------------------------
st.markdown(
    """
    <div style='text-align: center; padding-top: 0.5rem;'>
        <h1 style='color: #8AB4F8; font-size: 2.0rem; font-weight: 800; margin-bottom: 6px;'>🌅 Morning Brief</h1>
        <p style='color: #94a3b8; font-size: 0.95rem; margin-bottom: 16px;'>글로벌 20대 핵심 지표 · AI &amp; Semi Performance · Hyperliquid 반도체 프리마켓 통합 브리핑</p>
        <hr style='border: 0; height: 1px; background-color: #334155; margin: 16px 0 24px 0;'>
    </div>
    """,
    unsafe_allow_html=True
)

# Load history
df_ngt = load_kospi_night_history()

# Header Metric Cards
if not df_ngt.empty:
    latest_row = df_ngt.iloc[-1]
    prev_row = df_ngt.iloc[-2] if len(df_ngt) >= 2 else latest_row
    ngt_p = latest_row["price"]
    prev_p = prev_row["price"]
    diff = ngt_p - prev_p
    diff_pct = (diff / prev_p * 100) if prev_p else 0

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">KOSPI200 야간 선물 종가</div>
                <div class="metric-val">{ngt_p:.2f}</div>
                <div class="{'metric-change-up' if diff >= 0 else 'metric-change-down'}">
                    {'▲' if diff >= 0 else '▼'} {abs(diff):.2f} ({diff_pct:+.2f}%)
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )
    with col2:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">야간 선물 5일 최고가</div>
                <div class="metric-val">{df_ngt['price'].tail(5).max():.2f}</div>
                <div style="color: #94a3b8; font-size: 0.85rem;">최근 5거래일 범위</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    with col3:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">야간 선물 5일 최저가</div>
                <div class="metric-val">{df_ngt['price'].tail(5).min():.2f}</div>
                <div style="color: #94a3b8; font-size: 0.85rem;">최근 5거래일 범위</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    with col4:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-title">조회 기준일</div>
                <div class="metric-val" style="font-size: 1.2rem; padding-top: 4px;">{selected_date or today_str}</div>
                <div style="color: #10b981; font-size: 0.85rem;">🟢 3대 리포트 통합 연동</div>
            </div>
            """,
            unsafe_allow_html=True
        )

# 5 Integrated Tabs
tab_mb, tab_ai, tab_hl, tab_ngt, tab_guide = st.tabs([
    "📋 Morning Brief",
    "📊 AI & Semi Performance",
    "⚡ Hyperliquid (SMSN·SKHX)",
    "🌙 KOSPI200 야간 선물 60일 추이",
    "ℹ️ 리포트 & 지표 구성 가이드"
])

# ---------------------------------------------------------
# Tab 1: Morning Brief
# ---------------------------------------------------------
with tab_mb:
    mb_path = reports["morning_brief"].get(selected_date) if selected_date else None
    disp_date = selected_date
    fallback_note = None
    if not mb_path:
        latest_d, latest_p = get_latest_entry(reports["morning_brief"])
        if latest_p:
            mb_path = latest_p
            disp_date = latest_d
            fallback_note = f"선택하신 **{selected_date}**에는 Morning Brief가 없어 가장 최근 발송본(**{latest_d}**)을 표시합니다."

    st.markdown(
        f"<div style='font-size: 1.20rem; font-weight: 700; color: #8AB4F8; margin: 18px 0 10px 0; display: flex; align-items: center; gap: 8px;'>"
        f"<span>📋</span> [{disp_date or today_str}] Morning Brief (글로벌 20대 핵심 지표)"
        f"</div>",
        unsafe_allow_html=True
    )
    if fallback_note:
        st.info(fallback_note)

    if mb_path and os.path.exists(mb_path):
        render_image_card(
            mb_path,
            caption=f"[{disp_date}] Morning Brief",
            download_name=f"MorningBrief_{disp_date}.png",
            key_suffix=f"mb_{disp_date}"
        )
    else:
        st.warning("생성된 Morning Brief 리포트 이미지가 없습니다. 사이드바에서 [🔄 Update] 버튼을 눌러 생성해 주세요.")

# ---------------------------------------------------------
# Tab 2: AI & Semi Performance
# ---------------------------------------------------------
with tab_ai:
    ai_path = reports["ai_semi"].get(selected_date) if selected_date else None
    disp_date = selected_date
    fallback_note = None
    if not ai_path:
        latest_d, latest_p = get_latest_entry(reports["ai_semi"])
        if latest_p:
            ai_path = latest_p
            disp_date = latest_d
            fallback_note = f"선택하신 **{selected_date}**에는 AI & Semi Performance 차트가 없어 가장 최근 발송본(**{latest_d}**)을 표시합니다."

    st.markdown(
        f"<div style='font-size: 1.20rem; font-weight: 700; color: #8AB4F8; margin: 18px 0 10px 0; display: flex; align-items: center; gap: 8px;'>"
        f"<span>📊</span> [{disp_date or today_str}] AI &amp; Semi Performance (1D · 1W)"
        f"</div>",
        unsafe_allow_html=True
    )
    if fallback_note:
        st.info(fallback_note)

    if ai_path and os.path.exists(ai_path):
        render_image_card(
            ai_path,
            caption=f"[{disp_date}] AI & Semi Performance (24개 AI·반도체 종목)",
            download_name=f"AI_Semi_Performance_{disp_date}.png",
            key_suffix=f"ai_{disp_date}"
        )
    else:
        st.warning("생성된 AI & Semi Performance 차트가 없습니다. 사이드바에서 대상을 'AI & Semi Performance'로 선택 후 [🔄 Update]를 눌러 생성해 주세요.")

# ---------------------------------------------------------
# Tab 3: Hyperliquid (Morning 07:05 & Evening 19:00)
# ---------------------------------------------------------
with tab_hl:
    hl_am_path = reports["hl_morning"].get(selected_date) if selected_date else None
    hl_pm_path = reports["hl_evening"].get(selected_date) if selected_date else None
    disp_date = selected_date
    fallback_note = None

    if not hl_am_path and not hl_pm_path:
        # Fallback to latest available date that has either morning or evening Hyperliquid report
        hl_all_dates = sorted(set(reports["hl_morning"].keys()) | set(reports["hl_evening"].keys()), reverse=True)
        if hl_all_dates:
            disp_date = hl_all_dates[0]
            hl_am_path = reports["hl_morning"].get(disp_date)
            hl_pm_path = reports["hl_evening"].get(disp_date)
            fallback_note = f"선택하신 **{selected_date}**에는 Hyperliquid 리포트가 없어 가장 최근 발송본(**{disp_date}**)을 표시합니다."

    st.markdown(
        f"<div style='font-size: 1.20rem; font-weight: 700; color: #8AB4F8; margin: 18px 0 10px 0; display: flex; align-items: center; gap: 8px;'>"
        f"<span>⚡</span> [{disp_date or today_str}] Hyperliquid 거래 가격 동향 (SMSN · SKHX)"
        f"</div>",
        unsafe_allow_html=True
    )
    if fallback_note:
        st.info(fallback_note)

    if hl_am_path and hl_pm_path and os.path.exists(hl_am_path) and os.path.exists(hl_pm_path):
        c_am, c_pm = st.columns(2, gap="large")
        with c_am:
            st.markdown(
                "<div style='font-size: 0.98rem; font-weight: 700; color: #f8fafc; margin-bottom: 8px;'>"
                "🌅 아침 리포트 (07:05 발송 · 개장 전 체크)</div>",
                unsafe_allow_html=True
            )
            render_image_card(
                hl_am_path,
                caption=f"[{disp_date}] Hyperliquid 아침판 (07:00 기준)",
                download_name=f"Hyperliquid_{disp_date}.png",
                key_suffix=f"hl_am_{disp_date}"
            )
        with c_pm:
            st.markdown(
                "<div style='font-size: 0.98rem; font-weight: 700; color: #f8fafc; margin-bottom: 8px;'>"
                "🌆 저녁 리포트 (19:00 발송 · 애프터장 체크)</div>",
                unsafe_allow_html=True
            )
            render_image_card(
                hl_pm_path,
                caption=f"[{disp_date}] Hyperliquid 저녁판 (15:30 → 19:00)",
                download_name=f"Hyperliquid_{disp_date}_1900.png",
                key_suffix=f"hl_pm_{disp_date}"
            )
    elif hl_am_path and os.path.exists(hl_am_path):
        st.markdown(
            "<div style='font-size: 0.98rem; font-weight: 700; color: #f8fafc; margin-bottom: 8px;'>"
            "🌅 아침 리포트 (07:05 발송 · 개장 전 체크)</div>",
            unsafe_allow_html=True
        )
        col_left, _ = st.columns([1.4, 0.6])
        with col_left:
            render_image_card(
                hl_am_path,
                caption=f"[{disp_date}] Hyperliquid 아침판 (07:00 기준)",
                download_name=f"Hyperliquid_{disp_date}.png",
                key_suffix=f"hl_am_only_{disp_date}"
            )
    elif hl_pm_path and os.path.exists(hl_pm_path):
        st.markdown(
            "<div style='font-size: 0.98rem; font-weight: 700; color: #f8fafc; margin-bottom: 8px;'>"
            "🌆 저녁 리포트 (19:00 발송 · 애프터장 체크)</div>",
            unsafe_allow_html=True
        )
        col_left, _ = st.columns([1.4, 0.6])
        with col_left:
            render_image_card(
                hl_pm_path,
                caption=f"[{disp_date}] Hyperliquid 저녁판 (15:30 → 19:00)",
                download_name=f"Hyperliquid_{disp_date}_1900.png",
                key_suffix=f"hl_pm_only_{disp_date}"
            )
    else:
        st.warning("생성된 Hyperliquid 리포트 이미지가 없습니다. 사이드바에서 대상을 선택 후 [🔄 Update]를 눌러 생성해 주세요.")

# ---------------------------------------------------------
# Tab 4: KOSPI200 Night Futures 60-Day Trend
# ---------------------------------------------------------
with tab_ngt:
    st.markdown(
        "<div style='font-size: 1.20rem; font-weight: 700; color: #8AB4F8; margin: 18px 0 10px 0; display: flex; align-items: center; gap: 8px;'>"
        "<span>🌙</span> KOSPI200 야간 선물 일별 종가 추이 (최근 60거래일)"
        "</div>",
        unsafe_allow_html=True
    )

    if not df_ngt.empty:
        try:
            import plotly.graph_objects as go
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=df_ngt["date"],
                y=df_ngt["price"],
                mode="lines+markers",
                name="야간선물 종가",
                line=dict(color="#38BDF8", width=2.5),
                marker=dict(size=5, color="#818CF8"),
                hovertemplate="날짜: %{x|%Y-%m-%d}<br>종가: %{y:.2f} pt<extra></extra>"
            ))

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor=STANDARD_CHART_THEME['paper_bgcolor'],
                plot_bgcolor=STANDARD_CHART_THEME['plot_bgcolor'],
                title=dict(
                    text="<b>KOSPI200 Night Futures Trend</b>",
                    font=dict(color=STANDARD_CHART_THEME['text_main'], size=15),
                    x=0.5,
                    xanchor="center"
                ),
                hovermode="x unified",
                hoverlabel=dict(
                    bgcolor=STANDARD_CHART_THEME['hover_bg'],
                    bordercolor=STANDARD_CHART_THEME['hover_border'],
                    font=dict(color="#FFFFFF", size=12)
                ),
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="center",
                    x=0.5,
                    bgcolor=STANDARD_CHART_THEME['legend_bg'],
                    bordercolor=STANDARD_CHART_THEME['legend_border'],
                    borderwidth=1,
                    font=dict(color=STANDARD_CHART_THEME['text_main'], size=11)
                ),
                margin=dict(l=40, r=40, t=75, b=40),
                height=460
            )

            fig.update_xaxes(
                gridcolor=STANDARD_CHART_THEME['grid_color'],
                linecolor=STANDARD_CHART_THEME['border_color'],
                tickfont=dict(color=STANDARD_CHART_THEME['text_muted'], size=11)
            )
            fig.update_yaxes(
                gridcolor=STANDARD_CHART_THEME['grid_color'],
                linecolor=STANDARD_CHART_THEME['border_color'],
                tickfont=dict(color=STANDARD_CHART_THEME['text_muted'], size=11)
            )

            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.warning(f"Plotly 렌더링 대체: {e}")
            chart_df = df_ngt.set_index("date")[["price"]]
            st.line_chart(chart_df, height=400)

        st.markdown(
            "<div style='font-size: 1.00rem; font-weight: 600; color: #E2E8F0; margin: 14px 0 6px 0; display: flex; align-items: center; gap: 6px;'>"
            "<span>📅</span> 야간 선물 일별 데이터 테이블"
            "</div>",
            unsafe_allow_html=True
        )
        with st.expander("📋 일별 데이터 테이블 상세 보기 (펼치기)", expanded=False):
            disp_df = df_ngt.sort_values("date", ascending=False).copy()
            disp_df["date"] = disp_df["date"].dt.strftime("%Y-%m-%d")
            disp_df.columns = ["거래일자", "야간선물 종가 (pt)"]
            st.dataframe(disp_df, use_container_width=True, hide_index=True)
    else:
        st.info("야간 선물 누적 이력 데이터(kospif_ngt_history.json)가 아직 없습니다.")

# ---------------------------------------------------------
# Tab 5: Report & Indicator Guide
# ---------------------------------------------------------
with tab_guide:
    st.markdown(
        "<div style='font-size: 1.20rem; font-weight: 700; color: #8AB4F8; margin: 18px 0 10px 0; display: flex; align-items: center; gap: 8px;'>"
        "<span>🌐</span> 3대 통합 리포트 구성 및 모니터링 목적"
        "</div>",
        unsafe_allow_html=True
    )

    g1, g2 = st.columns(2, gap="large")
    with g1:
        st.markdown(
            """
            #### 1. 📋 Morning Brief (화~토 06:05)
            매일 아침 한국 증시 개장 전 글로벌 매크로·반도체·야간선물 20대 핵심 지표를 점검합니다.

            1. **01. 미국 S&P 500 지수 (`^GSPC`)** - 미국 대형주 500개 벤치마크
            2. **02. 미국 나스닥 지수 (`^IXIC`)** - 글로벌 기술주 및 성장주 흐름
            3. **03. 미국 국채 10년물 금리 (`^TNX`)** - 무위험 금리 및 밸류에이션 기준
            4. **04. 미국 달러 지수 (`DX-Y.NYB`)** - 달러화 강세/약세 척도
            5. **05. USD/KRW 원/달러 환율 (`KRW=X`)** - 외국인 수급 핵심 선행 지표
            6. **06. CBOE VIX 변동성 지수 (`^VIX`)** - 월가 공포 지수
            7. **07. CNN Fear & Greed Index** - 시장 참여자 심리 지표
            8. **08. WTI 원유 선물 (`CL=F`)** - 에너지 원가 및 인플레이션 압력
            9. **09. 금 선물 (`GC=F`)** - 안전 자산 선호 및 지정학적 리스크
            10. **10. 비트코인 (`BTC-USD`)** - 글로벌 유동성 및 위험 자산 선호도
            11. **11. 필라델피아 반도체 지수 (`^SOX`)** - 반도체 섹터 최우선 벤치마크
            12. **12. 엔비디아 (`NVDA`)** - AI 반도체 대장주
            13. **13. 마이크론 (`MU`)** - 글로벌 메모리(DRAM/NAND) 벤치마크
            14. **14. 샌디스크 (`SNDK`)** - 플래시 메모리 섹터 지표
            15. **15. 앤트로픽 (`ANT`)** - 생성형 AI 대표주
            16. **16. EWY (MSCI South Korea ETF)** - 미국 상장 한국물 대표 ETF
            17. **17. SKHY (SK하이닉스 ADR)** - 미국 거래 SK하이닉스 ADR
            18. **18. SKHYNIX-USDC (`xyz:SKHX`)** - Hyperliquid 24시간 SK하이닉스 선물
            19. **19. SAMSUNG-USDC (`xyz:SMSN`)** - Hyperliquid 24시간 삼성전자 선물
            20. **20. KOSPI200 야간 선물 지수** - 한국 증시 시초가 갭 직접 선행 지표
            """
        )

    with g2:
        st.markdown(
            """
            #### 2. 📊 AI & Semi Performance (화~토 06:05)
            AI·반도체 핵심 **24개 종목**(개별주 13 · ADR 1 · ETF 10)의 **일간(1D) 및 주간(1W, 5거래일) 수익률**을 FINVIZ 스타일 좌·우 2단 차트로 비교합니다.
            - **개별주 (13)**: `ANT`, `NVDA`, `META`, `MU`, `SNDK`, `INTC`, `AMD`, `CRWD`, `PLTR`, `ORCL`, `AVGO`, `NBIS`, `CRWV`
            - **ADR (1)**: `SKHY (ADR)`
            - **ETF (10)**: `SOXX`, `SMH`, `DRAM`, `CCML`, `AIQ`, `BAI`, `CHAT`, `ARTY`, `ROBT`, `BOTZ`
            - 배당락·분배락·액면분할 왜곡 자동 보정(Corporate Action Guard) 적용

            ---

            #### 3. ⚡ Hyperliquid 거래 가격 동향 (월~금 07:05 / 19:00)
            24시간 거래되는 Hyperliquid 합성 무기한 선물(`xyz:SMSN`, `xyz:SKHX`)을 원화 환산(`KRW=X`)하여 삼성전자·SK하이닉스 KRX 정규장 종가 대비 괴리율과 변동폭을 추적합니다.
            - **07:05 아침 평일판 (화~금)**: `전일 15:30 ➔ 오늘 07:00` 야간 모멘텀 및 시초가 갭 진단
            - **07:05 아침 주말판 (월요일)**: `금 15:30 ➔ 토 06:00 ➔ 월 07:00` 주말 63시간 누적 변동 진단
            - **19:00 저녁판 (월~금)**: `오늘 15:30 ➔ 오늘 19:00` 애프터마켓 마감 1시간 전 가격 동향 체크
            """
        )

# 5. Legal Disclaimer Footer (가이드 01 - 5(2) 준수)
st.markdown("<hr style='border: 0; height: 1px; background-color: #334155; margin: 30px 0 10px 0;'>", unsafe_allow_html=True)
st.markdown(
    "<div style='text-align: center; color: #64748b; font-size: 0.8rem; margin-top: 8px; margin-bottom: 24px; line-height: 1.6;'>"
    "⚠️ 본 서비스에서 제공하는 모든 정보는 투자 참고용이며, 투자의 최종 결정과 책임은 투자자 본인에게 있습니다."
    "</div>",
    unsafe_allow_html=True
)
