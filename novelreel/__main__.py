import argparse
import logging
import sys
from pathlib import Path

from . import config, film, images, llm, project, render, shorts, story


def main() -> int:
    config.load_env()
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="novelreel", description="Biến light novel, web novel, manga, phim thành video có giọng đọc")
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="mở giao diện")
    web.add_argument("--port", type=int, default=8777)
    web.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe; chỉ đổi khi chạy trong Docker")
    web.add_argument("--open", action="store_true", help="mở luôn trình duyệt")
    make = commands.add_parser("make", help="làm trọn một video")
    make.add_argument("book", type=Path)
    make.add_argument("--mode", choices=project.MODES, default="quick", help="full: đọc nguyên văn, deep: review kĩ, quick: review nhanh")
    make.add_argument("--art", type=Path, help="thư mục tranh gốc, đặt tên file theo tên nhân vật")
    make.add_argument("--from", dest="first", type=int, default=1, help="từ chương")
    make.add_argument("--to", dest="last", type=int, default=0, help="đến chương")
    make.add_argument("--minutes", type=float, default=0)
    make.add_argument("--vertical", action="store_true", help="khổ dọc 9:16")
    make.add_argument("--language", default="tiếng Việt")
    make.add_argument("--translate", action="store_true", help="chế độ full: dịch sang --language")
    make.add_argument("--title", default="")
    make.add_argument("--notes", default="")
    make.add_argument("--voice", default="")
    make.add_argument("--manga", action="store_true", help="truyện tranh trong file PDF, EPUB; CBZ, ZIP và thư mục ảnh thì tự nhận")
    make.add_argument("--direction", choices=("rtl", "ltr", "down"), default="rtl", help="chiều đọc truyện tranh: manga rtl, comic ltr, webtoon down")
    make.add_argument("--subs", type=Path, help="phim: file phụ đề .srt, .ass, .vtt; bỏ trống thì dùng phụ đề trong phim hoặc tự nghe")
    make.add_argument("--no-draw", action="store_true", help="không vẽ, chỉ dùng tranh gốc")
    make.add_argument("--after", default="", metavar="KEY", help="kể tiếp một dự án đã làm: giữ nhân vật, xưng hô, tranh mẫu, mạch chuyện")
    more = commands.add_parser("next", help="làm video cho các chương kế tiếp của một dự án")
    more.add_argument("key")
    more.add_argument("--to", dest="last", type=int, default=0, help="đến chương")
    more.add_argument("--no-draw", action="store_true")
    again = commands.add_parser("resume", help="làm tiếp một dự án dở")
    again.add_argument("key")
    again.add_argument("--no-draw", action="store_true")
    commands.add_parser("shorts", help="cắt video dọc dưới một phút từ một dự án đã có kịch bản").add_argument("key")
    commands.add_parser("check", help="thử các nguồn AI đọc chữ")
    args = parser.parse_args()

    if args.command == "web":
        logging.basicConfig(level=logging.WARNING)
        logging.getLogger("novelreel").setLevel(logging.INFO)
        from . import web as site

        site.serve(args.port, args.open, args.host)
        return 0
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("novelreel").setLevel(logging.INFO)
    if args.command == "check":
        for name, result in llm.check():
            print(f"{name}: {result}")
        print(f"Vẽ tranh: {images.source() or 'chưa có khóa nào'}")
        return 0
    try:
        if args.command == "shorts":
            shorts.make(args.key)
            print(*shorts.files(args.key), sep="\n")
            return 0
        if args.command == "make":
            key = project.create(args.book, args.title, args.mode, "tall" if args.vertical else "wide", args.language, args.translate, args.minutes, args.first,
                                 args.last, args.notes, args.voice, manga=args.manga, direction=args.direction, after=args.after)
            for path in sorted(args.art.iterdir()) if args.art else []:
                if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    project.add_art(key, path.read_bytes(), path.name)
            if args.subs:
                film.add_subs(key, args.subs.name, args.subs.read_bytes())
            print(f"Dự án: {key}")
        elif args.command == "next":
            key = project.follow(args.key)
            if args.last:
                from . import web as site

                site.save(key, {"last": args.last})
            print(f"Dự án: {key}")
        else:
            key = args.key
            project.folder(key)
        story.script(key)
        if project.load(key).get("manga"):
            pass  # dùng khung truyện có sẵn
        elif args.no_draw:
            story.reuse(key)
        else:
            from . import web as site

            print(site.finish(key))
        print(render.render(key))
        return 0
    except (RuntimeError, ValueError, OSError) as error:
        print(f"Lỗi: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
