# -*- coding: utf-8 -*-
"""
BeforeSunrise Deploy & Sync to Oracle Cloud App Server (168.110.38.90, Port 8507)
Packages BeforeSunrise files (including .env), deploys to /home/ubuntu/apps/07_BeforeSunrise,
ensures dependencies in shared venv_apps, and configures Crontab.
"""

import os
import sys
import tarfile
import subprocess
import tempfile
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
ROOT_DIR = CURRENT_DIR.parent
KEY_FILE = ROOT_DIR / "00 API Key" / "ssh-key-2026-10-24.key"
HOST_IP = "168.110.38.90"  # Oracle Cloud App Integration Server (investingapps, Port 8507)
USER = "ubuntu"
REMOTE_DIR = "/home/ubuntu/apps/07_BeforeSunrise"

EXCLUDE_NAMES = {
    ".git", "__pycache__", "execution.log", "hyperliquid_execution.log", "app.log", "*.log",
    "venv", ".venv", "env", ".vscode", "candle_images",
    "page_source.html", "api_response.json", "update_script.py"
}

def tar_filter(tarinfo):
    parts = Path(tarinfo.name).parts
    if any(x in EXCLUDE_NAMES for x in parts):
        return None
    # Skip temporary excel lock files, .xlsx, or test images
    basename = os.path.basename(tarinfo.name)
    if basename.startswith("~$") or basename.endswith(".xlsx"):
        return None
    if tarinfo.issym():
        return None
    return tarinfo

def run_ssh(cmd_str):
    ssh_cmd = [
        "ssh", "-i", str(KEY_FILE),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=15",
        f"{USER}@{HOST_IP}",
        cmd_str
    ]
    return subprocess.run(ssh_cmd, text=True, capture_output=True, encoding='utf-8', errors='replace')

def run_scp(local_file, remote_dest):
    scp_cmd = [
        "scp", "-i", str(KEY_FILE),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=15",
        str(local_file),
        f"{USER}@{HOST_IP}:{remote_dest}"
    ]
    return subprocess.run(scp_cmd, text=True, capture_output=True, encoding='utf-8', errors='replace')

