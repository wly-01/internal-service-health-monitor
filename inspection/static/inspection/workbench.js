"use strict";

const $ = (id) => document.getElementById(id);
const pages = {
  overview: {title: "巡检总览", panel: "最近巡检", copy: "按巡检时间显示最近 8 条结果。"},
  services: {title: "服务管理", copy: "管理服务地址、所属环境与负责团队。", item: "服务"},
  checks: {title: "巡检历史", copy: "查看每次巡检的状态码、结果及耗时。"},
  "daily-stats": {title: "每日统计", copy: "查看按北京时间汇总的服务健康率。"},
  environments: {title: "环境管理", copy: "管理开发、测试和生产环境。", item: "环境"},
  teams: {title: "团队管理", copy: "管理负责维护服务的团队。", item: "团队"},
};

const environmentNames = {dev: "开发", test: "测试", prod: "生产"};
const outcomes = {
  success: ["成功", "good"], http_error: ["状态异常", "bad"],
  timeout: ["超时", "warn"], connection_error: ["连接失败", "bad"],
};
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  second: "2-digit", timeZone: "Asia/Shanghai",
});
const formatDate = (value) => value ? dateTime.format(new Date(value)) : "—";
const rate = (value) => value === null ? "—" : (Number(value) * 100).toFixed(2) + "%";
const csrf = document.querySelector('[name="csrfmiddlewaretoken"]').value;
const state = {registry: {}, page: "overview", result: null, offset: 1, ready: false};
let renderVersion = 0;
let editing = null;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(text, callback, className = "secondary small") {
  const element = node("button", text, className);
  element.type = "button";
  element.addEventListener("click", () => callback(element));
  return element;
}

