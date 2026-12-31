const kind = $("new").elements.kind, film = /\.(mp4|mkv|mov|webm|avi|m4v|ts)$/i, fit = () => { const mode = $("new").elements.mode; mode.querySelector("[value=full]").disabled = kind.value === "film"; if (kind.value === "film" && mode.value === "full") mode.value = "deep"; document.querySelectorAll("#new [data-for]").forEach(n => n.hidden = !n.dataset.for.split(" ").includes(kind.value)); };
kind.onchange = fit; fit();
$("new").elements.book.onchange = e => { const name = e.target.files[0]?.name || "";
  if (film.test(name)) kind.value = "film"; else if (kind.value === "film") kind.value = "novel";
  fit(); if (/\.(cbz|zip|cbr|rar)$/i.test(e.target.files[0]?.name || "")) { kind.value = "manga"; fit(); } };
$("new").onsubmit = e => {
  e.preventDefault();
  const form = e.target, data = new FormData(form), book = data.get("book"), art = data.getAll("art").filter(f => f.size);
  const subs = data.get("subs");
  if ((kind.value === "film") !== film.test(book.name)) return toast(kind.value === "film" ? "Loại phim cần file MP4, MKV, MOV, WEBM hoặc AVI" : "Đây là file phim, hãy chọn loại Phim", true);
  data.delete("subs"); data.delete("book"); data.delete("art"); data.set("name", book.name);
  during(form.querySelector("button.main"), async () => {
    toast(film.test(book.name) ? "Đang đưa phim vào dự án" : "Đang đọc file");
    const {key} = await post("/new?" + new URLSearchParams(data), null, book);
    if (film.test(book.name) && subs.size) try { await post(`/subs/${key}?` + new URLSearchParams({name: subs.name}), null, subs); } catch (x) { alert("Chưa dùng được phụ đề: " + x.message); }
    const failed = [];
    for (const file of art) try { await post(`/art/${key}?` + new URLSearchParams({name: file.name}), null, file); } catch { failed.push(file.name); }
    if (failed.length) alert("Không dùng được các ảnh: " + failed.join(", "));
    location = "/p/" + key;
  });
};
