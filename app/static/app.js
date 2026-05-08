/* Constellation ThemeWeaver — dashboard interactions */

function showToast(msg, type = "") {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className = "toast" + (type ? " " + type : "");
  setTimeout(() => { t.className = "toast hidden"; }, 4000);
}

function setLoading(btn, loading, originalText) {
  if (loading) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Working…';
  } else {
    btn.disabled = false;
    btn.textContent = originalText;
  }
}

async function draftStory(themeId) {
  const btn = document.getElementById(`story-btn-${themeId}`);
  if (!btn) return;
  const orig = btn.textContent;
  setLoading(btn, true, orig);

  try {
    const res = await fetch(`/generate-story/${themeId}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");
    // Navigate to preview/edit page
    window.location.href = data.preview_url;
  } catch (err) {
    setLoading(btn, false, orig);
    showToast("Error: " + err.message, "error");
  }
}

async function generateMockup(themeId) {
  const btn = document.getElementById(`mockup-btn-${themeId}`);
  if (!btn) return;
  const orig = btn.textContent;
  setLoading(btn, true, orig);

  try {
    const res = await fetch(`/generate-mockup/${themeId}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");

    const viewUrl = `/mockup/${data.mockup_id}/view`;
    btn.outerHTML = `<a href="${viewUrl}" target="_blank" class="btn btn-success btn-sm">✓ View Mockup ↗</a>`;
    showToast("Wireframe mockup generated!", "success");
  } catch (err) {
    setLoading(btn, false, orig);
    showToast("Error: " + err.message, "error");
  }
}

async function runPipeline() {
  const btn = document.getElementById("run-pipeline-btn");
  if (!btn) return;
  const orig = btn.textContent;
  setLoading(btn, true, orig);
  showToast("Pipeline started — this may take a minute…");

  try {
    const res = await fetch("/run-pipeline", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");

    showToast(
      `Done! Fetched ${data.counts.raw_fetched} items, found ${data.counts.themes_count} themes.`,
      "success"
    );
    setTimeout(() => location.reload(), 1500);
  } catch (err) {
    setLoading(btn, false, orig);
    showToast("Pipeline error: " + err.message, "error");
  }
}
