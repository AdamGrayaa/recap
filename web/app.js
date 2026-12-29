// Recap's pages. No framework: h() makes elements, and every page is a function that returns some.

const $ = (selector) => document.querySelector(selector);
const main = $("#main");
let owner = false;
let leave; // stops the timers or key presses of the page on screen

function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name in element && name !== "list") element[name] = value;
    else if (value !== false && value != null) element.setAttribute(name, value);
  }
  element.append(...children.flat(9).filter((child) => child != null && child !== false));
  return element;
}

function drawing(className, width, height, ...paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", className);
  svg.setAttribute("width", width);
  svg.setAttribute("height", height);
  for (const [d, animated] of paths) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    svg.append(path);
    if (!animated) continue;
    const length = path.getTotalLength();
    path.style.setProperty("--length", length);
    path.style.strokeDasharray = length;
    path.classList.add("new");
  }
  return svg;
}

const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
const wobble = (size) => (Math.random() - 0.5) * size;

// Talking to the server

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("No connection. Check your internet and try again.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something broke on our side. Try again in a minute.");
  return data;
}

const send = (method, path, data) =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: data && JSON.stringify(data) });

let toastTimer;
function toast(message) {
  const box = $("#toast");
  box.textContent = message;
  box.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("on"), 5000);
}

// Visitors can practise the examples too. Their progress stays in their own browser.
const DAYS = [0, 1, 3, 7, 14, 30, 60];
const progress = {
  read() {
    try {
      return JSON.parse(localStorage.getItem("recap-progress")) || {};
    } catch {
      return {};
    }
  },
  save(card, right) {
    const all = this.read();
    const step = right ? Math.min((all[card]?.step || 0) + 1, DAYS.length - 1) : 0;
    all[card] = { step, due: Date.now() + (right ? DAYS[step] * 864e5 : 6e5) };
    try {
      localStorage.setItem("recap-progress", JSON.stringify(all));
    } catch {
      // Private browsing: the round still works, it is just not remembered.
    }
  },
};

async function cardsFor(lecture) {
  const query = new URLSearchParams({ size: owner ? 10 : 80, ...(lecture && { lecture }) });
  const { cards } = await api(`practice?${query}`);
  if (owner) return cards;
  const seen = progress.read();
  const due = (card) => seen[card.id]?.due || 0;
  const ready = cards.filter((card) => due(card) <= Date.now());
  return (ready.length ? ready : cards).sort((a, b) => due(a) - due(b)).slice(0, 10);
}

const record = (card, right) => (owner ? send("POST", `cards/${card.id}`, { correct: right }) : progress.save(card.id, right));
const pdf = (lecture, page) => `/api/lectures/${lecture}/file${page ? `#page=${page}` : ""}`;
const pageLink = (lecture, page, text, className = "") =>
  h("a", { className, href: pdf(lecture, page), target: "_blank", rel: "noopener", title: `Open page ${page} of the PDF`, "aria-label": `Open page ${page} of the PDF` }, text);

// A question on an index card, corrected in red pen

