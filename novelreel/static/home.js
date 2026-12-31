$("new").onsubmit = e => {
  e.preventDefault();
  const form = e.target, data = new FormData(form), book = data.get("book"), art = data.getAll("art").filter(f => f.size);
  data.delete("book"); data.delete("art"); data.set("name", book.name);
  during(form.querySelector("button.main"), async () => {
    toast("Đang đọc file");
    const {key} = await post("/new?" + new URLSearchParams(data), null, book);
    const failed = [];
    for (const file of art) try { await post(`/art/${key}?` + new URLSearchParams({name: file.name}), null, file); } catch { failed.push(file.name); }
    if (failed.length) alert("Không dùng được các ảnh: " + failed.join(", "));
    location = "/p/" + key;
  });
};
