const root = $("project");
let P, voices = null;
const art = id => P.art.find(a => a.id === id);
const run = (step, only) => e => during(e.target, async () => { await post("/run/" + P.key, {step, only}); was = true; $("bar").hidden = false; });
const go = (label, step, main) => el("button", {className: main ? "main" : "", onclick: run(step)}, label);
const load = async () => { P = await (await fetch("/data/" + APP.key)).json(); };
const refresh = async () => { await load(); draw(); };

function overview() {
  const e = P.estimate, f = (name, label, node) => { node.name = name; return el("label", {}, label, node); };
  const form = el("div", {className: "panel"},
    f("mode", "Chế độ", el("select", {}, Object.entries(P.modes).map(([k, v]) => el("option", {value: k, selected: k === P.mode}, v)))),
    !P.film && f("first", "Từ chương", el("input", {type: "number", min: 1, max: P.chapters.length, value: P.first})),
    !P.film && f("last", `Đến chương (có ${P.chapters.length})`, el("input", {type: "number", min: 1, max: P.chapters.length, value: P.last})),
    P.mode !== "full" && f("minutes", "Số phút (0 = tự chọn)", el("input", {type: "number", min: 0, step: .5, value: P.minutes})),
    f("shape", "Khổ video", el("select", {}, [["wide", "Ngang 16:9"], ["tall", "Dọc 9:16"]].map(([k, v]) => el("option", {value: k, selected: k === P.shape}, v)))),
    f("language", "Ngôn ngữ lời đọc", el("input", {value: P.language})),
    f("voice", "Giọng đọc", el("input", {value: P.voice, placeholder: voices?.default || "mặc định", "list": "voices"})),
    el("button", {onclick: ev => during(ev.target, async () => {
      const get = n => form.querySelector(`[name=${n}]`).value;
      const {audio} = await post("/try-voice/" + P.key, {voice: get("voice"), language: get("language"), says: get("says")});
      await new Audio(audio).play();
    })}, "Nghe thử giọng"),
    el("label", {className: "wide"}, "Cách đọc tên riêng, mỗi dòng một tên (phụ đề vẫn hiện tên gốc)", Object.assign(el("textarea", {rows: 2, value: P.says || "", placeholder: "Kirito = Ki ri tô"}), {name: "says"})),
    P.film ? null : P.manga ? f("direction", "Chiều đọc", el("select", {}, [["rtl", "Phải sang trái (manga)"], ["ltr", "Trái sang phải"], ["down", "Trên xuống (webtoon)"]].map(([k, v]) => el("option", {value: k, selected: k === P.direction}, v)))) : el("label", {className: "wide"}, "Nét vẽ (tiếng Anh, AI tự tả theo tranh gốc)", Object.assign(el("input", {value: P.style}), {name: "style"})),
    P.mode !== "full" && f("spoil", "Kết truyện", el("select", {}, [["all", "Kể hết"], ["hint", "Chỉ gợi mở"], ["none", "Giấu hoàn toàn"]].map(([k, v]) => el("option", {value: k, selected: k === (P.spoil || "all")}, v)))),
    P.manga && !P.film && f("limit", "Số khung tối đa mỗi chương (0 = không giới hạn)", el("input", {type: "number", min: 0, max: 500, value: P.limit || 0, title: "Có tác dụng khi viết kịch bản"})),
    f("rights", "Quyền dùng truyện", el("select", {}, [["", "Chưa chọn"], ...Object.entries(P.rightsNames)].map(([k, v]) => el("option", {value: k, selected: k === (P.rights || "")}, v)))),
    P.mode !== "full" && el("label", {className: "wide"}, "Nhận xét của bạn, AI sẽ đưa vào video", Object.assign(el("textarea", {rows: 2, value: P.opinion || ""}), {name: "opinion"})),
    (P.first > 1 || P.after) && el("label", {className: "wide"}, "Chuyện trước đó" + (P.after && !P.before ? " (AI sẽ tự ghi khi đọc truyện)" : ""), Object.assign(el("textarea", {rows: 4, value: P.before || ""}), {name: "before"})),
    el("label", {className: "wide"}, "Ghi chú cho AI", Object.assign(el("textarea", {rows: 2, value: P.notes}), {name: "notes"})),
    el("datalist", {id: "voices"}, (voices?.voices || []).map(v => el("option", {value: v.name}, v.about || {Male: "nam", Female: "nữ"}[v.gender] || ""))),
    el("button", {onclick: ev => during(ev.target, async () => {
      const values = Object.fromEntries([...form.querySelectorAll("[name]")].map(i => [i.name, i.value]));
      if (P.film) { values.first = P.first; values.last = P.last; } else { values.first = +values.first; values.last = +values.last; } if ("minutes" in values) values.minutes = +values.minutes;
      const lost = P.scenes.length && (values.mode !== P.mode || values.first !== P.first || values.last !== P.last || (P.manga && !P.film && values.direction !== P.direction));
      if (lost && !confirm(P.manga ? "Đổi chế độ, chương hoặc chiều đọc sẽ bỏ kịch bản. Tiếp tục?" : "Đổi chế độ hoặc chương sẽ bỏ kịch bản và tranh đã vẽ. Tiếp tục?")) return;
      const {also} = await post("/save/" + P.key, values); voices = null; await loadVoices(); await refresh(); toast(saved(also));
    })}, "Lưu"));
  const money = e.usd === null ? "" : e.usd ? `, khoảng ${e.usd} USD` : ", miễn phí";
  const done = P.scenes.length;
  return [el("h1", {}, P.title + (P.part ? ` - Phần ${P.part}` : "")),
    P.after && el("p", {className: "soft"}, "Kể tiếp ", el("a", {href: "/p/" + P.after.key}, "video trước"), ". Nhân vật, xưng hô và tranh mẫu được mang sang."),
    P.film ? el("p", {className: "soft"}, `Phim ${Math.round(P.film.duration / 60)} phút, ${P.panels.length ? P.panels.length + " cảnh quay" : "chưa tách cảnh quay"}${P.heard ? `, lời thoại: ${P.heard === "file" ? "phụ đề bạn đưa vào" : P.heard}` : ""}. Video khoảng ${e.minutes} phút.`) :
    P.manga ? el("p", {className: "soft"}, `${P.pages} trang, ${P.panels.length ? P.panels.length + " khung" : "chưa tách khung"}. ` + (e.minutes ? `Video khoảng ${e.minutes} phút.` : "")) :
    el("p", {className: "soft"}, `${e.characters.toLocaleString("vi")} ký tự, AI đọc ${e.parts} lượt (đã đọc ${P.read}). Video khoảng ${e.minutes} phút, ${e.pictures} tranh.` +
      (done ? ` Còn phải vẽ ${e.left} tranh${e.left ? money : ""}.` : "") + (e.source ? ` Nguồn vẽ: ${e.source}.` : "")),
    P.waiting && el("p", {className: "soft"}, "Có một lô tranh đang chờ trên Kaggle. Bấm Vẽ tranh còn thiếu để lấy về."),
    P.missed?.length > 0 && el("details", {className: "warn"}, el("summary", {}, `Có thể còn thiếu ${P.missed.length} bước ngoặt`), el("ul", {}, P.missed.map(m => el("li", {}, m)))),
    P.advice.length > 0 && el("details", {className: "warn"}, el("summary", {}, "Trước khi đăng"), el("ul", {}, P.advice.map(m => el("li", {}, m)))),
    !P.manga && !e.source && el("p", {className: "bad"}, "Chưa có nguồn vẽ tranh. ", el("a", {href: "/settings"}, "Dán khóa trong Cài đặt"), ", hoặc tự đưa ảnh vào từng cảnh."),
    el("p", {className: "row"}, go(P.film ? "1. Tách cảnh, xem phim" : P.manga ? "1. Tách khung, đọc truyện" : "1. Đọc truyện, xem tranh", "prepare"), done ? el("button", {onclick: ev => confirm("Bỏ kịch bản và tranh hiện tại để viết lại?") && run("again")(ev)}, "2. Viết lại kịch bản") : go("2. Viết kịch bản", "script"),
      !P.manga && done > 0 && e.left > 0 && e.source && go("3a. Vẽ mẫu nhân vật để duyệt", "cast"), !P.manga && go("3. Vẽ tranh còn thiếu", "draw"), P.art.length > 0 && done > 0 && go("hoặc dùng tranh gốc", "reuse"), go(P.manga ? "3. Dựng video" : "4. Dựng video", "render"), go("Làm hết các bước", "all", true),
      P.more && el("button", {title: "Giữ nhân vật, xưng hô, tranh mẫu và mạch chuyện", onclick: ev => during(ev.target, async () => { location = "/p/" + (await post("/follow/" + P.key)).key; })}, `Làm video tiếp theo (từ chương ${P.last + 1})`)),
    e.left > 0 && el("details", {open: P.colab}, el("summary", {}, "Vẽ bằng Google Colab, tự bấm chạy"),
      el("p", {className: "note"}, "Tải notebook về, mở colab.research.google.com, chọn Upload, đổi runtime sang T4 GPU rồi bấm Run all. Xong thì đưa file novelreel-colab.zip vào đây."),
      el("p", {className: "row"}, el("button", {onclick: ev => during(ev.target, async () => {
        const {notebook} = await post("/colab/" + P.key), link = el("a", {href: URL.createObjectURL(new Blob([notebook], {type: "application/json"})), download: "novelreel.ipynb"});
        link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 5000); await refresh();
      })}, "Tải notebook"), P.colab && el("label", {}, "Kết quả ", el("input", {type: "file", accept: ".zip", onchange: ev => during(null, async () => {
        const {note} = await post("/colab-result/" + P.key, null, ev.target.files[0]); await refresh(); toast(note); })})))),
    el("details", {open: !P.read}, el("summary", {}, "Tùy chọn"), form)];
}