function questionCard(card, { from = card.title, onanswer, after }) {
  const [before, ...rest] = card.question.split("_____");
  const gaps = rest.map(() => h("span", { className: "gap" }, h("span", { className: "skip" }, "blank")));
  const buttons = card.choices.map((choice, index) =>
    h("button", { type: "button", className: "choice", onclick: () => choose(index) }, h("kbd", { "aria-hidden": "true" }, index + 1), h("span", {}, choice)));
  const verdict = h("div", { className: "verdict", hidden: true });
  const element = h("article", { className: "card" },
    h("p", { className: "from" }, h("span", {}, card.type === "term" ? "Which term is this?" : "Fill the gap"), h("span", {}, from)),
    h("p", { className: "question" }, before, rest.map((text, index) => [gaps[index], text])),
    h("div", { className: "choices" }, buttons),
    h("div", { "aria-live": "polite" }, verdict));
  let answered = false;

  function choose(index) {
    if (answered || !buttons[index]) return;
    answered = true;
    const right = card.choices[index] === card.answer;
    for (const [at, button] of buttons.entries()) {
      button.disabled = true;
      // The pen follows the words, not the whole box.
      const words = button.lastElementChild;
      const width = Math.min(words.offsetLeft + words.offsetWidth + 18, button.offsetWidth), height = button.offsetHeight;
      if (card.choices[at] === card.answer) {
        button.classList.add("right");
        button.append(drawing("pen", width, height, [circle(width, height), true]));
      } else if (at === index) {
        button.classList.add("wrong");
        button.append(drawing("pen", width, height, [strike(width, height), true]));
      }
    }
    for (const gap of gaps) {
      if (card.type !== "gap") continue;
      gap.textContent = card.answer;
      gap.classList.add("filled");
    }
    verdict.append(
      h("b", {}, right ? pick(["Right!", "Yes!", "Well done"]) : pick(["Not quite", "Look again", "Nearly"])),
      card.type === "term" || !right ? h("p", {}, card.source) : "",
      h("div", { className: "row" }, after(right), pageLink(card.lecture, card.page, `See page ${card.page}`, "text")));
    verdict.hidden = false;
    onanswer?.(right);
    verdict.querySelector(".btn")?.focus({ preventScroll: true });
    const bottom = verdict.getBoundingClientRect().bottom;
    if (bottom > innerHeight) scrollBy({ top: bottom - innerHeight + 24, behavior: "smooth" });
  }
  return { element, choose };
}

const pick = (list) => list[Math.floor(Math.random() * list.length)];

function circle(w, h) {
  const x = -5, y = -4, right = w + 5, bottom = h + 4, mid = h / 2;
  return `M${w * 0.62 + wobble(20)} ${y - 2} C${w * 0.2} ${y - 5 + wobble(4)} ${x - 4} ${y + 4} ${x} ${mid}
    C${x + 3} ${bottom + 5} ${w * 0.3} ${bottom + 2 + wobble(4)} ${w * 0.55} ${bottom}
    C${w * 0.9} ${bottom - 1} ${right + 6} ${bottom - 6} ${right} ${mid - 2}
    C${right - 4} ${y - 3} ${w * 0.75} ${y - 6 + wobble(4)} ${w * 0.45} ${y + 3}`;
}

const strike = (w, h) => `M8 ${h * 0.58 + wobble(5)} C${w * 0.3} ${h * 0.4} ${w * 0.5} ${h * 0.64} ${w * 0.72} ${h * 0.48} S${w - 12} ${h * 0.5} ${w - 2} ${h * 0.42 + wobble(5)}`;

function tally(count) {
  const groups = [];
  for (let start = 0; start < count; start += 5) {
    const size = Math.min(5, count - start);
    const last = start + size === count;
    const strokes = [];
    for (let i = 0; i < size; i++) {
      const slash = i === 4;
      strokes.push([slash ? "M0 24 L38 8" : `M${5 + i * 9} 3 L${4 + i * 9} 29`, last && i === size - 1]);
    }
    groups.push(drawing("", size === 5 ? 40 : 4 + size * 9, 32, ...strokes));
  }
  return groups;
}

// Pages

