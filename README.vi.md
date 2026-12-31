# NovelReel

[English](README.md) | **Tiếng Việt**

**Biến light novel, web novel thành video có tranh minh họa và giọng đọc.**

NovelReel đọc truyện, lập hồ sơ nhân vật, chia cảnh rồi vẽ tranh cho từng cảnh, lấy tranh gốc của truyện làm mẫu để nhân vật giữ đúng ngoại hình. Sau đó nó thêm giọng đọc, phụ đề, chuyển động chậm và chuyển cảnh mượt.

![Một dự án trong NovelReel](docs/images/project.jpg)

## Ba chế độ

| Chế độ | Lời đọc | Độ dài thường gặp |
| --- | --- | --- |
| **Đầy đủ** (`full`) | Nguyên văn từng chữ, hoặc bản dịch đầy đủ | Khoảng 1 phút cho 900 ký tự |
| **Review kĩ** (`deep`) | Kể lại theo thứ tự, có động cơ, chi tiết cài cắm và nhận xét | 8-25 phút |
| **Review nhanh** (`quick`) | Mạch chính và những bước ngoặt đắt nhất | Khoảng 2,5 phút |

Ở chế độ đầy đủ, AI chỉ quyết định cảnh bắt đầu và kết thúc ở đâu. Lời đọc do chương trình cắt thẳng từ file của bạn, nên không câu nào bị bỏ hay viết lại.

## Cách hoạt động

```mermaid
flowchart LR
  A[Truyện + tranh gốc] --> B[Đọc và tóm tắt]
  B --> C[Hồ sơ nhân vật<br>và tranh mẫu]
  C --> D[Kịch bản, chia cảnh]
  D --> E[Vẽ tranh]
  E --> F[Giọng, phụ đề, video]
```

Bạn chạy hết một lượt, hoặc dừng sau từng bước để xem và sửa. Phần đã xong được lưu lại, đứt giữa chừng thì làm tiếp.

| Xem lại nhân vật | Sửa từng cảnh |
| --- | --- |
| ![Nhân vật](docs/images/characters.jpg) | ![Các cảnh](docs/images/scenes.jpg) |

## Cài đặt

**Windows:** tải code về, giải nén, bấm đúp `NovelReel.cmd`. Lần đầu sẽ tự cài mọi thứ vào thư mục đó, kể cả Python.