const saved = also => also ? `Đã lưu, sửa theo ở ${also} video cùng bộ` : "Đã lưu";

function shorts() {
  if (!P.scripted) return [];
  const made = (P.shorts || []).filter(s => P.files[s.file]);
  return [el("h2", {}, "Video ngắn"), el("p", {className: "note"}, "AI chọn 1-3 đoạn cuốn nhất, thêm câu mở đầu rồi dựng bản dọc dưới một phút cho Shorts, TikTok, Reels."),
    made.length > 0 && el("div", {className: "shorts"}, made.map(s => el("figure", {}, el("video", {src: `/result/${P.key}/${s.file}?${P.files[s.file]}`, controls: true, preload: "metadata"}),
      el("figcaption", {}, s.title, " ", el("a", {href: `/result/${P.key}/${s.file}`, download: s.file}, "Tải"), " ", copyButton("Chép lời đăng", [s.hook, hashtags()].filter(Boolean).join("\n")))))),
    el("p", {className: "row"}, el("button", {onclick: run("shorts")}, made.length ? "Chọn đoạn và cắt lại" : "Cắt video ngắn"))];
}

const hashtags = () => (P.post?.tags || []).map(t => "#" + t).join(" ");
const copyButton = (label, text) => el("button", {onclick: async () => { await copyText(text); toast("Đã chép"); }}, label);
const minute = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