async function home() {
  const data = await api("lectures");
  owner = data.owner;
  const { lectures } = data;
  const ready = lectures.filter((lecture) => lecture.status === "ready");
  const example = owner ? null : (await cardsFor()).find((card) => card.type === "term");
  const input = h("input", { type: "file", accept: "application/pdf,.pdf", multiple: true, hidden: true, onchange: () => add([...input.files]) });

  let hero;
  if (owner) {
    const start = ready.length > 0 && data.due > 0;
    hero = h("div", { className: "wrap hero" },
      h("div", {},
        h("h1", {}, !ready.length ? "Add your first lecture" : start ? `${plural(data.due, "question")} to go over` : "Nothing left to go over today"),
        h("p", { className: "lead" }, !ready.length
          ? "Choose the PDF your teacher shared. Notes and questions are ready about a minute later."
          : start ? "Ten at a time is enough. What you get right comes back later, what you miss comes back soon."
          : "Come back tomorrow, or practise one lecture again from its page."),
        h("div", { className: "actions" },
          start && h("a", { className: "btn chalk", href: "#/practice" }, "Practise 10 questions"),
          h("button", { type: "button", className: `btn ${start ? "line" : "chalk"}`, onclick: () => input.click() }, "Add a lecture"),
          input)));
  } else {
    hero = h("div", { className: "wrap hero" },
      h("div", {},
        h("h1", {}, "Turn lecture PDFs into notes and quizzes"),
        h("p", { className: "lead" }, "Recap reads your slides, writes the short version, and keeps asking until you know it. Two example lectures are open for you to try."),
        h("div", { className: "actions" },
          h("a", { className: "btn chalk", href: "#/practice" }, "Try 10 questions"),
          h("button", { type: "button", className: "btn line", onclick: signIn }, "Sign in to add yours"))),
      example && questionCard(example, {
        from: "",
        onanswer: (right) => record(example, right),
        after: () => h("a", { className: "btn ink", href: "#/practice" }, "Try 10 more"),
      }).element);
  }

  const list = h("ul", { className: "list" });
  const draw = (records) => list.replaceChildren(...records.map(lectureRow));
  draw(lectures);
  const heading = owner ? "Your lectures" : "Example lectures";
  return {
    title: "Recap",
    leave: lectures.some(unfinished) && watch(draw),
    content: [
      h("section", { className: "board" }, hero),
      h("section", { className: "desk" }, h("div", { className: "wrap" },
        h("div", { className: "paper lift" }, ready.length > 0 && searchForm(""), h("h2", {}, heading),
          lectures.length ? list : h("p", { className: "empty" }, "Nothing here yet. You can also drop a PDF anywhere on this page.")))),
    ],
  };
}

const unfinished = (lecture) => lecture.status === "waiting" || lecture.status === "reading";

function lectureRow(lecture) {
  const row = h("li", { className: "lecture" });
  if (lecture.status === "ready") {
    row.append(
      h("span", { className: "out", title: plural(lecture.pages, "page") }, `${lecture.pages} p.`),
      h("a", { className: "name", href: `#/lecture/${lecture.id}` }, lecture.title),
      h("p", {}, `${plural(lecture.cards, "question")} and ${plural(lecture.terms, "term")}`));
  } else if (lecture.status === "failed") {
    row.append(
      h("span", { className: "out" }, "!"),
      h("strong", {}, lecture.file),
      h("p", { className: "bad" }, lecture.problem),
      h("button", { type: "button", className: "text", onclick: () => remove(lecture, false) }, "Remove it"));
  } else {
    const slow = Date.now() - Date.parse(lecture.added) > 3 * 60_000;
    row.append(
      h("strong", {}, lecture.file),
      h("p", {}, h("span", { className: "busy" }, slow ? "Still reading. Long lectures can take a few minutes" : "Reading it and writing your notes")));
  }
  return row;
}

/** Asks again until every lecture is read, waiting a little longer each time. */
function watch(draw) {
  let timer, wait = 1500;
  const check = async () => {
    try {
      const { lectures } = await api("lectures");
      if (!lectures.some(unfinished)) return show();
      draw(lectures);
    } catch {
      // The next round tries again.
    }
    wait = Math.min(wait * 1.25, 15_000);
    timer = setTimeout(check, wait);
  };
  timer = setTimeout(check, wait);
  return () => clearTimeout(timer);
}

function searchForm(query) {
  const input = h("input", { type: "search", name: "q", value: query, placeholder: "Search", "aria-label": "Search every page", enterKeyHint: "search", autocomplete: "off" });
  return h("form", { className: "find", role: "search", onsubmit: (event) => {
    event.preventDefault();
    if (input.value.trim()) location.hash = `#/search/${encodeURIComponent(input.value.trim())}`;
  } }, input, h("button", { className: "btn ink" }, "Search"));
}

