const $ = id => document.getElementById(id);
// Dựng phần tử bằng DOM, không ghép HTML: chữ trong truyện là dữ liệu lạ.
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node) node[k] = v; else node.setAttribute(k, v);
  }
  node.append(...kids.flat().filter(x => x !== null && x !== undefined && x !== false));
  return node;
}
let toastTimer;
function toast(text, bad) {
  $("toast")?.remove(); clearTimeout(toastTimer);
  if (!text) return;
  document.body.append(el("div", {id: "toast", className: bad ? "bad" : "", role: "status"}, text));
  toastTimer = setTimeout(() => $("toast")?.remove(), bad ? 9000 : 4000);
}
async function post(path, body = {}, raw) {
  const reply = await fetch(path, {method: "POST", headers: {"X-Token": APP.token}, body: raw || JSON.stringify(body)});
  const data = await reply.json().catch(() => ({error: "Lỗi " + reply.status}));
  if (!reply.ok) throw new Error(data.error || "Lỗi " + reply.status);
  return data;
}
// Chạy một việc theo nút bấm: khóa nút, báo lỗi.
async function during(button, work) {
  if (button) button.disabled = true;
  try { return await work(); } catch (e) { toast(e.message, true); } finally { if (button) button.disabled = false; }
}
let was = false, asked = 0, onStep = () => {}, onEnd = () => {};
async function poll() {
  try {
    const s = await (await fetch("/status")).json();
    $("bar").hidden = !s.running; $("message").textContent = s.message;
    if (s.running && APP.key === s.key) onStep(s);
    if (was && !s.running) { toast(s.error || s.done, !!s.error); if (APP.key === s.key) onEnd(s); }
    was = s.running;
    if (s.ask !== asked) { asked = s.ask; $("ask").hidden = !asked; $("reply").value = ""; $("ask-note").textContent = ""; }
  } catch { $("message").textContent = "Mất kết nối với NovelReel"; }
  setTimeout(poll, was ? 1000 : 2500);
}
$("stop").onclick = e => during(e.target, () => post("/stop"));
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const box = el("textarea", {value: text}); document.body.append(box); box.select(); document.execCommand("copy"); box.remove();
  }
  toast("Đã chép");
}
$("copy").onclick = e => during(e.target, async () => copyText((await post("/prompt")).prompt));
$("send").onclick = async e => {
  e.target.disabled = true;
  try { await post("/answer", {id: asked, text: $("reply").value}); $("ask").hidden = true; } catch (x) { $("ask-note").textContent = x.message; }
  e.target.disabled = false;
};
poll();