function posting() {
  if (!P.scripted) return [];
  const post = P.post || {}, again = el("button", {onclick: run("post")}, post.titles ? "Viết lại" : "AI viết tên và lời giới thiệu");
  if (!post.titles) return [el("p", {className: "row"}, again)];
  return [el("h2", {}, "Để đăng"), ...post.titles.map(t => el("p", {className: "row"}, el("b", {}, t), copyButton("Chép", t))),
    el("p", {}, post.intro), el("p", {className: "note"}, hashtags()),
    post.question && el("p", {className: "row"}, "Câu hỏi ghim: " + post.question, copyButton("Chép", post.question)), el("p", {className: "row"}, again)];
}

function result() {
  const at = P.files["video.mp4"];
  if (!at) return [];
  const link = (name, label) => P.files[name] && el("a", {href: `/result/${P.key}/${name}`, download: name}, label);
  const player = el("video", {src: `/result/${P.key}/video.mp4?${at}`, controls: true, preload: "metadata"}), faults = P.faults || [];
  return [el("h2", {}, "Video"), player,
    faults.length > 0 && el("details", {open: true}, el("summary", {}, `Máy thấy ${faults.length} chỗ nên xem lại`), faults.map(f => el("p", {className: "row"},
      el("button", {onclick: () => { player.currentTime = Math.max(0, f.at - 1); player.play(); }}, minute(f.at)), `Cảnh ${P.scenes.findIndex(s => s.id === f.scene) + 1}: ${f.what}`))),
    el("p", {className: "row"}, link("video.mp4", "Tải video"), link("video.srt", "Phụ đề"), link("thumbnail.jpg", "Ảnh bìa"), link("description.txt", "Mô tả"))];
}

