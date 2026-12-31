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

# Trên Colab hai thư mục này được đổi bằng biến môi trường.
IN, OUT = os.environ.get("NOVELREEL_IN", "/kaggle/input"), os.environ.get("NOVELREEL_OUT", "/kaggle/working")


def light_attention(torch):
    """GPU T4 không có bfloat16 thật nên PyTorch dùng cách tính attention tốn nhiều GB. Tính bằng float16 với nhân tiết kiệm,
    không được thì chia nhỏ theo từng nhóm hàng. Kết quả như nhau, chỉ khác bộ nhớ."""
    from torch.nn.attention import SDPBackend, sdpa_kernel

    plain, told = torch.nn.functional.scaled_dot_product_attention, set()

    def say(text):
        if text not in told:
            told.add(text)
            print("attention:", text, flush=True)

    def pieces(q, k, v, scale):
        scale = scale or q.shape[-1] ** -0.5
        step = max(1, 256 * 2 ** 20 // (4 * k.shape[-2] * max(1, q[..., 0, 0].numel())))  # mỗi lần khoảng 256 MB
        turned = k.transpose(-1, -2)
        return torch.cat([torch.softmax((q[..., i:i + step, :] @ turned * scale).float(), -1).to(v.dtype) @ v for i in range(0, q.shape[-2], step)], -2)

    def attention(query, key, value, attn_mask=None, dropout_p=0.0, is_causal=False, scale=None, **more):
        if attn_mask is not None or is_causal or dropout_p or query.dtype != torch.bfloat16:
            return plain(query, key, value, attn_mask=attn_mask, dropout_p=dropout_p, is_causal=is_causal, scale=scale, **more)
        half = [t.to(torch.float16) for t in (query, key, value)]
        if "chia nhỏ" not in told:
            try:
                with sdpa_kernel([SDPBackend.FLASH_ATTENTION, SDPBackend.EFFICIENT_ATTENTION]):
                    out = plain(*half, scale=scale)
                say("nhân tiết kiệm")
                return out.to(query.dtype)
            except torch.cuda.OutOfMemoryError:
                raise
            except RuntimeError as error:
                print(str(error)[:300], flush=True)
        say("chia nhỏ")
        return pieces(query, key, value, scale)

    torch.nn.functional.scaled_dot_product_attention = attention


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
    light_attention(torch)

    def painter(gpu):
        own = Flux2KleinPipeline.from_pretrained(model, text_encoder=None, tokenizer=None, torch_dtype=kind).to(f"cuda:{gpu}")
        own.set_progress_bar_config(disable=True)
        if job.get("half", True):  # T4 không có bfloat16 thật nên tính bằng float16 nhanh hơn nhiều
            own.transformer.to(torch.float16)
        decode = own.vae.decode

        def decode_alone(latents, *args, **more):
            """Lúc giải mã tranh thì model vẽ tạm ra RAM, nhường khoảng 8 GB bộ nhớ GPU."""
            own.transformer.to("cpu")
            torch.cuda.empty_cache()
            try:
                return decode(latents.to(own.vae.dtype), *args, **more)
            finally:
                torch.cuda.empty_cache()
                own.transformer.to(f"cuda:{gpu}")

        own.vae.decode = decode_alone

        def once(item, refs):
            with torch.inference_mode():
                return own(image=refs or None, prompt_embeds=hints[item["name"]].to(f"cuda:{gpu}", own.transformer.dtype), width=item["width"], height=item["height"],
                           num_inference_steps=4, guidance_scale=1.0, generator=torch.Generator("cpu").manual_seed(item["seed"])).images[0]

        def good(picture):
            """float16 tràn số thì tranh ra đen hoặc một màu."""
            return max(high - low for low, high in picture.convert("RGB").getextrema()) > 40

        def paint(item, refs):
            if own.transformer.dtype == torch.float16:
                try:
                    picture = once(item, refs)
                    if good(picture):
                        return picture
                    print("float16 ra tranh hỏng", flush=True)
                except torch.cuda.OutOfMemoryError as error:
                    print("thiếu bộ nhớ với float16:", str(error)[:200], flush=True)
                except Exception as error:
                    print("float16 lỗi:", type(error).__name__, str(error)[:300], flush=True)
                own.transformer.to(kind)  # quay về cách chậm mà chắc cho mọi tranh sau
                gc.collect()
                torch.cuda.empty_cache()
            try:
                picture = once(item, refs)
            except torch.cuda.OutOfMemoryError as error:
                print("thiếu bộ nhớ, thử lại nhẹ hơn:", str(error)[:200], flush=True)
                picture = None
            if picture is None:  # thử lại ngoài khối except, vì lỗi còn giữ các mảng cũ
                gc.collect()
                torch.cuda.empty_cache()
                if hasattr(own.vae, "enable_tiling"):
                    own.vae.enable_tiling()
                picture = once(item, [ref.resize((ref.width * 2 // 3, ref.height * 2 // 3)) for ref in refs])
            print(f"GPU {gpu} dùng nhiều nhất {torch.cuda.max_memory_allocated(gpu) / 2 ** 30:.1f} GB", flush=True)
            return picture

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
    found = glob.glob(IN + "/**/job.json", recursive=True)
    if not found:
        raise RuntimeError("Không thấy job.json trong dữ liệu đầu vào")
    with open(found[0], encoding="utf-8") as file:
        job = json.load(file)
    draw_all(job, os.path.dirname(found[0]), OUT, engines(job), began + job["seconds"])


if __name__ == "__main__":
    main()