def main():
    print("=" * 65)
    print(f"  BeforeSunrise Deployment to Oracle App Server ({HOST_IP}:8507)")
    print("=" * 65)

    if not KEY_FILE.exists():
        print(f"[ERROR] SSH Key not found at {KEY_FILE}")
        return False

    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tmp:
        tmp_tar = Path(tmp.name)

    try:
        # 1. Package files
        print("\n[1/5] 로컬 파일 패키징 중 (.env 포함)...")
        with tarfile.open(tmp_tar, "w:gz") as tar:
            for item in CURRENT_DIR.iterdir():
                if item.name not in EXCLUDE_NAMES:
                    tar.add(item, arcname=item.name, filter=tar_filter)

        sz_kb = tmp_tar.stat().st_size / 1024
        print(f"      패키지 크기: {sz_kb:.1f} KB")

        # 2. Upload to Oracle Server
        print(f"\n[2/5] 오라클 통합 앱 서버({HOST_IP})로 업로드 중...")
        run_ssh(f"mkdir -p {REMOTE_DIR}")
        res = run_scp(tmp_tar, f"/home/ubuntu/tmp_beforesunrise.tar.gz")
        if res.returncode != 0:
            print(f"[FAIL] 업로드 실패: {res.stderr}")
            return False
        print("      업로드 완료.")

        # 3. Unpack on Remote Server
        print("\n[3/5] 원격 서버에 파일 압축 해제 중...")
        unpack_cmd = (
            f"tar -xzf /home/ubuntu/tmp_beforesunrise.tar.gz -C {REMOTE_DIR}/ && "
            f"rm -f /home/ubuntu/tmp_beforesunrise.tar.gz && "
            f"sed -i 's/\\r$//' {REMOTE_DIR}/run_oracle.sh {REMOTE_DIR}/run_hyperliquid_oracle.sh && "
            f"chmod +x {REMOTE_DIR}/run_oracle.sh {REMOTE_DIR}/run_hyperliquid_oracle.sh"
        )
        res_unpack = run_ssh(unpack_cmd)
        if res_unpack.returncode != 0:
            print(f"[FAIL] 압축 해제 실패: {res_unpack.stderr}")
            return False
        print("      압축 해제 및 권한 설정 완료.")

        # 4. Verify shared venv_apps or setup local venv on Remote Server
        print("\n[4/5] 원격 서버 Python 가상환경 확인 중...")
        setup_cmd = (
            f"if [ -f /home/ubuntu/venv_apps/bin/pip ]; then "
            f"  /home/ubuntu/venv_apps/bin/pip install -q -r {REMOTE_DIR}/requirements.txt; "
            f"else "
            f"  cd {REMOTE_DIR} && python3 -m venv venv && ./venv/bin/pip install -q -r requirements.txt; "
            f"fi"
        )
        res_setup = run_ssh(setup_cmd)
        if res_setup.returncode != 0:
            print(f"[WARN] 가상환경 설정 출력: {res_setup.stderr}")
        else:
            print("      공용 가상환경(venv_apps) 패키지 확인 완료.")

        # 5. Configure Crontab
        #   - Morning Brief:       화~토 06:05 KST (연중 단일 실행: 미국장 마감 + KRX 야간선물 06:00 마감 반영)
        #   - Hyperliquid Morning: 월~금 07:05 KST (월=주말판, 화~금=평일판 자동 분기)
        #   - Hyperliquid Evening: 월~금 19:00 KST (오늘 15:30 -> 오늘 19:00)
        print("\n[5/5] Crontab 스케줄러 등록 중...")
        cron_before_sunrise = f"5 6 * * 2-6 {REMOTE_DIR}/run_oracle.sh --cron"
        cron_hyperliquid_am = f"5 7 * * 1-5 {REMOTE_DIR}/run_hyperliquid_oracle.sh --cron"
        cron_hyperliquid_pm = f"0 19 * * 1-5 {REMOTE_DIR}/run_hyperliquid_oracle.sh --cron --mode evening"
        
        # Read existing crontab
        res_cron_read = run_ssh("crontab -l 2>/dev/null || true")
        existing_cron = res_cron_read.stdout.strip()
        
        new_cron_lines = []
        for line in existing_cron.splitlines():
            # Clean up old CRON_TZ or old morningwatch/beforesunrise entries
            if line.startswith("CRON_TZ="):
                continue
            if "run_oracle.sh" in line or "run_hyperliquid_oracle.sh" in line or "MorningWatch" in line or "BeforeSunrise" in line:
                continue
            new_cron_lines.append(line)

        new_cron_lines.append(cron_before_sunrise)
        new_cron_lines.append(cron_hyperliquid_am)
        new_cron_lines.append(cron_hyperliquid_pm)
        crontab_content = "\n".join(new_cron_lines) + "\n"
        crontab_update_cmd = f"cat << 'EOF' | crontab -\n{crontab_content}EOF"
        res_cron_write = run_ssh(crontab_update_cmd)
        if res_cron_write.returncode == 0:
            print(f"      Crontab 등록 완료!")
            print(f"        - Morning Brief      : {cron_before_sunrise}")
            print(f"        - Hyperliquid (07:05): {cron_hyperliquid_am}")
            print(f"        - Hyperliquid (19:00): {cron_hyperliquid_pm}")
        else:
            print(f"[FAIL] Crontab 등록 오류: {res_cron_write.stderr}")

        print("\n" + "=" * 65)
        print("  오라클 통합 앱 서버(168.110.38.90:8507) 동기화가 완료되었습니다!")
        print("=" * 65)
        return True

    finally:
        if tmp_tar.exists():
            tmp_tar.unlink()

def pull_data_from_remote():
    """Download generated PNG and data files from Oracle server to local DailyData."""
    print("=" * 65)
    print(f"  오라클 제2서버({HOST_IP}) -> 로컬 DailyData 파일 동기화 (다운로드)")
    print("=" * 65)
    if not KEY_FILE.exists():
        print(f"[ERROR] SSH Key not found at {KEY_FILE}")
        return False

    local_daily = CURRENT_DIR / "DailyData"
    local_daily.mkdir(exist_ok=True)

    res = run_ssh(f"ls {REMOTE_DIR}/DailyData/MorningBrief_*.png {REMOTE_DIR}/DailyData/BeforeSunrise_*.png {REMOTE_DIR}/DailyData/Hyperliquid_*.png {REMOTE_DIR}/DailyData/AI_Semi_Performance_*.png 2>/dev/null || true")
    remote_files = [f.strip() for f in res.stdout.splitlines() if f.strip().endswith('.png')]
    if not remote_files:
        print("[Notice] 원격 서버에 동기화할 PNG 파일이 없습니다.")
        return True

    for rf in remote_files:
        fname = Path(rf).name
        dest = local_daily / fname
        print(f"      다운로드 중: {fname}...")
        scp_cmd = [
            "scp", "-i", str(KEY_FILE),
            "-o", "StrictHostKeyChecking=no",
            "-o", "ConnectTimeout=15",
            f"{USER}@{HOST_IP}:{rf}",
            str(dest)
        ]
        subprocess.run(scp_cmd, check=True)

    print("\n[성공] 원격 서버의 PNG 파일들이 로컬 DailyData 폴더로 동기화되었습니다!")
    return True

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].lower() in ['--pull', '-p', 'pull']:
        pull_data_from_remote()
    else:
        main()