function people() {
  const cards = P.people.map(p => {
    const mine = {...p, was: p.name};
    const see = el("div");
    const show = () => see.replaceChildren(art(mine.art) ? el("img", {src: art(mine.art).boxes?.[p.name] ? `/crop/${P.key}/${mine.art}/${encodeURIComponent(p.name)}` : `/file/${P.key}/art/${art(mine.art).file}`, alt: mine.name}) : el("div", {className: "none"}, "chưa có tranh mẫu"));
    show();
    const card = el("div", {className: P.manga ? "person plain" : "person"}, !P.manga && see, el("div", {},
      el("input", {value: p.name, "aria-label": "Tên", oninput: e => mine.name = e.target.value}),
      el("textarea", {rows: 3, value: p.look || "", placeholder: "Ngoại hình (tiếng Anh)", "aria-label": "Ngoại hình", oninput: e => mine.look = e.target.value}),
      !P.manga && el("textarea", {rows: 2, value: (p.states || []).map(s => `${s.from}: ${s.look}`).join("\n"), placeholder: "Đổi ngoại hình, ví dụ\n12: school uniform, bandaged arm", "aria-label": "Ngoại hình đổi từ chương", oninput: e => mine.states = e.target.value}),
      el("input", {value: p.address || "", placeholder: "Ghi chú xưng hô", "aria-label": "Ghi chú xưng hô", oninput: e => mine.address = e.target.value}),
      !P.manga && el("select", {"aria-label": "Tranh mẫu", onchange: e => { mine.art = +e.target.value || null; show(); }}, el("option", {value: ""}, "chọn tranh mẫu"),
        P.art.map(a => el("option", {value: a.id, selected: a.id === p.art}, `Tranh ${a.id}${a.name ? " " + a.name : ""}${a.who.length ? " (" + a.who.join(", ") + ")" : ""}`))),
      !P.manga && el("textarea", {rows: 2, value: p.drawn || "", placeholder: "Trang phục như trong tranh gốc (tiếng Anh)", "aria-label": "Trang phục trong tranh gốc", oninput: e => mine.drawn = e.target.value}),
      el("div", {className: "row"}, p.sheet && el("button", {onclick: e => confirm(`Vẽ lại tranh mẫu của ${p.name}?`) && during(e.target, async () => {
        mine.sheet = false; mine.art = p.origin || null; await post("/save/" + P.key, {people: cards.map(c => c[0]).filter(m => !m.gone)}); await post("/run/" + P.key, {step: "cast"}); was = true; $("bar").hidden = false; })}, "Vẽ lại mẫu"),
        el("button", {onclick: () => { mine.gone = true; card.remove(); }}, "Bỏ"))));
    return [mine, card];
  });
  const pairs = el("textarea", {rows: Math.min(10, (P.pairs || []).length + 2), value: (P.pairs || []).map(k => `${k.since > 1 ? k.since + ": " : ""}${k.from} -> ${k.to}: ${k.self} / ${k.call}`).join("\n")});
  const box = el("div", {className: "people"}, cards.map(c => c[1]));
  return [el("h2", {}, `Nhân vật (${P.people.length})`), !P.people.length ? el("p", {className: "soft"}, "AI sẽ lập hồ sơ khi đọc truyện.") :
    el("p", {className: "note"}, P.manga ? "AI nhận nhân vật từ hình và lời thoại. Một người bị ghi hai tên thì đặt cho giống nhau để gộp. Sửa xong thì viết lại kịch bản." : "Tranh mẫu và ngoại hình quyết định nhân vật có giống nhau giữa các cảnh không. Hãy xem kĩ trước khi vẽ."), box,
    P.people.length > 1 && el("label", {className: "wide"}, "Xưng hô từng cặp, mỗi dòng một chiều: Nam -> Lan: anh / em. Thêm số chương ở đầu nếu đổi từ chương đó, ví dụ 12: Nam -> Lan: tớ / cậu", pairs),
    P.people.length > 0 && el("button", {onclick: e => during(e.target, async () => { const also = (await post("/save/" + P.key, {people: cards.map(c => c[0]).filter(m => !m.gone), pairs: pairs.value})).also; await refresh(); toast(saved(also)); })}, "Lưu nhân vật")];
}

