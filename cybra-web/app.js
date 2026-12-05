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
    item => card(item.title, item.description + " · " + item.country));
}
function refreshClips() {
  return load("/api/clips", document.getElementById("clips-list"),
    item => card(item.title, "Автор: " + item.creator_id));
}
document.getElementById("search").addEventListener("click", refreshAds);
refreshAds();
refreshClips();