**Linux, macOS** (cần [uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/QuangTQV/novelreel.git && cd novelreel
uv sync
uv run python -m novelreel web --open
```

**Docker:**

```bash
docker compose up -d   # rồi mở http://127.0.0.1:8777
```

Muốn dùng Claude Code trong Docker thì dựng bằng `AI_TOOLS="@anthropic-ai/claude-code" docker compose up -d --build`, rồi đăng nhập một lần bằng `docker compose exec novelreel claude`.

## Cấu hình

Cần hai thứ, đều chỉnh trong trang **Cài đặt**.

**1. AI để đọc và viết.** Mặc định là [Claude Code](https://claude.com/claude-code) đã đăng nhập trên máy, không cần API key. `LLM_CHAIN` còn nhận `codex`, `gemini_cli`, `anthropic`, `openai`, `gemini`, `openrouter`, `local` (Ollama, LM Studio) và `chat` để dán tay sang trang chat bất kỳ.

**2. Một nguồn vẽ tranh,** chỉ cần một khóa:

| Nguồn | Model mặc định | Giá |
| --- | --- | --- |
| `agnes` | agnes-image-2.5-flash | Được quảng cáo là miễn phí, hãy tự xem điều khoản và hạn mức |
| `fal` | FLUX.2 klein 9B | 0,011 USD mỗi megapixel, tính cả tranh mẫu: khoảng 0,03-0,05 USD một tranh |
| `gemini` | gemini-nano-banana-3 | Xem bảng giá của Google |
| `openai` | gpt-image-2 | Xem bảng giá của OpenAI. Dịch vụ có API ảnh kiểu OpenAI cũng dùng được, chỉ cần đổi `OPENAI_IMAGE_URL` |

Mỗi video chỉ dùng một nguồn, vì mỗi nguồn vẽ một kiểu.

**Chưa có nguồn vẽ tranh** thì vẫn làm được video: dùng tranh gốc cho mọi cảnh, tự đưa ảnh vào, hoặc chép lời nhắc của cảnh sang ứng dụng vẽ bất kỳ rồi đưa kết quả về.

Giọng đọc mặc định của Microsoft Edge, miễn phí nhưng không phải API chính thức. Có thể dùng giọng kiểu OpenAI hoặc ElevenLabs. Nhạc nền: bỏ file `.mp3` bạn được phép dùng vào `assets/music`.

## Sử dụng

Trên web: chọn file truyện (EPUB, TXT, MD, HTML, DOCX, PDF), thêm tranh gốc, chọn chế độ. Tranh nằm sẵn trong EPUB hoặc DOCX được lấy ra tự động.

Bằng dòng lệnh:

```bash
python -m novelreel make truyen.epub --mode quick
python -m novelreel make truyen.epub --mode full --from 3 --to 3 --art ./tranh
python -m novelreel make truyen.txt --mode deep --minutes 12 --no-draw --art ./tranh   # chỉ dùng tranh gốc
python -m novelreel resume <mã dự án>                                                 # làm tiếp
```

**Để nhân vật giống nhau giữa các cảnh**
- Đặt tên file tranh theo tên nhân vật, ví dụ `Lan Anh.jpg`. Không đặt thì AI tự xem tranh và nhận người.
- Xem lại hồ sơ nhân vật trước khi vẽ. Tranh mẫu và phần tả ngoại hình quyết định nhiều nhất.
- Nhân vật xuất hiện nhiều lần mà chưa có tranh gốc sẽ được vẽ chân dung trước, rồi lấy chân dung đó làm mẫu.

**Để không tốn quá tay**
- Trang dự án hiện số tranh còn phải vẽ, kèm giá ước tính với model `fal` mặc định.
- Tăng `SECONDS_PER_PICTURE` để ít tranh hơn, giảm `REFERENCES` để tranh trên `fal` rẻ hơn.
- Chế độ đầy đủ mặc định làm một chương, review mặc định dừng ở khoảng một tập, trừ khi bạn chọn thêm.

Mỗi dự án cho ra `video.mp4`, `video.srt`, `thumbnail.jpg` và `description.txt` có mốc từng chương.

## Mức độ đã kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Đọc truyện, hồ sơ nhân vật, nhận người trong tranh, kịch bản cả ba chế độ | Chạy thật bằng Claude với một truyện ngắn ba chương |
| Giọng đọc, phụ đề, dựng video | Chạy thật trên Windows: video 115 giây dựng trong 70 giây, máy i5-1135G7 4 nhân |
| Giao diện web | Đã bấm thử trong Edge |
| **Nguồn vẽ tranh** | **Mới thử với máy chủ giả.** Yêu cầu viết theo tài liệu của từng dịch vụ, nhưng chưa vẽ tranh thật nào |
| Truyện dài, DOCX và PDF từ sách thật, video dọc, dịch | Mới qua test tự động |

AI có thể kể sai. Hãy đối chiếu kịch bản với truyện trước khi đăng.

## Quyền riêng tư và bản quyền

- Dự án nằm trong thư mục `data` trên máy bạn. Chữ trong truyện và bản thu nhỏ của tranh gốc được gửi tới AI bạn chọn, mô tả cảnh và tranh mẫu tới nguồn vẽ tranh, lời đọc tới dịch vụ giọng.
- Chỉ dùng truyện và tranh bạn có quyền dùng. Chế độ đầy đủ đọc lại toàn bộ tác phẩm nên muốn đăng thì cần tác giả cho phép. NovelReel không tải truyện từ trang web.
- Hãy ghi rõ khi video dùng tranh và giọng AI, vì nền tảng có thể yêu cầu. File mô tả tạo ra đã có sẵn câu này.

## Phát triển

```bash
uv sync --all-groups
uv run python -m pytest
```

| File | Việc |
| --- | --- |
| [book.py](novelreel/book.py) | Đọc file truyện, chương và tranh có sẵn |
| [story.py](novelreel/story.py) | Hồ sơ nhân vật, kịch bản, chia cảnh |
| [images.py](novelreel/images.py) | Tranh mẫu, lời nhắc và nguồn vẽ tranh |
| [tts.py](novelreel/tts.py), [render.py](novelreel/render.py) | Giọng, phụ đề, video |
| [web.py](novelreel/web.py), [static](novelreel/static) | Giao diện |

## Giấy phép

[MIT](LICENSE). Thư viện, model AI và dịch vụ giọng đọc có điều khoản riêng. Cách gửi tranh mẫu tới Agnes tham khảo [agnes-video-generator](https://github.com/lcy362/agnes-video-generator) (MIT).

Tranh trong ảnh chụp là của [David Revoy](https://www.davidrevoy.com), từ [Pepper&Carrot](https://www.peppercarrot.com), giấy phép [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Truyện trong ảnh được viết để thử, không thuộc bộ truyện chính thức.