function gallery() {
  const what = P.film ? "cảnh quay" : "khung";
  if (P.manga) {
    const subs = P.film && el("p", {}, "Phụ đề khác (làm lại từ đầu): ", el("input", {type: "file", accept: ".srt,.ass,.ssa,.vtt", onchange: async e => {
      if (P.scenes.length && !confirm("Đổi phụ đề sẽ bỏ kịch bản hiện tại. Tiếp tục?")) return;
      try { const {lines} = await post(`/subs/${P.key}?` + new URLSearchParams({name: e.target.files[0].name}), null, e.target.files[0]); toast(`Đã nhận ${lines} dòng thoại`); await refresh(); } catch (x) { toast(x.message, true); }
    }}));
    const box = el("div", {className: "art"}), used = new Set(P.scenes.flatMap(s => s.panels || []));
    const all = el("details", {ontoggle: () => { if (all.open && !box.children.length) box.append(...P.panels.map(p => el("figure", {className: p.skip ? "off" : ""},
      el("img", {src: panelSrc(p), alt: p.see || "", loading: "lazy"}), `${p.id}${used.has(p.id) ? " ✓" : ""}. ${p.see || ""}${p.say ? " | " + p.say : ""}`))); }},
      el("summary", {}, P.film ? `Các cảnh quay (${P.panels.length})` : `Các khung truyện (${P.panels.length})`), subs, el("p", {className: "note"}, `Dấu ✓ là ${what} đã có trong video, ${what} mờ là chỗ AI bỏ qua (${P.film ? "logo, danh sách ghi công" : "quảng cáo, ghi công"}) hoặc không đọc được.`), box);
    return [all];
  }
  const add = el("input", {type: "file", accept: "image/*", multiple: true, onchange: async e => {
    for (const file of e.target.files) try { await post(`/art/${P.key}?` + new URLSearchParams({name: file.name}), null, file); } catch (x) { toast(`${file.name}: ${x.message}`, true); }
    await refresh();
  }});
  return [el("details", {open: !P.read}, el("summary", {}, `Tranh gốc (${P.art.length})`), el("p", {}, "Thêm tranh: ", add),
    el("div", {className: "art"}, P.art.map(a => el("figure", {}, el("img", {src: `/file/${P.key}/art/${a.file}`, alt: a.about || a.name, loading: "lazy"}), `${a.id}. ${a.who.join(", ") || a.name} ${a.about}`))))];
}

