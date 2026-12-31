"""Chạy trên máy có GPU (Kaggle), không chạy trên máy của bạn: đọc job.json, vẽ mọi tranh bằng FLUX.2 klein, ghi ra ảnh và result.json.
File này đứng một mình, không dùng phần nào khác của NovelReel."""

import glob
import json
import os
import queue
import subprocess
import sys
import threading
import time

OUT = "/kaggle/working"


def engines(job):
    """Mã hóa lời nhắc bằng một GPU rồi giải phóng, sau đó mỗi GPU giữ một bản model vẽ. Nhờ vậy vừa 16 GB mỗi GPU."""
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "diffusers==0.44.0", "accelerate"])
    os.environ.setdefault("HF_HOME", "/tmp/hf")
    import gc

    import torch
    from diffusers import Flux2KleinPipeline

    if not torch.cuda.is_available():
        raise RuntimeError("Phiên này không có GPU")
    model, kind = job["model"], torch.bfloat16
    pipe = Flux2KleinPipeline.from_pretrained(model, transformer=None, vae=None, torch_dtype=kind)
    pipe.text_encoder.to("cuda:0")
    hints = {}
    with torch.inference_mode():
        for item in job["items"]:
            hints[item["name"]] = pipe.encode_prompt(item["prompt"], device="cuda:0")[0].cpu()
    del pipe
    gc.collect()
    torch.cuda.empty_cache()

    def painter(gpu):
        own = Flux2KleinPipeline.from_pretrained(model, text_encoder=None, tokenizer=None, torch_dtype=kind).to(f"cuda:{gpu}")
        own.set_progress_bar_config(disable=True)

        def paint(item, refs):
            with torch.inference_mode():
                return own(image=refs or None, prompt_embeds=hints[item["name"]].to(f"cuda:{gpu}"), width=item["width"], height=item["height"],
                           num_inference_steps=4, guidance_scale=1.0, generator=torch.Generator("cpu").manual_seed(item["seed"])).images[0]

        return paint

    return [painter(n) for n in range(torch.cuda.device_count())]


def draw_all(job, folder, out, painters, until):
    """Vẽ chân dung mẫu trước, rồi tới các cảnh dùng chúng làm mẫu. Tranh nào lỗi thì ghi lại lý do và làm tiếp."""
    from PIL import Image

    names, result = {i["name"] for i in job["items"]}, {}

    def work(paint, line):
        while True:
            try:
                item = line.get_nowait()
            except queue.Empty:
                return
            name, began = item["name"], time.time()
            try:
                if began > until:
                    raise RuntimeError("Hết giờ của phiên này, vẽ tiếp sẽ gửi phiên mới")
                refs = []
                for ref in item["refs"]:
                    if ref in names and result.get(ref) != "ok":
                        raise RuntimeError("Chưa vẽ được chân dung mẫu của nhân vật")
                    refs.append(Image.open(os.path.join(out if ref in names else folder, ref)).convert("RGB"))
                paint(item, refs).save(os.path.join(out, name), quality=94)
                result[name] = "ok"
            except Exception as error:
                result[name] = f"{type(error).__name__}: {error}"[:300]
            print(f"{len(result)}/{len(job['items'])} {name} {time.time() - began:.0f}s {result[name]}", flush=True)
            with open(os.path.join(out, "result.json.part"), "w", encoding="utf-8") as file:
                json.dump(dict(result), file, ensure_ascii=False)

    first = [i for i in job["items"] if any(i["name"] in other["refs"] for other in job["items"])]
    for group in (first, [i for i in job["items"] if i not in first]):
        line = queue.Queue()
        for item in group:
            line.put(item)
        threads = [threading.Thread(target=work, args=(paint, line)) for paint in painters]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False)
    return result


def main():
    began = time.time()
    found = glob.glob("/kaggle/input/**/job.json", recursive=True)
    if not found:
        raise RuntimeError("Không thấy job.json trong dữ liệu đầu vào")
    with open(found[0], encoding="utf-8") as file:
        job = json.load(file)
    draw_all(job, os.path.dirname(found[0]), OUT, engines(job), began + job["seconds"])


if __name__ == "__main__":
    main()
