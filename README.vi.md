# NovelReel

[English](README.md) | **Tiếng Việt**

**Biến light novel, web novel, manga thành video có giọng đọc, phim và anime thành video review.**

NovelReel đọc truyện, lập hồ sơ nhân vật, chia cảnh rồi vẽ tranh cho từng cảnh, lấy tranh gốc của truyện làm mẫu để nhân vật giữ đúng ngoại hình. Sau đó nó thêm giọng đọc, phụ đề, chuyển động chậm và chuyển cảnh mượt.

![Một dự án trong NovelReel](docs/images/project.jpg)

## Ba chế độ

| Chế độ | Lời đọc | Độ dài thường gặp |
| --- | --- | --- |
| **Đầy đủ** (`full`) | Nguyên văn từng chữ, hoặc bản dịch đầy đủ | Khoảng 1 phút cho 900 ký tự |
| **Review kĩ** (`deep`) | Kể lại theo thứ tự, có động cơ, chi tiết cài cắm và nhận xét | 8-25 phút |
| **Review nhanh** (`quick`) | Mạch chính và những bước ngoặt đắt nhất | Khoảng 2,5 phút |

Ở chế độ đầy đủ, AI chỉ quyết định cảnh bắt đầu và kết thúc ở đâu. Lời đọc do chương trình cắt thẳng từ file của bạn, nên không câu nào bị bỏ hay viết lại.

## Manga, webtoon, comic

Đưa vào file CBZ, ZIP, PDF hoặc EPUB (dòng lệnh nhận cả thư mục ảnh), NovelReel dựng video từ **chính các khung truyện**. Không vẽ gì thêm nên không cần nguồn vẽ tranh.

1. Trang được tách thành khung theo đúng chiều đọc: phải sang trái, trái sang phải, hoặc trên xuống với webtoon. Một model nhỏ tìm khung và nhân vật trong khung (tải 132 MB một lần, chạy bằng CPU); không có model thì cắt theo khoảng trắng, `PANEL_MODEL=0` là chỉ dùng cách này. Trang đôi được đọc từng trang một, khung webtoon bị cắt ngang giữa hai file được nối lại.
2. AI xem từng trang, ghi lại ai làm gì, nói gì trong mỗi khung, dịch lời thoại nếu cần, và bỏ qua quảng cáo, trang ghi công. Khung nào AI sót thì được hỏi lại, vẫn không đọc được thì báo số khung cho bạn. Sau đó AI rà lại cả chương một lượt để gộp nhân vật bị ghi hai tên.
3. AI viết lời kể và chọn khung để chiếu. Bạn sửa được cả hai ở từng cảnh, và đặt được số khung tối đa mỗi chương.
4. Mỗi khung hiện ra đúng lúc giọng đọc nhắc tới nó. Khung cao thì cuộn dọc, khung dẹt thì lia ngang, còn lại phóng chậm về phía nhân vật chính. Cảnh căng thẳng cắt thẳng, cảnh khác hòa hình, sang chương mới thì hòa chậm.

**Đầy đủ** kể lại lần lượt từng khung, **review kĩ** có thêm nhận xét, **review nhanh** chỉ giữ mạch chính. Mỗi thư mục trong file CBZ, ZIP là một chương. AI đọc truyện phải xem được ảnh. File CBR cần đổi sang CBZ trước.

```bash
python -m novelreel make manga.cbz --mode deep
python -m novelreel make webtoon.pdf --manga --direction down --vertical
```

Xưng hô được ghi theo từng cặp nhân vật và đổi được từ một chương nhất định. Sửa ở mục **Nhân vật**, mỗi dòng một chiều: `12: Nam -> Lan: anh / em`. Tiểu thuyết cũng dùng được.

NovelReel không tải truyện từ trang web. Chiếu nhiều khung truyện dễ bị khiếu nại bản quyền kể cả khi là review, nên hãy dùng truyện bạn có quyền dùng.

## Phim và anime

Đưa vào file MP4, MKV, MOV, WEBM hoặc AVI, NovelReel làm bản review kĩ hoặc review nhanh từ **những đoạn ngắn cắt trong chính bộ phim**. Không có chế độ đầy đủ, vì như vậy là chiếu lại phim.