const panelSrc = p => `/file/${P.key}/panels/${p.file}`;
function comicCard(s, n) {
  const voice = el("textarea", {rows: 4, value: s.voice, "aria-label": "Lời đọc"}), list = el("input", {value: (s.panels || []).join(", "), "aria-label": "Số khung"}), quote = el("input", {type: "number", min: 0, value: s.quote || "", placeholder: "không", "aria-label": "Câu thoại gốc"});
  const save = (more = {}) => post("/scene/" + P.key, {id: s.id, voice: voice.value, panels: list.value.split(/[^0-9]+/).filter(Boolean).map(Number), ...(P.film ? {quote: +quote.value} : {}), ...more});
  const act = (label, work) => el("button", {onclick: e => during(e.target, work)}, label);
  return el("div", {className: "scene", id: "s" + s.id},
    el("div", {className: "strip"}, (s.panels || []).map(id => P.panels.find(p => p.id === id)).filter(Boolean).map(p => el("figure", {}, el("img", {src: panelSrc(p), alt: p.see || "", title: p.see || "", loading: "lazy"}), `${p.id}`))),
    el("div", {}, el("b", {}, `Cảnh ${n + 1}`), s.chapter ? el("span", {className: "soft"}, " · " + (P.chapters[s.chapter - 1] || "")) : null,
      s.doubt && el("p", {className: "doubt"}, s.doubt, " ", act("Đã xem", async () => { await post("/scene/" + P.key, {id: s.id, fine: true}); await one(s.id); }),
        s.before && el("button", {title: s.before, onclick: e => during(e.target, async () => { await post("/scene/" + P.key, {id: s.id, undo: true}); await one(s.id); })}, "Lấy lại câu cũ")),
      voice, el("label", {}, P.film ? "Cảnh quay chiếu theo thứ tự (số ở mục Các cảnh quay)" : "Khung chiếu theo thứ tự (số ở mục Các khung truyện)", list), P.film && el("label", {}, "Đọc xong thì nghe câu thoại gốc của cảnh quay số", quote),
      el("div", {className: "row"}, act("Lưu", async () => { await save(); await one(s.id); toast("Đã lưu"); }),
        act("AI sửa lời", async () => { const request = prompt("Muốn sửa gì ở cảnh này?"); if (request === null) return; await save(); voice.value = (await post("/rewrite/" + P.key, {id: s.id, request})).voice; toast("Xem lại rồi bấm Lưu"); }),
        act("Tách đôi", async () => { await save({split: true}); await refresh(); }),
        act("Xóa cảnh", async () => { if (confirm("Xóa cảnh này?")) { await post("/scene/" + P.key, {id: s.id, remove: true}); await refresh(); } }))));
}
function sceneCard(s, n) {
  if (P.manga) return comicCard(s, n);
  const src = s.picture ? `/file/${P.key}/pictures/${s.picture}` : art(s.original) ? `/file/${P.key}/art/${art(s.original).file}` : "";
  const voice = el("textarea", {rows: 4, value: s.voice, "aria-label": "Lời đọc"}), image = el("textarea", {rows: 3, value: s.image, "aria-label": "Tả tranh"});
  let chosen = [...s.people];
  const tags = P.people.map(p => el("button", {className: "tag" + (chosen.includes(p.name) ? " on" : ""), onclick: e => {
    chosen = chosen.includes(p.name) ? chosen.filter(x => x !== p.name) : [...chosen, p.name]; e.target.classList.toggle("on"); }}, p.name));
  const main = tags.filter((t, i) => s.people.includes(P.people[i].name) || i < 6), rest = tags.filter(t => !main.includes(t));
  const save = (more = {}) => post("/scene/" + P.key, {id: s.id, voice: voice.value, image: image.value, people: chosen, ...more});
  const act = (label, work) => el("button", {onclick: e => during(e.target, work)}, label);
  const file = el("input", {type: "file", accept: "image/*", hidden: true, onchange: () => during(null, async () => { await save(); await post(`/picture/${P.key}?scene=${s.id}`, null, file.files[0]); await one(s.id); })});
  const card = el("div", {className: "scene", id: "s" + s.id},
    el("div", {className: "view"}, src ? el("img", {src, alt: s.image, loading: "lazy"}) : el("div", {className: "none"}, "chưa có tranh"),
      s.error && el("p", {className: "bad"}, s.error),
      el("select", {"aria-label": "Dùng tranh gốc", onchange: e => during(null, async () => { await save({original: +e.target.value}); await one(s.id); })}, el("option", {value: 0}, "dùng tranh gốc..."),
        P.art.map(a => el("option", {value: a.id, selected: a.id === s.original}, `Tranh ${a.id} ${a.who.join(", ") || a.name}`)))),
    el("div", {}, el("b", {}, `Cảnh ${n + 1}`), s.chapter ? el("span", {className: "soft"}, " · " + (P.chapters[s.chapter - 1] || "")) : null,
      s.doubt && el("p", {className: "doubt"}, s.doubt, " ", el("button", {onclick: e => during(e.target, async () => { await post("/scene/" + P.key, {id: s.id, fine: true}); await one(s.id); })}, "Đã xem"),
        s.before && el("button", {title: s.before, onclick: e => during(e.target, async () => { await post("/scene/" + P.key, {id: s.id, undo: true}); await one(s.id); })}, "Lấy lại câu cũ")),
      voice, image, el("div", {}, main, rest.length > 0 && el("details", {}, el("summary", {}, "Người khác"), rest)),
      el("div", {className: "row"}, act("Lưu", async () => { await save(); toast("Đã lưu"); }),
        act(s.picture ? "Vẽ lại" : "Vẽ", async () => { await save(); await post("/run/" + P.key, {step: "draw", only: [s.id]}); was = true; }),
        act("AI sửa", async () => { const request = prompt("Muốn sửa gì ở cảnh này?"); if (request === null) return; await save(); const r = await post("/rewrite/" + P.key, {id: s.id, request});
          voice.value = r.voice; image.value = r.image; chosen = r.people; P.people.forEach((p, i) => tags[i].classList.toggle("on", chosen.includes(p.name))); toast("Xem lại rồi bấm Lưu"); }),
        act("Đưa ảnh vào", () => file.click()), file,
        act("Chép lời nhắc vẽ", async () => { await save(); const d = await post("/describe/" + P.key, {id: s.id}); await copyText(d.prompt); if (d.art.length) toast(`Đã chép. Đính kèm theo thứ tự: tranh ${d.art.map(f => +f.slice(0, 3)).join(", ")}`); }),
        el("select", {"aria-label": "Hiệu ứng", onchange: e => during(null, () => save({effect: e.target.value}))}, [["", "không hiệu ứng"], ["rain", "mưa"], ["snow", "tuyết"], ["petals", "hoa rơi"], ["embers", "tàn lửa"], ["dust", "bụi sáng"]].map(([k, v]) => el("option", {value: k, selected: k === (s.effect || "")}, v))),
        act("Tách đôi", async () => { await save({split: true}); await refresh(); }),
        act("Xóa cảnh", async () => { if (confirm("Xóa cảnh này?")) { await post("/scene/" + P.key, {id: s.id, remove: true}); await refresh(); } }))));
  return card;
}
async function one(id) { await load(); const n = P.scenes.findIndex(s => s.id === id); $("s" + id)?.replaceWith(sceneCard(P.scenes[n], n)); }

