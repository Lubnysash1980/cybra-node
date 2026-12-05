async function load(path, element, render) {
  element.replaceChildren();
  try {
    const response = await fetch(path);
    if (!response.ok) throw Error("HTTP " + response.status);
    const records = await response.json();
    if (!records.length) {
      element.textContent = "Поки немає публікацій.";
      return;
    }
    for (const record of records) element.append(render(record));
  } catch {
    element.textContent = "Не вдалося завантажити дані.";
  }
}
function card(title, details) {
  const item = document.createElement("article");
  const heading = document.createElement("strong");
  heading.textContent = title;
  const note = document.createElement("p");
  note.textContent = details;
  item.append(heading, note);
  return item;
}
function refreshAds() {
  const country = document.getElementById("country").value.trim();
  const query = country ? "?country=" + encodeURIComponent(country) : "";
  return load("/api/ads" + query, document.getElementById("ads-list"),
    item => ownerCard(item, "ads", item.description + " · " + item.country));
}
function refreshClips() {
  return load("/api/clips", document.getElementById("clips-list"),
    item => clipCard(item));
}
document.getElementById("search").addEventListener("click", refreshAds);
refreshAds();
refreshClips();

async function publish(form, endpoint, refresh) {
  const message = document.getElementById("message");
  const key = document.getElementById("admin-key").value;
  if (!key) { message.textContent = "Вкажіть локальний ключ власника."; return; }
  const payload = Object.fromEntries(new FormData(form));
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {"Content-Type": "application/json", "Authorization": "Bearer " + key},
      body: JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "HTTP " + response.status);
    message.textContent = "Публікацію збережено.";
    form.reset();
    await refresh();
  } catch (error) {
    message.textContent = "Помилка публікації: " + error.message;
  }
}
document.getElementById("ads-form").addEventListener("submit", event => {
  event.preventDefault();
  publish(event.currentTarget, "/api/ads", refreshAds);
});
document.getElementById("clips-form").addEventListener("submit", event => {
  event.preventDefault();
  publish(event.currentTarget, "/api/clips", refreshClips);
});

function ownerCard(item, type, details) {
  const element = card(item.title, details);
  const button = document.createElement("button");
  button.textContent = type === "ads" ? "Позначити проданим" : "Зняти з публікації";
  button.addEventListener("click", async () => {
    const key = document.getElementById("admin-key").value;
    const message = document.getElementById("message");
    if (!key) { message.textContent = "Вкажіть локальний ключ власника."; return; }
    try {
      const response = await fetch("/api/" + type + "/" + encodeURIComponent(item.id), {
        method: "PATCH",
        headers: {"Content-Type": "application/json", "Authorization": "Bearer " + key},
        body: JSON.stringify({status: type === "ads" ? "sold" : "unpublished"})
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "HTTP " + response.status);
      message.textContent = "Статус оновлено.";
      await (type === "ads" ? refreshAds() : refreshClips());
    } catch (error) {
      message.textContent = "Помилка оновлення: " + error.message;
    }
  });
  element.append(button);
  return element;
}

function clipCard(item) {
  const element = ownerCard(item, "clips", "Автор: " + item.creator_id);
  let url;
  try { url = new URL(item.media_url); } catch { return element; }
  if (url.protocol === "https:") {
    const link = document.createElement("a");
    link.href = url.href;
    link.textContent = "Переглянути відео";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    element.append(link);
  }
  return element;
}