1. Phim được tách thành từng cảnh quay. Lời thoại lấy từ file phụ đề bạn đưa vào (SRT, ASS, VTT), không có thì lấy phụ đề chữ nằm trong phim, không có nữa thì máy tự nghe (tải khoảng 2 GB ở lần đầu cần tới).
2. AI xem mỗi cảnh quay một hình kèm lời thoại, ghi lại ai làm gì, nói gì, và bỏ qua logo, danh sách ghi công.
3. AI viết lời bình, chọn cảnh quay để chiếu, và chọn vài câu thoại gốc đáng nghe. Bạn sửa được cả ba ở từng cảnh.
4. Cảnh quay hiện ra đúng lúc giọng đọc nhắc tới nó. Không đoạn nào chiếu liền quá 7 giây. Tiếng phim để nhỏ dưới lời kể (`FILM_SOUND`, mặc định 15%, 0 là tắt) và to rõ trở lại ở những câu thoại được chọn, có phụ đề dịch.

Mặc định review kĩ dài tối đa 40% phim, review nhanh 20%. Phim nhiều tập thì chọn tập trước ở ô **Tiếp theo của** để giữ nhân vật, xưng hô và mạch chuyện.

```bash
python -m novelreel make phim.mkv --mode deep
python -m novelreel make tap2.mp4 --mode quick --subs tap2.srt --after MÃ_DỰ_ÁN
```

**Bản quyền.** Các nền tảng tự quét cả hình lẫn tiếng, nên video review vẫn có thể bị chặn hoặc mất tiền. Lời bình của riêng bạn giúp ích khi khiếu nại nhưng không bảo đảm. NovelReel không tải phim và không có mẹo né quét.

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
| `fal` | FLUX.2 klein 9B | 0,011 USD mỗi megapixel, tính cả tranh mẫu: khoảng 0,03-0,05 USD một tranh. Đổi `FAL_MODEL` sang `blackforestlabs/flux-3/klein` thì khoảng 0,011 USD |
| `gemini` | gemini-nano-banana-3 | Xem bảng giá của Google |
| `cloudflare` | FLUX.2 klein 4B trên Workers AI | Miễn phí khoảng 45-65 tranh mỗi ngày (10.000 neuron). Xem bên dưới |
| `kaggle` | FLUX.2 klein 4B trên GPU của Kaggle | Miễn phí, chỉ cho dùng cá nhân, phi thương mại. Xem bên dưới |
| `local` | Máy chủ của bạn, có API ảnh kiểu OpenAI | Miễn phí, cần máy đủ mạnh |
| `openai` | gpt-image-2 | Xem bảng giá của OpenAI. Dịch vụ có API ảnh kiểu OpenAI cũng dùng được, chỉ cần đổi `OPENAI_IMAGE_URL` |

Mỗi video chỉ dùng một nguồn, vì mỗi nguồn vẽ một kiểu.

### Vẽ miễn phí bằng Cloudflare, dễ nhất cho máy yếu

