(() => {
  const STATUS_LABELS = {
    pending: "Pending",
    in_progress: "In Progress",
    completed: "Completed",
  };

  const NEXT_STATUS = {
    pending: "in_progress",
    in_progress: "completed",
    completed: "pending",
  };

  const state = {
    items: [],
    editingId: null,
  };

  const el = {
    webAz: document.getElementById("web-az"),
    webIp: document.getElementById("web-ip"),
    webId: document.getElementById("web-id"),
    webStatus: document.getElementById("web-status-dot"),
    appAz: document.getElementById("app-az"),
    appIp: document.getElementById("app-ip"),
    appId: document.getElementById("app-id"),
    appStatus: document.getElementById("app-status-dot"),
    dbStatus: document.getElementById("db-status-dot"),
    healthTimestamp: document.getElementById("health-timestamp"),
    lastApiResponder: document.getElementById("last-api-responder"),
    refreshTelemetryBtn: document.getElementById("refresh-telemetry-btn"),
    probeAlbBtn: document.getElementById("probe-alb-btn"),
    probePanel: document.getElementById("probe-results-panel"),
    probeBody: document.getElementById("probe-results-body"),
    closeProbeBtn: document.getElementById("close-probe-btn"),
    statTotal: document.getElementById("stat-total"),
    statPending: document.getElementById("stat-pending"),
    statProgress: document.getElementById("stat-progress"),
    statCompleted: document.getElementById("stat-completed"),
    statUnits: document.getElementById("stat-units"),
    form: document.getElementById("item-form"),
    formHeading: document.getElementById("form-heading"),
    cancelEditBtn: document.getElementById("cancel-edit-btn"),
    submitBtn: document.getElementById("submit-btn"),
    editingIdInput: document.getElementById("editing-id"),
    titleInput: document.getElementById("title-input"),
    descriptionInput: document.getElementById("description-input"),
    categoryInput: document.getElementById("category-input"),
    quantityInput: document.getElementById("quantity-input"),
    statusInput: document.getElementById("status-input"),
    priorityInput: document.getElementById("priority-input"),
    searchInput: document.getElementById("search-input"),
    filterStatus: document.getElementById("filter-status"),
    filterCategory: document.getElementById("filter-category"),
    itemsContainer: document.getElementById("items-container"),
    toastContainer: document.getElementById("toast-container"),
  };

  function showToast(message, type = "success") {
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    el.toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 4000);
  }

  function setStatusDot(node, ok, label) {
    node.className = `status-dot ${ok ? "status-ok" : "status-err"}`;
    node.textContent = label;
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function updateAppTelemetry(instance) {
    if (!instance) return;
    el.appAz.textContent = instance.availabilityZone || "unknown";
    el.appIp.textContent = instance.privateIp || "unknown";
    el.appId.textContent = instance.instanceId || "unknown";
    el.lastApiResponder.textContent =
      `Last API response handled by App Tier ${instance.privateIp} (${instance.availabilityZone})`;
  }

  async function fetchWebMetadata() {
    try {
      const resp = await fetch(`/web-instance.json?t=${Date.now()}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      el.webAz.textContent = data.availabilityZone || "unknown";
      el.webIp.textContent = data.privateIp || "unknown";
      el.webId.textContent = data.instanceId || "unknown";
      setStatusDot(el.webStatus, true, "Healthy");
      return data;
    } catch {
      el.webAz.textContent = "local-preview";
      el.webIp.textContent = window.location.hostname || "127.0.0.1";
      el.webId.textContent = "nginx-web-tier";
      setStatusDot(el.webStatus, true, "Local / Static");
      return null;
    }
  }

  async function fetchApiHealth() {
    try {
      const resp = await fetch(`/api/health?t=${Date.now()}`, { cache: "no-store" });
      const data = await resp.json();
      updateAppTelemetry(data.instance);
      el.healthTimestamp.textContent = data.timestamp
        ? new Date(data.timestamp).toLocaleTimeString()
        : "--";

      const isHealthy = resp.ok && data.status === "healthy";
      setStatusDot(el.appStatus, isHealthy, isHealthy ? "Healthy" : "Degraded");
      setStatusDot(
        el.dbStatus,
        data.database === "connected",
        data.database === "connected" ? "Connected" : "Disconnected"
      );
      return data;
    } catch {
      setStatusDot(el.appStatus, false, "Unreachable");
      setStatusDot(el.dbStatus, false, "Unknown");
      el.lastApiResponder.textContent = "Unable to reach /api/health";
      return null;
    }
  }

  async function refreshTelemetry() {
    await Promise.all([fetchWebMetadata(), fetchApiHealth()]);
  }

  async function probeLoadBalancers() {
    el.probeAlbBtn.disabled = true;
    el.probeAlbBtn.textContent = "Probing...";
    try {
      const webCounts = new Map();
      const appCounts = new Map();

      for (let i = 0; i < 6; i += 1) {
        const [webData, appData] = await Promise.all([
          fetch(`/web-instance.json?probe=${i}-${Date.now()}`, { cache: "no-store" })
            .then((r) => (r.ok ? r.json() : null))
            .catch(() => null),
          fetch(`/api/health?probe=${i}-${Date.now()}`, { cache: "no-store" })
            .then((r) => r.json())
            .catch(() => null),
        ]);

        if (webData) {
          const webKey = `${webData.privateIp} (${webData.availabilityZone})`;
          webCounts.set(webKey, (webCounts.get(webKey) || 0) + 1);
        }
        if (appData && appData.instance) {
          const appKey = `${appData.instance.privateIp} (${appData.instance.availabilityZone})`;
          appCounts.set(appKey, (appCounts.get(appKey) || 0) + 1);
        }
      }

      const renderBucket = (title, map) => {
        const rows = Array.from(map.entries())
          .map(
            ([label, count]) =>
              `<div class="probe-hit"><span class="mono">${escapeHtml(label)}</span><strong>${count} / 6</strong></div>`
          )
          .join("");
        return `<div class="probe-box"><h3>${escapeHtml(title)}</h3>${
          rows || '<p class="panel-subtitle">No metadata responses captured.</p>'
        }</div>`;
      };

      el.probeBody.innerHTML =
        renderBucket("External ALB -> Web Tier", webCounts) +
        renderBucket("Internal ALB -> App Tier", appCounts);
      el.probePanel.classList.remove("hidden");
      await refreshTelemetry();
    } finally {
      el.probeAlbBtn.disabled = false;
      el.probeAlbBtn.textContent = "Probe Load Balancers (6x)";
    }
  }

  function renderStats(items) {
    const pending = items.filter((i) => i.status === "pending").length;
    const progress = items.filter((i) => i.status === "in_progress").length;
    const completed = items.filter((i) => i.status === "completed").length;
    const units = items.reduce((sum, i) => sum + Number(i.quantity || 0), 0);

    el.statTotal.textContent = String(items.length);
    el.statPending.textContent = String(pending);
    el.statProgress.textContent = String(progress);
    el.statCompleted.textContent = String(completed);
    el.statUnits.textContent = String(units);
  }

  function renderItems(items) {
    if (!items.length) {
      el.itemsContainer.innerHTML =
        '<div class="empty-state">No inventory or task items match your current filters.</div>';
      return;
    }

    el.itemsContainer.innerHTML = items
      .map((item) => {
        const nextStatus = NEXT_STATUS[item.status] || "pending";
        const created = item.createdAt ? new Date(item.createdAt).toLocaleString() : "--";
        return `
          <article class="item-card" data-id="${item.id}">
            <div class="item-main">
              <div class="item-title-row">
                <h3 class="item-title">${escapeHtml(item.title)}</h3>
                <span class="badge badge-status-${escapeHtml(item.status)}">${escapeHtml(
          STATUS_LABELS[item.status] || item.status
        )}</span>
                <span class="badge badge-priority-${escapeHtml(item.priority)}">${escapeHtml(
          item.priority
        )}</span>
                <span class="badge badge-category">${escapeHtml(item.category)}</span>
              </div>
              ${
                item.description
                  ? `<p class="item-desc">${escapeHtml(item.description)}</p>`
                  : ""
              }
              <div class="item-meta">
                <span>Qty: <strong>${Number(item.quantity)}</strong></span>
                <span>ID: <span class="mono">#${item.id}</span></span>
                <span>Created: ${escapeHtml(created)}</span>
              </div>
            </div>
            <div class="item-actions">
              <button class="btn btn-secondary btn-sm js-advance" data-id="${item.id}" data-next="${nextStatus}" type="button">
                Mark ${escapeHtml(STATUS_LABELS[nextStatus])}
              </button>
              <button class="btn btn-ghost btn-sm js-edit" data-id="${item.id}" type="button">Edit</button>
              <button class="btn btn-danger btn-sm js-delete" data-id="${item.id}" type="button">Delete</button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  async function loadItems() {
    const params = new URLSearchParams();
    if (el.filterStatus.value !== "all") params.set("status", el.filterStatus.value);
    if (el.filterCategory.value !== "all") params.set("category", el.filterCategory.value);
    if (el.searchInput.value.trim()) params.set("search", el.searchInput.value.trim());

    try {
      const qs = params.toString();
      const resp = await fetch(`/api/items${qs ? `?${qs}` : ""}`, { cache: "no-store" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      state.items = data.items || [];
      updateAppTelemetry(data.instance);
      renderItems(state.items);
      if (!qs) {
        renderStats(state.items);
      } else {
        // Fetch unfiltered summary counts only when filters are active
        const allResp = await fetch("/api/items", { cache: "no-store" });
        if (allResp.ok) {
          const allData = await allResp.json();
          renderStats(allData.items || []);
        }
      }
    } catch (err) {
      el.itemsContainer.innerHTML = `<div class="empty-state">Failed to load items: ${escapeHtml(
        err.message
      )}</div>`;
    }
  }

  function resetForm() {
    state.editingId = null;
    el.editingIdInput.value = "";
    el.form.reset();
    el.quantityInput.value = "1";
    el.priorityInput.value = "medium";
    el.statusInput.value = "pending";
    el.formHeading.textContent = "Add Inventory / Task Item";
    el.submitBtn.textContent = "Create Item in RDS";
    el.cancelEditBtn.classList.add("hidden");
  }

  function startEdit(item) {
    state.editingId = item.id;
    el.editingIdInput.value = String(item.id);
    el.titleInput.value = item.title;
    el.descriptionInput.value = item.description || "";
    el.categoryInput.value = item.category || "General";
    el.quantityInput.value = String(item.quantity ?? 1);
    el.statusInput.value = item.status || "pending";
    el.priorityInput.value = item.priority || "medium";
    el.formHeading.textContent = `Edit Item #${item.id}`;
    el.submitBtn.textContent = "Save Changes to RDS";
    el.cancelEditBtn.classList.remove("hidden");
    el.titleInput.focus();
  }

  async function handleFormSubmit(event) {
    event.preventDefault();
    const payload = {
      title: el.titleInput.value.trim(),
      description: el.descriptionInput.value.trim(),
      category: el.categoryInput.value,
      quantity: Number(el.quantityInput.value),
      status: el.statusInput.value,
      priority: el.priorityInput.value,
    };

    if (!payload.title) {
      showToast("Please enter a title.", "error");
      el.titleInput.focus();
      return;
    }

    el.submitBtn.disabled = true;
    try {
      const isEditing = state.editingId !== null;
      const url = isEditing ? `/api/items/${state.editingId}` : "/api/items";
      const method = isEditing ? "PUT" : "POST";

      const resp = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);

      updateAppTelemetry(data.instance);
      const az = data.instance ? `${data.instance.privateIp} (${data.instance.availabilityZone})` : "API";
      showToast(`${isEditing ? "Updated" : "Created"} via ${az}`, "success");
      resetForm();
      await loadItems();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      el.submitBtn.disabled = false;
    }
  }

  async function handleItemAction(event) {
    const target = event.target.closest("button");
    if (!target) return;
    const itemId = Number(target.dataset.id);
    if (!itemId) return;

    if (target.classList.contains("js-edit")) {
      const item = state.items.find((i) => i.id === itemId);
      if (item) startEdit(item);
      return;
    }

    if (target.classList.contains("js-advance")) {
      const nextStatus = target.dataset.next;
      try {
        const resp = await fetch(`/api/items/${itemId}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: nextStatus }),
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
        updateAppTelemetry(data.instance);
        showToast(`Status updated to ${STATUS_LABELS[nextStatus]}`, "success");
        await loadItems();
      } catch (err) {
        showToast(err.message, "error");
      }
      return;
    }

    if (target.classList.contains("js-delete")) {
      try {
        const resp = await fetch(`/api/items/${itemId}`, { method: "DELETE" });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
        updateAppTelemetry(data.instance);
        if (state.editingId === itemId) resetForm();
        showToast(`Deleted item #${itemId}`, "success");
        await loadItems();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  }

  let searchTimer = null;
  el.searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadItems, 200);
  });
  el.filterStatus.addEventListener("change", loadItems);
  el.filterCategory.addEventListener("change", loadItems);
  el.form.addEventListener("submit", handleFormSubmit);
  el.cancelEditBtn.addEventListener("click", resetForm);
  el.itemsContainer.addEventListener("click", handleItemAction);
  el.refreshTelemetryBtn.addEventListener("click", refreshTelemetry);
  el.probeAlbBtn.addEventListener("click", probeLoadBalancers);
  el.closeProbeBtn.addEventListener("click", () => el.probePanel.classList.add("hidden"));

  refreshTelemetry();
  loadItems();
})();
