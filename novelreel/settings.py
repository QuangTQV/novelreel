"""Trang Cài đặt: những biến trong .env sửa được trên web."""

import os

from . import config, llm

KEY, TEXT, SWITCH = "key", "text", "switch"
GROUPS = [
    ("Vẽ tranh", [
        ("IMAGE_SOURCE", "Nguồn vẽ tranh", ("", "cloudflare", "agnes", "fal", "gemini", "openai", "kaggle", "local"), "", "cloudflare: miễn phí khoảng 45-65 tranh mỗi ngày. kaggle: GPU miễn phí theo lô. local: máy chủ vẽ tranh của bạn. Để trống thì dùng nguồn đầu tiên có khóa. Cả video chỉ dùng một nguồn cho đều nét"),
        ("IMAGE_FALLBACK", "Nguồn vẽ dự phòng", TEXT, "cloudflare,agnes,local", "Nguồn đang dùng hết lượt thì tự sang nguồn có khóa trong danh sách này. Mặc định chỉ có nguồn miễn phí; ghi thêm fal, gemini hoặc openai nếu bạn chấp nhận tốn tiền"),
        ("CLOUDFLARE_ACCOUNT_ID", "Cloudflare: Account ID", TEXT, "", "Có trong trang Workers AI của dash.cloudflare.com, 32 ký tự"),
        ("CLOUDFLARE_API_TOKEN", "Cloudflare: token", KEY, "", "Tạo token với mẫu Workers AI. Gói miễn phí hết hạn mức thì chờ hôm sau, gói trả phí thì tính tiền thêm"),
        ("AGNES_API_KEY", "Agnes: khóa", KEY, "", "Được quảng cáo là miễn phí. Lấy ở platform.agnes-ai.com"),
        ("KAGGLE_API_TOKEN", "Kaggle: token", KEY, "", "Tạo ở kaggle.com/settings/api. Tài khoản phải xác minh số điện thoại. Điều khoản Kaggle chỉ cho dùng cá nhân, phi thương mại: đừng dùng cho video kiếm tiền"),
        ("FAL_KEY", "fal.ai: khóa", KEY, "", "FLUX.2 klein mặc định khoảng 0,03-0,05 USD một tranh kèm tranh mẫu. FLUX 3 Klein rẻ hơn, xem ô model"),
        ("GEMINI_API_KEY", "Google Gemini: khóa", KEY, "", "Tạo ảnh cần tài khoản có trả phí"),
        ("OPENAI_API_KEY", "OpenAI: khóa", KEY, "", "Cũng dùng cho dịch vụ khác có API ảnh kiểu OpenAI, khi đổi địa chỉ bên dưới"),
        ("OPENAI_IMAGE_URL", "Địa chỉ API ảnh kiểu OpenAI", TEXT, "https://api.openai.com/v1", ""),
        ("OPENAI_IMAGE_QUALITY", "OpenAI: chất lượng", ("", "low", "medium", "high"), "", "Để trống thì dịch vụ tự chọn, khó đoán giá"),
        ("LOCAL_IMAGE_URL", "Máy chủ vẽ tranh trên máy: địa chỉ", TEXT, "", "Có API ảnh kiểu OpenAI, ví dụ http://127.0.0.1:1234/v1. Tên nguồn: local"),
        ("LOCAL_IMAGE_MODEL", "Máy chủ vẽ tranh trên máy: model", TEXT, "", ""),
        ("CHARACTER_SHEETS", "Vẽ tranh mẫu toàn thân cho nhân vật trước", ("", "1", "0"), "1", "Giữ trang phục giống nhau giữa các cảnh, tốn thêm một tranh mỗi nhân vật chính. 0 là dùng thẳng tranh gốc"),
        ("PICTURE_CHECK", "AI kiểm tra tranh sau khi vẽ", SWITCH, "1", "Tự vẽ lại, tối đa hai lần, các tranh hỏng (thừa người, lẫn nhân vật, có chữ), tốn thêm vài tranh"),
        ("REFERENCES", "Số tranh mẫu mỗi cảnh", ("", "0", "1", "2", "3", "4"), "3", "Nhiều hơn thì giữ được nhiều nhân vật hơn, nhưng fal tính tiền từng tranh mẫu"),
        ("SECONDS_PER_PICTURE", "Số giây mỗi tranh", TEXT, "9", "Từ 4 đến 60. Số lớn thì ít tranh và rẻ hơn"),
        ("AGNES_IMAGE_MODEL", "Agnes: model", TEXT, "agnes-image-2.5-flash", ""),
        ("FAL_MODEL", "fal.ai: model", TEXT, "fal-ai/flux-2/klein/9b", "Rẻ hơn: blackforestlabs/flux-3/klein, khoảng 0,011 USD một tranh"),
        ("GEMINI_IMAGE_MODEL", "Gemini: model", TEXT, "gemini-nano-banana-3", ""),
        ("OPENAI_IMAGE_MODEL", "OpenAI: model", TEXT, "gpt-image-2", ""),
    ]),
    ("AI đọc truyện và viết kịch bản", [
        ("LLM_CHAIN", "Thứ tự nguồn", TEXT, "claude_cli,anthropic,local", "Ngăn cách bằng dấu phẩy. chat là dán tay sang ChatGPT, Claude, Gemini bản web"),
        ("ANTHROPIC_API_KEY", "Anthropic: khóa", KEY, "", ""),
        ("GEMINI_MODEL", "Gemini: model đọc chữ", TEXT, "", "Dùng chung khóa Gemini ở trên. Tên nguồn: gemini"),
        ("OPENAI_MODEL", "OpenAI: model đọc chữ", TEXT, "", "Tên nguồn: openai"),
        ("OPENROUTER_API_KEY", "OpenRouter: khóa", KEY, "", "Tên nguồn: openrouter"),
        ("OPENROUTER_MODEL", "OpenRouter: model", TEXT, "", ""),
        ("LOCAL_BASE_URL", "AI trên máy: địa chỉ", TEXT, "", "Ví dụ http://127.0.0.1:11434/v1 của Ollama. Tên nguồn: local"),
        ("LOCAL_MODEL", "AI trên máy: model", TEXT, "", ""),
    ]),
    ("Giọng đọc và video", [
        ("VOICE_ENGINE", "Nguồn giọng", ("", "edge", "google", "vieneu", "openai", "elevenlabs"), "edge", "edge: miễn phí, chỉ 2 giọng Việt, không phải API chính thức. google: Chirp 3 HD, 30 giọng. vieneu: 25 giọng, chạy trên máy bạn, bấm Cài giọng VieNeu ở cuối trang trước"),
        ("VOICE_SPEED", "Tốc độ đọc (%)", TEXT, "+0", "Ví dụ +10 hoặc -10. Cho edge, google và vieneu"),
        ("GOOGLE_TTS_KEY", "Google Cloud Text-to-Speech: khóa", KEY, "", "Khóa riêng của Google Cloud, khác khóa Gemini. Miễn phí 1 triệu ký tự mỗi tháng, sau đó 30 USD một triệu"),
        ("VIENEU_URL", "VieNeu-TTS: địa chỉ", TEXT, "http://127.0.0.1:8000/v1", "NovelReel tự mở và tự tắt nếu đã cài trên máy này"),
        ("OPENAI_TTS_URL", "Địa chỉ giọng kiểu OpenAI", TEXT, "https://api.openai.com/v1", ""),
        ("OPENAI_TTS_MODEL", "Model giọng OpenAI", TEXT, "gpt-4o-mini-tts", ""),
        ("ELEVENLABS_API_KEY", "ElevenLabs: khóa", KEY, "", ""),
        ("ELEVENLABS_VOICE_ID", "ElevenLabs: mã giọng", TEXT, "", ""),
        ("PANEL_MODEL", "Truyện tranh: model tìm khung", SWITCH, "1", "Cắt khung đúng hơn ở trang phức tạp và biết nhân vật đứng đâu. Lần đầu tải 132 MB. Tắt thì cắt theo khoảng trắng"),
        ("DEPTH", "Chiều sâu cho tranh", SWITCH, "1", "Nhân vật trôi nhẹ so với nền. Lần đầu tải model 99 MB. Tắt thì dựng nhanh hơn"),
        ("FILM_SOUND", "Phim: tiếng gốc dưới lời kể (%)", TEXT, "15", "Từ 0 đến 100, tự nhỏ thêm khi đang đọc. 0 là tắt. Câu thoại gốc được chọn để nghe thì luôn to rõ"),
        ("HEARING_MODEL", "Phim: model nghe lời thoại", ("", "large-v3-turbo", "small"), "large-v3-turbo", "Chỉ dùng khi phim không có phụ đề. small nhanh và nhẹ hơn nhưng nghe sai nhiều hơn"),
        ("SUBTITLES", "Gắn phụ đề vào hình", SWITCH, "1", "File .srt luôn được tạo"),
        ("SUBTITLE_WORDS", "Phụ đề sáng theo chữ đang đọc", ("", "shorts", "all", "0"), "shorts", "shorts: chỉ video ngắn, all: mọi video, 0: tắt"),
        ("MUSIC", "Nhạc nền", SWITCH, "1", "Lấy ngẫu nhiên một file .mp3 trong assets/music; không có thì tự tạo nhạc êm theo không khí từng cảnh"),
        ("NATURE_SOUNDS", "Tiếng mưa, gió, lửa", SWITCH, "1", "Theo hiệu ứng của từng cảnh"),
        ("SUBTITLE_FONT", "Font phụ đề", TEXT, "Segoe UI", ""),
    ]),
]
FIELDS = {f[0]: f for _, fields in GROUPS for f in fields}


