"""Vẽ trên Google Colab bằng tay: xuất một notebook có sẵn mọi thứ, người dùng tự bấm chạy rồi đưa file kết quả về.
Không tự điều khiển Colab, vì bản miễn phí không cho dùng từ xa."""

import base64
import io
import json
import random
import zipfile
from pathlib import Path

from . import config, images, project, remote

HOURS = 3  # sau chừng này giờ thì không bắt đầu tranh mới, để còn kịp tải kết quả


def notebook(key: str) -> str:
    items, files, people = images.plan(key, None)
    if not items:
        raise ValueError("Không còn cảnh nào cần vẽ")
    job = {"model": config.get("KAGGLE_MODEL", remote.MODEL), "seconds": HOURS * 3600, "items": [{**i, "seed": random.randrange(2 ** 31)} for i in items]}
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("job.json", json.dumps(job, ensure_ascii=False))
        for name, data in files.items():
            out.writestr(name, data)
    worker = Path(__file__).with_name("worker.py").read_text(encoding="utf-8")
    cells = [
        ("markdown", f"# NovelReel: vẽ {len(items)} tranh\n\n1. **Runtime > Change runtime type**, chọn **T4 GPU**.\n2. **Runtime > Run all**, giữ tab này mở.\n"
                     "3. Vẽ xong, trình duyệt tự tải `novelreel-colab.zip`. Đưa file đó vào trang dự án NovelReel.\n\n"
                     "File này chứa mô tả cảnh và tranh mẫu của bạn, đừng chia sẻ công khai."),
        ("code", "import base64, io, zipfile\nDATA = '" + base64.b64encode(packed.getvalue()).decode() + "'\nzipfile.ZipFile(io.BytesIO(base64.b64decode(DATA))).extractall('/content/novelreel-in')\nprint('Đã sẵn sàng')"),
        ("code", "%%writefile /content/worker.py\n" + worker),
        ("code", "import os\nos.makedirs('/content/novelreel-out', exist_ok=True)\n!NOVELREEL_IN=/content/novelreel-in NOVELREEL_OUT=/content/novelreel-out python /content/worker.py"),
        ("code", "import glob, zipfile\nfrom google.colab import files\nwith zipfile.ZipFile('/content/novelreel-colab.zip', 'w') as out:\n"
                 "    for path in glob.glob('/content/novelreel-out/*'):\n        out.write(path, path.split('/')[-1])\nfiles.download('/content/novelreel-colab.zip')"),
    ]
    project.edit(key, lambda p: p.update(colab={"names": [i["name"] for i in items], "people": people}))
    return json.dumps({"nbformat": 4, "nbformat_minor": 5, "metadata": {"accelerator": "GPU", "colab": {"name": "NovelReel", "gpuType": "T4"}, "kernelspec": {"name": "python3", "display_name": "Python 3"}},
                       "cells": [{"cell_type": kind, "id": f"c{n}", "metadata": {}, "source": text, **({"outputs": [], "execution_count": None} if kind == "code" else {})} for n, (kind, text) in enumerate(cells)]}, ensure_ascii=False)


def bring(key: str, data: bytes) -> tuple[int, int]:
    """(số tranh nhận được, số còn thiếu). Chỉ đọc những tên file đã hẹn trước."""
    job = project.load(key).get("colab")
    if not job:
        raise ValueError("Dự án này chưa tải notebook Colab nào")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            sizes = {i.filename: i.file_size for i in packed.infolist()}
            found = {n: packed.read(n) for n in job["names"] if 0 < sizes.get(n, 0) < 30_000_000}
            result = next((json.loads(packed.read(n)) for n in ("result.json", "result.json.part") if 0 < sizes.get(n, 0) < 5_000_000), {})
    except (zipfile.BadZipFile, ValueError, RuntimeError):
        raise ValueError("Đây không phải file novelreel-colab.zip, hoặc file bị hỏng") from None
    if not found and not result:
        raise ValueError("File này không có tranh nào của dự án")
    good = sum([images.receive(key, n, found.get(n), str(result.get(n) or "Colab chưa vẽ tranh này"), job["people"]) for n in job["names"]])
    project.edit(key, lambda p: p.pop("colab", None))
    return good, len(job["names"]) - good
