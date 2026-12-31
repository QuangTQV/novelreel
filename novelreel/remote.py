"""Vẽ tranh bằng GPU miễn phí của Kaggle qua công cụ chính thức của họ: gửi cả lô lên một notebook riêng tư, chờ vẽ xong, tải về rồi xóa.
Lô đang vẽ được ghi vào dự án, nên tắt máy hay bấm Dừng thì lần sau lấy tiếp, không vẽ lại từ đầu."""

import json
import logging
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config, project, stop

log = logging.getLogger("novelreel.remote")
MODEL = "black-forest-labs/FLUX.2-klein-4B"
WAIT = 1.0
LIMIT = 11 * 3600  # Kaggle cho một phiên GPU tối đa 12 giờ


class Refused(RuntimeError):
    """Chưa đăng nhập, hết giờ GPU, chưa xác minh điện thoại: gửi tiếp cũng vô ích."""


def ready() -> bool:
    return bool(config.get("KAGGLE_API_TOKEN"))


def cli(*args, timeout: float = 600) -> tuple[bool, str]:
    """(thành công, chữ in ra). Token đi qua biến môi trường, không nằm trong dòng lệnh."""
    if not ready():
        raise Refused("Chưa có token Kaggle. Vào Cài đặt để dán")
    home = config.data_dir() / "kaggle"
    home.mkdir(exist_ok=True)
    python = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable)  # pythonw không có cửa sổ thì không in ra được
    env = {**os.environ, "KAGGLE_CONFIG_DIR": str(home.resolve()), "KAGGLE_API_TOKEN": config.get("KAGGLE_API_TOKEN"), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        done = stop.run([python, "-m", "kaggle", *map(str, args)], timeout=timeout, env=env, cwd=home, text=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return False, "Kaggle không trả lời"
    text = (done.stdout + "\n" + done.stderr).strip()
    if "Authentication required" in text or re.search(r"\b401\b", text):
        raise Refused("Token Kaggle không đúng hoặc đã hết hạn. Tạo token mới ở kaggle.com/settings/api rồi dán lại trong Cài đặt")
    return done.returncode == 0, text


def account() -> str:
    _, text = cli("config", "view", timeout=60)
    found = re.search(r"username:\s*([\w-]+)", text)
    if not found or found.group(1) == "None":
        raise Refused(f"Không đọc được tên tài khoản Kaggle. {_tail(text)}")
    return found.group(1)


def _tail(text: str, size: int = 250) -> str:
    return " ".join(text.split())[-size:]


def _pause(seconds: float) -> None:
    for _ in range(max(1, round(seconds))):
        stop.check()
        time.sleep(WAIT)


def submit(items: list[dict], files: dict[str, bytes]) -> dict:
    """Gửi một lô. items: [{name, prompt, refs, width, height}]. Trả về thông tin để lấy kết quả sau này."""
    user, tag = account(), secrets.token_hex(4)
    work = config.data_dir() / "kaggle" / tag
    seconds = min(LIMIT, 1800 + 240 * len(items))
    job = {"kernel": f"{user}/novelreel-{tag}", "dataset": f"{user}/novelreel-{tag}-input", "started": time.time(), "seconds": seconds}
    try:
        inputs, code = work / "input", work / "code"
        inputs.mkdir(parents=True)
        code.mkdir()
        for name, data in files.items():
            (inputs / name).write_bytes(data)
        (inputs / "job.json").write_text(json.dumps({"model": config.get("KAGGLE_MODEL", MODEL), "seconds": seconds,
                                                     "items": [{**i, "seed": random.randrange(2 ** 31)} for i in items]}, ensure_ascii=False), encoding="utf-8")
        (inputs / "dataset-metadata.json").write_text(json.dumps({"id": job["dataset"], "title": f"novelreel {tag} input", "licenses": [{"name": "other"}]}), encoding="utf-8")
        log.info("Đang gửi %s tranh mẫu lên Kaggle (riêng tư)", len(files))
        good, text = cli("datasets", "create", "-p", inputs, "-q")
        if not good or "is being created" not in text:
            raise Refused(f"Kaggle không nhận dữ liệu. {_tail(text)}")
        for _ in range(80):
            good, text = cli("datasets", "status", job["dataset"], timeout=60)
            if good and "ready" in text.lower():
                break
            _pause(8)
        else:
            raise Refused("Kaggle xử lý dữ liệu quá lâu, hãy thử lại sau")
        shutil.copy(Path(__file__).with_name("worker.py"), code / "worker.py")
        (code / "kernel-metadata.json").write_text(json.dumps({
            "id": job["kernel"], "title": f"novelreel {tag}", "code_file": "worker.py", "language": "python", "kernel_type": "script", "is_private": "true",
            "enable_gpu": "true", "enable_internet": "true", "machine_shape": "NvidiaTeslaT4", "dataset_sources": [job["dataset"]]}), encoding="utf-8")
        good, text = cli("kernels", "push", "-p", code, "-t", seconds + 900)
        if not good or "successfully pushed" not in text or "not valid dataset" in text:
            raise Refused(f"Kaggle không chạy được notebook: {_tail(text)}. Tài khoản cần xác minh số điện thoại để dùng GPU và Internet, và còn giờ GPU trong tuần")
        return job
    except BaseException:
        clean(job)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def wait(job: dict, count: int) -> bool:
    """Chờ tới khi xong. False nếu notebook lỗi hoặc bị hủy."""
    failures = 0
    while True:
        good, text = cli("kernels", "status", job["kernel"], timeout=90)
        found = re.search(r'has status "(?:\w+\.)?(\w+)"', text)
        state = found.group(1).upper() if good and found else ""
        minutes = round((time.time() - job["started"]) / 60)
        if state == "COMPLETE":
            return True
        if state in ("ERROR", "CANCEL_REQUESTED", "CANCEL_ACKNOWLEDGED"):
            return False
        failures = 0 if state else failures + 1
        if failures > 20 or time.time() - job["started"] > LIMIT + 3 * 3600:
            raise RuntimeError("Mất liên lạc với notebook Kaggle. Bấm Vẽ lần nữa để thử lấy tranh về")
        log.info("Kaggle %s, %s tranh, đã %s phút. Có thể bấm Dừng hoặc tắt máy, lần sau bấm Vẽ để lấy tiếp",
                 "đang xếp hàng" if state in ("QUEUED", "NEW_SCRIPT") else "đang vẽ", count, minutes)
        _pause(30)


def fetch(job: dict, folder: Path) -> dict:
    """Tải tranh về folder. Trả về {tên: "ok" hoặc lý do lỗi}."""
    for attempt in range(4):
        good, text = cli("kernels", "output", job["kernel"], "-p", folder, "-o", "-q", "--page-size", "200", timeout=1800)
        if good:
            break
        _pause(15 * (attempt + 1))
    else:
        raise RuntimeError(f"Chưa tải được tranh từ Kaggle, bấm Vẽ lần nữa để thử lại. {_tail(text)}")
    for name in ("result.json", "result.json.part"):
        if (path := folder / name).exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def reason(folder: Path) -> str:
    """Dòng lỗi cuối trong nhật ký notebook."""
    for path in folder.glob("*.log"):
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            text = "".join(str(row.get("data", "")) for row in json.loads(text))
        except (ValueError, AttributeError):
            pass
        errors = re.findall(r"^\w*(?:Error|Exception)\b.*$", text, re.M)
        if re.search(r"resolve host|Name or service|ConnectionError|No matching distribution", text):
            return "Notebook không có Internet. Hãy xác minh số điện thoại trong tài khoản Kaggle"
        return _tail(errors[-1] if errors else text)
    return "không có nhật ký"


def clean(job: dict) -> None:
    """Xóa notebook và dữ liệu do chính lô này tạo ra."""
    def work():
        for kind, name in (("kernels", job["kernel"]), ("datasets", job["dataset"])):
            try:
                cli(kind, "delete", name, "-y", timeout=60)
            except Exception:
                log.debug("Chưa xóa được %s", name)

    # Luồng riêng thì không bị lệnh Dừng ngắt, nên bấm Dừng giữa chừng vẫn dọn được.
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()


def run(key: str, items: list[dict], files: dict[str, bytes], people: dict[str, str], arrived) -> None:
    """Gửi một lô mới và lấy kết quả. arrived(tên, ảnh hoặc None, lỗi) được gọi cho từng tranh."""
    job = submit(items, files)
    job.update(names=[i["name"] for i in items], people=people)
    project.edit(key, lambda p: p.update(kaggle=job))
    collect(key, arrived)


def collect(key: str, arrived) -> bool:
    """Lấy kết quả của lô đang chờ, nếu có."""
    job = project.load(key).get("kaggle")
    if not job:
        return False
    good = wait(job, len(job["names"]))
    folder = config.data_dir() / "kaggle" / f"out-{job['kernel'].split('-')[-1]}"
    try:
        log.info("Đang tải tranh từ Kaggle về")
        folder.mkdir(parents=True, exist_ok=True)
        result = fetch(job, folder)
        why = "" if good and result else reason(folder)
        for path in list(folder.glob("*.log"))[:1]:  # giữ nhật ký lần gần nhất để tìm lỗi
            shutil.copy(path, folder.parent / "last.log")
        for name in job["names"]:
            path = folder / name
            fine = result.get(name) == "ok" and path.exists()
            arrived(name, path.read_bytes() if fine else None, "" if fine else result.get(name) or why or "Kaggle không trả về tranh này")
        project.edit(key, lambda p: p.pop("kaggle", None))
        clean(job)
        if not result:
            raise RuntimeError(f"Notebook Kaggle bị lỗi: {why}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return True