async function api(path, method = "GET", body) {
  const response = await fetch(path, {
    method,
    headers: {"Accept": "application/json", "Content-Type": "application/json", "X-CSRFToken": csrf},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) {
    const message = data.detail || Object.entries(data).map(([field, errors]) =>
      field + "：" + (Array.isArray(errors) ? errors.join("、") : errors)
    ).join("；");
    throw new Error(message || "请求失败，请重试。");
  }
  return data;
}

async function registry(kind) {
  const rows = [];
  let path = "/api/" + kind + "/";
  while (path) {
    const result = await api(path);
    rows.push(...result.results);
    path = result.next;
  }
  return rows;
}

function showNotice(message, error = false, id = "notice") {
  const notice = $(id);
  notice.hidden = !message;
  notice.classList.toggle("error", error);
  notice.textContent = message;
}

function table(headers, rows, empty) {
  if (!rows.length) return node("p", empty, "empty");
  const wrap = node("div", undefined, "table-scroll");
  const grid = node("table");
  const heading = grid.createTHead().insertRow();
  headers.forEach((label) => {
    const th = node("th", label);
    th.scope = "col";
    heading.append(th);
  });
  const body = grid.createTBody();
  rows.forEach((values) => {
    const row = body.insertRow();
    values.forEach((value) => row.insertCell().append(value ?? "—"));
  });
  wrap.append(grid);
  return wrap;
}

function nameFor(kind, id, field = "name") {
  return state.registry[kind].find((row) => row.id === id)?.[field] ?? "#" + id;
}

function outcomePill(outcome) {
  const [text, tone] = outcomes[outcome] || [outcome, ""];
  return node("span", text, "pill " + tone);
}

function checkTable(rows) {
  return table(["服务", "结果", "状态码", "耗时", "巡检时间"], rows.map((row) => [
    nameFor("services", row.service), outcomePill(row.outcome), row.status_code,
    row.duration_ms + " ms", formatDate(row.checked_at),
  ]), "还没有巡检记录。你可以在服务管理中发起一次巡检。");
}

function statsTable(rows) {
  return table(["日期", "服务", "环境", "团队", "成功 / 总次数", "健康率"], rows.map((row) => [
    row.report_date, nameFor("services", row.service), node("span", row.environment_code, "pill"),
    row.team_name, row.successful_checks + " / " + row.total_checks, rate(row.health_rate),
  ]), "还没有每日统计。Celery 将在每日午夜汇总。");
}

function summary(rows, count) {
  const success = rows.filter((row) => row.outcome === "success").length;
  const items = [
    ["已登记服务", state.registry.services.length],
    ["累计巡检", count],
    ["最近 " + rows.length + " 次成功率", rows.length ? rate(success / rows.length) : "—"],
  ];
  $("metrics").replaceChildren(...items.map(([label, value]) => {
    const card = node("div", undefined, "metric");
    card.append(node("span", label), node("strong", value));
    return card;
  }));
}

function registryTable(kind) {
  let rows = state.registry[kind];
  if (kind === "services") {
    const query = $("search").value.trim().toLowerCase();
    rows = rows.filter((row) => (row.name + " " + row.base_url).toLowerCase().includes(query));
  }
  const content = rows.map((row) => {
    const actions = node("div", undefined, "row-actions");
    if (kind === "services") {
      actions.append(button("巡检", (trigger) => runCheck(row, trigger), "primary small"));
    }
    actions.append(button("编辑", () => openEditor(row)),
      button("删除", (trigger) => deleteRow(kind, row, trigger), "secondary small danger"));
    if (kind === "services") {
      const name = node("div", row.name);
      name.append(node("span", row.base_url + row.health_path, "muted"));
      return [name, node("span", nameFor("environments", row.environment, "code"), "pill"),
        nameFor("teams", row.team), formatDate(row.token_rotated_at), actions];
    }
    return kind === "environments" ? [row.code, environmentNames[row.code], actions] : [row.name, actions];
  });
  const headers = {
    services: ["服务 / 健康地址", "环境", "负责团队", "Token 轮换时间", "操作"],
    environments: ["环境标识", "名称", "操作"],
    teams: ["团队名称", "操作"],
  };
  return table(headers[kind], content, kind === "services" && $("search").value.trim()
    ? "没有匹配的记录。" : "还没有记录。点击右上方的新增按钮开始。");
}

function renderResult() {
  if (!state.ready) return;
  const {page, result} = state;
  let content;
  if (page === "overview") {
    summary(result.results, result.count);
    content = checkTable(result.results.slice(0, 8));
  } else if (pages[page].item) {
    content = registryTable(page);
  } else {
    content = page === "checks" ? checkTable(result.results) : statsTable(result.results);
  }
  $("content").replaceChildren(content);
  if (result && page !== "overview" && (result.next || result.previous)) {
    const pagination = node("div", undefined, "pagination");
    const previous = button("上一页", () => changeOffset(-1));
    const next = button("下一页", () => changeOffset(1));
    previous.disabled = !result.previous;
    next.disabled = !result.next;
    pagination.append(previous, node("span", "第 " + state.offset + " 页"), next);
    $("content").append(pagination);
  }
}

async function load() {
  const version = ++renderVersion;
  const key = window.location.hash.slice(1);
  const page = Object.hasOwn(pages, key) ? key : "overview";
  if (page !== state.page) {
    state.offset = 1;
    $("search").value = "";
  }
  state.page = page;
  state.ready = false;
  const definition = pages[page];
  $("heading").textContent = definition.title;
  $("panel-heading").textContent = definition.panel || definition.title;
  $("panel-copy").textContent = definition.copy;
  $("summary").hidden = page !== "overview";
  $("search").hidden = page !== "services";
  $("create").hidden = true;
  $("content").replaceChildren(node("p", "正在读取巡检数据…", "empty"));
  $("navigation").querySelectorAll("a").forEach((link) => {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  try {
    const endpoint = page === "overview" ? "checks" : page;
    const [environments, teams, services, result] = await Promise.all([
      registry("environments"), registry("teams"), registry("services"),
      definition.item ? null : api("/api/" + endpoint + "/?page=" + state.offset),
    ]);
    if (version !== renderVersion) return;
    state.registry = {environments, teams, services};
    state.result = result;
    state.ready = true;
    $("create").hidden = !definition.item;
    $("create").textContent = definition.item ? "新增" + definition.item : "";
    renderResult();
  } catch (error) {
    if (version === renderVersion) {
      $("content").replaceChildren(node("p", "加载失败：" + error.message, "empty"));
    }
  }
}

function changeOffset(delta) {
  state.offset += delta;
  load();
}

function addField(name, labelText, value = "", options = null) {
  const label = node("label", labelText);
  const field = node(options ? "select" : "input");
  field.name = name;
  field.required = true;
  if (options) {
    const placeholder = node("option", "请选择");
    placeholder.value = "";
    field.append(placeholder);
    options.forEach(([id, text]) => {
      const option = node("option", text);
      option.value = id;
      field.append(option);
    });
  }
  field.value = value;
  label.append(field);
  $("editor-fields").append(label);
}

function openEditor(row = null) {
  const kind = state.page;
  if (kind === "services" && (!state.registry.environments.length || !state.registry.teams.length)) {
    showNotice("新增服务前，请先在环境管理和团队管理中各建一条记录。", true);
    return;
  }
  editing = {kind, row};
  $("editor-heading").textContent = (row ? "编辑" : "新增") + pages[kind].item;
  $("editor-fields").replaceChildren();
  showNotice("", false, "editor-error");
  if (kind === "environments") addField("code", "环境", row?.code, Object.entries(environmentNames));
  if (kind === "teams") addField("name", "团队名称", row?.name);
  if (kind === "services") {
    addField("name", "服务名称", row?.name);
    addField("environment", "环境", row?.environment, state.registry.environments.map((entry) =>
      [entry.id, entry.code + " · " + environmentNames[entry.code]]));
    addField("team", "负责团队", row?.team, state.registry.teams.map((entry) => [entry.id, entry.name]));
    addField("base_url", "服务基础地址", row?.base_url);
    addField("health_path", "健康检查路径", row?.health_path ?? "/health");
  }
  $("editor").showModal();
}

async function deleteRow(kind, row, trigger) {
  const prompt = kind === "services" ? "删除服务及其巡检和统计记录？" : "删除该记录？";
  if (!window.confirm(prompt)) return;
  trigger.disabled = true;
  try {
    await api("/api/" + kind + "/" + row.id + "/", "DELETE");
    showNotice("已删除。");
    await load();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    trigger.disabled = false;
  }
}

async function runCheck(row, trigger) {
  trigger.disabled = true;
  trigger.textContent = "巡检中";
  try {
    const result = await api("/api/services/" + row.id + "/check/", "POST");
    const [label] = outcomes[result.outcome];
    const http = result.status_code ? " · HTTP " + result.status_code : "";
    showNotice(row.name + " · " + label + http + " · " + result.duration_ms + " ms",
      result.outcome !== "success");
    if (state.page === "checks" || state.page === "overview") await load();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    trigger.textContent = "巡检";
    trigger.disabled = false;
  }
}

$("refresh").addEventListener("click", () => load());
$("search").addEventListener("input", renderResult);
$("create").addEventListener("click", () => openEditor());
$("cancel").addEventListener("click", () => $("editor").close());
$("record-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const {kind, row} = editing;
  $("save").disabled = true;
  try {
    const data = Object.fromEntries(new FormData(event.currentTarget));
    const path = "/api/" + kind + "/" + (row ? row.id + "/" : "");
    await api(path, row ? "PATCH" : "POST", data);
    $("editor").close();
    showNotice("已保存。");
    await load();
  } catch (error) {
    showNotice(error.message, true, "editor-error");
  } finally {
    $("save").disabled = false;
  }
});
window.addEventListener("hashchange", () => {
  showNotice("");
  load();
});
load();