async function searchPage(query) {
  const { results } = await api(`search?${new URLSearchParams({ q: query })}`);
  return {
    title: `${query}, search in Recap`,
    content: [
      h("section", { className: "board" }, h("div", { className: "wrap title" },
        h("h1", {}, results.length ? `${plural(results.length, "page")} about “${query}”` : `Nothing about “${query}”`))),
      h("section", { className: "desk" }, h("div", { className: "wrap" }, h("div", { className: "paper lift" },
        searchForm(query),
        results.length ? h("ul", { className: "list" }, results.map((result) => h("li", { className: "result" },
          h("span", { className: "out" }, `p. ${result.page}`),
          pageLink(result.lecture, result.page, result.title, "name"),
          h("p", {}, result.snippet.map((part) => (part.hit ? h("mark", {}, part.text) : part.text))))))
        : h("p", { className: "empty" }, "Try one word instead of several, or a word your teacher uses. Search looks at the text of every page.")))),
    ],
  };
}

async function lecturePage(id, tab) {
  const lecture = await api(`lectures/${id}`);
  if (lecture.status !== "ready") {
    location.replace("#/");
    return null;
  }
  const onTerms = tab === "terms";
  const facts = [plural(lecture.pages, "page"), plural(lecture.cards, "question")];
  if (owner && lecture.known) facts.push(`${lecture.known} already known`);
  const contents = !onTerms && lecture.sections.length > 2 && h("nav", { className: "contents", "aria-label": "Sections" },
    h("h2", {}, "In this lecture"),
    lecture.sections.map((section, index) => h("a", { href: `#section-${index}`, onclick: (event) => {
      event.preventDefault();
      document.getElementById(`section-${index}`).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
    } }, section.title)));

  return {
    title: `${lecture.title}, Recap`,
    content: [
      h("section", { className: "board" }, h("div", { className: "wrap title" },
        h("h1", {}, lecture.title),
        h("p", {}, facts.join(", ")),
        h("div", { className: "actions" },
          lecture.cards > 0 && h("a", { className: "btn chalk", href: `#/practice/${id}` }, "Practise this lecture"),
          h("a", { className: "btn line", href: pdf(id), target: "_blank", rel: "noopener" }, "Open the PDF")))),
      h("section", { className: "desk" }, h("div", { className: "wrap split" },
        h("div", { className: "paper lift" },
          h("nav", { className: "tabs", "aria-label": "Notes or terms" },
            h("a", { href: `#/lecture/${id}`, "aria-current": onTerms ? null : "page" }, "Notes"),
            lecture.glossary.length > 0 && h("a", { href: `#/lecture/${id}/terms`, "aria-current": onTerms ? "page" : null }, "Terms")),
          onTerms ? termsList(lecture) : notesList(lecture),
          h("div", { className: "tools" },
            h("button", { type: "button", className: "text", onclick: () => download(`${lecture.title}.md`, asMarkdown(lecture)) }, "Save as text"),
            h("button", { type: "button", className: "text", onclick: () => print() }, "Print"),
            owner && h("button", { type: "button", className: "text", onclick: () => rename(lecture) }, "Rename"),
            owner && h("button", { type: "button", className: "text", onclick: () => remove(lecture, true) }, "Delete"))),
        contents)),
    ],
  };
}

