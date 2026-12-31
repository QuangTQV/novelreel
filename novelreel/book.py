"""Đọc file truyện thành các chương, và lấy tranh có sẵn trong file."""

import io
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

from PIL import Image

KINDS = (".epub", ".txt", ".md", ".html", ".htm", ".docx", ".pdf")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
MAX_UNPACKED = 1024 ** 3
MAX_ART = 80
SMALLEST = 300  # tranh nhỏ hơn thường là biểu tượng, hoa văn
PART = 15000  # truyện không có tên chương thì cắt khoảng chừng này ký tự

HEADING = re.compile(
    r"^\s*(?:#{1,3}\s+)?((?:chương|hồi|quyển|tập|phần|chapter|volume|vol\.|part|episode|ep\.)\s*(?:\d+|[ivxlc]+\b|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười).{0,90}"
    r"|(?:mở đầu|lời mở đầu|lời kết|kết thúc|ngoại truyện|phiên ngoại|vĩ thanh|prologue|epilogue|interlude|afterword|side story)\b.{0,90}"
    r"|第\s*[\d一二三四五六七八九十百千零〇两]+\s*[章話话回卷巻].{0,60}|제?\s*\d+\s*[화장].{0,60})\s*$", re.I)


class _Text(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "blockquote", "section", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.heading, self.images = [], "", []
        self._skip, self._head = 0, ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "head", "rt", "rp"):  # rt: chữ phiên âm đè trên chữ Hán
            self._skip += 1
        if tag in self.BLOCKS:
            self.out.append("\n")
        if tag in ("h1", "h2", "h3") and not self.heading:
            self._head = tag
        source = attrs.get("src") or attrs.get("xlink:href") if tag in ("img", "image") else None
        if source or (tag == "image" and (source := attrs.get("href"))):
            self.images.append(source)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "rt", "rp"):
            self._skip = max(0, self._skip - 1)
        if tag in self.BLOCKS:
            self.out.append("\n")
        if tag == self._head:
            self._head = ""

    def handle_data(self, data):
        if self._skip:
            return
        self.out.append(re.sub(r"\s+", " ", data))
        if self._head:
            self.heading = (self.heading + " " + data).strip()


