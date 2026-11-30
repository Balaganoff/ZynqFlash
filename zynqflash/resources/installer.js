"use strict";

const byId = (id) => document.getElementById(id);
const buttons = [...document.querySelectorAll("[data-action]")];
const confirmations = {
  reinitialize: () => `Установить «${byId("image").selectedOptions[0].textContent}»? Система и пользовательские данные в NAND будут удалены.`,
  restore: () => "Восстановить выбранную копию? Система и данные в NAND будут заменены.",
  delete: () => "Удалить выбранную резервную копию?",
  "delete-all": () => "Безвозвратно удалить все резервные копии с этой карты?"
};
let revision = document.querySelector("main").dataset.revision;
let job = "";
let busy = false;
let requestPending = false;

function setBusy(value) {
  busy = value;
  buttons.forEach((button) => { button.disabled = busy; });
}

function updateDownload() {
  const key = byId("backup").value;
  const link = byId("download");
  link.hidden = !key;
  if (key) link.href = "/backup/" + encodeURIComponent(key);
}

async function refreshBackups() {
  const response = await fetch("/api/backups", {cache: "no-store"});
  if (!response.ok) return;
  const data = await response.json();
  const select = byId("backup");
  const selected = select.value;
  select.replaceChildren(new Option("Выберите копию", ""));
  for (const item of data.copies) select.add(new Option(item.label, item.key));
  select.value = data.copies.some((item) => item.key === selected) ? selected : "";
  byId("free").textContent = data.free;
  updateDownload();
}

async function poll() {
  if (requestPending) return;
  const response = await fetch("/api/status?job=" + encodeURIComponent(job), {cache: "no-store"});
  if (!response.ok) return;
  const data = await response.json();
  if (data.state === "ready") return;
  job = data.id;
  const running = data.state === "running";
  setBusy(running);
  byId("status").textContent = running ? (data.phase === "write" ? "Установка" : "Проверка") :
    data.state === "done" ? "Завершено" : "Ошибка";
  byId("stage").textContent = running ? (data.events.at(-1) || "Проверяем совместимость") :
    data.state === "done" ? "Операция завершена" : "Операция остановлена";
  byId("journal").textContent = data.events.join("\n");
  byId("result").textContent = data.message;
  if (running) byId("progress").removeAttribute("value");
  else byId("progress").value = data.state === "done" ? 100 : 0;
  if (running) byId("stage-progress").removeAttribute("value");
  else byId("stage-progress").value = data.state === "done" ? 100 : 0;
  if (!running && job) {
    job = "";
    await refreshBackups();
  }
}

for (const button of buttons) {
  button.addEventListener("click", async () => {
    if (busy) return;
    const action = button.dataset.action;
    const selection = action === "reinitialize" ? byId("image").value :
      action === "profile" ? byId("profile").value : byId("backup").value;
    if (["restore", "delete"].includes(action) && !selection) {
      byId("result").textContent = "Сначала выберите резервную копию";
      return;
    }
    if (confirmations[action] && !window.confirm(confirmations[action]())) return;
    setBusy(true);
    requestPending = true;
    byId("result").textContent = "";
    byId("journal").textContent = "";
    byId("stage").textContent = "Запускаем операцию";
    byId("status").textContent = "Проверка";
    byId("progress").removeAttribute("value");
    try {
      const body = new URLSearchParams({action, selection, confirmation: "yes", revision});
      const response = await fetch("/operation", {method: "POST", body});
      const data = await response.json();
      if (!response.ok) throw new Error(data.message);
      if (action === "profile") {
        byId("result").textContent = data.message;
        byId("status").textContent = "Готов";
        byId("stage").textContent = "Профиль проверен";
        byId("progress").value = 100;
        setBusy(false);
        return;
      }
      revision = data.revision;
      job = data.id;
    } catch (error) {
      byId("result").textContent = error.message;
      byId("status").textContent = "Ошибка";
      byId("progress").value = 0;
      setBusy(false);
    } finally {
      requestPending = false;
    }
    poll().catch(() => {});
  });
}

byId("backup").addEventListener("change", updateDownload);
poll().catch(() => {});
setInterval(() => poll().catch(() => {}), 1500);
