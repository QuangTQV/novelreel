const boxes = {};
for (const group of APP.groups) {
  const panel = el("div", {className: "panel"});
  for (const f of group.fields) {
    const choices = f.kind === "switch" ? ["", "1", "0"] : f.choices;
    const names = {"": `mặc định${f.default ? " (" + (f.kind === "switch" ? (f.default === "1" ? "bật" : "tắt") : f.default) + ")" : ""}`, ...(f.kind === "switch" ? {1: "bật", 0: "tắt"} : {})};
    const box = boxes[f.key] = choices.length ? el("select", {}, choices.map(c => el("option", {value: c, selected: c === f.value}, names[c] || c)))
      : el("input", {value: f.value, type: f.kind === "key" ? "password" : "text", autocomplete: "off", placeholder: f.kind === "key" ? (f.set ? "đã có, để trống để giữ nguyên" : "chưa có") : f.default});
    box.dataset.kind = f.kind; box.dataset.was = f.value;
    const clear = f.kind === "key" && f.set && el("button", {type: "button", onclick: e => during(e.target, async () => { await post("/settings", {[f.key]: ""}); location.reload(); })}, "Xóa khóa");
    panel.append(el("label", {}, f.label, box, el("small", {}, f.help), clear));
  }
  $("settings").append(el("h2", {}, group.title), panel);
}
async function save() {
  const changed = {};
  for (const [key, box] of Object.entries(boxes)) if (box.dataset.kind === "key" ? box.value : box.value !== box.dataset.was) changed[key] = box.value;
  await post("/settings", changed);
  for (const box of Object.values(boxes)) if (box.dataset.kind === "key") { if (box.value) box.placeholder = "đã có, để trống để giữ nguyên"; box.value = ""; } else box.dataset.was = box.value;
}
$("save").onclick = e => during(e.target, async () => { await save(); toast("Đã lưu"); });
$("check").onclick = e => during(e.target, async () => {
  await save(); $("result").replaceChildren(el("p", {}, "Đang thử, có thể mất một phút"));
  $("result").replaceChildren(el("ul", {}, (await post("/check-ai")).result.map(([n, r]) => el("li", {}, `${n}: ${r}`))));
});
if ($("vieneu")) $("vieneu").onclick = e => during(e.target, async () => { await post("/install-vieneu"); was = true; $("bar").hidden = false; });
$("test-image").onclick = e => during(e.target, async () => {
  await save(); $("result").replaceChildren(el("p", {}, "Đang vẽ thử"));
  try { const r = await post("/test-image"); if (r.note) return $("result").replaceChildren(el("p", {}, r.note)); $("result").replaceChildren(el("p", {}, "Vẽ được bằng " + r.source), el("img", {src: r.picture, alt: "Tranh vẽ thử", width: 640, style: "max-width:100%"})); }
  catch (x) { $("result").replaceChildren(el("p", {className: "bad"}, x.message)); }
});