1. Tạo tài khoản tại [dash.cloudflare.com](https://dash.cloudflare.com), mở **Workers AI**, chọn dùng **REST API**.
2. Tạo token Workers AI và chép **Account ID**, dán cả hai vào **Cài đặt**.
3. Chọn nguồn `cloudflare` rồi vẽ như bình thường.

Mức cao nhất tính từ [bảng giá](https://developers.cloudflare.com/workers-ai/platform/pricing/) với tranh 1536x864 và ba tranh mẫu. Tranh mẫu nhân vật và tranh vẽ lại cũng tính vào đó. Bộ lọc của Cloudflare đôi khi chặn nhầm cảnh bình thường; NovelReel sẽ diễn đạt lại rồi thử thêm một lần. Hết hạn mức thì hôm sau bấm vẽ để làm tiếp. Cloudflare chỉ nhận tranh mẫu nhỏ hơn 512x512, nên chi tiết nhỏ của nhân vật có thể kém hơn.

### Vẽ bằng Google Colab, tự bấm chạy

Trong trang dự án, mở **Vẽ bằng Google Colab**, tải notebook, đưa lên [Colab](https://colab.research.google.com), chọn T4 GPU rồi bấm **Run all**. Xong thì đưa file `novelreel-colab.zip` về trang dự án. NovelReel không tự điều khiển Colab vì [bản miễn phí không cho phép](https://research.google.com/colaboratory/faq.html).

### Vẽ bằng GPU của Kaggle, máy yếu vẫn dùng được

1. Tạo tài khoản [Kaggle](https://www.kaggle.com) và xác minh số điện thoại.
2. Tạo token ở [kaggle.com/settings/api](https://www.kaggle.com/settings/api), dán vào ô **Kaggle: token** trong **Cài đặt**.
3. Chọn nguồn `kaggle`, lưu, rồi bấm **Vẽ tranh còn thiếu** như bình thường.

NovelReel gửi cả lô tranh lên một notebook **riêng tư**, chờ vẽ xong, tải về rồi xóa notebook và dữ liệu đã gửi. Tắt máy giữa chừng cũng không sao, lần sau bấm vẽ là lấy tiếp.

- **Chỉ dùng cá nhân, phi thương mại** theo [điều khoản Kaggle](https://www.kaggle.com/terms). Video để kiếm tiền thì hãy dùng nguồn khác.
- Mỗi lô phải chờ mở máy và tải model, nên hãy vẽ cả video một lần. Vẽ lại lẻ từng tranh sẽ chậm.
- Kaggle giới hạn số giờ GPU mỗi tuần, xem trong tài khoản của bạn.

**Chưa có nguồn vẽ tranh** thì vẫn làm được video: dùng tranh gốc cho mọi cảnh, tự đưa ảnh vào, hoặc chép lời nhắc của cảnh sang ứng dụng vẽ bất kỳ rồi đưa kết quả về.

### Giọng đọc

| Nguồn | Giọng Việt | Ghi chú |
| --- | --- | --- |
| `edge` (mặc định) | 2 | Miễn phí, nhưng không phải API chính thức |
| `google` | 30 giọng Chirp 3 HD | Cần khóa Google Cloud. Miễn phí 1 triệu ký tự mỗi tháng, sau đó 30 USD một triệu |
| `vieneu` | 25 giọng ba miền | [VieNeu-TTS](https://github.com/pnnbao97/VieNeu-TTS) chạy trên máy bạn, xem bên dưới |
| `openai`, `elevenlabs` | Đa ngôn ngữ | Trả phí |

**VieNeu:** bấm **Cài giọng VieNeu** trong Cài đặt, rồi chọn nguồn giọng `vieneu`. NovelReel cài nó vào môi trường riêng ở `data/vieneu`, tự mở khi cần đọc và tự tắt trước khi dựng hình để trả lại bộ nhớ. Lần mở đầu tiên phải tải thêm model giọng. Muốn dùng máy chủ VieNeu ở máy khác thì đặt `VIENEU_URL`.

Tên riêng đọc sai thì ghi `Kirito = Ki ri tô` vào ô **Cách đọc tên riêng**: giọng đọc theo cách ghi, phụ đề vẫn hiện tên gốc.

**Nhạc và âm thanh nền.** NovelReel tự tạo nhạc êm theo không khí từng cảnh, kèm tiếng mưa, gió, lửa, nên không vướng bản quyền nhạc. Muốn dùng nhạc riêng thì bỏ file `.mp3` bạn được phép dùng vào `assets/music`. Tắt bằng `MUSIC=0` và `NATURE_SOUNDS=0`.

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
- Trước khi vẽ cảnh, mỗi nhân vật chính có một tranh mẫu toàn thân dựa trên tranh gốc. Bấm **3a** trong trang dự án để chỉ vẽ tranh mẫu, rồi duyệt hoặc vẽ lại. Bỏ bước này bằng `CHARACTER_SHEETS=0`.
- Vẽ xong, AI soi từng tranh xem có thừa người, lẫn nhân vật hay dính chữ không, so với ảnh mẫu của từng nhân vật, và tự vẽ lại tối đa hai lần. Tranh vẫn chưa ổn được đánh dấu cho bạn xem. Với Kaggle thì chỉ đánh dấu. Tắt bằng `PICTURE_CHECK=0`.
- Trước khi dựng, AI chỉ ra khuôn mặt nằm ở đâu để cận cảnh không cắt mất đầu nhân vật, và chọn tranh làm ảnh bìa.
- Nhân vật đổi trang phục, bị thương hay lớn lên thì hồ sơ ghi theo chương, ví dụ `12: school uniform`. AI tự ghi khi đọc, bạn sửa được.
- Tranh gốc có nhiều người được cắt riêng từng người làm mẫu, để model không vẽ lẫn mặt.

**Để review đúng truyện và có góc nhìn riêng**
- Mỗi cảnh review ghi lại đoạn truyện mà nó dựa vào. Sau đó AI đối chiếu lại: chỗ sai có trích dẫn chứng minh thì được sửa, chỗ chưa chắc thì tô vàng cho bạn xem.
- Review kĩ còn liệt kê những bước ngoặt có thể đã bị bỏ sót.
- Ghi suy nghĩ của bạn vào ô **Nhận xét của bạn**, AI sẽ đưa vào video. Bạn cũng chọn được kể hết hay giấu kết truyện.

**Để không tốn quá tay**
- Trang dự án hiện số tranh còn phải vẽ, kèm giá ước tính với model `fal` mặc định.
- Tăng `SECONDS_PER_PICTURE` để ít tranh hơn, giảm `REFERENCES` để tranh trên `fal` rẻ hơn.
- Chế độ đầy đủ mặc định làm một chương, review mặc định dừng ở khoảng một tập, trừ khi bạn chọn thêm.

**Nhiều video cho một bộ truyện**
- Viết xong kịch bản một video, bấm **Làm video tiếp theo** để làm các chương kế. Video mới có sẵn nhân vật, xưng hô, nơi chốn, tranh mẫu, nét vẽ và giọng của video trước, kèm bản ghi ngắn chuyện đã xảy ra mà bạn xem và sửa được.
- Tập sau nằm ở file khác thì chọn video trước ở ô **Tiếp theo của** khi tạo dự án.
- Sửa tên, ngoại hình, xưng hô, nơi chốn, nét vẽ hay cách đọc ở một video thì mọi video cùng bộ đổi theo. Chỗ nào bạn đã sửa riêng cho một video thì được giữ. Kịch bản đã viết chỉ đổi tên nhân vật, và video đã dựng thì phải dựng lại.

```bash
python -m novelreel next MÃ_DỰ_ÁN --to 20
python -m novelreel make tap2.epub --after MÃ_DỰ_ÁN
```

**Khi nguồn vẽ hết lượt trong ngày**, NovelReel chuyển sang nguồn kế tiếp trong `IMAGE_FALLBACK` đã có khóa. Mặc định chỉ gồm nguồn miễn phí, nên nó không tự tiêu tiền của bạn. Không còn nguồn nào thì **Làm hết các bước** mượn tranh gốc, vẫn dựng xong video và đánh dấu cảnh cần vẽ lại sau.

**Khi nguồn vẽ từ chối một cảnh**, NovelReel tả lại nhẹ hơn rồi thử thêm một lần, vẫn không được thì tạm dùng tranh gốc hợp nhất và ghi rõ ở cảnh đó.

**Cắt video ngắn từ video dài**
- Có kịch bản rồi thì bấm **Cắt video ngắn**. AI chọn một đến ba đoạn cuốn nhất, viết câu mở đầu cho biết ai đang gặp chuyện gì, đối chiếu câu đó với truyện để không gây hiểu lầm, rồi dựng mỗi đoạn thành video dọc dưới một phút.

```bash
python -m novelreel shorts MÃ_DỰ_ÁN
```

Mỗi dự án cho ra `video.mp4`, `video.srt`, `thumbnail.jpg` và `description.txt` có mốc từng chương.

**Trước khi đăng**
- AI viết ba tên video, lời giới thiệu, hashtag và câu hỏi để ghim. Tên nào cũng phải chỉ ra cảnh chứng minh cho nó. Chép ở mục **Để đăng**, chưa ưng thì bấm **Viết lại**.
- Video dựng xong được soi lại: giọng đọc im hoặc ngắt quãng, đọc quá nhanh hay quá chậm, hình đen, hình đứng, sai độ dài. Bấm vào từng chỗ để xem đúng lúc đó. Máy chỉ báo, bạn quyết định.
- Video ngắn có phụ đề sáng theo từng chữ đang đọc. Đặt `SUBTITLE_WORDS` là `all` để dùng cho mọi video, `0` để tắt.

## Mức độ đã kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Kịch bản bám nguyên văn và bước đối chiếu | Chạy thật bằng Claude với truyện ngắn ba chương, và review nhanh trọn cuốn *The Wonderful Wizard of Oz* (24 chương, 80 tranh) |
| Chiều sâu, cận cảnh, mưa, tuyết, hoa, tàn lửa | Đã dựng và xem khung hình trên tranh thật |
| Vẽ bằng Kaggle | Đã chạy trên Kaggle thật: 5 cảnh ngang hết 15,6 phút tính cả mở máy, khoảng 2 phút mỗi tranh trên mỗi GPU T4 (có hai GPU). Sau đó đã đổi sang cách tính nhanh hơn: 6 tranh mẫu hết khoảng 5 phút kể từ lúc có máy |
| Cloudflare | Đã chạy với tài khoản thật: 6 tranh mẫu hết 9 giây, 22 cảnh hết 31 giây |
| AI soi tranh | Chạy trên 22 tranh đó: đánh dấu 11 tranh, vẽ lại một lần còn 5. Bốn cảnh trong số này phải viết lại mô tả đơn giản hơn bằng tay |
| Notebook Colab | Mới qua test tự động |
| Nhạc và âm thanh tự tạo | Đã đo âm lượng, chưa đánh giá bằng tai |
| Giọng VieNeu | Chạy thật trên i5-1135G7 không có GPU: khoảng 0,6 giây cho mỗi giây tiếng. Chưa đánh giá bằng tai |
| Giọng Google | Mới thử với máy chủ giả |
| Đọc truyện, hồ sơ nhân vật, nhận người trong tranh, kịch bản cả ba chế độ | Chạy thật bằng Claude với một truyện ngắn ba chương |
| Truyện tranh | Chạy thật bằng Claude với hai tập webcomic mở Pepper&Carrot (16 trang, 64 khung, đọc trái sang phải): nhận đúng khung, người nói và trang ghi công; video review kĩ gần 4 phút làm hết 11 phút, quá nửa là chờ giọng miễn phí và dựng hình. Sau đó với 26 trang đen trắng, đọc phải sang trái của *Give My Regards to Black Jack* (SHUHO SATO): đọc đủ 131 khung, video review gần 4 phút làm hết chưa tới 10 phút |
| Tách khung | 40 trang của bộ đó: đúng khung và đúng thứ tự cả 40 trang, kiểm tra bằng mắt; bản cũ chỉ đúng 10. Rãnh nghiêng, khung nhỏ lồng trong khung lớn và cột so le vẫn có thể sai |
| Kể tiếp ở video thứ hai | Viết kịch bản thật bằng Claude cho 14 trang tiếp theo của bộ đó: giữ đúng tên, xưng hô và chuyện cũ. Không có video đầu thì nhân vật chính không có tên và xưng hô khác đi. Sau đó làm ba video nối tiếp từ chương 1 đến 9 của *The Wonderful Wizard of Oz*, mỗi video khoảng một phút: giữ được nhân vật, xưng hô và chuyện cũ. Tên mới và cách đọc ghi ở video thứ hai đã sang đủ hai video kia |
| Phim và anime | Chạy thật bằng Claude với hai phim giấy phép mở. *Tears of Steel* (12 phút, có phụ đề chính thức): 158 cảnh quay, đã dựng review kĩ 4 phút 48 giây và ba video ngắn khổ dọc, thêm một kịch bản review nhanh. *Morevna* tập 3 (10 phút, không có phụ đề): máy nghe hết 90 giây, đúng phần lớn lời thoại, đã dựng review nhanh. Đã đối chiếu khung hình và kịch bản với phim bằng mắt, chưa đánh giá âm thanh bằng tai. Chưa thử phim dài, tập 24 phút, phim nhiều tập và phim nói tiếng khác |
| Tên và lời giới thiệu, soi video, phụ đề sáng từng chữ | Viết thật bằng Claude cho một review phim và một video *Oz*. Soi hình ba video đã dựng, không báo gì; thử với file cố ý làm hỏng thì bắt được. Dựng lại một video ngắn và xem bốn khung hình |
| Video dọc, video ngắn | Video *Oz* thứ hai làm khổ dọc, và đã cắt video ngắn dài khoảng 30 giây từ cả ba video. Đã xem bố cục từng khung hình; chưa biết có giữ được người xem không |
| Webtoon, trang đôi, PDF truyện tranh | Một dải dài ghép từ khung manga đã chạy trọn thành video dọc 68 giây: 36 khung, không sót và không bị cắt ngang. Chưa tìm được webtoon có giấy phép mở để thử. Trang đôi và PDF: mới qua test tự động |
| Giọng đọc, phụ đề, dựng video | Chạy thật trên Windows với giọng Edge: video 254 giây có chiều sâu và hiệu ứng dựng trong 209 giây, máy i5-1135G7 4 nhân, trong lúc máy còn chạy việc khác |
| Giao diện web | Đã bấm thử trong Edge |
| Agnes, fal, Gemini, OpenAI, máy chủ vẽ riêng | **Mới thử với máy chủ giả.** Yêu cầu viết theo tài liệu của từng dịch vụ |
| Review kĩ và chế độ đầy đủ với truyện dài, DOCX và PDF từ sách thật, video dọc, dịch | Mới qua test tự động |

AI có thể kể sai. Hãy đối chiếu kịch bản với truyện trước khi đăng.

## Quyền riêng tư và bản quyền

- Dự án nằm trong thư mục `data` trên máy bạn. Chữ trong truyện và bản thu nhỏ của tranh gốc (với phim là lời thoại và mỗi cảnh quay một hình) được gửi tới AI bạn chọn, mô tả cảnh và tranh mẫu tới nguồn vẽ tranh, lời đọc tới dịch vụ giọng. Với `kaggle`, các thứ này được tải lên tài khoản Kaggle của bạn ở chế độ riêng tư rồi xóa sau khi lấy tranh.
- YouTube không cho kiếm tiền từ video [chỉ đọc lại nội dung của người khác](https://support.google.com/youtube/answer/1311392), kể cả khi được phép. Trang dự án sẽ nhắc trước khi bạn đăng.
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
| [comic.py](novelreel/comic.py), [detect.py](novelreel/detect.py) | Trang truyện tranh, tách khung, đọc khung |
| [film.py](novelreel/film.py), [hearing.py](novelreel/hearing.py) | Cảnh quay, lời thoại, đoạn phim |
| [images.py](novelreel/images.py) | Tranh mẫu, lời nhắc và nguồn vẽ tranh |
| [publish.py](novelreel/publish.py), [faults.py](novelreel/faults.py) | Tên và lời giới thiệu, soi video đã dựng |
| [tts.py](novelreel/tts.py), [render.py](novelreel/render.py) | Giọng, phụ đề, video |
| [sound.py](novelreel/sound.py) | Nhạc và âm thanh nền tự tạo |
| [remote.py](novelreel/remote.py), [colab.py](novelreel/colab.py), [worker.py](novelreel/worker.py) | Vẽ trên GPU của Kaggle và Colab |
| [depth.py](novelreel/depth.py), [effects.py](novelreel/effects.py) | Chiều sâu, mưa, tuyết |
| [web.py](novelreel/web.py), [static](novelreel/static) | Giao diện |

## Giấy phép

[MIT](LICENSE). Các model tìm khung truyện được ghi nguồn trong [NOTICE](NOTICE). Thư viện, model AI và dịch vụ giọng đọc có điều khoản riêng. Cách gửi tranh mẫu tới Agnes tham khảo [agnes-video-generator](https://github.com/lcy362/agnes-video-generator) (MIT).

Tranh trong ảnh chụp là của [David Revoy](https://www.davidrevoy.com), từ [Pepper&Carrot](https://www.peppercarrot.com), giấy phép [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Truyện trong ảnh được viết để thử, không thuộc bộ truyện chính thức.