function notesList(lecture) {
  const names = lecture.glossary.map((term) => term.name.replace(/\s*\(.*\)$/, "")).sort((a, b) => b.length - a.length);
  if (!lecture.sections.length) return h("p", { className: "empty" }, "Recap found no clear points in this lecture. Its pages can still be searched.");
  const marked = new Set(); // each term is highlighted once, where it first comes up
  return h("div", { className: "notes" }, lecture.sections.map((section, index) => {
    let page = 0;
    return h("section", { id: `section-${index}` },
      h("h2", {}, section.title),
      h("ul", {}, section.points.map((point) => {
        const link = point.page !== page && pageLink(lecture.id, point.page, `p. ${point.page}`, "out");
        page = point.page;
        // The term being defined is highlighted at the start of its sentence.
        const start = point.text.replace(/^((the|an?|le|la|les|une?)\s+|l['’])/i, "");
        const skipped = point.text.length - start.length;
        const name = names.find((candidate) => start.toLowerCase().startsWith(candidate.toLowerCase()) && !/[\p{L}\p{N}]/u.test(start[candidate.length] || ""));
        const first = name && !marked.has(name);
        marked.add(name);
        return h("li", {}, link, first
          ? [point.text.slice(0, skipped), h("strong", {}, point.text.slice(skipped, skipped + name.length)), point.text.slice(skipped + name.length)]
          : point.text);
      })));
  }));
}

function termsList(lecture) {
  const list = h("dl", { className: "terms" });
  let covered = false;
  const draw = () => {
    list.classList.toggle("cover", covered);
    list.replaceChildren(...lecture.glossary.map((term) => {
      const meaning = h("dd", {}, covered
        ? h("button", { type: "button", onclick: () => meaning.replaceChildren(term.meaning) }, "Say it, then tap to check")
        : term.meaning);
      return h("div", {}, pageLink(lecture.id, term.page, `p. ${term.page}`, "out"), h("dt", {}, term.name), meaning);
    }));
    toggle.textContent = covered ? "Show the meanings" : "Cover the meanings";
  };
  const toggle = h("button", { type: "button", className: "text", onclick: () => { covered = !covered; draw(); } });
  draw();
  return h("div", {}, h("div", { className: "tools" }, toggle), list);
}

function asMarkdown(lecture) {
  const lines = [`# ${lecture.title}`, ""];
  for (const section of lecture.sections) {
    lines.push(`## ${section.title}`, "", ...section.points.map((point) => `- ${point.text} (p. ${point.page})`), "");
  }
  if (lecture.glossary.length) lines.push("## Terms", "", ...lecture.glossary.map((term) => `- **${term.name}**: ${term.meaning} (p. ${term.page})`), "");
  return lines.join("\n");
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  h("a", { href: url, download: name.replace(/[\\/:*?"<>|]+/g, " ") }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function practicePage(id) {
  const cards = await cardsFor(id);
  const back = id ? `#/lecture/${id}` : "#/";
  const stage = h("div", {});
  const strokes = h("div", { className: "tally" });
  const place = h("span", {});
  const misses = [];
  let at = 0, right = 0, current;

  function deal() {
    if (at === cards.length) return finish();
    const card = cards[at];
    place.textContent = `Question ${at + 1} of ${cards.length}`;
    current = questionCard(card, {
      from: id ? "" : card.title,
      onanswer(correct) {
        if (correct) strokes.replaceChildren(...tally(++right));
        else misses.push(card);
        strokes.setAttribute("aria-label", `${right} right so far`);
        Promise.resolve(record(card, correct)).catch(() => toast("That answer was not saved. Check your connection."));
      },
      after: () => [
        h("button", { type: "button", className: "btn ink", onclick: () => { at++; deal(); } }, at + 1 === cards.length ? "See your mark" : "Next question"),
        owner && h("button", { type: "button", className: "text", onclick: (event) => drop(card, event.target) }, "Remove this question"),
      ],
    });
    current.element.classList.add("deal");
    stage.replaceChildren(current.element);
    if (at) scrollTo({ top: 0 });
  }

  function finish() {
    current = null;
    place.textContent = "Done";
    const mark = h("div", { className: "grade" }, `${right}/${cards.length}`);
    const share = right / cards.length;
    stage.replaceChildren(h("article", { className: "card marked deal" }, mark,
      h("h1", { tabIndex: -1 }, share === 1 ? "Every one right" : share >= 0.7 ? "Most of it is there" : share >= 0.4 ? "Half way there" : "Read the notes, then try again"),
      h("p", {}, misses.length ? "These come back soon:" : "These come back in a few days, to make sure they stick."),
      misses.length > 0 && h("ul", { className: "misses" }, misses.map((card) => h("li", {}, h("strong", {}, card.answer), card.source, " ", pageLink(card.lecture, card.page, `Page ${card.page}`, "text")))),
      h("div", { className: "actions" },
        h("button", { type: "button", className: "btn ink", onclick: () => show() }, "Practise again"),
        h("a", { className: "btn line", href: back }, id ? "Back to the notes" : "Back to the lectures"))));
    mark.append(drawing("pen", mark.offsetWidth, mark.offsetHeight, [circle(mark.offsetWidth, mark.offsetHeight), true]));
    stage.querySelector("h1").focus({ preventScroll: true });
    scrollTo({ top: 0 });
  }

  const keys = (event) => {
    if (event.metaKey || event.ctrlKey || event.altKey || document.querySelector("dialog[open]")) return;
    if (/^[1-4]$/.test(event.key)) current?.choose(event.key - 1);
  };
  addEventListener("keydown", keys);

  if (cards.length) deal();
  else {
    stage.append(h("article", { className: "card marked" },
      h("h1", {}, id ? "No questions for this lecture" : "Nothing to practise right now"),
      h("p", {}, id ? "Recap makes questions from full sentences and definitions, and found too few here." : "Everything you know is resting. Come back tomorrow, or open a lecture to practise it again."),
      h("div", { className: "actions" }, h("a", { className: "btn ink", href: back }, id ? "Back to the notes" : "Back to the lectures"))));
  }
  return {
    title: "Practice, Recap",
    leave: () => removeEventListener("keydown", keys),
    content: h("section", { className: "board practice" }, h("div", { className: "wrap" },
      h("div", { className: "score" }, place, strokes), stage,
      cards.length > 0 && h("p", { className: "keys" }, "Press 1 to 4 to answer, and Enter for the next question."))),
  };
}

async function drop(card, button) {
  button.disabled = true;
  try {
    await api(`cards/${card.id}`, { method: "DELETE" });
    button.replaceWith("Removed");
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
}

// Adding, renaming and deleting

function upload(file, onprogress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest(); // fetch can't tell how much has been sent
    request.open("POST", `/api/lectures?${new URLSearchParams({ name: file.name })}`);
    request.setRequestHeader("Content-Type", "application/pdf");
    request.upload.onprogress = (event) => event.lengthComputable && onprogress(event.loaded / event.total);
    request.onerror = () => reject(new Error("The upload stopped. Check your internet and try again."));
    request.onload = () => {
      let data = {};
      try {
        data = JSON.parse(request.responseText);
      } catch {
        // Not from Recap, so there is no message to show.
      }
      if (request.status < 300) resolve(data);
      else reject(new Error(data.error || "The upload did not work. Try again in a minute."));
    };
    request.send(file);
  });
}

async function add(files) {
  if (!files.length) return;
  if (!owner) return signIn();
  if (location.hash.length > 2) {
    history.pushState(null, "", "#/");
    await show();
  }
  stopPage(); // or the list would be redrawn over the progress bars
  const list = $(".list") || $(".empty").parentNode.appendChild(h("ul", { className: "list" }));
  $(".empty")?.remove();
  let added = 0;
  for (const file of files) {
    const bar = h("i");
    const row = h("li", { className: "lecture" }, h("strong", {}, file.name), h("p", {}, "Uploading"), h("div", { className: "meter" }, bar));
    list.prepend(row);
    row.scrollIntoView({ block: "center", behavior: "smooth" });
    try {
      if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") throw new Error("This is not a PDF. Export your slides as PDF first.");
      if (file.size > 20 * 1024 * 1024) throw new Error("This file is larger than 20 MB. Export it with smaller images and try again.");
      const lecture = await upload(file, (share) => (bar.style.width = `${share * 100}%`));
      if (lecture.status === "ready") toast(`“${lecture.title}” is already in your lectures.`);
      added++;
    } catch (error) {
      row.replaceChildren(h("strong", {}, file.name), h("p", { className: "bad" }, error.message));
    }
  }
  if (added === files.length) show();
}

function dialog(title, ...content) {
  const element = h("dialog", { onclose: () => element.remove() }, h("h2", {}, title), ...content);
  document.body.append(element);
  element.showModal();
  return element;
}

function form(title, text, field, action, submit) {
  const problem = h("p", { className: "problem", role: "alert" });
  const button = h("button", { className: `btn ink` }, action);
  const box = dialog(title, text && h("p", {}, text), h("form", { onsubmit: async (event) => {
    event.preventDefault();
    button.disabled = true;
    problem.textContent = "";
    try {
      await submit();
      box.close();
    } catch (error) {
      problem.textContent = error.message;
    }
    button.disabled = false;
  } }, field, problem, h("div", { className: "row" }, button, h("button", { type: "button", className: "text", onclick: () => box.close() }, "Cancel"))));
}

function signIn() {
  const code = h("input", { type: "password", name: "code", autocomplete: "current-password", required: true, autocapitalize: "off", spellcheck: false });
  form("Sign in", "Recap belongs to one student. If that is you, enter your access code.", h("label", {}, "Access code", code), "Sign in", async () => {
    await send("POST", "session", { code: code.value });
    show();
  });
}

function rename(lecture) {
  const title = h("input", { name: "title", value: lecture.title, required: true, maxLength: 120 });
  form("Rename this lecture", "", h("label", {}, "Name", title), "Rename", async () => {
    await send("PATCH", `lectures/${lecture.id}`, { title: title.value });
    show();
  });
}

function remove(lecture, ask) {
  const work = async () => {
    await api(`lectures/${lecture.id}`, { method: "DELETE" });
    if (location.hash.length > 2) location.hash = "#/";
    else show();
  };
  if (ask) form("Delete this lecture?", "Its PDF, notes, questions and your progress are deleted for good.", null, "Delete", work);
  else work().catch((error) => toast(error.message));
}

// Finding the right page

let visit = 0;
function stopPage() {
  if (leave) leave();
  leave = null;
}

async function show() {
  const mine = ++visit;
  stopPage();
  const [page = "", id, tab] = location.hash.replace(/^#\/?/, "").split("/").map((part) => {
    try {
      return decodeURIComponent(part);
    } catch {
      return part;
    }
  });
  let view;
  const waiting = setTimeout(() => main.setAttribute("aria-busy", "true"), 300);
  try {
    if (page && !known) owner = (await api("session")).owner;
    known = true;
    view = page === "lecture" ? await lecturePage(id, tab) : page === "practice" ? await practicePage(id) : page === "search" ? await searchPage(id || "") : await home();
  } catch (error) {
    view = { title: "Recap", content: h("section", { className: "board practice" }, h("div", { className: "wrap" }, h("article", { className: "card marked" },
      h("h1", {}, error.message), h("div", { className: "actions" },
        h("button", { type: "button", className: "btn ink", onclick: () => show() }, "Try again"), h("a", { className: "btn line", href: "#/" }, "Back to the lectures"))))) };
  }
  clearTimeout(waiting);
  if (mine !== visit) view?.leave && view.leave(); // the visitor has already gone somewhere else
  if (mine !== visit || !view) return;
  leave = view.leave;
  main.removeAttribute("aria-busy");
  document.title = view.title;
  main.replaceChildren(...[view.content].flat());
  $("#account").textContent = owner ? "Sign out" : "Sign in";
  for (const link of document.querySelectorAll(".top nav a")) {
    const current = link.hash === (page === "practice" ? "#/practice" : page ? "" : "#/");
    if (current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
let known = false;

addEventListener("hashchange", async () => {
  await show();
  scrollTo(0, 0);
  main.focus({ preventScroll: true });
});
$("#account").addEventListener("click", async () => {
  if (!owner) return signIn();
  try {
    await api("session", { method: "DELETE" });
  } catch (error) {
    return toast(error.message);
  }
  owner = false;
  if (location.hash.length > 2) location.hash = "#/";
  else show();
});

let dragging = 0;
const holdsFiles = (event) => event.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (event) => holdsFiles(event) && document.body.classList.toggle("drop", ++dragging > 0));
addEventListener("dragleave", (event) => holdsFiles(event) && document.body.classList.toggle("drop", --dragging > 0));
addEventListener("dragover", (event) => holdsFiles(event) && event.preventDefault());
addEventListener("drop", (event) => {
  if (!holdsFiles(event)) return;
  event.preventDefault();
  dragging = 0;
  document.body.classList.remove("drop");
  add([...event.dataTransfer.files]);
});

$(".bottom").append(h("div", { className: "wrap" }, h("p", {}, "Notes and questions are picked from the lecture's own sentences, without AI. Check the page when something looks odd.")));
show();