def current() -> list[dict]:
    """Khóa chỉ báo có hay chưa, không bao giờ gửi nội dung."""
    return [{"title": title, "fields": [{"key": key, "label": label, "kind": "choice" if isinstance(kind, tuple) else kind, "choices": list(kind) if isinstance(kind, tuple) else [],
                                         "default": default, "help": note, "set": bool(os.environ.get(key)), "value": "" if kind == KEY else os.environ.get(key, "")}
                                        for key, label, kind, default, note in fields]} for title, fields in GROUPS]


def save(values: dict) -> None:
    clean = {}
    for key, value in values.items():
        if key not in FIELDS:
            raise ValueError(f"Không sửa được {key} ở đây")
        _, label, kind, _, _ = FIELDS[key]
        value = str(value).strip()[:2000]
        if isinstance(kind, tuple) and value not in kind or kind == SWITCH and value not in ("", "0", "1"):
            raise ValueError(f"{label}: giá trị không đúng")
        if kind == KEY and ("://" in value or any(c.isspace() or c in "{}\"" for c in value)):
            raise ValueError(f"{label}: đây là đường link hoặc cả đoạn chữ, không phải khóa. Hãy chép đúng chuỗi khóa")
        if key == "SECONDS_PER_PICTURE" and value:
            try:
                float(value.replace(",", "."))
            except ValueError:
                raise ValueError(f"{label}: phải là số") from None
        if key == "LLM_CHAIN" and (wrong := [n.strip() for n in value.split(",") if n.strip() and n.strip() not in llm.PROVIDERS]):
            raise ValueError(f"Không có nguồn AI tên {', '.join(wrong)}")
        if key == "IMAGE_FALLBACK" and (wrong := [n.strip() for n in value.split(",") if n.strip() and n.strip() not in ("cloudflare", "agnes", "fal", "gemini", "openai", "local")]):
            raise ValueError(f"Không có nguồn vẽ dự phòng tên {', '.join(wrong)}")
        clean[key] = value
    config.save(clean)
    from . import images

    images.SPENT.clear()  # có thể vừa đổi khóa