def tidy(text: str) -> str:
    lines = [re.sub(r"[ \t\u00a0\u3000]+", " ", line).strip() for line in text.replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def from_html(source: str) -> tuple[str, str, list[str]]:
    parser = _Text()
    parser.feed(source)
    parser.close()
    return tidy("".join(parser.out)), " ".join(parser.heading.split()), parser.images


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp932", "gb18030", "cp1258"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def split(text: str) -> list[dict]:
    """Chia chữ thuần thành chương theo dòng tên chương; không có thì cắt theo độ dài ở cuối đoạn."""
    chapters, title, body = [], "", []
    for line in tidy(text).split("\n"):
        found = HEADING.match(line)
        if found and len(line) <= 110:
            chapters.append((title, body))
            title, body = found.group(1).strip(), []
        else:
            body.append(line)
    chapters.append((title, body))
    chapters = [(t, b) for t, b in chapters if b]  # mục lục chỉ có tên chương, không có nội dung
    if len(chapters) > 1 or (chapters and chapters[0][0]):
        return [{"title": t or "Mở đầu", "text": "\n".join(b)} for t, b in chapters]
    out, body, size = [], [], 0
    for line in tidy(text).split("\n"):
        body.append(line)
        size += len(line)
        if size >= PART:
            out.append(body)
            body, size = [], 0
    if body and (not out or size > PART / 4):
        out.append(body)
    elif body:
        out[-1] += body
    return [{"title": f"Phần {i + 1}" if len(out) > 1 else "", "text": "\n".join(b)} for i, b in enumerate(out) if any(b)]


def _archive(path: Path) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(path)
    if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
        archive.close()
        raise ValueError("File giải nén ra quá lớn")
    return archive


def usable(data: bytes) -> bytes | None:
    """Ảnh đủ lớn để làm tranh, đổi về JPEG. Trả None nếu hỏng hoặc quá nhỏ."""
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if min(picture.size) < SMALLEST or picture.width * picture.height > 80_000_000:
                return None
            picture = picture.convert("RGBA")
            flat = Image.new("RGB", picture.size, "white")
            flat.paste(picture, mask=picture.getchannel("A"))
            flat.thumbnail((2400, 2400))
            out = io.BytesIO()
            flat.save(out, "JPEG", quality=93)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _epub(path: Path) -> tuple[list[dict], list[bytes], str]:
    with _archive(path) as z:
        names = set(z.namelist())
        root = ElementTree.fromstring(z.read("META-INF/container.xml"))
        opf = next(e.get("full-path") for e in root.iter() if e.tag.endswith("rootfile"))
        package = ElementTree.fromstring(z.read(opf))
        base = posixpath.dirname(opf)

        def locate(href: str, folder: str = base) -> str:
            return posixpath.normpath(posixpath.join(folder, unquote(href.split("#")[0])))

        items = {e.get("id"): e for e in package.iter() if e.tag.endswith("}item")}
        title = next((e.text or "" for e in package.iter() if e.tag.endswith("}title")), "")
        labels = _contents(z, items, locate, names)
        chapters, seen, art = [], set(), []

        def take(name: str) -> None:
            if name in names and name not in seen and len(art) < MAX_ART:
                seen.add(name)
                if picture := usable(z.read(name)):
                    art.append(picture)

        for item in items.values():  # bìa đứng đầu
            if "cover-image" in (item.get("properties") or "") or ("cover" in (item.get("id") or "").lower() and "image" in (item.get("media-type") or "")):
                take(locate(item.get("href")))
        for ref in (e for e in package.iter() if e.tag.endswith("}itemref")):
            item = items.get(ref.get("idref"))
            if item is None or "nav" in (item.get("properties") or "").split():
                continue
            name = locate(item.get("href"))
            if name not in names:
                continue
            text, heading, images = from_html(decode(z.read(name)))
            for image in images:
                take(locate(image, posixpath.dirname(name)))
            label = labels.get(name) or heading
            if not text:
                continue
            if chapters and not label and len(text) < 100_000:  # một chương bị cắt thành nhiều file
                chapters[-1]["text"] += "\n" + text
            else:
                chapters.append({"title": label, "text": text})
    # Bỏ trang bìa, bản quyền, mục lục: quá ngắn so với chương thật.
    longest = max((len(c["text"]) for c in chapters), default=0)
    kept = [c for c in chapters if len(c["text"]) >= min(400, longest)]
    if len(kept) == 1 and not kept[0]["title"]:
        kept = split(kept[0]["text"])
    return kept, art, title.strip()


def _contents(z: zipfile.ZipFile, items: dict, locate, names: set) -> dict[str, str]:
    """{file: tên chương} theo mục lục EPUB 2 (ncx) hoặc EPUB 3 (nav)."""
    out: dict[str, str] = {}
    for item in items.values():
        name = locate(item.get("href") or "")
        if name not in names:
            continue
        folder = posixpath.dirname(name)
        if "nav" in (item.get("properties") or "").split():
            for href, label in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', decode(z.read(name)), re.S | re.I):
                out.setdefault(locate(href, folder), from_html(label)[0].replace("\n", " "))
        elif (item.get("media-type") or "").endswith("dtbncx+xml"):
            for point in (e for e in ElementTree.fromstring(z.read(name)).iter() if e.tag.endswith("navPoint")):
                label = next((e.text or "" for e in point.iter() if e.tag.endswith("}text")), "")
                source = next((e.get("src") for e in point.iter() if e.tag.endswith("}content")), None)
                if source:
                    out.setdefault(locate(source, folder), " ".join(label.split()))
    return out


def _docx(path: Path) -> tuple[list[dict], list[bytes], str]:
    with _archive(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
        lines = []
        for p in (e for e in root.iter() if e.tag.endswith("}p")):
            lines.append("".join("\n" if e.tag.endswith("}br") else e.text or "" for e in p.iter() if e.tag.endswith(("}t", "}br"))))
        media = [n for n in z.namelist() if n.startswith("word/media/") and n.lower().endswith(PICTURES)][:MAX_ART]
        return split("\n".join(lines)), [p for n in media if (p := usable(z.read(n)))], ""


def _pdf(path: Path) -> tuple[list[dict], list[bytes], str]:
    import pypdfium2

    document = pypdfium2.PdfDocument(path)
    try:
        pages = [page.get_textpage().get_text_range() for page in document]
    finally:
        document.close()
    # Dòng bị ngắt giữa câu do khổ giấy thì nối lại.
    text = re.sub(r"(?<![.!?…:”\"»。！？」])\n(?=[^\W\dA-ZĐÀ-Ỹ])", " ", "\n".join(pages).replace("\r\n", "\n").replace("\x02", ""))
    return split(text), [], ""


def read(path: Path) -> tuple[list[dict], list[bytes], str]:
    """(chương [{title, text}], tranh JPEG, tên sách)"""
    kind = path.suffix.lower()
    try:
        if kind == ".epub":
            chapters, art, title = _epub(path)
        elif kind == ".docx":
            chapters, art, title = _docx(path)
        elif kind == ".pdf":
            chapters, art, title = _pdf(path)
        elif kind in (".html", ".htm"):
            text, title, _ = from_html(decode(path.read_bytes()))
            chapters, art = split(text), []
        elif kind in (".txt", ".md"):
            chapters, art, title = split(decode(path.read_bytes())), [], ""
        else:
            raise ValueError(f"Chưa đọc được file {kind or 'này'}. Dùng {', '.join(KINDS)}")
    except (zipfile.BadZipFile, KeyError, StopIteration, ElementTree.ParseError):
        raise ValueError("File truyện bị hỏng hoặc có khóa") from None
    if not chapters:
        raise ValueError("Không thấy chữ trong file. Nếu là bản scan thì cần chuyển thành chữ trước")
    for n, chapter in enumerate(chapters, 1):
        chapter["title"] = chapter["title"][:120] or f"Chương {n}"
    return chapters, art, title


END = re.compile(r"[.!?…。！？]+[\"”’»」』)\]]*\s*|\n")


def sentences(text: str, longest: int = 320, short: int = 12) -> list[str]:
    """Cắt thành câu nhưng không bỏ chữ nào: ghép lại vẫn đúng nguyên văn."""
    out, start = [], 0
    cuts = [m.end() for m in END.finditer(text)] + [len(text)]
    for cut in cuts:
        piece = text[start:cut]
        while len(piece) > longest:  # câu quá dài thì ngắt ở dấu phẩy hoặc khoảng trắng
            at = max(piece.rfind(c, longest // 3, longest) for c in ",;，、")
            at = at + 1 if at > 0 else piece.rfind(" ", longest // 3, longest) + 1 or longest
            out.append(piece[:at])
            piece = piece[at:]
        if piece:
            out.append(piece)
        start = cut
    merged: list[str] = []
    for piece in out:
        if merged and (not re.search(r"\w", piece) or len(merged[-1].strip()) < short and len(merged[-1] + piece) <= longest):
            merged[-1] += piece
        else:
            merged.append(piece)
    return merged