function draw() {
  const list = el("div"), step = 30;
  const more = from => { P.scenes.slice(from, from + step).forEach((s, i) => list.append(sceneCard(s, from + i)));
    if (from + step < P.scenes.length) { const b = el("button", {onclick: () => { b.remove(); more(from + step); }}, `Hiện thêm (còn ${P.scenes.length - from - step} cảnh)`); list.append(b); } };
  more(0);
  root.replaceChildren(...[...overview(), ...result(), ...posting(), ...shorts(), ...people(), ...gallery(), el("h2", {}, `Các cảnh (${P.scenes.length})${P.scenes.some(s => s.doubt) ? `, ${P.scenes.filter(s => s.doubt).length} cảnh cần xem lại` : ""}`), list,
    el("p", {}, el("button", {className: "bad", onclick: e => confirm("Xóa hẳn dự án này, gồm tranh và video?") && during(e.target, async () => { await post("/delete/" + P.key); location = "/"; })}, "Xóa dự án"))].filter(Boolean));
}
async function loadVoices() { try { voices = await post("/voices", {language: P.language}); } catch { voices = {voices: []}; } }
onEnd = refresh;
let seen = "";
onStep = s => { if (/vẽ tranh/.test(s.message) && s.message !== seen) { seen = s.message; load().then(() => P.scenes.forEach((c, n) => { const card = $("s" + c.id), img = card?.querySelector("img"); if (c.picture && card && !img?.src.endsWith(c.picture) && !card.contains(document.activeElement)) card.replaceWith(sceneCard(c, n)); })); } };
load().then(async () => { draw(); await loadVoices(); $("voices")?.replaceChildren(...(voices.voices || []).map(v => el("option", {value: v.name}, v.about || {Male: "nam", Female: "nữ"}[v.gender] || ""))); });
