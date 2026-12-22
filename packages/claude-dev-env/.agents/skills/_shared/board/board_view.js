const BoardView = (() => {
  const { escapeHtml: esc } = BoardWords;
  const WAIT_WORDS = /(?<=data-wait>)[^<]*/g;
  const $ = id => document.getElementById(id);
  const drawn = {};

  const isSafe = url => { try { return ["http:", "https:", "aibo:"].includes(new URL(url, "https://page.invalid/").protocol); } catch { return false; } };
  const linked = (url, words, css, key, is_new_tab = !url?.startsWith("/")) => {
    const attributes = css ? ` class="${css}"` : "";
    if (!url || !isSafe(url)) return `<span${attributes}>${esc(words)}</span>`;
    return `<a${attributes} data-key="${esc(key)}" href="${esc(url)}"${is_new_tab ? ` target="_blank" rel="noopener"` : ""}>${esc(words)}</a>`;
  };
  const text = (id, words) => { const node = $(id); if (node.textContent !== words) node.textContent = words; };

  const put = (id, markup) => {
    if (drawn[id] === markup) return;
    const host = $(id);
    const is_same_list = markup.replace(WAIT_WORDS, "") === drawn[id]?.replace(WAIT_WORDS, "");
    drawn[id] = markup;
    const all_waits = is_same_list && host.querySelectorAll?.("[data-wait]");
    if (all_waits) {
      const all_words = markup.match(WAIT_WORDS) ?? [];
      all_waits.forEach((node, index) => { node.innerHTML = all_words[index]; });
      return;
    }
    const all_folds = new Map([...(host.querySelectorAll?.("details[data-key]") ?? [])].map(node => [node.dataset.key, node]));
    host.innerHTML = markup;
    for (const node of host.querySelectorAll?.("details[data-key]") ?? []) {
      const before = all_folds.get(node.dataset.key);
      if (before && before.dataset.open === node.dataset.open) node.open = before.open;
    }
  };

  const openState = is_open => (is_open ? ` data-open="${esc(String(is_open))}" open` : "");
  const stamped = (item, part) => (item.stamps?.[part] ? ` data-changed-round="${esc(item.stamps[part])}" data-changed-part="${part}"` : "");
  const paragraph = (words, css, attributes = "") => (words ? `<p${css ? ` class="${css}"` : ""}${attributes}>${esc(words)}</p>` : "");
  const meter = progress => (progress ? `<div class="meter" role="img" aria-label="${esc(progress.label ?? `${progress.percent}% done`)}"><i style="width:${progress.percent}%"></i></div>${paragraph(progress.label)}` : "");
  const fold = (item, more) => {
    if (!more.summary) return paragraph(more.text, "", stamped(item, more.part));
    const list_tag = more.ordered ? "ol" : "ul";
    const items = more.items?.length ? `<${list_tag}>${more.items.map(each => `<li>${esc(each)}</li>`).join("")}</${list_tag}>` : "";
    return `<details data-key="${esc(`${item.id}|${more.summary}`)}"${openState(more.open)}${stamped(item, more.part)}><summary data-key="${esc(`summary|${item.id}|${more.summary}`)}">${esc(more.summary)}</summary>${items}${paragraph(more.text)}</details>`;
  };
  const button = (action, row_id) => `<button type="button" data-action="${esc(action.key)}" data-row="${esc(row_id)}" data-key="${esc(`${row_id}|${action.key}`)}"${action.aria ? ` aria-label="${esc(action.aria)}"` : ""}${action.pressed === undefined ? "" : ` aria-pressed="${action.pressed}"`}${action.disabled ? " disabled" : ""}>${esc(action.label)}</button>`;

  const row = item => {
    const links = (item.links ?? []).map((each, place, all_links) => linked(each.url, each.label, each.is_button ? "button" : "", `${item.id}|${each.label}|${each.url}|${all_links.slice(0, place).filter(earlier => earlier.label === each.label && earlier.url === each.url).length}`, each.is_new_tab)).join("");
    const actions = (item.actions ?? []).map(action => button(action, item.id)).join("");
    const when = item.when ? `<span data-wait>${esc(item.when)}</span>` : "";
    return `<li class="${item.state}" data-item="${esc(item.id)}"><span class="mark" role="img" aria-label="${esc(item.label)}"></span><div><h3${stamped(item, "title")}>${linked(item.url, item.title, "", `${item.id}|title`)}${item.badge ? ` <span class="chip">${esc(item.badge)}</span>` : ""}</h3>${paragraph(item.need, "need")}${paragraph(item.doing, "", stamped(item, "doing"))}${meter(item.progress)}${paragraph(item.place)}${(item.more ?? []).map(more => fold(item, more)).join("")}</div><div class="side">${when}${links ? `<span class="row"${stamped(item, "links")}>${links}</span>` : ""}${actions}</div></li>`;
  };
  const list = all_rows => (all_rows.length ? `<ul class="rows">${all_rows.map(row).join("")}</ul>` : "");
  const doneFold = (all_done, key, words, is_open) => (all_done.length ? `<details data-key="done|${esc(key)}"${openState(is_open)}><summary data-key="summary|${esc(key)}">${esc(words)}</summary>${list(all_done)}</details>` : "");

  const header = group => `<header><h2>${linked(group.url, group.title, "", `${group.key}|title`)}</h2>${(group.actions ?? []).map(action => button(action, group.key)).join("")}</header>`;
  const groupedCards = (all_groups, all_rows) => {
    const rows_by_group = new Map(all_groups.map(group => [group.key, { open: [], done: [], is_busy: false }]));
    for (const item of all_rows) {
      const held = rows_by_group.get(item.group);
      if (!held) continue;
      if (!item.is_done) held.is_busy = true;
      if (!item.needs_you) held[item.is_done ? "done" : "open"].push(item);
    }
    const openRows = group => rows_by_group.get(group.key).open;
    const doneOf = group => { const all_done = rows_by_group.get(group.key).done; return doneFold(all_done, group.key, `${all_done.length} done`); };
    const isBusy = group => rows_by_group.get(group.key).is_busy;
    const all_busy = all_groups.filter(isBusy);
    const all_quiet = all_groups.filter(group => !isBusy(group));
    const cards = all_busy.map(group => `<article class="card">${header(group)}${paragraph(group.focus)}${openRows(group).length ? list(openRows(group)) : paragraph("Everything open here is in the list above.")}${doneOf(group)}</article>`);
    if (all_quiet.length) cards.push(`<article class="card"><h2>Nothing else open</h2>${all_quiet.map(group => `<div>${header(group)}${paragraph(group.focus)}${doneOf(group)}</div>`).join("")}</article>`);
    return cards.length ? `<div class="cards">${cards.join("")}</div>` : "";
  };
  const lanes = (all_groups, all_rows) => all_groups.map(group => {
    const in_lane = all_rows.filter(item => item.group === group.key && !item.needs_you && !item.is_done);
    return in_lane.length ? `<section class="lane ${group.state}"><h2 class="${group.state}"><span class="mark"></span>${esc(group.title)}</h2>${list(in_lane)}</section>` : "";
  }).join("");

  const draw = model => {
    const all_rows = model.rows ?? [];
    const focused_key = document.activeElement?.dataset?.key;
    const focused_row = document.activeElement?.closest?.("[data-item], [data-alert-item]")?.dataset;
    const focused_item = focused_row?.item ?? focused_row?.alertItem;
    const isInView = node => { const place = node.getBoundingClientRect(); return place.bottom > 0 && place.top < innerHeight; };
    const was_in_view = Boolean(focused_key) && isInView(document.activeElement);
    const urgent = model.arrange === "flat" ? [] : all_rows.filter(item => item.needs_you);
    document.body.dataset.status = model.status ?? "";
    $("stamp").className = `stamp ${model.stamp.state ?? ""}`;
    text("stamp-text", model.stamp.text);
    text("headline", model.headline);
    put("figures", (model.figures ?? []).map(figure => `<div class="figure"><b>${esc(figure.value)}</b>${esc(figure.label)}</div>`).join(""));
    put("lines", (model.lines ?? []).map(line => `<p>${esc(line)}</p>`).join(""));
    $("alert").hidden = !model.alert;
    if (model.alert) {
      $("alert").className = `callout ${model.alert.state}`;
      const items = (model.alert.items ?? []).map(each => `<li${each.id ? ` data-alert-item="${esc(each.id)}"` : ""}>${linked(each.url, each.text, "", `alert|${each.url ?? each.text}`)}</li>`).join("");
      put("alert", `<h3>${esc(model.alert.title ?? "")}</h3>${paragraph(model.alert.text)}${items ? `<ul>${items}</ul>` : ""}`);
    } else put("alert", "");
    $("tools").hidden = !model.tools;
    put("filters", (model.tools?.filters ?? []).map(filter => `<button type="button"${filter.state ? ` class="${filter.state}" data-state="${filter.state}"` : ""} data-filter="${esc(filter.key)}" data-key="filter|${esc(filter.key)}" aria-pressed="${Boolean(filter.pressed)}">${filter.state ? `<span class="mark"></span>` : ""}${esc(filter.label)}</button>`).join(""));
    put("urgent", urgent.length ? `<h2 class="you"><span class="mark"></span>Needs you</h2>${list(urgent)}` : "");
    if (model.arrange === "group") put("rest", groupedCards(model.groups, all_rows));
    else if (model.arrange === "flat") put("rest", list(all_rows));
    else put("rest", lanes(model.groups ?? [], all_rows));
    const finished = model.arrange === "state" ? all_rows.filter(item => item.is_done && !item.needs_you) : [];
    put("done", model.empty ? `<div class="empty"><p>${esc(model.empty)}</p></div>` : doneFold(finished, "all", `Done, ${finished.length}`, model.is_done_open));
    put("buttons", (model.buttons ?? []).map(action => button(action, "")).join(""));
    text("source", model.source ?? "");
    if (focused_key && document.activeElement.dataset.key !== focused_key) {
      const moved = () => [...document.querySelectorAll("[data-item], [data-alert-item]")].find(node => focused_item && (node.dataset.item ?? node.dataset.alertItem) === focused_item)?.querySelector("a[data-key]");
      const again = [...document.querySelectorAll("[data-key]")].find(node => node.dataset.key === focused_key) ?? moved();
      const target = again?.closest("details:not([open])")?.querySelector("summary") ?? again;
      target?.focus({ preventScroll: true });
      if (target && was_in_view) target.scrollIntoView({ block: "nearest" });
    }
  };

  const start = ({ guide, onAction, onFilter, onQuery, onSort, sorts, sort }) => {
    if (guide) { $("guide").hidden = false; put("guide", `<summary>${esc(guide.title)}</summary><ol>${guide.items.map(item => `<li>${item}</li>`).join("")}</ol>`); }
    document.addEventListener("click", event => {
      const control = event.target.closest("[data-action], [data-filter]");
      if (!control) return;
      if (control.dataset.filter !== undefined) onFilter?.(control.dataset.filter);
      else onAction?.(control.dataset.action, control.dataset.row);
    });
    if (onQuery) $("search").oninput = event => onQuery(event.target.value);
    if (sorts) {
      $("sorts").hidden = false;
      $("sorts").innerHTML = sorts.map(each => `<option value="${esc(each.key)}">${esc(each.label)}</option>`).join("");
      $("sorts").value = sort;
      $("sorts").onchange = event => onSort(event.target.value);
    }
  };

  return { draw, start };
})();
