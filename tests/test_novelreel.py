import base64
import io
import json
import re
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import httpx
import numpy as np
import pytest
from PIL import Image

from novelreel import book, colab, comic, config, depth, effects, faults, film, hearing, images, llm, project, publish, remote, render, series, settings, shorts, stop, story, tts, vieneu, web, worker

TEXT = """Chương 1: Cơn mưa
Lan đứng dưới mái hiên. Trời mưa rất to! "Cậu có ô không?" Minh hỏi.
Lan lắc đầu. Hai người cùng chạy qua cánh đồng.
Chương 2: Ngôi đền
Ngôi đền cổ hiện ra giữa rừng. Bên trong có ánh lửa. Lan nắm chặt tay Minh."""


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in [*settings.FIELDS, "FONT"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(config, "ENV", tmp_path / ".env")
    monkeypatch.setenv("PANEL_MODEL", "0")
    monkeypatch.setattr(images, "WAIT", 0)
    images.SPENT.clear()
    monkeypatch.setattr(depth, "near", lambda path: None)
    monkeypatch.setattr(llm, "complete", lambda *a: pytest.fail("không được gọi AI thật"))
    web.STATE.update(running=False, key="", message="", error="", done="")


def jpeg(color="teal", size=(800, 1100)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


def novel(tmp_path, text=TEXT, name="Truyện thử.txt") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


POST = {"titles": [{"text": "Ngôi đền giữa rừng giấu điều gì", "from": 1}, {"text": "Hai người chạy mưa gặp chuyện lạ", "from": 2}, {"text": "Tên không có bằng chứng", "from": 999}],
        "intro": "Review truyện thử.", "tags": ["#review truyện", "Truyện-thử", "x"], "question": "Bạn có bước vào không?"}


def fake_ai(monkeypatch, **answers):
    """Trả lời theo loại lời nhắc; ghi lại mọi lời nhắc đã gửi."""
    asked = []

    def complete(system, user, pictures=()):
        kind = next(k for k, mark in (("posting", "phần chữ để đăng một video"), ("hooks", "đối chiếu câu mở đầu"), ("finding", "Tìm tranh gốc có thể có mặt"), ("picking", "video dọc dưới một phút"), ("recalling", "các video trước của một bộ truyện"), ("shots", "xem phim để chuẩn bị"), ("filming", "Người xem đang nhìn thấy phim"), ("panels", "đọc truyện tranh để chuẩn bị"), ("telling", "Người xem đang nhìn thấy khung truyện"), ("seeing", "xem tranh minh họa gốc"), ("cutting", "chia nguyên văn"), ("translating", "dịch giả văn học"), ("rewriting", "sửa một cảnh"), ("choosing", "chọn tranh có sẵn"), ("feeling", "không khí nhạc nền"), ("inspecting", "kiểm tra tranh minh họa"), ("aiming", "chọn góc máy"), ("checking", "đối chiếu lời bình"), ("shortening", "rút gọn các bản tóm tắt"),
                                      ("writing", "viết lời bình"), ("reading", "đọc tiểu thuyết")) if mark in system)
        asked.append((kind, system, user, list(pictures)))
        reply = answers.get(kind, {"feeling": {"moods": {}}, "inspecting": {"bad": []}, "hooks": {"wrong": []}, "finding": {"found": {}}, "posting": POST, "aiming": {"pictures": []}}.get(kind)) or answers[kind]
        return json.dumps(reply(user) if callable(reply) else reply, ensure_ascii=False)

    monkeypatch.setattr(llm, "complete", complete)
    return asked


READ = {"summary": "Lan và Minh tránh mưa rồi tìm thấy ngôi đền.", "people": [{"name": "Lan", "aliases": ["cô bé"], "look": "girl, black hair", "role": "nữ chính", "address": "tớ - cậu"},
                                                                            {"name": "Minh", "look": "boy, brown hair"}], "places": [{"name": "Ngôi đền", "look": "old shrine"}]}


def cutting(user):
    last = max(int(n) for n in re.findall(r"^\[(\d+)\]", user, re.M))
    ends = sorted({max(1, last // 2), last})
    return {"scenes": [{"to": e, "image": f"Lan runs {e}", "people": ["cô bé", "Người lạ"], "place": "Ngôi đền", "original": 0} for e in ends]}


def silent_voice(monkeypatch, seconds=1.0):
    def speak(text, path, voice="", language="", says=""):
        render.ffmpeg("-f", "lavfi", "-i", f"sine=d={seconds}", "-f", "mp3", path)
        path.with_suffix(".json").write_text("[]", encoding="utf-8")

    monkeypatch.setattr(tts, "speak", speak)


# --- đọc file ---

def test_text_is_split_by_chapter_names():
    chapters = book.split(TEXT)
    assert [c["title"] for c in chapters] == ["Chương 1: Cơn mưa", "Chương 2: Ngôi đền"]
    assert chapters[1]["text"].startswith("Ngôi đền cổ")
    assert [c["title"] for c in book.split("第一章 旅立ち\n少年は歩いた。\n第二章 森\n暗い森だった。")] == ["第一章 旅立ち", "第二章 森"]


def test_table_of_contents_does_not_become_chapters():
    chapters = book.split("Chương 1: A\nChương 2: B\n" + "Chương 1: A\nnội dung một\nChương 2: B\nnội dung hai")
    assert [c["text"] for c in chapters] == ["nội dung một", "nội dung hai"]


def test_long_text_without_chapters_is_cut_into_parts():
    text = "\n".join(f"Đoạn {i} " + "chữ " * 100 for i in range(120))
    chapters = book.split(text)
    assert len(chapters) > 2 and "\n".join(c["text"] for c in chapters) == book.tidy(text)


@pytest.mark.parametrize("text", [TEXT, "Một câu rất dài, " * 80 + "hết.", "「行くぞ！」彼は言った。雨が降る。" * 30, "…\n\n!!!", "Không dấu chấm"])
def test_sentences_never_lose_a_character(text):
    pieces = book.sentences(text)
    assert "".join(book.sentences(text, short=0)) == text
    assert "".join(pieces) == text and all(len(p) < 400 for p in pieces)


def epub(tmp_path) -> Path:
    path = tmp_path / "sach.epub"
    long = "Nội dung chương. " * 60
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/c.opf"/></rootfiles></container>')
        z.writestr("OEBPS/c.opf", """<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>Rừng Sương</dc:title></metadata><manifest>
<item id="n" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/><item id="cover" href="i/cover.jpg" media-type="image/jpeg" properties="cover-image"/>
<item id="p" href="page.xhtml"/><item id="a" href="t/a%20b.xhtml"/><item id="b" href="t/b.xhtml"/><item id="c" href="t/c.xhtml"/></manifest>
<spine><itemref idref="p"/><itemref idref="a"/><itemref idref="b"/><itemref idref="c"/></spine></package>""")
        z.writestr("OEBPS/nav.xhtml", '<html><a href="t/a%20b.xhtml">Khởi đầu</a><a class="x" href="t/c.xhtml#s">Kết &amp; mở</a></html>')
        z.writestr("OEBPS/page.xhtml", "<html><body><p>Bản quyền</p></body></html>")
        z.writestr("OEBPS/t/a b.xhtml", f'<html><head><title>bỏ</title></head><body><p><ruby>漢<rt>かん</rt></ruby>{long}</p><img src="../i/one.jpg"/></body></html>')
        z.writestr("OEBPS/t/b.xhtml", f"<html><body><p>Tiếp nối. {long}</p></body></html>")
        z.writestr("OEBPS/t/c.xhtml", f'<html><body><svg><image xlink:href="../i/tiny.jpg"/></svg><p>{long}</p></body></html>')
        z.writestr("OEBPS/i/cover.jpg", jpeg("red"))
        z.writestr("OEBPS/i/one.jpg", jpeg("blue"))
        z.writestr("OEBPS/i/tiny.jpg", jpeg("blue", (60, 60)))
    return path


def test_epub_gives_chapters_title_and_art(tmp_path):
    chapters, art, title = book.read(epub(tmp_path))
    assert title == "Rừng Sương" and [c["title"] for c in chapters] == ["Khởi đầu", "Kết & mở"]
    assert "Tiếp nối" in chapters[0]["text"] and chapters[0]["text"].startswith("漢Nội") and "bỏ" not in chapters[0]["text"]
    assert len(art) == 2 and Image.open(io.BytesIO(art[0])).getpixel((5, 5))[0] > 200


def test_broken_and_unknown_files_are_refused(tmp_path):
    bad = tmp_path / "a.epub"
    bad.write_bytes(b"khong phai zip")
    for path in (bad, novel(tmp_path, name="a.exe"), novel(tmp_path, "", "b.txt")):
        with pytest.raises(ValueError):
            book.read(path)


def test_docx_and_pdf(tmp_path):
    path = tmp_path / "a.docx"
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {w}><w:body>" + "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in ("Chương 1", "Xin chào.", "Chương 2", "Tạm biệt.")) + "</w:body></w:document>")
        z.writestr("word/media/x.png", jpeg())
    chapters, art, _ = book.read(path)
    assert [c["text"] for c in chapters] == ["Xin chào.", "Tạm biệt."] and len(art) == 1


# --- dự án ---

def test_full_mode_starts_with_one_chapter_and_review_with_a_volume(tmp_path):
    assert project.load(project.create(novel(tmp_path), mode="full"))["last"] == 1
    assert project.load(project.create(novel(tmp_path), mode="quick"))["last"] == 2
    many = [{"title": "", "text": "x" * 100_000}] * 50
    assert project.default_last(many, 3, "deep") == 6


def test_project_keys_cannot_leave_the_folder():
    for key in ("..", "../../x", "a/b", "", "khongcogi"):
        with pytest.raises(ValueError):
            project.folder(key)


# --- kịch bản ---

def test_full_mode_reads_every_word(tmp_path, monkeypatch):
    asked = fake_ai(monkeypatch, reading=READ, cutting=cutting)
    key = project.create(novel(tmp_path), mode="full", last=2)
    story.script(key)
    data = project.load(key)
    flat = lambda t: re.sub(r"\s+", "", t)
    assert flat("".join(s["voice"] for s in data["scenes"])) == flat("".join(c["text"] for c in project.chapters(key)))
    assert data["scenes"][0]["people"] == ["Lan"]  # biệt danh đổi về tên chính, người lạ bị bỏ
    assert {s["chapter"] for s in data["scenes"]} == {1, 2}
    before = len(asked)
    story.script(key)
    assert len(asked) == before  # chạy lại không hỏi AI nữa


def test_wrong_cuts_are_asked_again(tmp_path, monkeypatch):
    tries = []

    def answer(user):
        tries.append(user)
        return {"scenes": [{"to": 1, "image": "x"}]} if len(tries) == 1 else cutting(user)

    fake_ai(monkeypatch, reading=READ, cutting=answer)
    story.script(project.create(novel(tmp_path), mode="full"))
    assert "câu trả lời bị lỗi" in tries[1]


def test_reading_continues_where_it_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(story, "READ", 100)
    monkeypatch.setattr(story, "parts", lambda chapters, size=100: ["phần một", "phần hai"])
    key = project.create(novel(tmp_path))

    def breaks(user):
        if "phần hai" in user:
            raise RuntimeError("mất mạng")
        return READ

    fake_ai(monkeypatch, reading=breaks)
    with pytest.raises(RuntimeError):
        story.read(key)
    asked = fake_ai(monkeypatch, reading=READ)
    story.read(key)
    assert len(asked) == 1 and "Phần trước: Lan và Minh" in asked[0][2] and "- Lan (cô bé): girl" in asked[0][2]
    assert len(project.load(key)["people"]) == 2


def test_edited_people_are_not_overwritten():
    known = [{"name": "Lan", "aliases": [], "look": "tóc trắng do người dùng sửa"}]
    story.merge(known, [{"name": "lan", "look": "black hair", "role": "nữ chính", "aliases": ["Lan Lan"]}, {"name": ""}, "rác"], ("aliases", "look", "role"))
    assert known == [{"name": "Lan", "aliases": ["Lan Lan"], "look": "tóc trắng do người dùng sửa", "role": "nữ chính"}]


@pytest.mark.parametrize("mode", ["quick", "deep"])
def test_review_modes_write_a_script(tmp_path, monkeypatch, mode):
    def writing(user):
        goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
        return {"scenes": [{"voice": "chữ " * (goal // 4), "from": 1, "to": 2, "image": "Lan", "people": ["Lan"]} for _ in range(4)]}

    asked = fake_ai(monkeypatch, reading=READ, writing=writing, checking={"problems": []})
    key = project.create(novel(tmp_path), mode=mode, minutes=2)
    story.script(key)
    assert len(project.load(key)["scenes"]) == 4
    assert "Ngôi đền cổ hiện ra" in next(u for kind, _, u, _ in asked if kind == "writing")  # truyện ngắn thì đưa nguyên văn


def test_long_deep_review_is_written_in_sections(tmp_path, monkeypatch):
    def writing(user):
        goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
        return {"scenes": [{"voice": "chữ " * goal, "image": "Lan", "from": 1, "to": 1}]}

    asked = fake_ai(monkeypatch, reading=READ, writing=writing, checking={"problems": []})
    text = "\n".join(f"Chương {n}: Tên\n" + "Câu chuyện tiếp diễn. " * 1000 for n in range(1, 5))
    key = project.create(novel(tmp_path, text), mode="deep", minutes=20)
    story.script(key)
    prompts = [u for kind, _, u, _ in asked if kind == "writing"]
    assert len(prompts) == 3 and "đoạn 1/3" in prompts[0] and "Kết bài" in prompts[-1] and "(chưa có)" not in prompts[1]


def test_long_story_keeps_its_ending_and_its_turning_points(tmp_path, monkeypatch):
    """Truyện dài: đoạn trích phải có mọi sự kiện không thể bỏ, và phần cuối không bị cắt khỏi mạch truyện."""
    def reading(user):
        n = int(re.search(r"\[(\d+)\] BƯỚC NGOẶT", user).group(1))
        return {**READ, "summary": "Tóm tắt dài. " * 400 + "KẾT PHẦN", "events": [{"what": "Bước ngoặt", "from": n, "to": n, "kind": "turn", "weight": 3}, {"what": "hỏng", "from": "x", "to": None}]}

    def writing(user):
        goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
        n = int(re.search(r"\[(\d+)\] BƯỚC NGOẶT", user).group(1))
        return {"scenes": [{"voice": "chữ " * goal, "image": "Lan", "from": n, "to": n}]}

    filler = "\n".join("Câu chuyện tiếp diễn không có gì lạ. " * 8 for _ in range(40))
    text = "\n".join(f"Chương {n}: Tên\n{filler}\nBƯỚC NGOẶT {n}.\n{filler}" for n in range(1, 13))
    asked = fake_ai(monkeypatch, reading=reading, writing=writing, checking={"problems": []}, shortening=lambda u: {"summary": f"Gộp {u.count('KẾT PHẦN')} phần"})
    key = project.create(novel(tmp_path, text), mode="quick", minutes=2, last=12)
    story.script(key)
    prompt, data = next(u for kind, _, u, _ in asked if kind == "writing"), project.load(key)
    assert all(f"BƯỚC NGOẶT {n}." in prompt for n in range(1, 13))
    assert len(prompt) < story.SOURCE * 1.4 + story.OUTLINE
    assert sum(int(n) for n in re.findall(r"Gộp (\d+) phần", prompt)) == len(data["summaries"])
    assert data["scenes"][0]["at"] == 1 and data["scenes"][0]["chapter"] == 0
    part, line = data["scenes"][0]["cite"][:2]
    assert story.lines_of(story.parts(project.chapters(key))[part])[line - 1][1].startswith("BƯỚC NGOẶT 1.")


def test_false_claims_are_fixed_only_with_a_real_quote(tmp_path, monkeypatch):
    def writing(user):
        goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
        return {"scenes": [{"voice": f"Cảnh{n} " + "chữ " * (goal // 3), "from": 1, "to": 2, "image": "Lan", "people": ["Lan"]} for n in range(3)]}

    def checking(user):
        ids = [int(n) for n in re.findall(r"### Cảnh (\d+)", user)]
        voice = "Lan lắc đầu, " + "chữ " * 125
        return {"problems": [{"id": ids[0], "wrong": "Lan gật đầu", "quote": "Trời mưa rất to!", "voice": voice}, {"id": ids[1], "wrong": "bịa", "quote": "Câu này không có trong truyện", "voice": voice}, {"id": 999, "wrong": "lạ"}]}

    fake_ai(monkeypatch, reading={**READ, "events": [{"what": "Vào đền", "from": 4, "to": 5, "weight": 3}]}, writing=writing, checking=checking)
    key = project.create(novel(tmp_path), mode="deep", minutes=2, last=2)
    story.script(key)
    one, two, three = project.load(key)["scenes"]
    assert one["voice"].startswith("Lan lắc đầu") and one["before"].startswith("Cảnh0") and "Đã sửa" in one["doubt"]
    assert two["voice"].startswith("Cảnh1") and "Cần xem lại" in two["doubt"]
    assert "doubt" not in three and project.load(key)["missed"] == ["Vào đền"]
    web.save_scene(key, {"id": one["id"], "undo": True})
    assert project.load(key)["scenes"][0]["voice"].startswith("Cảnh0")


def test_looks_follow_the_story(tmp_path):
    data = {"people": [{"name": "Lan", "aliases": [], "look": "black hair"}], "places": []}
    lines = [(1, "a"), (5, "b"), (9, "c")]
    story.note_events(data, 0, lines, {"changes": [{"name": "lan", "line": 2, "look": "red coat"}, {"name": "Lan", "line": 3, "look": "arm in a sling"}, {"name": "Lạ", "line": 1, "look": "x"}]})
    lan = data["people"][0]
    assert story.look_at(lan, 1) == "black hair" and "red coat" in story.look_at(lan, 5) and "sling" in story.look_at(lan, 30) and "red coat" not in story.look_at(lan, 30)
    assert web.states("12: áo mới\nsai\n3:  mưa ") == [{"from": 3, "look": "mưa"}, {"from": 12, "look": "áo mới"}] and web.states(web.states("4: a")) == [{"from": 4, "look": "a"}]


def test_translation_keeps_the_source(tmp_path, monkeypatch):
    fake_ai(monkeypatch, reading=READ, cutting=cutting, translating=lambda user: {"lines": {n: f"bản dịch {n}" for n in re.findall(r"^\[(\d+)\]", user, re.M)}})
    key = project.create(novel(tmp_path), mode="full", translate=True, language="English")
    story.script(key)
    scenes = project.load(key)["scenes"]
    assert all(s["voice"] == f"bản dịch {s['id']}" and s["source"] for s in scenes)


def test_art_is_matched_by_file_name_then_by_ai(tmp_path, monkeypatch):
    asked = fake_ai(monkeypatch, reading=READ, seeing={"pictures": [{"n": 1, "who": [], "about": "bìa", "text": True}, {"n": 2, "who": ["Minh", "Ai đó"], "about": "cậu bé", "solo": True}], "style": "watercolor"})
    key = project.create(novel(tmp_path))
    project.add_art(key, jpeg(), "Lan.png")
    project.add_art(key, jpeg("navy"), "anh 2.png")
    story.prepare(key)
    data = project.load(key)
    assert {p["name"]: p["art"] for p in data["people"]} == {"Lan": 1, "Minh": 2} and data["style"] == "watercolor"
    assert len(asked[-1][3]) == 2


# --- vẽ tranh ---

def ready(tmp_path, monkeypatch, mode="full"):
    fake_ai(monkeypatch, reading=READ, cutting=cutting, choosing={"scenes": {"1": 1, "2": 99}}, seeing={"pictures": [{"n": 1, "who": ["Lan"], "about": "Lan", "solo": True}], "style": "ink"})
    key = project.create(novel(tmp_path), mode=mode, last=2)
    project.add_art(key, jpeg(), "Lan.jpg")
    story.script(key)
    return key


class Api:
    """Máy chủ vẽ tranh giả, ghi lại yêu cầu."""

    def __init__(self, monkeypatch, answer):
        self.calls = []

        def post(url, headers=None, timeout=None, **options):
            self.calls.append((url, headers, options))
            code, data = answer(len(self.calls))
            return httpx.Response(code, json=data, request=httpx.Request("POST", url))

        monkeypatch.setattr(httpx, "post", post)


B64 = {"data": [{"b64_json": base64.b64encode(jpeg("orange", (1536, 864))).decode()}]}


def test_agnes_gets_the_original_art_of_people_in_the_scene(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_SHEETS", "0")
    key = ready(tmp_path, monkeypatch)
    monkeypatch.setenv("AGNES_API_KEY", "k")
    api = Api(monkeypatch, lambda n: (200, B64))
    assert images.draw(key) == 0
    body = api.calls[0][2]["json"]
    assert body["size"] == "1536x864" and body["extra_body"]["image"][0].startswith("data:image/jpeg;base64,")
    assert "Reference image 1 shows the character Lan" in body["prompt"] and "ink" in body["prompt"] and "old shrine" in body["prompt"]
    assert all(project.picture_of(key, s) for s in project.load(key)["scenes"])
    before = len(api.calls)
    images.draw(key)
    assert len(api.calls) == before  # đã đủ tranh thì không vẽ thêm


def test_request_shapes_of_other_services(monkeypatch):
    for name in images.KEYS.values():
        monkeypatch.setenv(name, "k")
    data_uri = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
    api = Api(monkeypatch, lambda n: (200, {"images": [{"url": data_uri}]}))
    assert images.fal("p", [b"r"], True) == jpeg()
    assert api.calls[0][0].endswith("/klein/9b/edit") and api.calls[0][1]["Authorization"] == "Key k" and api.calls[0][2]["json"]["image_size"]["height"] == 1536
    api = Api(monkeypatch, lambda n: (200, {"candidates": [{"content": {"parts": [{"text": "đây"}, {"inlineData": {"data": base64.b64encode(b"anh").decode()}}]}}]}))
    assert images.gemini("p", [b"r"], False) == b"anh"
    assert api.calls[0][2]["json"]["generationConfig"]["imageConfig"] == {"aspectRatio": "16:9"} and "k" not in api.calls[0][0].split("/")
    api = Api(monkeypatch, lambda n: (200, B64))
    images.openai("p", [b"1", b"2"], False)
    images.openai("p", [], False)
    assert api.calls[0][0].endswith("/images/edits") and len(api.calls[0][2]["files"]) == 2 and api.calls[1][0].endswith("/images/generations")


def test_bad_key_stops_at_once_and_busy_is_retried(tmp_path, monkeypatch):
    key = ready(tmp_path, monkeypatch)
    monkeypatch.setenv("AGNES_API_KEY", "k")
    api = Api(monkeypatch, lambda n: (401, {"error": "bad key"}))
    with pytest.raises(images.NotReady):
        images.draw(key)
    assert len(api.calls) <= 3
    api = Api(monkeypatch, lambda n: (429, {}) if n == 1 else (200, B64))
    images.agnes("p", [], False)
    assert len(api.calls) == 2


def test_one_failed_scene_does_not_stop_the_rest(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_SHEETS", "0")
    key = ready(tmp_path, monkeypatch)
    monkeypatch.setenv("AGNES_API_KEY", "k")
    Api(monkeypatch, lambda n: (400, {"error": "blocked"}) if n == 1 else (200, B64))
    assert images.draw(key) == 1
    scenes = project.load(key)["scenes"]
    assert sum(bool(s["picture"]) for s in scenes) == len(scenes) - 1 and sum("blocked" in s["error"] for s in scenes) == 1


def test_people_without_art_get_a_portrait_first(tmp_path, monkeypatch):
    fake_ai(monkeypatch, reading=READ, cutting=cutting)
    key = project.create(novel(tmp_path), mode="full", last=2)
    story.script(key)
    monkeypatch.setenv("AGNES_API_KEY", "k")
    api = Api(monkeypatch, lambda n: (200, B64))
    images.draw(key)
    assert "Character reference" in api.calls[0][2]["json"]["prompt"] and "extra_body" in api.calls[1][2]["json"]
    assert project.load(key)["people"][0]["art"] == 1


def test_black_or_broken_pictures_are_refused():
    for data in (jpeg("black"), b"khong phai anh"):
        with pytest.raises(RuntimeError):
            images.checked(data)


# --- giọng, phụ đề, video ---

def test_captions_follow_the_voice():
    text = "Lan chạy qua cánh đồng, mưa rơi trắng trời. Minh đuổi theo phía sau rất xa."
    words = [[w.strip(",."), i * 0.5, i * 0.5 + 0.4] for i, w in enumerate(text.split())]
    lines = render.captions(text, words, 9, 45)
    assert " ".join(t for t, _, _ in lines) == text and lines[1][0].startswith("Minh") and lines[1][1] == words[9][1]
    assert all(a < b for _, a, b in lines) and lines[-1][2] == 9
    assert [t for t, _, _ in render.captions("雨が降る。彼は走った。" * 4, [], 10, 20)]


def test_captions_do_not_leave_a_lone_word():
    text = "Theo tiếng chuông họ tìm thấy một ngôi nhà nhỏ ở giữa đám nấm khổng lồ. Mèo chạy tới cào cửa."
    lines = [t for t, _, _ in render.captions(text, [], 8, 64)]
    assert " ".join(lines) == text and all(len(t.split()) > 3 and len(t) <= 64 for t in lines)


def test_symbols_are_not_read_aloud():
    assert tts.spoken("***\n— Đi thôi! [1] ■■") == "— Đi thôi! 1"


@pytest.mark.parametrize("language,code", [("tiếng Việt", "vi"), ("English", "en"), ("日本語", "ja"), ("tiếng Nhật", "ja"), ("pt-BR", "vi")])
def test_language_codes(language, code):
    assert tts.code(language) == code


@pytest.mark.parametrize("shape", ["wide", "tall"])
def test_video_has_sound_pictures_and_the_right_length(tmp_path, monkeypatch, shape):
    monkeypatch.setitem(project.SIZES, shape, (320, 180) if shape == "wide" else (180, 320))
    silent_voice(monkeypatch)
    key = ready(tmp_path, monkeypatch)
    project.edit(key, lambda p: p.update(shape=shape))
    story.reuse(key)
    images.keep(key, 2, jpeg("orange", (1536, 864)))
    video = render.render(key)
    data = project.load(key)
    expect = sum(1.0 + (render.CHAPTER_PAUSE if n in (1, 3) else render.PAUSE) for n in range(len(data["scenes"])))
    assert abs(render.seconds_of(video) - expect) < 0.3
    info = render.ffmpeg("-i", video, "-f", "null", "-")
    assert "Audio: aac" in info and ("320x180" if shape == "wide" else "180x320") in info
    folder = project.folder(key)
    assert "-->" in (folder / "video.srt").read_text(encoding="utf-8") and (folder / "thumbnail.jpg").stat().st_size > 1000 and "AI" in (folder / "description.txt").read_text(encoding="utf-8")
    said = {p.name: p.stat().st_mtime_ns for p in (folder / "voice").glob("*.mp3")}
    web.save_scene(key, {"id": 1, "voice": "Lời mới."})
    render.speak(key)
    assert all((folder / "voice" / n).stat().st_mtime_ns == t for n, t in said.items()) and len(list((folder / "voice").glob("*.mp3"))) == len(said) + 1


def test_motion_never_leaves_the_picture(tmp_path):
    path = tmp_path / "a.jpg"
    path.write_bytes(jpeg("white", (1536, 864)))
    for number in range(8):
        shot = render.Shot(path, (320, 180), 0, 5, number)
        shot.prepare()
        for now in (0, 2.5, 5.7):
            frame = shot.frame(now)
            assert frame.shape == (180, 320, 3) and frame.min() > 240


def test_near_and_far_move_apart(tmp_path, monkeypatch):
    path = tmp_path / "a.png"
    stripes = np.zeros((900, 1600, 3), np.uint8)
    stripes[:, 400:420] = stripes[:, 1200:1220] = 255
    cv2.imwrite(str(path), stripes)
    near = np.zeros((90, 160), np.float32)
    near[:, 80:] = 1  # nửa phải ở gần
    monkeypatch.setattr(depth, "near", lambda path: near)
    shot = render.Shot(path, (1600, 900), 0, 5, 0)
    shot.prepare()

    def gap(now):
        row = shot.frame(now)[450, :, 0].astype(float)
        middle = lambda a, b: float((row[a:b] * np.arange(a, b)).sum() / row[a:b].sum())
        return middle(800, 1600) - middle(0, 800)

    flat = render.Shot(path, (1600, 900), 0, 5, 0)
    monkeypatch.setattr(depth, "near", lambda path: None)
    flat.prepare()
    zoomed = [gap(0), gap(5.7)]
    shot = flat
    assert abs((zoomed[1] - zoomed[0]) - (gap(5.7) - gap(0))) > 15


def test_effects_move_smoothly_and_only_when_asked():
    dark = np.full((180, 320, 3), 40, np.uint8)
    assert effects.add(dark.copy(), "", 1).max() == 40
    for name in effects.COUNT:
        a, b = effects.add(dark.copy(), name, 1.0), effects.add(dark.copy(), name, 1.5)
        assert (a != dark).any() and (a != b).any() and (a == effects.add(dark.copy(), name, 1.0)).all()
    assert set(story.EFFECTS) == set(effects.COUNT)


def test_long_pictures_get_a_close_view(tmp_path):
    wide, tall = tmp_path / "w.jpg", tmp_path / "t.jpg"
    wide.write_bytes(jpeg("teal", (1536, 864)))
    tall.write_bytes(jpeg("teal", (800, 1200)))
    shots = render.framings([render.Shot(wide, (320, 180), 0, 5, 0), render.Shot(wide, (320, 180), 5, 23, 1, "rain"), render.Shot(tall, (320, 180), 23, 50, 2)])
    assert [s.close for s in shots] == [False, False, True, False, False] and shots[2].effect == "rain"
    assert all(a.end == b.start for a, b in zip(shots, shots[1:])) and shots[-1].end == 50


def test_camera_is_aimed_once_per_picture(tmp_path, monkeypatch):
    asked = fake_ai(monkeypatch, reading=READ, cutting=cutting, aiming={"pictures": [{"n": 1, "faces": [10, 5, 30, 25], "cover": 8}, {"n": 2, "faces": [50, 5, 40, 25], "cover": 9}, {"n": 99, "faces": [1, 1, 2, 2]}]})
    key = project.create(novel(tmp_path), mode="full")
    story.script(key)
    folder = project.folder(key) / "pictures"
    folder.mkdir(exist_ok=True)
    count = len(project.load(key)["scenes"])
    for n in range(count):
        (folder / f"{n}.jpg").write_bytes(jpeg("teal", (320, 180)))
    project.edit(key, lambda p: [s.update(picture=f"{n}.jpg") for n, s in enumerate(p["scenes"])])
    images.aim(key)
    scenes = project.load(key)["scenes"]
    assert scenes[0]["aim"] == {"of": "0.jpg", "faces": [0.1, 0.05, 0.3, 0.25], "cover": 8}
    assert count < 2 or "aim" not in scenes[1]  # khung ngược thì bỏ, dựng theo cách đoán
    before = len([a for a in asked if a[0] == "aiming"])
    project.edit(key, lambda p: [s.update(aim={"of": s["picture"], "faces": [0, 0, 1, 1], "cover": 1}) for s in p["scenes"]])
    images.aim(key)
    assert len([a for a in asked if a[0] == "aiming"]) == before


def test_close_view_keeps_heads_in_frame(tmp_path):
    picture = np.zeros((864, 1536, 3), np.uint8)
    picture[90:200, 300:420] = 255  # cái đầu ở góc trên bên trái
    path = tmp_path / "head.png"
    Image.fromarray(picture).save(path)
    faces = [300 / 1536, 90 / 864, 420 / 1536, 200 / 864]
    shot = render.framings([render.Shot(path, (320, 180), 0, 18, 0, faces=faces)])[1]
    shot.prepare()
    assert shot.close
    for now in (shot.start, shot.end):
        seen = shot.frame(now)[..., 0] > 128
        assert seen[:2].sum() == 0 and seen.sum() > 320 * 180 * 110 * 120 / 1536 / 864 * 1.2  # trọn cái đầu, không chạm mép trên
    crowd = render.framings([render.Shot(path, (320, 180), 0, 18, 0, faces=[0.05, 0.1, 0.95, 0.4])])
    assert not any(s.close for s in crowd)  # người đứng rải rác thì không cận cảnh


def test_names_are_said_one_way_and_shown_another():
    said, spans = tts.pronounce("Kirito gặp Kirito-kun.", "Kirito = Ki ri tô\nsai dòng")
    assert said == "Ki ri tô gặp Ki ri tô-kun."
    words = [[w, n, n + 1] for n, w in enumerate("Ki ri tô gặp Ki ri tô kun".split())]
    assert tts.restore(words, said, spans) == [["Kirito", 0, 3], ["gặp", 3, 4], ["Kirito", 4, 7], ["kun", 7, 8]]
    assert tts.pronounce("Anna", "An = Ân")[1] == []


@pytest.mark.parametrize("engine", ["google", "vieneu"])
def test_voice_services_give_sentence_times(tmp_path, monkeypatch, engine):
    sample = tmp_path / "s.wav"
    render.ffmpeg("-f", "lavfi", "-i", "sine=d=2:r=24000", sample)
    sent = []

    def request(method, url, **more):
        sent.append((method, url, more))
        if engine == "google":
            return httpx.Response(200, json={"audioContent": base64.b64encode(sample.read_bytes()).decode()}, request=httpx.Request(method, url))
        return httpx.Response(200, content=sample.read_bytes(), request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", request)
    monkeypatch.setattr(httpx, "post", lambda url, **more: request("POST", url, **more))
    monkeypatch.setenv("VOICE_ENGINE", engine)
    monkeypatch.setenv("GOOGLE_TTS_KEY", "bi-mat")
    text = "Trời mưa rất to và gió thổi mạnh qua cánh đồng vắng lặng đêm ấy. Lan chạy thật nhanh về phía ngôi đền cổ ở giữa khu rừng già."
    tts.speak(text, tmp_path / "v.mp3", "vi-VN-NamMinhNeural")
    words = json.loads((tmp_path / "v.json").read_text(encoding="utf-8"))
    assert len(sent) == 2 and next(w for w in words if w[0] == "Lan")[1] == pytest.approx(2 + tts.GAP, abs=0.1)
    assert render.seconds_of(tmp_path / "v.mp3") == pytest.approx(4 + 2 * tts.GAP, abs=0.15) and not list(tmp_path.glob("*.piece"))
    body = sent[0][2]["json"]
    if engine == "google":
        assert body["voice"] == {"languageCode": "vi-VN", "name": "vi-VN-Chirp3-HD-Charon"} and "bi-mat" not in sent[0][1]
    else:
        assert body["response_format"] == "wav" and "voice" not in body


# --- web ---

@pytest.fixture
def site():
    server = web.Server(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None, token=web.TOKEN, host=None):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        request = Request(f"http://127.0.0.1:{server.server_port}{path}", data=data, headers={"X-Token": token, **({"Host": host} if host else {})})
        try:
            with urlopen(request, timeout=20) as reply:
                return reply.status, reply.read()
        except HTTPError as error:
            return error.code, error.read()

    yield call
    server.shutdown()
    server.server_close()


def test_web_from_upload_to_edit(site, tmp_path, monkeypatch):
    code, body = site("/new?name=truyen.txt&title=%3Cscript%3E&mode=full&last=2", TEXT.encode())
    key = json.loads(body)["key"]
    assert code == 200 and site(f"/art/{key}?name=Lan.jpg", jpeg())[0] == 200
    assert b"<script>alert" not in site("/")[1] and b"&lt;script&gt;" in site("/")[1]
    fake_ai(monkeypatch, reading=READ, cutting=cutting, seeing={"pictures": [{"n": 1, "who": ["Lan"], "about": "x", "solo": True}]})
    assert site(f"/run/{key}", {"step": "script"})[0] == 200
    for _ in range(100):
        if not json.loads(site("/status")[1])["running"]:
            break
        time.sleep(0.05)
    data = json.loads(site(f"/data/{key}")[1])
    assert len(data["scenes"]) == 4 and data["estimate"]["left"] == 4 and "summaries" not in data
    people = [{**p, "was": p["name"], "name": "Lan Anh" if p["name"] == "Lan" else p["name"]} for p in data["people"]]
    assert site(f"/save/{key}", {"people": people})[0] == 200
    assert project.load(key)["scenes"][0]["people"] == ["Lan Anh"] and project.load(key)["art"][0]["who"] == ["Lan Anh"]
    assert site(f"/scene/{key}", {"id": 1, "split": True})[0] == 200 and len(project.load(key)["scenes"]) == 5
    assert site(f"/picture/{key}?scene=2", jpeg("orange"))[0] == 200 and project.load(key)["scenes"][-1]["picture"] == ""
    assert "Reference image 1" in json.loads(site(f"/describe/{key}", {"id": 1})[1])["prompt"]
    picture = next(s["picture"] for s in project.load(key)["scenes"] if s["picture"])
    assert site(f"/file/{key}/pictures/{picture}")[0] == 200
    assert site(f"/save/{key}", {"mode": "quick"})[0] == 200 and project.load(key)["scenes"] == []
    assert site(f"/delete/{key}", {})[0] == 200 and site(f"/data/{key}")[0] == 404


def test_web_refuses_strangers(site):
    assert site("/settings", {"AGNES_API_KEY": "x"}, token="sai")[0] == 403
    assert site("/", host="evil.example")[0] == 403
    for path in ("/static/..%2fweb.py", "/file/../art/x.jpg", "/result/abcdefg/project.json", "/data/..%2f.."):
        assert site(path)[0] == 404


def test_keys_are_saved_but_never_shown(site):
    assert site("/settings", {"FAL_KEY": "bi-mat-123", "REFERENCES": "2"})[0] == 200
    assert "FAL_KEY=bi-mat-123" in config.ENV.read_text(encoding="utf-8") and b"bi-mat-123" not in site("/settings")[1]
    assert images.source() == "fal" and site("/settings", {"PATH": "x"})[0] == 400 and site("/settings", {"LLM_CHAIN": "sai"})[0] == 400


def test_running_job_can_be_stopped(tmp_path, monkeypatch):
    key = project.create(novel(tmp_path))

    def slow(_):
        while True:
            stop.check()
            time.sleep(0.01)

    monkeypatch.setitem(web.STEPS, "prepare", slow)
    web.start(key, "prepare")
    with pytest.raises(web.Busy):
        web.start(key, "draw")
    while not stop.request():
        time.sleep(0.01)
    for _ in range(200):
        if not web.STATE["running"]:
            break
        time.sleep(0.01)
    assert "Đã dừng" in web.STATE["done"]


# --- vẽ bằng GPU của Kaggle, tranh mẫu cắt riêng ---

def group_art(tmp_path, monkeypatch):
    """Dự án có một tranh chung của Lan (bên trái, đỏ) và Minh (bên phải, xanh)."""
    fake_ai(monkeypatch, reading=READ, cutting=cutting,
            seeing={"pictures": [{"n": 1, "who": ["Lan", "Minh"], "about": "hai người", "solo": False, "text": False,
                                  "boxes": {"Lan": [0, 0, 480, 1000], "Minh": [520, 0, 1000, 1000], "Ai đó": [0, 0, 9, 9]}}], "style": "ink"})
    key = project.create(novel(tmp_path), mode="full", last=2)
    picture = Image.new("RGB", (1200, 900), "red")
    picture.paste("blue", (600, 0, 1200, 900))
    out = io.BytesIO()
    picture.save(out, "PNG")
    project.add_art(key, out.getvalue(), "chung.png")
    story.script(key)
    project.edit(key, lambda p: [s.update(people=["Lan", "Minh"]) for s in p["scenes"]])
    return key


def test_group_art_is_cut_into_one_person_each(tmp_path, monkeypatch):
    key = group_art(tmp_path, monkeypatch)
    data = project.load(key)
    art, notes = images.references(data, data["scenes"][0])
    assert len(art) == 2 and notes == ["shows the character Lan", "shows the character Minh"]
    left, right = (Image.open(io.BytesIO(images.sample(key, a))).resize((1, 1), Image.BOX).getpixel((0, 0)) for a in art)
    assert left[0] > 200 > 60 > left[2] and right[2] > 200 > 60 > right[0]


class Kaggle:
    """Công cụ dòng lệnh Kaggle giả: chạy đúng worker.py với model giả."""

    def __init__(self, monkeypatch, tmp_path, break_names=()):
        self.calls, self.input, self.out, self.broken, self.states = [], tmp_path / "in", tmp_path / "out", break_names, ["QUEUED", "RUNNING", "COMPLETE"]
        monkeypatch.setenv("KAGGLE_API_TOKEN", "t")
        monkeypatch.setattr(remote, "WAIT", 0)
        monkeypatch.setattr(remote, "cli", self.cli)

    def cli(self, *args, timeout=0):
        self.calls.append(args)
        match args[:2]:
            case ("config", _):
                return True, "- username: ai-do"
            case ("datasets", "create"):
                shutil.copytree(args[3], self.input)
                return True, "Your private Dataset is being created."
            case ("datasets", "status"):
                return True, "ready"
            case ("kernels", "push"):
                self.meta = json.loads((Path(args[3]) / "kernel-metadata.json").read_text())
                return True, "Kernel version 1 successfully pushed."
            case ("kernels", "status"):
                return True, f'x has status "KernelWorkerStatus.{self.states.pop(0) if len(self.states) > 1 else self.states[0]}"'
            case ("kernels", "output"):
                self.job = json.loads((self.input / "job.json").read_text(encoding="utf-8"))

                def paint(item, refs):
                    if item["name"] in self.broken:
                        raise ValueError("hỏng")
                    return Image.new("RGB", (item["width"], item["height"]), "orange")

                worker.draw_all(self.job, str(self.input), str(args[4]), [paint, paint], time.time() + 60)
                return True, ""
        return True, ""


def test_kaggle_draws_portraits_and_scenes_in_one_private_batch(tmp_path, monkeypatch):
    fake_ai(monkeypatch, reading=READ, cutting=cutting)
    key = project.create(novel(tmp_path), mode="full", last=2)
    story.script(key)
    kaggle = Kaggle(monkeypatch, tmp_path)
    assert images.source() == "kaggle" and images.draw(key) == 0
    data = project.load(key)
    assert all(s["picture"] for s in data["scenes"]) and data["art"][0]["made"] and data["people"][0]["art"] == 1 and "kaggle" not in data
    assert kaggle.meta["is_private"] == "true" and kaggle.meta["machine_shape"] == "NvidiaTeslaT4"
    assert kaggle.job["items"][0]["name"] == "p1.jpg" and kaggle.job["items"][1]["refs"] == ["p1.jpg"] and kaggle.job["items"][1]["width"] == 1536
    assert sum(c[1] == "push" for c in kaggle.calls) == 1 and [c[0] for c in kaggle.calls if c[1] == "delete"] == ["kernels", "datasets"]


def test_kaggle_batch_is_picked_up_after_a_stop(tmp_path, monkeypatch):
    key = ready(tmp_path, monkeypatch)
    kaggle = Kaggle(monkeypatch, tmp_path)
    real = remote.wait
    monkeypatch.setattr(remote, "wait", lambda *a: (_ for _ in ()).throw(stop.Stopped()))
    with pytest.raises(stop.Stopped):
        images.draw(key)
    assert project.load(key)["kaggle"]["kernel"].startswith("ai-do/novelreel-") and not any(c[1] == "delete" for c in kaggle.calls)
    monkeypatch.setattr(remote, "wait", real)
    assert images.draw(key) == 0 and all(s["picture"] for s in project.load(key)["scenes"])
    assert sum(c[1] == "push" for c in kaggle.calls) == 1


def test_kaggle_failures_are_explained(tmp_path, monkeypatch):
    fake_ai(monkeypatch, reading=READ, cutting=cutting)
    key = project.create(novel(tmp_path), mode="full", last=2)
    story.script(key)
    Kaggle(monkeypatch, tmp_path, break_names=("p1.jpg",))
    assert images.draw(key) > 1
    assert "chân dung" in project.load(key)["scenes"][0]["error"]
    monkeypatch.setattr(remote, "cli", lambda *a, **k: (_ for _ in ()).throw(remote.Refused("Token Kaggle không đúng")))
    with pytest.raises(images.NotReady, match="Token"):
        images.draw(key)


def test_kaggle_token_is_never_on_the_command_line(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "bi-mat")
    seen = {}

    def run(args, **options):
        seen.update(args=args, env=options["env"])
        return subprocess.CompletedProcess(args, 1, "Authentication required to call the Kaggle API.", "")

    monkeypatch.setattr(stop, "run", run)
    with pytest.raises(remote.Refused, match="Token"):
        remote.account()
    assert "bi-mat" not in " ".join(seen["args"]) and seen["env"]["KAGGLE_API_TOKEN"] == "bi-mat" and "pythonw" not in seen["args"][0]


def test_flux_3_and_local_server_requests(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "k")
    monkeypatch.setenv("FAL_MODEL", "blackforestlabs/flux-3/klein")
    api = Api(monkeypatch, lambda n: (200, {"images": [{"url": images._uri(jpeg())}]}))
    images.fal("p", [b"r"], False)
    images.fal("p", [], False)
    assert api.calls[0][0].endswith("/klein/edit-image") and api.calls[1][0].endswith("/klein/text-to-image") and api.calls[0][2]["json"]["enable_prompt_expansion"] is False
    monkeypatch.setenv("LOCAL_IMAGE_URL", "http://127.0.0.1:1234/v1")
    api = Api(monkeypatch, lambda n: (200, B64))
    images.local("p", [], True)
    assert api.calls[0][0] == "http://127.0.0.1:1234/v1/images/generations" and "Authorization" not in api.calls[0][1]


def test_home_page_never_blocks_saving(tmp_path):
    """Trên Windows, ghi đè file đang bị chỗ khác mở sẽ bị từ chối. Việc chạy nền không được chết vì thế."""
    key, over = project.create(novel(tmp_path)), threading.Event()

    def look():
        while not over.is_set():
            project.every()
            time.sleep(0.001)

    reader = threading.Thread(target=look)
    reader.start()
    try:
        for n in range(60):
            project.edit(key, lambda p: p.update(notes=str(n)))
    finally:
        over.set()
        reader.join()
    # Phần mềm khác (diệt virus, sao lưu) giữ file một lúc thì chờ rồi ghi lại.
    held = (project.folder(key) / "project.json").open("rb")
    threading.Timer(0.15, held.close).start()
    project.edit(key, lambda p: p.update(notes="cuối"))
    assert project.load(key)["notes"] == "cuối"


@pytest.mark.parametrize("value", ["https://www.kaggle.com/settings/api", '{"username": "a", "key": "b"}', "token của tôi"])
def test_links_are_not_accepted_as_keys(value):
    with pytest.raises(ValueError, match="không phải khóa"):
        settings.save({"KAGGLE_API_TOKEN": value})


def test_cloudflare_request_and_daily_limit(tmp_path, monkeypatch):
    sent = []

    def post(url, headers=None, timeout=None, **options):
        sent.append((url, headers, dict((name, value) for name, value in options["files"])))
        if len(sent) > 1:
            return httpx.Response(429, text='{"errors":[{"code":3036,"message":"you have used up your daily free allocation of 10,000 neurons"}]}', request=httpx.Request("POST", url))
        return httpx.Response(200, json={"success": True, "result": {"image": base64.b64encode(jpeg("green")).decode()}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "bi-mat")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    assert images.source() == "cloudflare"
    assert images.checked(images.cloudflare("Lan", [jpeg("red", (1000, 1500))], False))
    url, headers, files = sent[0]
    assert "bi-mat" not in url and "a" * 32 in url and headers["Authorization"] == "Bearer bi-mat"
    assert files["prompt"] == (None, "Lan") and files["width"][1] == "1536"
    assert max(Image.open(io.BytesIO(files["input_image_0"][1])).size) < 512
    with pytest.raises(images.NotReady, match="hết hạn mức"):
        images.cloudflare("Lan", [], False)
    assert len(sent) == 2
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "../x")
    with pytest.raises(images.NotReady, match="Account ID"):
        images.cloudflare("Lan", [], False)


def test_colab_notebook_goes_out_and_pictures_come_back(tmp_path, monkeypatch):
    key = ready(tmp_path, monkeypatch)
    book_ = json.loads(colab.notebook(key))
    code = ["".join(c["source"]) for c in book_["cells"] if c["cell_type"] == "code"]
    space = {}
    exec(code[0].replace("/content/novelreel-in", (tmp_path / "in").as_posix()), space)
    compile(code[1].split("\n", 1)[1], "worker.py", "exec")
    job, out = json.loads((tmp_path / "in" / "job.json").read_text(encoding="utf-8")), tmp_path / "out"
    out.mkdir()
    worker.draw_all(job, str(tmp_path / "in"), str(out), [lambda item, refs: Image.new("RGB", (item["width"], item["height"]), "teal")], time.time() + 60)
    (out / job["items"][-1]["name"]).unlink()
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("../../ngoài.jpg", jpeg())
        for path in out.iterdir():
            z.write(path, path.name)
    with pytest.raises(ValueError, match="không phải file"):
        colab.bring(key, b"hong")
    assert colab.bring(key, packed.getvalue()) == (len(job["items"]) - 1, 1)
    scenes = project.load(key)["scenes"]
    assert sum(bool(s["picture"]) for s in scenes) == len(scenes) - 1 and not list(tmp_path.rglob("ngoài.jpg"))
    with pytest.raises(ValueError, match="chưa tải notebook"):
        colab.bring(key, packed.getvalue())


def test_guessed_looks_give_way_to_the_reference_art():
    person = {"name": "Pepper", "look": "brown hair, black dress (assumed), green eyes (assumed)", "states": [{"from": 2, "look": "torn cloak"}]}
    data = {"people": [person], "places": [], "style": ""}
    scene = {"people": ["Pepper"], "place": "", "image": "She waits.", "chapter": 0, "at": 2}
    with_art = images.describe(data, scene, ["shows the character Pepper"])
    assert "brown hair" in with_art and "torn cloak" in with_art and with_art.startswith("Exactly one main character")
    assert "black dress" not in with_art and "green eyes" not in with_art
    assert "black dress" in images.describe(data, scene, ["shows only the art style to imitate"])
    assert "black dress" in images.describe(data, scene, ["shows the character Peppermint"])


def test_epub_with_several_chapters_in_one_file(tmp_path):
    chapters = "".join(f'<p><img alt="Chapter {n}" src="x.jpg"/></p><div><img alt="&quot;A" src="a.jpg"/></div><p>LICE went home {n}. {"Then she slept. " * 800}</p>' for n in ("I", "II", "III"))
    opf = """<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>B</dc:title></metadata><manifest>
<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/><item id="b" href="b.xhtml" media-type="application/xhtml+xml"/><item id="n" href="t.ncx" media-type="application/x-dtbncx+xml"/>
</manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>"""
    ncx = '''<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint><navLabel><text>[2]</text></navLabel><content src="a.xhtml#p2"/></navPoint></navMap></ncx>'''
    path = tmp_path / "b.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf", opf)
        z.writestr("t.ncx", ncx)
        z.writestr("a.xhtml", f"<html><body>{chapters}</body></html>")
        z.writestr("b.xhtml", f"<html><body><h2>THE FULL PROJECT GUTENBERG LICENSE</h2><p>{'Terms. ' * 200}</p></body></html>")
    found, _, _ = book.read(path)
    assert [c["title"] for c in found] == ["Chapter I", "Chapter II", "Chapter III"]
    assert found[1]["text"].startswith('"ALICE went home II.')


def test_main_characters_get_a_full_body_sheet_from_the_original_art(tmp_path, monkeypatch):
    def seeing(user):
        return {"pictures": [{"n": 1, "who": ["Lan"], "about": "Lan", "solo": True, "wears": {"Lan": "black hair"}},
                             {"n": 2, "who": ["Lan"], "about": "Lan", "solo": True, "wears": {"Lan": "black hair, red coat, blue boots"}}], "style": "ink"}

    fake_ai(monkeypatch, reading=READ, cutting=cutting, seeing=seeing)
    key = project.create(novel(tmp_path), mode="full", last=2)
    for shade in ("teal", "navy"):
        project.add_art(key, jpeg(shade))
    story.script(key)
    assert "red coat" in project.load(key)["people"][0]["drawn"]
    monkeypatch.setenv("AGNES_API_KEY", "k")
    api = Api(monkeypatch, lambda n: (200, B64))
    assert images.cast(key) == 0 and len(api.calls) == 1  # chỉ vẽ tranh mẫu
    sent = api.calls[0][2]["json"]
    assert "Full body" in sent["prompt"] and "red coat" in sent["prompt"] and len(sent["extra_body"]["image"]) == 2
    lan = project.load(key)["people"][0]
    assert lan["sheet"] and lan["origin"] in (1, 2) and lan["art"] == 3
    web.save(key, {"people": project.load(key)["people"]})
    images.draw(key)  # đã duyệt thì không vẽ lại mẫu
    assert not any("Character reference" in c[2]["json"]["prompt"] for c in api.calls[1:])
    assert len(api.calls[1][2]["json"]["extra_body"]["image"]) == 2  # tranh mẫu và tranh gốc


def test_music_bed_is_seamless_and_follows_the_scenes(tmp_path):
    import wave

    import numpy as np

    from novelreel import sound

    def made(name, scenes, **more):
        sound.bed(tmp_path / name, scenes, 20.0, **more)
        with wave.open(str(tmp_path / name)) as f:
            return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)

    scenes = [{"start": 0, "length": 10, "mood": "sad", "effect": "rain"}, {"start": 10, "length": 10, "mood": "tense", "effect": ""}]
    both, rain = made("a.wav", scenes), made("b.wav", scenes, music=False)
    assert len(both) == 20 * sound.RATE and 500 < abs(both).max() < 32000
    assert rain[4 * sound.RATE:9 * sound.RATE].std() > 100 and abs(rain[12 * sound.RATE:]).max() == 0
    pad = made("c.wav", scenes, nature=False)
    joint = abs(np.diff(pad))
    assert joint[sound.BLOCK * sound.RATE - 3:sound.BLOCK * sound.RATE + 3].max() <= joint.max() * 0.9 + 1  # không có tiếng lách tách ở chỗ nối khối


def test_moods_are_chosen_once(tmp_path, monkeypatch):
    asked = fake_ai(monkeypatch, reading=READ, cutting=cutting, feeling=lambda user: {"moods": {n: "sad" for n in re.findall(r"Cảnh (\d+)", user)}})
    key = project.create(novel(tmp_path), mode="full", last=1)
    story.script(key)
    story.feel(key)
    story.feel(key)
    assert {s["mood"] for s in project.load(key)["scenes"]} == {"sad"} and sum(a[0] == "feeling" for a in asked) == 1


def test_the_ending_of_a_long_story_has_source_text():
    texts = [f"## Chương {n}: C{n}\n" + "\n".join(f"line {n}-{i} " + "x" * 200 for i in range(200)) for n in range(1, 11)]
    events = [{"part": n, "from": 10 * k + 1, "to": 10 * k + 10, "what": "e", "kind": "turn", "weight": 3} for n in range(10) for k in range(15)]
    lines, where = story.evidence({"events": events}, texts, 0, 10)
    got = [sum(len(line) for chapter, line in lines if chapter == n) for n in range(1, 11)]
    assert min(got) > story.SOURCE / 10 * 0.8 and sum(got) <= story.SOURCE and where == sorted(where)


def test_blocked_scene_is_described_more_gently_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_SHEETS", "0")
    fake_ai(monkeypatch, reading=READ, cutting=cutting, rewriting={"voice": "khác", "image": "a calm wide view", "people": [], "place": ""})
    key = project.create(novel(tmp_path), mode="full", last=1)
    story.script(key)
    project.edit(key, lambda p: [s.update(people=[]) for s in p["scenes"]])
    voices = [s["voice"] for s in project.load(key)["scenes"]]
    monkeypatch.setenv("AGNES_API_KEY", "k")
    monkeypatch.setattr(images, "_call", lambda url, headers, json: B64 if "calm wide view" in json["prompt"] else (_ for _ in ()).throw(images.Blocked("chặn")))
    assert images.draw(key) == 0
    assert all(s["image"] == "a calm wide view" and s["picture"] for s in project.load(key)["scenes"]) and voices == [s["voice"] for s in project.load(key)["scenes"]]


def test_bad_pictures_are_drawn_again_twice_then_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_SHEETS", "0")
    fake_ai(monkeypatch, reading=READ, cutting=cutting, inspecting={"bad": [{"n": 1, "why": "Hai Lan", "fix": "Show exactly one Lan."}, {"n": 99}]})
    key = project.create(novel(tmp_path), mode="full", last=1)
    story.script(key)
    project.edit(key, lambda p: [s.update(people=[]) for s in p["scenes"]])
    monkeypatch.setenv("AGNES_API_KEY", "k")
    api = Api(monkeypatch, lambda n: (200, B64))
    count = len(project.load(key)["scenes"])
    assert images.draw(key) == 0
    assert len(api.calls) == count + 2 and "exactly one Lan" in api.calls[-1][2]["json"]["prompt"]
    assert ["Hai Lan" in s["error"] for s in project.load(key)["scenes"]] == [True] + [False] * (count - 1)


# --- truyện tranh ---

def comic_page(boxes, size=(600, 900), paper="white") -> bytes:
    picture = Image.new("RGB", size, paper)
    for n, box in enumerate(boxes):
        picture.paste(("navy", "darkred", "darkgreen", "purple")[n % 4], box)
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


GRID = [(20, 20, 290, 440), (310, 20, 580, 440), (20, 460, 580, 880)]


def manga(tmp_path, **more) -> str:
    path = tmp_path / "Truyện.cbz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Tập 1/Chương 10/1.png", comic_page(GRID))
        z.writestr("Tập 1/Chương 2/10.png", comic_page(GRID))
        z.writestr("Tập 1/Chương 2/9.png", comic_page([(20, 20, 580, 880)]))
        z.writestr("__MACOSX/x.png", comic_page(GRID))
        z.writestr("../../evil.png", b"not a picture")
    return project.create(path, **more)


def seen(user):
    ids = re.findall(r"\d+", user.rsplit("Các khung cần đọc:", 1)[1])
    return {"panels": [{"n": int(n), "see": f"Lan làm việc {n}", "say": "Lan: đi thôi!", "skip": n == "2", "cover": int(n)} for n in ids], "people": [{"name": "Lan", "look": "girl"}]}


def told(user):
    lines = re.findall(r"^\[(\d+)\] \{K(\d+)\}", user, re.M)
    goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
    return {"scenes": [{"voice": " ".join(["lời"] * (goal // len(lines) + 1)) + ".", "from": int(n), "to": int(n), "panels": [int(k), 2, 999]} for n, k in lines]}


def test_panels_follow_the_reading_direction():
    picture = Image.open(io.BytesIO(comic_page(GRID)))
    right, left = comic.boxes(picture, True), comic.boxes(picture, False)
    assert len(right) == len(left) == 3 and right[0][0] > 300 and left[0][0] < 100 and right[2][1] > 400
    assert len(comic.boxes(Image.open(io.BytesIO(comic_page(GRID, paper="black"))).convert("RGB"), True)) >= 1
    strip = Image.effect_noise((400, 4000), 80).convert("RGB")  # webtoon liền mạch
    cut = comic.boxes(strip)
    assert len(cut) > 3 and all(b[3] - b[1] <= 400 * comic.LONG for b in cut) and cut[0][1] == 0 and cut[-1][3] == 4000
    assert all(a[3] == b[1] for a, b in zip(cut, cut[1:]))


def test_comic_chapters_come_from_folders_in_natural_order(tmp_path):
    key = manga(tmp_path, mode="deep")
    data = project.load(key)
    assert data["chapters"] == ["Chương 2", "Chương 10"] and data["manga"] and data["last"] == 2
    assert [len(c["pages"]) for c in project.chapters(key)] == [2, 1]
    assert sorted(p.name for p in (project.folder(key) / "pages").iterdir()) == ["0001.jpg", "0002.jpg", "0003.jpg"]
    comic.split(key)
    comic.split(key)  # chạy lại không tách trùng
    assert [p["chapter"] for p in project.load(key)["panels"]] == [1, 1, 1, 1, 2, 2, 2]
    assert project.load(manga(tmp_path, mode="full"))["last"] == 1


def test_bad_comic_files_are_explained_and_leave_nothing(tmp_path):
    before = len(list(project.home().iterdir()))
    for name, content in (("a.cbz", b"xx"), ("b.cbr", b"Rar!")):
        path = tmp_path / name
        path.write_bytes(content)
        with pytest.raises(ValueError):
            project.create(path, manga=True)
    with zipfile.ZipFile(tmp_path / "c.zip", "w") as z:
        z.writestr("a.txt", "x")
    with pytest.raises(ValueError, match="Không thấy trang"):
        project.create(tmp_path / "c.zip")
    assert len(list(project.home().iterdir())) == before


@pytest.mark.parametrize("mode", ["full", "quick"])
def test_comic_becomes_a_video_from_its_own_panels(tmp_path, monkeypatch, mode):
    asked = fake_ai(monkeypatch, panels=seen, telling=told, reading={"summary": "Lan đi.", "people": [], "places": []}, checking={"problems": []})
    monkeypatch.setattr(images, "draw", lambda *a: pytest.fail("không được vẽ"))
    silent_voice(monkeypatch, 1.7)
    monkeypatch.setattr(project, "SIZES", {"wide": (320, 180), "tall": (180, 320)})
    key = manga(tmp_path, mode=mode, last=2)
    web.everything(key)
    data = project.load(key)
    used = [n for s in data["scenes"] for n in s["panels"]]
    assert used and 2 not in used and 999 not in used and len(used) == len(set(used))  # bỏ khung quảng cáo, khung không có thật, không lặp
    assert "{K2}" not in project.chapters(key)[0]["text"] and "{K3}" in project.chapters(key)[0]["text"]
    if mode == "full":
        assert sorted(used) == [1, 3, 4, 5, 6, 7]
    folder = project.folder(key)
    assert (folder / "video.mp4").stat().st_size > 1000 and (folder / "thumbnail.jpg").exists()
    assert "Hình ảnh thuộc về tác giả" in (folder / "description.txt").read_text(encoding="utf-8")
    assert len([a for a in asked if a[0] == "panels"]) == 1 and len(next(a for a in asked if a[0] == "panels")[3]) == 3  # ba trang trong một lượt
    comic.read(key)
    assert len([a for a in asked if a[0] == "panels"]) == 1  # đọc rồi thì thôi
    assert images.cost(data)["left"] == 0
    with pytest.raises(ValueError):
        web.start(key, "draw")
    web.save_scene(key, {"id": data["scenes"][0]["id"], "panels": [3, 1, 999]})
    assert project.load(key)["scenes"][0]["panels"] == [3, 1] and web.view(key)["pages"] == 3
    with pytest.raises(ValueError):
        web.save_scene(key, {"id": data["scenes"][0]["id"], "panels": [999]})
    web.save(key, {"direction": "ltr"})
    assert project.load(key)["panels"] == [] and project.load(key)["scenes"] == []


@pytest.mark.parametrize("shape,move", [((300, 1200), "down"), ((1600, 300), "side"), ((1000, 700), "zoom")])
def test_panel_motion_shows_both_ends(tmp_path, shape, move):
    picture = Image.new("RGB", shape, "white")
    long = shape[1] > shape[0]
    picture.paste("red", (0, 0, shape[0], 40) if long else (0, 0, 40, shape[1]))
    picture.paste("blue", (0, shape[1] - 40, *shape) if long else (shape[0] - 40, 0, *shape))
    path = tmp_path / "p.png"
    picture.save(path)
    panel = render.Panel(path, (640, 360), 0, 6, 0, right_to_left=False)
    panel.prepare()
    assert panel.move == move
    red = lambda f: ((f[..., 0] > 200) & (f[..., 1] < 60)).sum()
    blue = lambda f: ((f[..., 2] > 200) & (f[..., 1] < 60)).sum()
    first, last = panel.frame(0), panel.frame(6 + render.FADE)
    assert red(first) > 100 and blue(last) > 100 and first.shape == (360, 640, 3)


def framed(size, boxes, paper=255, line=2, grain=0) -> Image.Image:
    """Trang chỉ có viền khung mảnh, bên trong gần như trống."""
    page = np.full((size[1], size[0]), paper, np.uint8)
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(page, (x0, y0), (x1, y1), 0, line)
        cv2.circle(page, ((x0 + x1) // 2, (y0 + y1) // 2), min(x1 - x0, y1 - y0) // 4, 60, 3)
    if grain:
        page = np.clip(page + np.random.default_rng(1).normal(0, grain, page.shape), 0, 255).astype(np.uint8)
    return Image.fromarray(page).convert("RGB")


@pytest.mark.parametrize("paper,grain", [(255, 0), (215, 0), (235, 6)])
def test_thin_frames_and_grey_paper_are_still_cut(paper, grain):
    want = [(740, 40, 1360, 900), (40, 40, 700, 900), (40, 940, 1360, 1120), (40, 1160, 1360, 1960)]  # khung thứ ba dẹt
    got = comic.boxes(framed((1400, 2000), want, paper, grain=grain))
    assert len(got) == 4 and all(abs(a - b) < 40 for g, w in zip(got, want) for a, b in zip(g, w))


def test_a_spread_is_read_page_by_page():
    left, right = [(40, 40, 960, 700), (40, 760, 960, 1360)], [(1040, 40, 1960, 700), (1040, 760, 1960, 1360)]
    page = framed((2000, 1400), left + right)
    assert [b[0] > 1000 for b in comic.boxes(page, True)] == [True, True, False, False]
    assert [b[0] > 1000 for b in comic.boxes(page, False)] == [False, False, True, True]


def test_webtoon_panels_broken_across_files_are_joined(tmp_path):
    long = Image.new("RGB", (400, 3000), "white")
    for y, color in ((50, "navy"), (900, "darkred"), (1900, "darkgreen")):
        long.paste(Image.effect_noise((360, 600), 70).convert("RGB"), (20, y))
        long.paste(color, (100, y + 100, 200, y + 300))
    path = tmp_path / "w.cbz"
    with zipfile.ZipFile(path, "w") as z:
        for n, (a, b) in enumerate(((0, 1200), (1200, 2100), (2100, 3000))):  # vết cắt nằm giữa khung hai và khung ba
            out = io.BytesIO()
            long.crop((0, a, 400, b)).save(out, "PNG")
            z.writestr(f"{n}.png", out.getvalue())
    key = project.create(path, direction="down", manga=True)
    comic.split(key)
    found = project.load(key)["panels"]
    assert len(found) == 3 and all(560 < Image.open(project.folder(key) / "panels" / p["file"]).height < 700 for p in found)


def test_missed_panels_are_asked_again_then_reported(tmp_path, monkeypatch):
    def forgetful(user):
        reply = seen(user)
        reply["panels"] = [p for p in reply["panels"] if p["n"] != 3 and (p["n"] != 4 or len(reply["panels"]) < 5)]
        return reply

    asked = fake_ai(monkeypatch, panels=forgetful)
    key = manga(tmp_path, mode="deep")
    comic.split(key)
    comic.read(key)
    panels = {p["id"]: p for p in project.load(key)["panels"]}
    assert len(asked) == 3 and asked[1][2].endswith("3, 4") and asked[2][2].endswith(": 3")
    assert panels[4]["see"] and not panels[4]["skip"] and panels[3]["unread"] and panels[3]["skip"] and not panels[2]["unread"]
    assert any("không đọc được 1 khung" in a and "3" in a for a in web.advice(project.load(key)))


def test_two_names_for_one_person_can_be_merged(tmp_path, monkeypatch):
    key = manga(tmp_path, mode="deep")
    comic.split(key)

    def fill(p):
        p["people"] = [{"name": "Lan", "look": "girl"}, {"name": "cô bé tóc đen", "look": "black hair", "role": "nữ chính"}, {"name": "Minh"}]
        p["pairs"] = [{"from": "cô bé tóc đen", "to": "Minh", "self": "tớ", "call": "cậu", "since": 1}]
        p["panels"][0].update(see="Cô bé tóc đen chạy", say="cô bé tóc đen: Minh ơi!")
    project.edit(key, fill)
    web.save(key, {"people": [{**q, "was": q["name"], "name": q["name"].replace("cô bé tóc đen", "Lan")} for q in project.load(key)["people"]]})
    data = project.load(key)
    assert [q["name"] for q in data["people"]] == ["Lan", "Minh"] and data["people"][0]["aliases"] == ["cô bé tóc đen"] and data["people"][0]["role"] == "nữ chính"
    assert data["pairs"][0]["from"] == "Lan" and data["panels"][0]["see"] == "Lan chạy" and data["panels"][0]["say"] == "Lan: Minh ơi!"
    data["people"].append({"name": "Lan nhỏ", "aliases": []})
    assert story.join(data, "Lan", "Lan nhỏ") and not story.join(data, "Lan", "Lan") and not story.join(data, "Lan", "không có")


def test_identity_check_runs_once_and_survives_ai_failure(tmp_path, monkeypatch):
    key = manga(tmp_path, mode="deep", last=1)

    def fill(p):
        p["people"] = [{"name": "Lan"}, {"name": "cô bé"}]
        for n in range(8 - len(p["panels"])):
            p["panels"].append({**p["panels"][0], "id": 100 + n, "chapter": 1})
        for q in p["panels"]:
            q.update(chapter=1, see="cô bé chạy", skip=False)
    comic.split(key)
    project.edit(key, fill)
    calls = []
    monkeypatch.setattr(comic, "ask", lambda *a: calls.append(a) or (_ for _ in ()).throw(RuntimeError("hết lượt")))
    comic.identify(key)
    assert len(project.load(key)["people"]) == 2
    monkeypatch.setattr(comic, "ask", lambda *a: calls.append(a) or {"same": [{"keep": "Lan", "also": "cô bé"}], "fix": [{"n": 100, "see": "Lan ngã", "say": ""}, {"n": 999, "see": "x"}]})
    comic.identify(key)
    comic.identify(key)
    data = project.load(key)
    assert len(calls) == 2 and len(calls[1][3]) == 1 and [q["name"] for q in data["people"]] == ["Lan"]
    assert next(q for q in data["panels"] if q["id"] == 100)["see"] == "Lan ngã" and data["panels"][0]["see"] == "Lan chạy"


def test_address_pairs_change_with_the_chapters():
    p = {"people": [{"name": "Nam", "aliases": ["thầy Nam"]}, {"name": "Lan", "aliases": []}]}
    say = lambda mine, yours, a="thầy Nam": [{"from": a, "to": "Lan", "self": mine, "call": yours}]
    story.note_pairs(p, say("tôi", "em"), 1)
    story.note_pairs(p, say("tôi", "em"), 2)  # không đổi thì không ghi thêm
    story.note_pairs(p, say("anh", "em"), 5)
    story.note_pairs(p, say("x", "y", "Người lạ") + ["hỏng"], 5)
    assert [(k["since"], k["self"]) for k in p["pairs"]] == [(1, "tôi"), (5, "anh")]
    assert "anh" not in story.pairs_of(p, 4) and "từ chương 5 xưng anh, gọi em" in story.pairs_of(p)
    assert story.pairs_from("Nam -> Lan: anh / em\n\n 7 : lan -> Thầy Nam : em / thầy ", p["people"])[1] == {"from": "Lan", "to": "Nam", "self": "em", "call": "thầy", "since": 7}
    for bad in ("Nam Lan anh em", "Nam -> Ai đó: a / b"):
        with pytest.raises(ValueError):
            story.pairs_from(bad, p["people"])


def test_panels_appear_when_the_voice_reaches_them():
    text = "Lan mở cửa. Căn phòng trống không. Rồi một bóng đen lao tới."
    words = [[w, n * 0.5, n * 0.5 + 0.4] for n, w in enumerate(text.split())]
    times = render.moments(text, words, 8, ["Lan mở", "Căn phòng", "một bóng đen"])
    assert times == [0, pytest.approx(1.35), pytest.approx(3.85)]
    assert render.moments(text, words, 8, ["", "không có chữ này", "một bóng đen"]) == [0, pytest.approx(1.925), pytest.approx(3.85)]
    assert render.moments(text, [], 9, ["", "", ""]) == [0, 3, 6]
    assert render.moments(text, words, 8, ["", "Lan mở", "Lan mở"]) == [0, pytest.approx(8 / 3), pytest.approx(16 / 3)]  # quá sát thì chia đều
    assert render.thin([1, 2, 3, 4, 5, 6], 3) == [1, 3, 6] or render.thin([1, 2, 3, 4, 5, 6], 3)[::2] == [1, 6]
    assert render.thin([1, 2, 3], 1) == [3] and render.thin([1, 2], 5) == [1, 2]


def test_transitions_follow_the_story(tmp_path):
    key = manga(tmp_path, mode="full", last=2)
    comic.split(key)
    data = project.load(key)
    plan = [{"scene": {"voice": "a", "panels": p, "chapter": 0, "at": at, "mood": mood}, "words": [], "start": n * 6.0, "length": 6.0}
            for n, (p, at, mood) in enumerate((([1, 3], 1, "calm"), ([4], 1, "tense"), ([5], 2, "tense")))]
    shots = render.panels(key, data, plan, None, (320, 180))
    assert [s.fade for s in shots] == [render.FADE, 0.2, 0, render.FADE] and [s.tail for s in shots[:3]] == [0.2, 0, render.FADE]
    data["mode"] = "deep"
    assert render.panels(key, data, plan, None, (320, 180))[3].fade == 0  # review liền mạch, không nghỉ giữa chương


def test_camera_leans_towards_the_person(tmp_path):
    path = tmp_path / "p.png"
    Image.new("RGB", (1000, 700), "white").save(path)
    aimed = render.Panel(path, (640, 360), 0, 6, 0, bodies=[[0.7, 0.2, 0.9, 1], [0, 0, 0.1, 0.1]])
    aimed.prepare()
    assert aimed.focus == (pytest.approx(0.8), pytest.approx(0.32)) and aimed.move == "zoom"
    white = lambda f: np.flatnonzero(f[180, :, 0] > 250)
    a, b = white(aimed.frame(0)), white(aimed.frame(7))
    assert a[0] - b[0] > 3 * (b[-1] - a[-1]) > 0  # phóng về bên phải thì mép trái lùi nhiều hơn


def test_chapter_marks_fit_youtube_rules(tmp_path):
    key = manga(tmp_path, mode="deep", last=2)
    data = project.load(key)
    scene = lambda start, at: {"start": start, "length": 20, "scene": {"chapter": 0, "at": at}}
    chapters = [{"number": n, "title": f"Chương {n}", "text": "", "pages": []} for n in range(1, 6)]
    (project.folder(key) / "book.json").write_text(json.dumps(chapters), encoding="utf-8")
    project.edit(key, lambda p: p.update(last=5))
    plan = [scene(3, 1), scene(20, 2), scene(26, 3), scene(40, 1), scene(60, 4)]
    text = render.about(key, data, plan)
    assert "00:00:00 Chương 1\n00:00:20 Chương 2\n00:01:00 Chương 4" in text and "Chương 3" not in text
    assert "00:00" not in render.about(key, {**data, "mode": "quick"}, plan) and "00:00" not in render.about(key, data, plan[:2])


def test_panel_limit_counts_each_chapter(tmp_path):
    key = manga(tmp_path, mode="deep", last=2)
    comic.split(key)
    project.edit(key, lambda p: [x.update(see="x") for x in p["panels"]])
    web.save(key, {"limit": "2"})
    data = project.load(key)
    assert comic.pick(data, {"panels": [{"k": 1, "on": "Lan mở"}, {"k": "K2"}, 3, 5]}, [], set()) == [1, 2, 5]
    data["scenes"] = [{"panels": [1, 2]}]
    assert comic.pick(data, {"panels": [3]}, [], {1, 2}) == [1]  # hết lượt thì dùng lại khung vừa chiếu
    assert comic.cues({"panels": [{"k": 1, "on": " Lan  mở "}, {"k": 9, "on": "x"}, 3]}, [1, 3]) == {"1": "Lan mở"}


def test_commentary_share_is_reported():
    scenes = [{"voice": "a" * 90, "kind": "tell"}, {"voice": "b" * 10, "kind": "comment"}]
    data = {"mode": "deep", "first": 1, "opinion": "hay", "rights": "own", "scenes": scenes}
    assert web.commentary(data) == 10 and any("10%" in a for a in web.advice(data))
    assert web.commentary({**data, "mode": "full"}) is None and web.commentary({**data, "scenes": [{"voice": "x"}]}) is None


def test_slow_voice_server_still_follows_the_speed(tmp_path):
    render.ffmpeg("-f", "lavfi", "-i", "sine=d=2", "-f", "wav", tmp_path / "a.wav")
    sound = (tmp_path / "a.wav").read_bytes()
    words = tts.in_pieces(lambda piece: sound, "Một hai ba bốn.", tmp_path / "o.mp3", 1.25)
    assert render.seconds_of(tmp_path / "o.mp3") == pytest.approx(1.72, abs=0.12) and words[-1][2] == pytest.approx(1.6, abs=0.1)


def test_checker_sees_the_character_reference(tmp_path, monkeypatch):
    monkeypatch.setenv("AGNES_API_KEY", "k")
    asked = fake_ai(monkeypatch, reading=READ, cutting=cutting)
    Api(monkeypatch, lambda n: (200, B64))
    key = project.create(novel(tmp_path), mode="full", last=1)
    story.script(key)
    assert images.draw(key) == 0
    look = next(a for a in asked if a[0] == "inspecting")
    assert "là ảnh mẫu của Lan" in look[2] and len(look[3]) == len(project.load(key)["scenes"]) + 1


LONG_STORY = "\n".join(f"Chương {n}: Đoạn {n}\n" + "Lan và Minh đi tiếp qua cánh đồng. " * 12 for n in range(1, 7))


def reviewed(user):
    goal = int(re.search(r"Viết khoảng (\d+) chữ", user).group(1))
    return {"scenes": [{"voice": " ".join(["lời"] * goal), "from": 1, "to": 1, "image": "Lan walks", "people": ["Lan"], "place": ""}]}


def first_part(tmp_path, monkeypatch, summary="Lan tìm thấy ngôi đền.", **more):
    asked = fake_ai(monkeypatch, reading={**READ, "summary": summary, "pairs": [{"from": "Lan", "to": "Minh", "self": "tớ", "call": "cậu"}]}, writing=reviewed, checking={"problems": []},
                    recalling={"summary": "Minh đã mất. Lan giữ chìa khóa."}, seeing={"pictures": [{"n": 1, "who": ["Lan"], "about": "Lan", "solo": True}], "style": "ink"})
    key = project.create(novel(tmp_path, LONG_STORY), mode="quick", first=1, last=2, voice="vi-VN-NamMinhNeural", **more)
    project.add_art(key, jpeg(), "Lan.jpg")
    story.script(key)
    return key, asked


def test_next_video_remembers_the_previous_one(tmp_path, monkeypatch):
    key, asked = first_part(tmp_path, monkeypatch, summary="Lan tìm thấy ngôi đền. " * 100)
    project.edit(key, lambda p: p["people"][0].update(look="girl, red hair", states=[{"from": 2, "look": "bandaged arm"}]))
    new = project.follow(key)
    data = project.load(new)
    assert (data["first"], data["last"], data["part"], data["voice"], data["style"]) == (3, 4, 2, "vi-VN-NamMinhNeural", "ink")
    assert data["people"][0]["look"] == "girl, red hair" and data["people"][0]["art"] and data["pairs"][0]["since"] == project.load(key)["pairs"][0]["since"]
    assert (project.folder(new) / "art" / data["art"][0]["file"]).exists() and data["scenes"] == [] and data["summaries"] == {}
    asked.clear()
    story.script(new)
    kinds = [a[0] for a in asked]
    assert kinds.count("recalling") == 1 and "seeing" not in kinds  # tranh đã xem thì không xem lại
    for kind in ("reading", "writing", "checking"):
        assert "Minh đã mất" in next(a[2] for a in asked if a[0] == kind)
    text = next(a[2] for a in asked if a[0] == "writing")
    assert "video thứ 2" in text and "xưng tớ, gọi cậu" in text and "bandaged arm" in text
    assert "Đoạn 3" in text or "cánh đồng" in text
    assert project.named(project.load(new)) == "Truyện thử - Phần 2"
    third = project.follow(new)
    assert project.load(third)["earlier"][0] == "Minh đã mất. Lan giữ chìa khóa." and project.load(third)["part"] == 3 and project.load(third)["last"] == 6
    project.edit(third, lambda p: p.update(scripted=True))
    with pytest.raises(ValueError, match="hết chương"):
        project.follow(third)
    project.remove(key)
    assert project.load(new)["people"]  # xóa video cũ không ảnh hưởng


def test_earlier_events_are_not_used_for_chapters_already_told(tmp_path, monkeypatch):
    key, _ = first_part(tmp_path, monkeypatch)
    new = project.follow(key)
    story.recall(new)
    assert "ngôi đền" in project.past(project.load(new))  # ngắn thì dùng thẳng, không hỏi AI
    web.save(new, {"first": 2, "last": 3})
    assert project.past(project.load(new)) == ""
    web.save(new, {"first": 4, "last": 5})
    assert project.past(project.load(new)) and any("Các chương ở giữa" in a for a in web.advice(project.load(new)))
    alone = project.create(novel(tmp_path, LONG_STORY), mode="quick", first=3, last=3)
    assert any("chưa biết chuyện trước đó" in a for a in web.advice(project.load(alone)))
    web.save(alone, {"before": "Lan lạc đường."})
    assert "Lan lạc đường." in story.bible(project.load(alone)) and not any("chưa biết" in a for a in web.advice(project.load(alone)))


def test_new_file_can_continue_an_older_story(tmp_path, monkeypatch, site):
    key, _ = first_part(tmp_path, monkeypatch)
    project.edit(key, lambda p: (p["people"][0].update(states=[{"from": 1, "look": "old cloak"}, {"from": 2, "look": "bandaged arm"}]),
                                 p["pairs"].append({"from": "Lan", "to": "Minh", "self": "em", "call": "anh", "since": 2})))
    code, body = site(f"/new?name=tap2.txt&mode=quick&last=1&after={key}", LONG_STORY.encode())
    data = project.load(json.loads(body)["key"])
    assert code == 200 and data["people"][0]["states"] == [{"from": 0, "look": "bandaged arm"}] and data["people"][0]["art"]
    assert [(k["self"], k["since"]) for k in data["pairs"]] == [("em", 0)] and "bandaged" in story.look_at(data["people"][0], 1)
    assert key in site("/")[1].decode() and site(f"/follow/{key}", {})[0] == 200
    bare = project.create(novel(tmp_path), mode="quick")
    assert site(f"/follow/{bare}", {})[0] == 400


def test_next_manga_video_reuses_the_pages(tmp_path, monkeypatch):
    fake_ai(monkeypatch, panels=seen, telling=told, reading={"summary": "Lan đi.", "people": [], "places": []}, checking={"problems": []})
    key = manga(tmp_path, mode="deep", last=1)
    story.script(key)
    new = project.follow(key)
    story.script(new)
    data = project.load(new)
    assert (data["first"], data["last"], data["manga"], data["direction"]) == (2, 2, True, "rtl") and {p["chapter"] for p in data["panels"]} == {2}
    assert "Lan đi." in project.past(data) and data["scenes"]


def edited(key, **changes):
    """Như trang web gửi lên: cả danh sách nhân vật, kèm tên cũ."""
    people = [{**q, "was": q["name"], **changes.get(q["name"], {})} for q in project.load(key)["people"]]
    return web.save(key, {"people": people, **{k: v for k, v in changes.items() if k in ("pairs", "says", "places", "style")}})


def test_corrections_reach_every_video_of_the_series(tmp_path, monkeypatch):
    first, _ = first_part(tmp_path, monkeypatch, summary="Minh gặp Lan ở ngôi đền.")
    second = project.follow(first)
    story.script(second)
    third = project.follow(second)
    other = project.create(novel(tmp_path), mode="quick")
    project.edit(second, lambda p: (p["people"][1].update(look="riêng của video 2"), p["scenes"][0].update(voice="Minh chạy. Bình Minh lên.", people=["Minh"])))
    assert series.family(first) == sorted([second, third]) and series.family(third) == sorted([first, second]) and series.family(other) == []
    assert edited(second, Minh={"name": "Trần Minh"}, Lan={"look": "girl, blue eyes"}, pairs="Lan -> Trần Minh: em / anh", says="Lan = Lan nhé") == 2
    for key in (first, third):
        data = project.load(key)
        assert [q["name"] for q in data["people"]] == ["Lan", "Trần Minh"] and data["people"][0]["look"] == "girl, blue eyes" and data["says"] == "Lan = Lan nhé"
        assert [(k["to"], k["self"], k["call"]) for k in data["pairs"]] == [("Trần Minh", "em", "anh")]
    assert "Trần Minh gặp Lan" in " ".join(project.load(third)["earlier"]) and project.load(second)["scenes"][0]["people"] == ["Trần Minh"]
    assert edited(first, **{"Trần Minh": {"look": "tall man"}}) >= 1 and project.load(second)["people"][1]["look"] == "riêng của video 2"  # đã sửa riêng thì giữ
    assert edited(first) == 0
    project.remove(second)
    assert series.family(first) == []


def test_merging_two_names_also_merges_them_in_the_series(tmp_path, monkeypatch):
    first, _ = first_part(tmp_path, monkeypatch)
    second = project.follow(first)
    assert edited(first, Minh={"name": "Lan"}) == 1
    data = project.load(second)
    assert [q["name"] for q in data["people"]] == ["Lan"] and "Minh" in data["people"][0]["aliases"] and data["pairs"] == []


def test_short_names_do_not_damage_ordinary_words():
    data = {"scenes": [{"people": ["An"], "voice": "An bước vào an toàn. Bình An!", "cues": {"1": "An bước"}}], "art": [], "summaries": {"0": "An đi."}, "events": [{"what": "An ngã"}],
            "panels": [{"see": "An ngồi an toàn", "say": ""}], "before": "An về."}
    story.rename(data, "An", "Hà", everywhere=True)
    assert data["scenes"][0]["voice"] == "Hà bước vào an toàn. Bình Hà!" and data["panels"][0]["see"] == "Hà ngồi an toàn" and data["before"] == "Hà về." and data["scenes"][0]["cues"]["1"] in data["scenes"][0]["voice"]
    data["panels"][0]["see"] = "Có một cô gái tóc dài"
    story.rename(data, "Cô gái tóc dài", "Lan")
    assert data["panels"][0]["see"] == "Có một Lan"


def test_shorts_are_checked_before_they_are_cut():
    data = {"scenes": [{"id": n, "voice": "x"} for n in (3, 1, 7, 9)]}
    good = {"from": 3, "to": 1, "hook": "Lan vừa mất chìa khóa.", "title": "Chìa khóa", "show": 7}
    raw = {"shorts": [{**good, "from": 1, "to": 3}, {**good, "to": 9}, {**good, "hook": ""}, good, {**good, "from": 1, "to": 1}, {**good, "from": 7, "to": "x"}, {**good, "from": 7, "to": 9, "show": 99}]}
    found = shorts.pick(data, {3: 10, 1: 12, 7: 15, 9: 40}, raw)
    assert [(s["scenes"], s["show"]) for s in found] == [([3, 1], 7), ([7, 9], 7)]


@pytest.mark.parametrize("comics", [False, True])
def test_a_long_video_gives_vertical_shorts(tmp_path, monkeypatch, comics, site):
    silent_voice(monkeypatch, 1)
    monkeypatch.setattr(shorts, "SHORTEST", 4)
    pick = {"shorts": [{"from": 1, "to": 3, "hook": "Lan bị bỏ lại một mình trong đền.", "title": "Một mình trong đền", "show": 2}]}
    if comics:
        fake_ai(monkeypatch, panels=seen, telling=told, reading={"summary": "Lan đi.", "people": [], "places": []}, checking={"problems": []}, picking=pick)
        key = manga(tmp_path, mode="deep", last=2)
        story.script(key)
        project.edit(key, lambda p: p.update(scenes=[{**p["scenes"][0], "id": n, "voice": f"Lan đi tiếp bước {n}."} for n in (1, 2, 3)]))
    else:
        fake_ai(monkeypatch, picking=pick)
        key = ready_scenes(tmp_path)
    assert shorts.make(key) == 1
    path = project.folder(key) / "short-1.mp4"
    with_size = cv2.VideoCapture(str(path))
    assert (with_size.get(cv2.CAP_PROP_FRAME_WIDTH), with_size.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (1080, 1920) and 5.5 < render.seconds_of(path) < 8
    with_size.release()
    assert not (project.folder(key) / "video.srt").exists() and project.load(key)["shape"] == "wide" and project.load(key)["shorts"][0]["file"] == "short-1.mp4"
    assert site(f"/result/{key}/short-1.mp4")[0] == 200


def test_a_misleading_hook_is_corrected(monkeypatch):
    fake_ai(monkeypatch, hooks={"wrong": [{"n": 2, "why": "là tai nạn", "hook": "Căn nhà rơi trúng một phù thủy.", "title": ""}, {"n": 9, "hook": "xxxxxxxx"}, "rác"]})
    chosen = [{"scenes": [1], "hook": "Lan lạc đường.", "title": "Lạc"}, {"scenes": [2], "hook": "Cô bé sắp giết một phù thủy.", "title": "Phù thủy"}]
    fixed = shorts.honest({"language": "tiếng Việt"}, chosen, "[1] a")
    assert [s["hook"] for s in fixed] == ["Lan lạc đường.", "Căn nhà rơi trúng một phù thủy."] and fixed[1]["title"] == "Phù thủy"
    monkeypatch.setattr(llm, "complete", lambda *a: None)
    assert shorts.honest({"language": "tiếng Việt"}, chosen, "") == chosen


def test_out_of_quota_moves_to_the_next_free_source(tmp_path, monkeypatch):
    key, asked = ready_scenes(tmp_path), []

    def empty(*a):
        asked.append("cloudflare")
        raise images.NotReady("hết hạn mức")

    monkeypatch.setitem(images.SOURCES, "cloudflare", empty)
    monkeypatch.setitem(images.SOURCES, "agnes", lambda *a: asked.append("agnes") or jpeg())
    monkeypatch.setitem(images.SOURCES, "fal", lambda *a: pytest.fail("nguồn tốn tiền không được tự dùng"))
    for name, value in (("IMAGE_SOURCE", "cloudflare"), ("CLOUDFLARE_API_TOKEN", "x"), ("FAL_KEY", "x")):
        monkeypatch.setenv(name, value)
    with pytest.raises(images.NotReady):
        images.paint(key, "p", [])
    assert images.source() == "cloudflare"
    monkeypatch.setenv("AGNES_API_KEY", "x")
    assert images.paint(key, "p", []) and images.source() == "agnes" and asked == ["cloudflare", "agnes"]
    settings.save({"FAL_KEY": "y"})
    assert images.source() == "cloudflare"
    with pytest.raises(ValueError):
        settings.save({"IMAGE_FALLBACK": "kaggle"})


def test_out_of_quota_still_gives_a_video_and_remembers_what_to_redraw(tmp_path, monkeypatch):
    fake_ai(monkeypatch, choosing={"scenes": {}})
    silent_voice(monkeypatch)
    monkeypatch.setattr(project, "SIZES", {"wide": (320, 180), "tall": (180, 320)})
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "x")

    def empty(*a):
        raise images.NotReady("hết hạn mức")

    monkeypatch.setitem(images.SOURCES, "cloudflare", empty)
    key = ready_scenes(tmp_path)
    project.edit(key, lambda p: [s.update(picture="", original=0) for s in p["scenes"]])
    monkeypatch.setattr(story, "script", lambda key: None)
    if not project.load(key)["art"]:
        project.add_art(key, jpeg(), "Lan")
    assert "tạm dùng tranh gốc" in web.everything(key)
    data = project.load(key)
    assert (project.folder(key) / "video.mp4").exists() and all(s["borrowed"] and s["original"] and "hết hạn mức" in s["error"] for s in data["scenes"])
    assert images.cost(data)["left"] == len(data["scenes"])
    monkeypatch.setitem(images.SOURCES, "cloudflare", lambda *a: jpeg())
    images.draw(key)
    assert not any(s.get("borrowed") or s["original"] for s in project.load(key)["scenes"])


def test_newcomers_are_found_in_art_seen_earlier(tmp_path, monkeypatch):
    asked = fake_ai(monkeypatch, finding={"found": {"Người Thiếc": [1, 77], "Lạ": [2]}},
                    seeing={"pictures": [{"n": 1, "who": ["Người Thiếc", "Lan"], "about": "hai người", "boxes": {"Người Thiếc": [500, 0, 1000, 1000]}, "wears": {"Người Thiếc": "tin body, funnel hat"}}], "style": ""})
    key = project.create(novel(tmp_path))
    for name in ("a", "b"):
        project.add_art(key, jpeg(), name)

    def old(p):
        p["people"] = [{"name": "Lan", "aliases": [], "look": "girl", "art": 2}, {"name": "Người Thiếc", "aliases": [], "look": "man made of tin"}]
        p["art"][0].update(seen=True, who=["Lan"], about="cô bé và người máy", wears={"Lan": "blue dress"}, boxes={"Lan": [0, 0, 0.5, 1]}, solo=False, text=False)
        p["art"][1].update(seen=True, who=["Lan"], about="cô bé", solo=True, text=False)

    project.edit(key, old)
    story.recognise(key)
    data = project.load(key)
    tin = data["people"][1]
    assert tin["art"] == 1 and tin["drawn"] == "tin body, funnel hat" and data["people"][0]["art"] == 2
    assert data["art"][0]["who"] == ["Lan", "Người Thiếc"] and data["art"][0]["wears"]["Lan"] == "blue dress" and set(data["art"][0]["boxes"]) == {"Lan", "Người Thiếc"}
    story.recognise(key)
    assert [a[0] for a in asked] == ["finding", "seeing"] and len(asked[1][3]) == 1


def ready_scenes(tmp_path) -> str:
    key = project.create(novel(tmp_path), mode="quick")
    project.add_art(key, jpeg(size=(1600, 900)))
    project.edit(key, lambda p: p.update(scripted=True, scenes=[{"id": n, "voice": f"Lan chạy bước {n}.", "chapter": 0, "at": 1, "people": [], "place": "", "image": "", "picture": "", "original": 1, "error": "", "mood": "calm"} for n in (1, 2, 3)]))
    return key


def test_voice_server_opens_when_needed_and_closes_after(tmp_path, monkeypatch):
    url = "http://127.0.0.1:8911/v1"
    vieneu.ensure(url)  # chưa cài thì không làm gì
    assert not vieneu.RUNNING
    vieneu.home().mkdir(parents=True)
    (vieneu.home() / "installed").write_text("x")
    (vieneu.home() / "openai_speech.py").write_text("""
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data": ["Ngoc"]}')
HTTPServer((os.environ["HOST"], int(os.environ["PORT"])), H).serve_forever()""")
    monkeypatch.setattr(vieneu, "python", lambda: Path(__import__("sys").executable))
    monkeypatch.setenv("VOICE_ENGINE", "vieneu")
    monkeypatch.setenv("VIENEU_URL", url)
    try:
        assert tts.voices("tiếng Việt") == [{"name": "Ngoc", "gender": "", "about": ""}] and len(vieneu.RUNNING) == 1
        vieneu.ensure(url)
        assert len(vieneu.RUNNING) == 1
    finally:
        vieneu.close()
    assert not vieneu._answers(url) and tts.voices("tiếng Việt") == [{"name": "Ngoc", "gender": "", "about": ""}] and not vieneu.RUNNING  # đã nhớ danh sách, không mở lại
    (vieneu.home() / "openai_speech.py").write_text("raise SystemExit(3)")
    with pytest.raises(RuntimeError, match="không mở được"):
        vieneu.ensure(url)


def test_changed_voice_server_is_not_installed(monkeypatch):
    monkeypatch.setattr(vieneu.httpx, "get", lambda *a, **k: httpx.Response(200, content=b"print('khac')", request=httpx.Request("GET", "http://x")))
    with pytest.raises(RuntimeError, match="không khớp"):
        vieneu.install()
    assert not vieneu.ready() and not (vieneu.home() / "openai_speech.py").exists()


def test_blocked_scene_borrows_the_original_art(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_SHEETS", "0")
    monkeypatch.setenv("AGNES_API_KEY", "k")
    fake_ai(monkeypatch, rewriting={"voice": "khác", "image": "fight again", "people": [], "place": ""}, choosing={"scenes": {}})
    key = ready_scenes(tmp_path)
    project.add_art(key, jpeg("red"))
    project.edit(key, lambda p: (p["art"][1].update(text=True), [s.update(original=0, image="fight" if s["id"] == 2 else "calm") for s in p["scenes"]]))
    monkeypatch.setattr(images, "_call", lambda url, headers, json: B64 if "calm" in json["prompt"] else (_ for _ in ()).throw(images.Blocked("chặn")))
    assert images.draw(key) == 1
    one, two, three = project.load(key)["scenes"]
    assert one["picture"] and three["picture"] and not two["picture"] and two["original"] == 1 and "tạm dùng tranh gốc" in two["error"]
    assert story.scene(project.load(key), {"original": 2}, "x")["original"] == 0  # tranh chỉ có chữ thì không chọn


def test_narration_manner_is_carried_over(tmp_path, monkeypatch):
    first, asked = first_part(tmp_path, monkeypatch)
    project.edit(first, lambda p: p["scenes"][0].update(voice="Bù nhìn buồn bã, nó không có não. Minh cười."))
    second = project.follow(first)
    assert edited(first, Minh={"name": "Trần Minh"}) == 1
    asked.clear()
    story.script(second)
    text = next(a[2] for a in asked if a[0] == "writing")
    assert "<truoc>" in text and "nó không có não. Trần Minh cười." in text
    assert "nó không có não" in project.load(project.follow(second))["told"] and "told" not in web.view(second)


@pytest.mark.parametrize("faces", [[0.02, 0.3, 0.2, 0.5], [0.8, 0.6, 0.98, 0.9], [0.4, 0.05, 0.6, 0.2]])
def test_camera_moves_keep_the_face_in_view(tmp_path, faces):
    picture = np.full((1000, 900, 3), 40, np.uint8)
    a, b, c, d = (round(v * s) for v, s in zip(faces, (900, 1000, 900, 1000)))
    picture[b:d, a:c] = (250, 20, 20)
    path = tmp_path / "a.png"
    Image.fromarray(picture).save(path)
    whole = (c - a) * (d - b) * (640 * 1.12 / 1000 * 0.98) ** 2
    for number in range(8):
        shot = render.Shot(path, (360, 640), 0, 4, number, faces=faces)
        shot.prepare()
        seen = [shot.frame(t) for t in (0, 2, 4)]
        assert all((f[..., 0] > 200).sum() > whole * 0.75 for f in seen), number
        assert np.abs(seen[0].astype(int) - seen[2]).mean() > 0.2, number  # vẫn chuyển động


# --- phim ---

COLORS = ("red", "green", "blue", "white", "orange", "purple")


@pytest.fixture(scope="session")
def movie(tmp_path_factory) -> Path:
    """30 giây, mỗi 5 giây một màu, có tiếng và phụ đề tiếng Anh nằm trong file."""
    base = tmp_path_factory.mktemp("phim")
    (base / "a.srt").write_text("".join(f"{n + 1}\n00:00:{n * 5 + 1:02d},000 --> 00:00:{n * 5 + 3:02d},000\n<i>Line {n + 1}</i>\n\n" for n in range(6)), encoding="utf-8")
    inputs = [x for c in COLORS for x in ("-f", "lavfi", "-i", f"color={c}:s=480x200:d=5:r=24")]
    render.ffmpeg(*inputs, "-f", "lavfi", "-i", "sine=f=440:d=30", "-i", base / "a.srt", "-filter_complex", "".join(f"[{n}:v]" for n in range(6)) + "concat=n=6:v=1[v]",
                  "-map", "[v]", "-map", "6:a", "-map", "7", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-c:s", "srt", "-metadata:s:s:0", "language=eng", base / "Phim thử.mkv")
    return base / "Phim thử.mkv"


def watched(user):
    return {"panels": [{"n": int(n), "see": f"Lan ở cảnh {n}", "say": f"Lan: Câu {n}", "skip": n == "6", "cover": 9 if n == "3" else 1, "at": 50} for n in re.findall(r"^(\d+) \[", user, re.M)],
            "people": [{"name": "Lan", "look": "girl"}], "pairs": []}


FILMED = {"scenes": [{"voice": "Lan bước vào căn phòng xanh dương rồi quay ra ngay.", "from": 1, "to": 3, "panels": [{"k": 3, "on": "Lan bước"}, {"k": 2, "on": "rồi quay"}, {"k": 6}], "kind": "tell", "quote": 4},
                     {"voice": "Cảnh này khiến tôi nghĩ nhiều về lựa chọn của Lan. " * 2, "from": 4, "to": 5, "panels": [{"k": 5}], "kind": "comment", "quote": 6}]}


def film_ai(monkeypatch, **more):
    monkeypatch.setattr(film, "minutes", lambda data, usual: 0.17)
    return fake_ai(monkeypatch, shots=watched, filming=FILMED, reading={"summary": "Lan đi.", "people": [], "places": []}, checking={"problems": []}, **more)


def color_at(path: Path, second: float) -> tuple:
    clip = cv2.VideoCapture(str(path))
    clip.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
    ok, frame = clip.read()
    clip.release()
    assert ok
    blue, green, red = (int(v) for v in frame[frame.shape[0] // 3, frame.shape[1] // 2])
    return red, green, blue


def test_shots_are_found_but_fast_motion_is_not_chopped():
    change = np.full(12 * 60, 1.0)
    change[[120, 300]] = 40
    change[400:460] = 25 + np.arange(60) % 3  # máy quay lắc mạnh liên tục
    assert film.cuts(change) == [10.0, 25.0]
    spans = film.spans([10.0, 10.5, 25.0], 60)
    assert spans[0] == (0, 10.0) and spans[-1][1] == 60 and all(a[1] == b[0] for a, b in zip(spans, spans[1:])) and all(1.2 <= b - a <= 12 for a, b in spans)
    assert len(film.spans([n * 2.0 for n in range(1, 3600)], 7200)) <= film.MOST


def test_a_film_becomes_a_review_from_its_own_shots(tmp_path, monkeypatch, movie):
    asked = film_ai(monkeypatch)
    monkeypatch.setattr(images, "draw", lambda *a: pytest.fail("không được vẽ"))
    monkeypatch.setattr(hearing, "listen", lambda *a: pytest.fail("đã có phụ đề thì không nghe"))
    monkeypatch.setattr(project, "SIZES", {"wide": (320, 180), "tall": (180, 320)})
    monkeypatch.setenv("MUSIC", "0")
    silent_voice(monkeypatch, 4)
    key = project.create(movie, mode="quick")
    web.everything(key)
    data = project.load(key)
    assert data["heard"] == "trong phim" and [p["lines"][0][2] for p in data["panels"]] == [f"Line {n}" for n in range(1, 7)]
    assert [round(p["start"]) for p in data["panels"]] == [0, 5, 10, 15, 20, 25]
    shots = [a for a in asked if a[0] == "shots"]
    assert len(shots) == 1 and len(shots[0][3]) == 1 and "3 [0:00:10] Line 3" in shots[0][2]
    assert [s["panels"] for s in data["scenes"]] == [[3, 2], [5]] and [s.get("quote") for s in data["scenes"]] == [4, None]  # cảnh quay bị bỏ qua thì không chiếu, không trích
    folder = project.folder(key)
    video = folder / "video.mp4"
    said = (folder / "video.srt").read_text(encoding="utf-8")
    assert "Câu 4" in said and "Lan: Câu" not in said and "Trích đoạn phim" in (folder / "description.txt").read_text(encoding="utf-8")
    red, green, blue = color_at(video, 0.8)
    assert blue > 150 > red  # mở đầu bằng cảnh xanh dương
    assert min(color_at(video, 5.2)) > 200  # cảnh trắng lúc nghe thoại gốc
    assert abs(render.seconds_of(video) - (4 + 0.25 + 2.4 + 0.35 + 4 + 1.2)) < 0.3
    film.read(key)
    assert len([a for a in asked if a[0] == "shots"]) == 1
    assert not list((folder / "work").glob("*.wav"))
    with pytest.raises(ValueError):
        project.follow(key)
    with pytest.raises(ValueError):
        web.save_scene(key, {"id": data["scenes"][0]["id"], "quote": 6})
    web.save_scene(key, {"id": data["scenes"][0]["id"], "quote": 0})
    web.save(key, {"mode": "full"})
    assert project.load(key)["scenes"][0]["quote"] is None and project.load(key)["mode"] == "quick"


def test_a_film_gives_vertical_shorts(tmp_path, monkeypatch, movie):
    film_ai(monkeypatch, picking={"shorts": [{"from": 1, "to": 2, "hook": "Lan bị nhốt trong căn phòng lạ.", "title": "Căn phòng", "show": 1}]})
    monkeypatch.setattr(shorts, "SHORTEST", 4)
    silent_voice(monkeypatch, 2)
    key = project.create(movie, mode="deep")
    story.script(key)
    assert shorts.make(key) == 1
    assert color_at(project.folder(key) / "short-1.mp4", 1)[2] > 150


def test_the_same_film_stretch_never_runs_long(tmp_path, monkeypatch, movie):
    film_ai(monkeypatch)
    silent_voice(monkeypatch, 20)
    key = project.create(movie, mode="quick")
    story.script(key)
    data = project.load(key)
    render.speak(key)
    plan, total = render.timeline(key, data)
    shots = render.clips(key, data, plan, Path("x"), (320, 180))
    assert shots[0].start == 0 and abs(shots[-1].end - total) < 0.001 and all(abs(a.end - b.start) < 1e-6 for a, b in zip(shots, shots[1:]))
    assert all(c.end - c.start <= film.EXCERPT + 0.05 for c in shots) and all(c.src + c.end - c.start <= 30.1 for c in shots) and all(c.panel["id"] != 6 for c in shots)


def test_a_clip_gives_frames_in_any_order_and_survives_the_end(movie):
    picture = movie.with_name("x.jpg")
    picture.write_bytes(jpeg("gray"))
    clip = film.Clip(movie, (320, 180), 10, 12, 4.0, {"at": 0.9}, picture, 2.4, 30)
    clip.prepare()
    try:
        later, sooner = clip.frame(11.5), clip.frame(10.9)
        assert later.shape == (180, 320, 3) and later[90, 160][1] > 100 > later[90, 160][0] and sooner[90, 160][0] > 200
    finally:
        clip.ready = None
    end = film.Clip(movie, (180, 320), 0, 2, 29.5, {}, picture, 2.4, 30)
    end.prepare()
    assert end.frame(2.0)[130, 90][2] > 100 and end.process
    process = end.process
    end.ready = None
    assert process.poll() is not None


def test_film_uploads_go_to_disk_and_take_subtitles(site, tmp_path, monkeypatch, movie):
    body = movie.read_bytes()
    for _ in range(5):  # từ chối sớm vẫn phải nhận hết phần đang gửi
        assert site("/new?name=a.mkv&mode=quick", body + bytes(4_000_000), token="sai")[0] == 403
    assert site("/new?name=a.mkv&mode=full", body)[0] == 400
    assert site("/new?name=a.mkv&mode=quick", b"khong phai phim" * 99)[0] == 400
    code, reply = site("/new?name=a.mkv&mode=deep&title=Phim", body)
    key = json.loads(reply)["key"]
    assert code == 200 and not list(config.data_dir().glob("upload-*")) and len(list(project.home().iterdir())) == 1
    ass = "[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Default,Arial,20\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\\i1}Xin chào\\Nbạn\n"
    assert json.loads(site(f"/subs/{key}?name=a.ass", ass.encode())[1]) == {"lines": 1}
    assert project.load(key)["lines"] == [[1.0, 2.5, "Xin chào bạn"]] and project.load(key)["heard"] == "file"
    assert site(f"/subs/{key}?name=a.srt", b"khong co gi")[0] == 400 and site(f"/subs/{key}?name=a.exe", b"x")[0] == 400
    data = json.loads(site(f"/data/{key}")[1])
    assert set(data["modes"]) == {"deep", "quick"} and any("Facebook" in a for a in data["advice"]) and "lines" not in data


def test_a_film_without_subtitles_is_listened_to(tmp_path, monkeypatch, movie):
    silent = tmp_path / "im.mp4"
    render.ffmpeg("-i", movie, "-map", "0:v", "-map", "0:a", "-c", "copy", silent)
    monkeypatch.setattr(hearing, "listen", lambda path, work, seconds: [[1.0, 2.0, "Hello"]])
    key = project.create(silent, mode="quick")
    film.listen(key)
    film.split(key)
    data = project.load(key)
    assert data["heard"] == "máy nghe" and data["panels"][0]["lines"] == [[1.0, 2.0, "Hello"]]
    assert film.quoted(data, 1) is None  # AI chưa dịch câu thoại


def test_film_reviews_stay_short():
    data = {"film": {"duration": 720}, "mode": "deep", "minutes": 0}
    assert story.target(data, 2) == pytest.approx(4.8) and story.target({**data, "mode": "quick"}, 2) == pytest.approx(2.4) and story.target({**data, "minutes": 3}, 2) == 3
    assert story.target({**data, "film": {"duration": 7200}}, 6) == 16


def test_heard_words_do_not_stretch_over_silence():
    words = [[10.0, 20.0, " Sir,"], [20.0, 20.4, " can"], [20.4, 45.0, " I?"], [45.0, 45.5, " Stay"], [45.5, 46.0, " away!"]]
    assert hearing.phrases(words) == [[18.8, 21.6, "Sir, can I?"], [45.0, 46.0, "Stay away!"]]
    assert hearing.phrases([[0, 1, "行く"], [1, 1.8, "ぞ。"], [1.9, 2.4, "待て"]]) == [[0, 1.8, "行くぞ。"], [1.9, 2.4, "待て"]]
    assert hearing.phrases([]) == []


# --- đăng video, tự kiểm tra ---

def test_captions_light_up_the_word_being_read():
    text = "Lan chạy nhanh, rất nhanh. Minh đứng lại."
    words = [["Lan", 0.0, 0.3], ["chạy", 0.4, 0.7], ["nhanh", 0.8, 1.1], ["rất", 1.4, 1.6], ["nhanh", 1.7, 2.0], ["Minh", 2.5, 2.8], ["đứng", 2.9, 3.1], ["lại", 3.2, 3.5]]
    lines = render.captions(text, words, 4, 26)
    out = render.lit(text, words, lines)
    assert [line[slice(*mark)] for line, _, _, mark in out] == ["Lan", "chạy", "nhanh,", "rất", "nhanh.", "Minh", "đứng", "lại."]
    assert out[0][1] == 0 and out[-1][2] == lines[-1][2] and all(a[2] == b[1] for a, b in zip(out, out[1:]))  # không hở, không chồng
    assert render.lit(text, [], lines) == lines
    file = render.ass(out, [], (1080, 1920))
    assert "Lan {\\c&H4DE1FF&}chạy{\\c&HFFFFFF&} nhanh," in file


def test_posting_text_only_keeps_supported_titles(tmp_path, monkeypatch):
    fake_ai(monkeypatch)
    key = project.create(novel(tmp_path), "Truyện thử", mode="quick")
    with pytest.raises(ValueError):
        publish.write(key)
    project.edit(key, lambda p: p.update(scripted=True, scenes=[story.scene(p, {"image": "x"}, f"Câu kể số {n}.") for n in range(1, 2)]))
    project.edit(key, lambda p: p["scenes"].append({**p["scenes"][0], "id": 2, "voice": "Câu hai."}))
    post = publish.write(key)
    assert len(post["titles"]) == 2 and post["tags"] == ["reviewtruyện", "Truyệnthử"] and publish.fresh(project.load(key))
    data = project.load(key)
    text = render.about(key, data, [])
    assert text.startswith(post["titles"][0]) and "#Truyệnthử" in text and "giọng đọc có dùng AI" in text
    project.edit(key, lambda p: p.update(marks=["00:00:00 Đầu"]))
    render.describe(key)  # viết lại phần chữ thì vẫn còn mốc chương của lần dựng
    assert "00:00:00 Đầu" in (project.folder(key) / "description.txt").read_text(encoding="utf-8")
    project.edit(key, lambda p: [s.update(voice="Đã đổi " + s["voice"]) for s in p["scenes"]])
    assert not publish.fresh(project.load(key))
    monkeypatch.setattr(story, "ask", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("AI bận")))
    publish.ensure(key)  # AI lỗi không làm hỏng video


def test_broken_voices_are_noticed(tmp_path):
    def tone(name, *parts):
        path = tmp_path / name
        render.ffmpeg(*(x for seconds, loud in parts for x in ("-f", "lavfi", "-i", f"sine=d={seconds},volume={loud}")), "-filter_complex", f"concat=n={len(parts)}:v=0:a=1", "-ar", 48000, "-ac", 1, path)
        return path

    assert faults.voice(tone("a.wav", (2, 1), (3, 0)), 2) == ""  # im sau khi đọc xong là bình thường
    assert "im" in faults.voice(tone("b.wav", (1, 1), (2.5, 0), (1, 1)), 4.5)
    assert "không nghe thấy" in faults.voice(tone("c.wav", (2, 0)), 2)
    even = [(n, "x" * 80, 5.0) for n in range(6)]
    assert faults.pace(even) == {} and list(faults.pace([*even, (7, "x" * 80, 2.0), (8, "x" * 80, 12.0)])) == [7, 8] and faults.pace([(1, "x" * 80, 1.0)]) == {}


def test_dark_and_frozen_pictures_are_noticed(tmp_path):
    path = tmp_path / "v.mp4"
    render.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=3", "-f", "lavfi", "-i", "color=black:s=320x180:r=10:d=3", "-f", "lavfi", "-i", "color=red:s=320x180:r=10:d=8", "-filter_complex", "concat=n=3:v=1:a=0", path)
    fake = render.ffmpeg("-i", path, "-vf", "fps=5,scale=320:-2,blackdetect=d=1.5:pix_th=0.06,freezedetect=n=0.0003:d=6", "-f", "null", "-")
    found = faults.picture(fake, 14)
    assert any("đen" in why and 2.5 < t < 3.5 for t, why in found) and any("đứng yên" in why and 5 < t < 7 for t, why in found) and len(found) == 2
    assert any("đúng ra là 30" in why for _, why in faults.picture(fake, 30))
