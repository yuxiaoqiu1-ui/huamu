/* 华慕 AI 设计中心 · 工作台交互 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");

  const state = {
    user: null,
    isAdmin: false,
    gallery: [],
    galleryLoaded: false,
    filter: "全部",
    ref: null,
    generation: null,
    route: "home",
    uploadItems: [],
    uploadBusy: false,
    visibleWorks: [],
    modelConfig: null,
    lightboxItems: [],
    lightboxIndex: 0,
    lightboxTrigger: null,
    pendingDelete: null,
    generating: false,
    assets: [],
    assetsLoaded: false,
    assetFilter: "全部",
    pendingAsset: null,
    selectedAssets: [],
    pendingAssetDeleteIds: [],
    generationJobs: null,
    pollTimer: 0,
    myProducts: [],
    myProductFilter: "全部",
    badgeTimer: 0,
    videoSource: null,
    pptSource: null,
    pickerTarget: null,
    videoRequest: null,
    toolNotice: { video: "", ppt: "" },
  };

  const ROUTES = {
    home: {
      nav: "home",
      crumb: "作品库",
      title: "作品库 · 华慕 AI 设计中心",
    },
    tti: {
      nav: "tti",
      crumb: "文生图",
      title: "文生图 · 华慕 AI 设计中心",
    },
    i2v: {
      nav: "i2v",
      crumb: "图生视频",
      title: "图生视频 · 华慕 AI 设计中心",
    },
    ppt: {
      nav: "ppt",
      crumb: "生成 PPT",
      title: "生成 PPT · 华慕 AI 设计中心",
    },
    assets: {
      nav: "assets",
      crumb: "生成资产",
      title: "生成资产 · 华慕 AI 设计中心",
    },
    myproducts: {
      nav: "myproducts",
      crumb: "我的产品",
      title: "我的产品 · 华慕 AI 设计中心",
    },
  };

  const APP_PATHS = new Set([
    "/dashboard",
    "/text-to-image",
    "/image-to-video",
    "/ppt",
    "/assets",
    "/my-products",
  ]);

  function ttiStorageKey() {
    return `hm.tti.${state.user?.username || "guest"}`;
  }

  function saveTTIState() {
    if (!state.user) return;
    try {
      const payload = {
        generation: state.generation || null,
        jobs: state.generationJobs || null,
      };
      if (!payload.generation && !payload.jobs) {
        window.localStorage.removeItem(ttiStorageKey());
      } else {
        window.localStorage.setItem(ttiStorageKey(), JSON.stringify(payload));
      }
    } catch (_) {
      /* storage is optional */
    }
  }

  function restoreTTIState() {
    if (!state.user) return;
    try {
      const raw = window.localStorage.getItem(ttiStorageKey());
      if (!raw) return;
      const data = JSON.parse(raw);
      if (data?.generation && !state.generation) state.generation = data.generation;
      if (data?.jobs && !state.generationJobs) state.generationJobs = data.jobs;
    } catch (_) {
      /* ignore corrupt local state */
    }
  }

  function navigateTo(path) {
    const target = new URL(path, window.location.origin);
    if (target.origin !== window.location.origin) {
      window.location.href = target.href;
      return;
    }
    if (!APP_PATHS.has(target.pathname.replace(/\/+$/, "") || "/dashboard")) {
      window.location.href = target.href;
      return;
    }
    window.history.pushState({}, "", `${target.pathname}${target.search}${target.hash}`);
    if (document.body.classList.contains("nav-open")) closeNav();
    route();
  }

  const ICONS = {
    arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="m13 6 6 6-6 6"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M10 11v6M14 11v6"/><path d="m6 7 1 13h10l1-13"/><path d="M9 7V4h6v3"/></svg>',
    sparkles: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z"/><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v12"/><path d="m7 11 5 5 5-5"/><path d="M5 20h14"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg>',
    image: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9" r="1.6"/><path d="m4 17 5-5 4 4 2-2 5 5"/></svg>',
    video: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/></svg>',
    heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.8 5.6a5.2 5.2 0 0 0-7.4 0L12 7l-1.4-1.4a5.2 5.2 0 0 0-7.4 7.4L12 21l8.8-8a5.2 5.2 0 0 0 0-7.4Z"/></svg>',
    expand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="6.4"/><path d="m16 16 4 4"/><path d="M11 8v6M8 11h6"/></svg>',
    ppt: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/><path d="M8 12V8h3a2 2 0 0 1 0 4H8Z"/></svg>',
  };

  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));

  const option = (value, current) =>
    `<option value="${esc(value)}"${value === current ? " selected" : ""}>${esc(value)}</option>`;

  const dateFmt = new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : dateFmt.format(date);
  }

  function roleLabel(role) {
    return role === "admin" ? "管理员" : "客户";
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      credentials: "same-origin",
      ...options,
    });
    const text = await response.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = {};
    }
    if (!response.ok) {
      if (response.status === 401) {
        window.location.replace("/login");
      }
      const error = new Error(data.detail || "请求失败，请稍后再试。");
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  let toastTimer = 0;
  function showToast(message, tone = "success") {
    const toast = $("toast");
    toast.textContent = message;
    toast.classList.toggle("is-error", tone === "error");
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.classList.remove("is-visible");
    }, 3200);
  }

  function renderUser() {
    const name = state.user?.display_name || state.user?.username || "用户";
    const role = roleLabel(state.user?.role);
    $("side-avatar").textContent = Array.from(name)[0] || "华";
    $("side-name").textContent = name;
    $("side-role").textContent = state.user?.role === "admin"
      ? "作品管理与生成"
      : "浏览与生成";
    document.querySelectorAll("[data-admin-only]").forEach((element) => {
      element.hidden = state.user?.role !== "admin";
    });
    document.querySelectorAll("[data-client-only]").forEach((element) => {
      element.hidden = state.user?.role === "admin";
    });
    if (state.user?.role === "admin") setMyProductsBadge(0);
  }

  function setActiveNav(nav) {
    document.querySelectorAll(".side-link").forEach((link) => {
      const active = link.dataset.nav === nav;
      link.classList.toggle("is-active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
  }

  function setCrumb(text) {
    $("crumb-current").textContent = text;
  }

  function setNavOpen(open) {
    document.body.classList.toggle("nav-open", open);
    $("sidebar-backdrop").hidden = !open;
    $("menu-btn").setAttribute("aria-expanded", open ? "true" : "false");
    if (!open) $("menu-btn").focus({ preventScroll: true });
  }

  function closeNav() {
    document.body.classList.remove("nav-open");
    $("sidebar-backdrop").hidden = true;
    $("menu-btn").setAttribute("aria-expanded", "false");
  }

  function showViewError(error) {
    view.innerHTML = `
      <div class="view-loading view-error">
        <strong>工作台暂时无法载入</strong>
        <span>${esc(error.message || "请稍后刷新页面。")}</span>
        <button class="btn btn-ghost" id="retry-view" type="button">重新载入</button>
      </div>`;
    const retry = $("retry-view");
    if (retry) retry.addEventListener("click", () => route());
  }

  async function loadGallery(force = false) {
    if (state.galleryLoaded && !force) return;
    const data = await api("/api/gallery");
    state.gallery = Array.isArray(data.items) ? data.items : [];
    state.isAdmin = Boolean(data.is_admin);
    state.galleryLoaded = true;
  }

  async function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("无法读取图片。"));
      reader.readAsDataURL(file);
    });
  }

  function validImageFile(file) {
    if (!file) return false;
    const typeOk = ["image/png", "image/jpeg", "image/webp"].includes(file.type);
    const nameOk = /\.(png|jpe?g|webp)$/i.test(file.name || "");
    return typeOk || nameOk;
  }

  let uploadKey = 0;

  function formatFileSize(bytes) {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }

  function defaultTitle(file) {
    const raw = (file.name || "").replace(/\.[^.]+$/, "").trim();
    return (raw || "未命名作品").slice(0, 60);
  }

  function categoryOptions(current) {
    return ["展台设计", "室内设计"]
      .map((item) => `<option value="${esc(item)}"${item === current ? " selected" : ""}>${esc(item)}</option>`)
      .join("");
  }

  function updateUploadButton() {
    const button = $("upload-submit");
    const label = button.querySelector(".btn-label");
    if (!state.uploadBusy) {
      const count = state.uploadItems.length;
      button.disabled = count === 0;
      if (label) label.textContent = count ? `上传 ${count} 张` : "上传作品";
    }
    $("batch-count").textContent = `已选 ${state.uploadItems.length} 张`;
  }

  function renderUploadList() {
    const items = state.uploadItems;
    const toolbar = $("batch-toolbar");
    const list = $("batch-list");
    toolbar.hidden = items.length === 0;
    list.hidden = items.length === 0;
    $("upload-dialog").classList.toggle("has-items", items.length > 0);

    if (!items.length) {
      list.innerHTML = "";
      updateUploadButton();
      return;
    }

    list.innerHTML = items.map((item) => `
      <div class="batch-item">
        <img class="batch-thumb" src="${esc(item.preview)}" alt="">
        <div class="batch-meta">
          <input class="batch-title" data-title="${item.key}" value="${esc(item.title)}" maxlength="60" aria-label="作品名称">
          <span class="batch-filename">${esc(item.file.name)} · ${formatFileSize(item.file.size)}</span>
          <span class="batch-status${item.status === "error" ? " is-error" : ""}">${item.status === "error" ? esc(item.error || "上传失败") : "待上传"}</span>
        </div>
        <select class="batch-cat" data-cat="${item.key}" aria-label="作品分类">${categoryOptions(item.category)}</select>
        <button class="batch-remove" type="button" data-remove="${item.key}" aria-label="移除 ${esc(item.file.name)}">${ICONS.close}</button>
      </div>
    `).join("");

    list.querySelectorAll("[data-title]").forEach((input) => {
      input.addEventListener("input", () => {
        const item = state.uploadItems.find((entry) => entry.key === Number(input.dataset.title));
        if (item) item.title = input.value;
      });
    });

    list.querySelectorAll("[data-cat]").forEach((select) => {
      select.addEventListener("change", () => {
        const item = state.uploadItems.find((entry) => entry.key === Number(select.dataset.cat));
        if (item) item.category = select.value;
      });
    });

    list.querySelectorAll("[data-remove]").forEach((button) => {
      button.addEventListener("click", () => {
        if (state.uploadBusy) return;
        const key = Number(button.dataset.remove);
        state.uploadItems = state.uploadItems.filter((entry) => entry.key !== key);
        renderUploadList();
      });
    });

    updateUploadButton();
  }

  function setUploadBusy(busy, count = 0) {
    state.uploadBusy = busy;
    const button = $("upload-submit");
    const label = button.querySelector(".btn-label");
    button.classList.toggle("is-loading", busy);
    button.disabled = busy || state.uploadItems.length === 0;
    if (label) {
      label.textContent = busy
        ? `正在上传 ${count} 张…`
        : state.uploadItems.length
          ? `上传 ${state.uploadItems.length} 张`
          : "上传作品";
    }
    $("work-files").disabled = busy;
    $("batch-clear").disabled = busy;
    $("batch-category").disabled = busy;
    $("upload-dialog").classList.toggle("is-uploading", busy);
  }

  async function addUploadFiles(fileList) {
    if (state.uploadBusy) return;
    const files = Array.from(fileList || []);
    if (!files.length) return;

    const errorBox = $("upload-error");
    errorBox.textContent = "";
    const issues = [];
    const valid = [];

    files.forEach((file) => {
      if (!validImageFile(file)) {
        issues.push(`${file.name}：格式不支持`);
      } else if (file.size > 12 * 1024 * 1024) {
        issues.push(`${file.name}：超过 12 MB`);
      } else {
        valid.push(file);
      }
    });

    const remaining = 20 - state.uploadItems.length;
    if (remaining <= 0) {
      errorBox.textContent = "一次最多上传 20 张图片。";
      $("work-files").value = "";
      return;
    }
    const accepted = valid.slice(0, remaining);
    if (valid.length > remaining) {
      issues.push(`一次最多 20 张，已保留前 ${remaining} 张`);
    }
    if (!accepted.length) {
      errorBox.textContent = issues.join("；") || "没有可上传的图片。";
      $("work-files").value = "";
      return;
    }

    const category = $("batch-category").value;
    const newItems = [];
    for (const file of accepted) {
      let preview = "";
      try {
        preview = await fileToDataUrl(file);
      } catch (_) {
        /* keep an empty preview; upload can still continue */
      }
      newItems.push({
        key: ++uploadKey,
        file,
        title: defaultTitle(file),
        category,
        preview,
        status: "pending",
        error: "",
      });
    }
    state.uploadItems.push(...newItems);
    renderUploadList();
    if (issues.length) errorBox.textContent = issues.join("；");
    $("work-files").value = "";
  }

  function resetUploadForm() {
    state.uploadItems = [];
    state.uploadBusy = false;
    $("upload-form").reset();
    $("batch-category").value = "展台设计";
    $("upload-error").textContent = "";
    $("batch-list").innerHTML = "";
    $("batch-list").hidden = true;
    $("batch-toolbar").hidden = true;
    $("file-drop").classList.remove("is-dragging");
    $("upload-dialog").classList.remove("is-uploading", "has-items");
    $("work-files").disabled = false;
    $("batch-clear").disabled = false;
    $("batch-category").disabled = false;
    $("upload-submit").classList.remove("is-loading");
    renderUploadList();
  }

  function openUpload() {
    resetUploadForm();
    $("upload-dialog").showModal();
  }

  function openDelete(id) {
    const item = state.gallery.find((entry) => entry.id === id);
    if (!item) return;
    state.pendingDelete = item;
    $("delete-name").textContent = item.title;
    $("delete-error").textContent = "";
    const confirm = $("delete-confirm");
    confirm.disabled = false;
    confirm.textContent = "确认删除";
    $("delete-dialog").showModal();
  }

  async function submitUpload(event) {
    event.preventDefault();
    if (state.uploadBusy) return;

    const items = [...state.uploadItems];
    const errorBox = $("upload-error");
    errorBox.textContent = "";
    if (!items.length) {
      errorBox.textContent = "请先选择要上传的图片。";
      return;
    }

    const formData = new FormData();
    const titles = [];
    const categories = [];
    items.forEach((item) => {
      formData.append("files", item.file, item.file.name);
      titles.push(item.title.trim() || defaultTitle(item.file));
      categories.push(item.category);
    });
    formData.append("titles", JSON.stringify(titles));
    formData.append("categories", JSON.stringify(categories));
    formData.append("default_category", $("batch-category").value);

    setUploadBusy(true, items.length);
    try {
      const response = await fetch("/api/gallery/batch", {
        method: "POST",
        credentials: "same-origin",
        body: formData,
      });
      let data = {};
      try {
        data = await response.json();
      } catch (_) {
        data = {};
      }
      if (!response.ok) {
        throw new Error(data.detail || "批量上传失败，请稍后再试。");
      }

      const uploaded = Array.isArray(data.items) ? data.items.length : 0;
      const errors = Array.isArray(data.errors) ? data.errors : [];

      if (uploaded > 0) {
        await loadGallery(true);
        if (state.route === "home") renderGalleryView();
      }

      if (!errors.length) {
        $("upload-dialog").close();
        showToast(`已上传 ${uploaded} 张作品`);
        return;
      }

      const errorMap = new Map(
        errors.map((entry) => [Number(entry.index), entry.error || "上传失败"]),
      );
      const failed = [];
      state.uploadItems.forEach((item, index) => {
        if (errorMap.has(index)) {
          item.status = "error";
          item.error = errorMap.get(index);
          failed.push(item);
        }
      });
      state.uploadItems = failed;
      renderUploadList();

      const failedNames = errors
        .slice(0, 3)
        .map((entry) => entry.filename)
        .filter(Boolean)
        .join("、");
      errorBox.textContent = `${uploaded} 张上传成功，${errors.length} 张失败${
        failedNames ? `（${failedNames}）` : ""
      }。可修改后重试。`;
      showToast(`${uploaded} 张成功，${errors.length} 张失败`, "error");
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      $("work-files").value = "";
      setUploadBusy(false);
    }
  }

  function resetMediaForm(kind) {
    $(`${kind}-form`).reset();
    $(`${kind}-error`).textContent = "";
    const button = $(`${kind}-submit`);
    button.classList.remove("is-loading");
    button.disabled = false;
    const label = button.querySelector(".btn-label");
    if (label) label.textContent = kind === "video" ? "上传视频" : "上传 PPT";
  }

  function openVideoUpload() {
    resetMediaForm("video");
    $("video-dialog").showModal();
  }

  function openPptUpload() {
    resetMediaForm("ppt");
    $("ppt-dialog").showModal();
  }

  async function submitMediaUpload(event, kind) {
    event.preventDefault();
    const errorBox = $(`${kind}-error`);
    const fileInput = $(`${kind}-file`);
    const posterInput = $(`${kind}-poster`);
    const file = fileInput.files[0];
    errorBox.textContent = "";
    if (!file) {
      errorBox.textContent = kind === "video" ? "请选择视频文件。" : "请选择 PPT 文件。";
      return;
    }
    const category = $(`${kind}-category`).value;
    if (!category) {
      errorBox.textContent = "请选择设计分类。";
      $(`${kind}-category`).focus();
      return;
    }
    const button = $(`${kind}-submit`);
    const label = button.querySelector(".btn-label");
    button.classList.add("is-loading");
    button.disabled = true;
    if (label) label.textContent = kind === "video" ? "上传中…" : "上传中…";
    const formData = new FormData();
    formData.append("file", file, file.name);
    if (posterInput.files[0]) formData.append("poster", posterInput.files[0], posterInput.files[0].name);
    formData.append("title", $(`${kind}-title`).value.trim());
    formData.append("category", category);
    try {
      await api(`/api/gallery/${kind}`, { method: "POST", body: formData });
      $(`${kind}-dialog`).close();
      showToast(kind === "video" ? "视频已上传" : "PPT 已上传");
      await loadGallery(true);
      state.filter = kind === "video" ? "视频" : "PPT";
      renderGalleryView();
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.classList.remove("is-loading");
      button.disabled = false;
      if (label) label.textContent = kind === "video" ? "上传视频" : "上传 PPT";
    }
  }

  async function confirmDelete() {
    const item = state.pendingDelete;
    if (!item) return;
    const button = $("delete-confirm");
    const errorBox = $("delete-error");
    errorBox.textContent = "";
    button.disabled = true;
    button.textContent = "删除中…";

    try {
      await api(`/api/gallery/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      state.pendingDelete = null;
      $("delete-dialog").close();
      showToast("作品已删除");
      await loadGallery(true);
      renderGalleryView();
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = "确认删除";
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Gallery view                                                           */
  /* ---------------------------------------------------------------------- */

  function mediaLabel(type) {
    return { image: "图片", video: "视频", ppt: "PPT" }[type] || "图片";
  }

  function workCard(item) {
    const mediaType = item.media_type || "image";
    const isImage = mediaType === "image";
    const isVideo = mediaType === "video";
    const canDelete = state.isAdmin
      ? `<button class="work-del" type="button" data-delete="${esc(item.id)}" aria-label="删除 ${esc(item.title)}">${ICONS.trash}</button>`
      : "";
    const metaParts = [
      isImage ? "" : item.category,
      item.created_by,
      formatDate(item.created_at),
    ].filter(Boolean);
    const meta = metaParts.join(" · ");
    const liked = Boolean(item.liked);
    const likeCount = Number(item.like_count || 0);
    const generationCount = Number(item.generation_count || 0);
    const rank = Number(item.rank || 0);
    const poster = item.poster_url || "";
    const fallback = isVideo ? ICONS.video : ICONS.ppt;
    const mediaVisual = poster
      ? `<img src="${esc(poster)}" alt="${esc(item.title)}" loading="lazy" decoding="async">`
      : isImage && item.image_url
        ? `<img src="${esc(item.image_url)}" alt="${esc(item.title)}" loading="lazy" decoding="async">`
        : `<span class="media-fallback">${fallback}</span>`;

    let trigger = "";
    if (isImage) {
      trigger = `<button class="work-zoom" type="button" data-zoom="${esc(item.id)}" aria-label="放大查看 ${esc(item.title)}"><span class="work-zoom-icon">${ICONS.expand}</span></button>`;
    } else if (isVideo) {
      trigger = `<button class="work-zoom" type="button" data-play="${esc(item.id)}" aria-label="播放视频 ${esc(item.title)}"><span class="work-zoom-icon">${ICONS.video}</span></button>`;
    } else {
      trigger = `<a class="work-zoom" href="${esc(item.ppt_url)}" download aria-label="下载 PPT ${esc(item.title)}"><span class="work-zoom-icon">${ICONS.download}</span></a>`;
    }

    let cta = "";
    if (isImage) {
      cta = `<a class="work-cta" href="/text-to-image?ref=${encodeURIComponent(item.id)}">按此类型设计 ${ICONS.arrow}</a>`;
    } else if (isVideo) {
      cta = `<button class="work-cta" type="button" data-play="${esc(item.id)}">播放视频 ${ICONS.video}</button>`;
    } else {
      cta = `<a class="work-cta" href="${esc(item.ppt_url)}" download>下载 PPT ${ICONS.download}</a>`;
    }

    return `
      <article class="work work--${esc(mediaType)}">
        <div class="work-media">
          ${mediaVisual}
          ${trigger}
          <span class="work-cat">${esc(isImage ? item.category : mediaLabel(mediaType))}</span>
          ${canDelete}
        </div>
        <div class="work-body">
          <div class="work-heading">
            <h3 class="work-title">${esc(item.title)}</h3>
            ${rank ? `<span class="work-rank${rank <= 3 ? " is-top" : ""}" title="整体排名：按生成次数，其次爱心数">NO.${rank}</span>` : ""}
          </div>
          ${meta ? `<p class="work-meta">${esc(meta)}</p>` : ""}
          <div class="work-stats">
            <button class="like-btn${liked ? " is-liked" : ""}" type="button" data-like="${esc(item.id)}" aria-pressed="${liked}" aria-label="${liked ? "取消喜欢" : "喜欢"} ${esc(item.title)}">
              ${ICONS.heart}
              <span>${likeCount}</span>
            </button>
            ${isImage ? `<span class="gen-stat" title="使用这张图生成的次数">${ICONS.sparkles}<span>${generationCount}</span><em>生成</em></span>` : `<span class="media-kind">${mediaLabel(mediaType)}</span>`}
          </div>
          ${cta}
        </div>
      </article>`;
  }

  function galleryEmpty() {
    if (!state.gallery.length) {
      return `
        <div class="gallery-empty">
          ${ICONS.image}
          <h2>作品库还是空的</h2>
          <p>${state.isAdmin ? "上传第一张展台或室内设计作品，让客户从这里开始选择。" : "管理员上传作品后，会在这里展示。"}</p>
          ${state.isAdmin ? `<button class="btn btn-primary" type="button" id="empty-upload">${ICONS.upload} 上传作品</button>` : ""}
        </div>`;
    }
    return `
      <div class="gallery-empty">
        ${ICONS.image}
        <h2>这个分类还没有作品</h2>
        <p>切换到全部，看看其他设计作品。</p>
        <button class="btn btn-ghost" type="button" id="empty-all">查看全部</button>
      </div>`;
  }

  async function toggleLike(id, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const data = await api(`/api/gallery/${encodeURIComponent(id)}/like`, {
        method: "POST",
      });
      state.gallery = Array.isArray(data.items) ? data.items : state.gallery;
      if (typeof data.is_admin === "boolean") state.isAdmin = data.is_admin;
      renderGalleryView();
      const next = document.querySelector(`[data-like="${id}"]`);
      if (next) next.focus({ preventScroll: true });
      showToast(data.liked ? "已喜欢这件作品" : "已取消喜欢");
    } catch (error) {
      showToast(error.message, "error");
      button.disabled = false;
    }
  }

  function renderGalleryView() {
    let filtered;
    if (state.filter === "全部") filtered = state.gallery;
    else if (state.filter === "视频") filtered = state.gallery.filter((item) => (item.media_type || "image") === "video");
    else if (state.filter === "PPT") filtered = state.gallery.filter((item) => (item.media_type || "image") === "ppt");
    else filtered = state.gallery.filter((item) => item.category === state.filter);
    state.visibleWorks = filtered;
    const count = `${filtered.length} / ${state.gallery.length} 件作品`;
    const filters = ["全部", "展台设计", "室内设计", "视频", "PPT"]
      .map((name) => `<button class="filter${state.filter === name ? " is-active" : ""}" type="button" data-filter="${esc(name)}">${esc(name)}</button>`)
      .join("");
    const uploadButtons = state.isAdmin
      ? `<button class="btn btn-primary" type="button" id="open-upload">${ICONS.upload} 上传图片</button>
         <button class="btn btn-ghost" type="button" id="open-video-upload">${ICONS.video} 上传视频</button>
         <button class="btn btn-ghost" type="button" id="open-ppt-upload">${ICONS.ppt} 上传 PPT</button>`
      : "";

    view.innerHTML = `
      <section class="page-head">
        <div>
          <p class="eyebrow">GALLERY / 作品库</p>
          <h1>展台与空间设计</h1>
          <p class="page-lead">从图片、视频和设计提案中选择灵感，或直接进入文生图按条件生成。</p>
        </div>
        <div class="head-actions">
          ${uploadButtons}
          <a class="btn btn-ghost" href="/text-to-image">直接生成 ${ICONS.arrow}</a>
        </div>
      </section>
      <div class="filter-bar">
        <div class="filters" role="tablist" aria-label="作品分类">${filters}</div>
        <span class="gallery-count">${count}</span>
      </div>
      ${filtered.length ? `<section class="works">${filtered.map(workCard).join("")}</section>` : galleryEmpty()}
    `;

    ["open-upload", "empty-upload"].forEach((id) => {
      const button = $(id);
      if (button) button.addEventListener("click", openUpload);
    });
    const videoUpload = $("open-video-upload");
    if (videoUpload) videoUpload.addEventListener("click", openVideoUpload);
    const pptUpload = $("open-ppt-upload");
    if (pptUpload) pptUpload.addEventListener("click", openPptUpload);

    document.querySelectorAll("[data-filter]").forEach((button) => {
      button.addEventListener("click", () => {
        state.filter = button.dataset.filter;
        renderGalleryView();
      });
    });

    const emptyAll = $("empty-all");
    if (emptyAll) {
      emptyAll.addEventListener("click", () => {
        state.filter = "全部";
        renderGalleryView();
      });
    }

    document.querySelectorAll("[data-delete]").forEach((button) => {
      button.addEventListener("click", () => openDelete(button.dataset.delete));
    });

    document.querySelectorAll("[data-like]").forEach((button) => {
      button.addEventListener("click", () => toggleLike(button.dataset.like, button));
    });

    const openWork = (id, trigger) => {
      const lightboxItems = state.visibleWorks.filter((item) => ["image", "video"].includes(item.media_type || "image"));
      const index = lightboxItems.findIndex((item) => item.id === id);
      if (index < 0) return;
      openLightbox(lightboxItems.map(gallerySlide), index, trigger);
    };
    document.querySelectorAll("[data-zoom], [data-play]").forEach((button) => {
      if (button.classList.contains("work-cta")) {
        button.addEventListener("click", () => openWork(button.dataset.play, button));
      } else {
        button.addEventListener("click", () => openWork(button.dataset.zoom || button.dataset.play, button));
      }
    });
  }

  async function renderGallery() {
    view.innerHTML = '<div class="view-loading"><span class="spinner" aria-hidden="true"></span>正在载入作品库…</div>';
    try {
      await loadGallery();
      renderGalleryView();
    } catch (error) {
      if (error.status !== 401) showViewError(error);
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Image picker + standalone video / PPT tools                            */
  /* ---------------------------------------------------------------------- */

  function toolSource(target) {
    return target === "video" ? state.videoSource : state.pptSource;
  }

  function setToolSource(target, asset) {
    if (target === "video") state.videoSource = asset;
    else state.pptSource = asset;
  }

  function toolPage(target) {
    const isVideo = target === "video";
    const source = toolSource(target);
    const title = isVideo ? "从图片生成第一视角视频" : "从图片生成设计提案 PPT";
    const eyebrow = isVideo ? "IMAGE TO VIDEO / 图生视频" : "PRESENTATION / 生成 PPT";
    const lead = isVideo
      ? "选择一张已生成图片，生成第一视角空间漫游视频；后台会同时自动生成设计提案 PPT。"
      : "选择一张已生成图片，自动生成包含设计理念、材料、报价和施工计划的设计提案 PPT。";
    const notice = state.toolNotice[target] || "";
    const libraryPath = state.isAdmin ? "/assets" : "/my-products";
    const libraryLabel = state.isAdmin ? "生成资产" : "我的产品";
    const image = source
      ? `<img src="${esc(source.file_url)}" alt="${esc(source.title)}" loading="lazy">`
      : `<span class="tool-empty-icon">${ICONS.image}</span>`;
    const sourceMeta = source
      ? `<strong>${esc(source.title)}</strong><span>${esc(source.category)} · ${esc(formatDate(source.created_at))}</span>`
      : "<strong>还没有选择图片</strong><span>从我的产品中选择，或手动上传一张图片</span>";
    const generateAction = isVideo
      ? `<button class="btn btn-primary" type="button" id="tool-generate"${source ? "" : " disabled"}>${ICONS.video}<span class="btn-label">生成视频 + PPT</span></button>`
      : `<button class="btn btn-primary" type="button" id="tool-generate"${source ? "" : " disabled"}>${ICONS.ppt}<span class="btn-label">生成设计提案 PPT</span></button>`;
    view.innerHTML = `
      <section class="page-head">
        <div>
          <p class="eyebrow">${eyebrow}</p>
          <h1>${title}</h1>
          <p class="page-lead">${lead}</p>
        </div>
        <div class="head-actions"><a class="btn btn-ghost" href="${libraryPath}">打开${libraryLabel} ${ICONS.arrow}</a></div>
      </section>
      <div class="tool-layout">
        <section class="tool-card">
          <div class="tool-preview${source ? "" : " is-empty"}">${image}</div>
          <div class="tool-source-meta">${sourceMeta}</div>
          <button class="btn btn-ghost" type="button" id="tool-add">${ICONS.image} ${source ? "更换图片" : "添加图片"}</button>
        </section>
        <section class="tool-guide">
          <p class="eyebrow">WORKFLOW</p>
          <h2>${isVideo ? "先有图，再让空间动起来" : "先有图，再形成提案"}</h2>
          <ol>
            <li><b>添加图片</b><span>优先从「${libraryLabel}」选择已生成图片，找不到再手动上传。</span></li>
            <li><b>${isVideo ? "生成漫游视频" : "生成 PPT"}</b><span>${isVideo ? "第一视角缓慢走一圈，无水印；确认后后台生成视频并自动生成 PPT。" : "读取图片与设计参数，DeepSeek 生成内容后排版为 .pptx。"}</span></li>
            <li><b>完成后查看</b><span>图片、视频、PPT 会进入${libraryLabel}；客户端生成完成会收到未读气泡。</span></li>
          </ol>
          <div class="tool-actions">${generateAction}</div>
          ${notice ? `<p class="tool-notice">${esc(notice)}</p>` : ""}
        </section>
      </div>`;
    const add = $("tool-add");
    if (add) add.addEventListener("click", () => openImagePicker(target));
    const generate = $("tool-generate");
    if (generate) {
      generate.addEventListener("click", () => {
        if (!source) return;
        if (isVideo) openToolVideoConfirm();
        else generatePptFromTool();
      });
    }
  }

  function renderVideoTool() {
    toolPage("video");
  }

  function renderPptTool() {
    toolPage("ppt");
  }

  async function renderPickerImages(assets, isAdmin) {
    const title = $("picker-source-title");
    if (title) title.textContent = isAdmin ? "从生成资产选择" : "从我的产品选择";
    const grid = $("picker-products");
    if (!grid) return;
    if (!assets.length) {
      grid.innerHTML = `<div class="picker-empty">暂时没有可选图片，可在下方手动上传。</div>`;
      return;
    }
    grid.innerHTML = assets.map((asset) => `
      <button class="picker-image" type="button" data-picker-image="${esc(asset.id)}">
        <img src="${esc(asset.file_url)}" alt="${esc(asset.title)}" loading="lazy">
        <span>${esc(asset.title)}</span>
        <small>${esc(asset.category)}</small>
      </button>`).join("");
    grid.querySelectorAll("[data-picker-image]").forEach((button) => {
      button.addEventListener("click", () => {
        const asset = assets.find((item) => item.id === button.dataset.pickerImage);
        if (asset) choosePickerImage(asset);
      });
    });
  }

  async function openImagePicker(target) {
    state.pickerTarget = target;
    $("picker-error").textContent = "";
    $("picker-upload-form").reset();
    $("image-picker-dialog").showModal();
    $("picker-products").innerHTML = '<div class="picker-empty">正在读取可选图片…</div>';
    try {
      const data = await api("/api/selectable-images");
      await renderPickerImages(data.items || [], Boolean(data.is_admin));
    } catch (error) {
      $("picker-products").innerHTML = `<div class="picker-empty">${esc(error.message)}</div>`;
    }
  }

  function choosePickerImage(asset) {
    setToolSource(state.pickerTarget, asset);
    $("image-picker-dialog").close();
    if (state.pickerTarget === "video") renderVideoTool();
    else renderPptTool();
  }

  async function submitPickerUpload(event) {
    event.preventDefault();
    const errorBox = $("picker-error");
    const file = $("picker-file").files[0];
    const category = $("picker-category").value;
    errorBox.textContent = "";
    if (!file) {
      errorBox.textContent = "请选择一张图片。";
      return;
    }
    if (!category) {
      errorBox.textContent = "请选择设计分类。";
      $("picker-category").focus();
      return;
    }
    const button = $("picker-upload-submit");
    const label = button.querySelector(".btn-label");
    button.classList.add("is-loading");
    button.disabled = true;
    if (label) label.textContent = "上传中…";
    const formData = new FormData();
    formData.append("file", file, file.name);
    formData.append("title", $("picker-title").value.trim());
    formData.append("category", category);
    try {
      const data = await api("/api/select-images/upload", { method: "POST", body: formData });
      choosePickerImage(data.asset);
      showToast("图片已上传并选中");
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.classList.remove("is-loading");
      button.disabled = false;
      if (label) label.textContent = "上传并选择";
    }
  }

  async function generatePptFromTool() {
    if (!state.pptSource) return;
    const button = $("tool-generate");
    const label = button.querySelector(".btn-label");
    button.disabled = true;
    if (label) label.textContent = "创建任务中…";
    try {
      await api("/api/generate/ppt", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image_asset_id: state.pptSource.id }),
      });
      state.toolNotice.ppt = "PPT 任务已提交，完成后会出现在" + (state.isAdmin ? "「生成资产」。" : "「我的产品」。");
      renderPptTool();
      showToast(state.isAdmin ? "PPT 任务已提交，可在生成资产查看" : "PPT 任务已提交，完成后会出现在我的产品");
      if (!state.isAdmin) refreshMyProductsBadge();
    } catch (error) {
      showToast(error.message, "error");
      button.disabled = false;
      if (label) label.textContent = "生成设计提案 PPT";
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Client my products                                                     */
  /* ---------------------------------------------------------------------- */

  function setMyProductsBadge(count) {
    const badge = $("my-products-badge");
    if (!badge) return;
    const number = Number(count) || 0;
    if (!state.user || state.user.role === "admin" || number <= 0) {
      badge.hidden = true;
      badge.textContent = "0";
      return;
    }
    badge.textContent = number > 99 ? "99+" : String(number);
    badge.hidden = false;
  }

  async function refreshMyProductsBadge() {
    if (!state.user || state.user.role === "admin") {
      setMyProductsBadge(0);
      return;
    }
    try {
      const data = await api("/api/my-products/unread");
      setMyProductsBadge(data.count);
    } catch (_) {
      /* badge is optional */
    }
  }

  function startMyProductsBadgePoll() {
    window.clearInterval(state.badgeTimer);
    if (!state.user || state.user.role === "admin") {
      setMyProductsBadge(0);
      return;
    }
    refreshMyProductsBadge();
    state.badgeTimer = window.setInterval(refreshMyProductsBadge, 15000);
  }

  function myProductCard(asset) {
    const kind = asset.kind;
    const kindLabel = assetKindLabel(kind);
    const previewUrl = asset.poster_url || (kind === "image" ? asset.file_url : "");
    const fallback = kind === "video" ? ICONS.video : kind === "ppt" ? ICONS.ppt : ICONS.image;
    const visual = previewUrl
      ? `<img src="${esc(previewUrl)}" alt="${esc(asset.title)}" loading="lazy" decoding="async">`
      : `<span class="media-fallback">${fallback}</span>`;
    let action = "";
    if (kind === "ppt") {
      action = `<a class="btn btn-small btn-ghost" href="${esc(asset.download_url)}" download>下载 PPT</a>`;
    } else {
      action = `<button class="btn btn-small btn-ghost" type="button" data-product-view="${esc(asset.id)}">${kind === "video" ? "播放视频" : "查看大图"}</button>`;
    }
    return `
      <article class="asset-card my-product-card">
        <div class="asset-media">
          ${visual}
          <span class="asset-kind">${esc(kindLabel)}</span>
          <span class="job-status is-completed">已完成</span>
        </div>
        <div class="asset-body">
          <div class="work-heading">
            <h3 class="asset-title">${esc(asset.title)}</h3>
            <span class="work-rank">${esc(asset.category)}</span>
          </div>
          <p class="work-meta">${esc(formatDate(asset.created_at))}</p>
          <div class="asset-actions">${action}</div>
        </div>
      </article>`;
  }

  function renderMyProductsView() {
    const filtered = state.myProductFilter === "全部"
      ? state.myProducts
      : state.myProducts.filter((asset) => asset.kind === ({
          图片: "image",
          视频: "video",
          PPT: "ppt",
        }[state.myProductFilter] || ""));
    const filters = ["全部", "图片", "视频", "PPT"]
      .map((name) => `<button class="filter${state.myProductFilter === name ? " is-active" : ""}" type="button" data-product-filter="${esc(name)}">${esc(name)}</button>`)
      .join("");
    view.innerHTML = `
      <section class="page-head">
        <div>
          <p class="eyebrow">MY PRODUCTS / 我的产品</p>
          <h1>我的生成内容</h1>
          <p class="page-lead">这里只展示你自己生成完成的图片、视频和 PPT；内容由管理员统一归档，客户端不可编辑或发布。</p>
        </div>
        <div class="head-actions"><span class="asset-total">${filtered.length} / ${state.myProducts.length} 项产品</span></div>
      </section>
      <div class="filter-bar">
        <div class="filters" role="tablist" aria-label="我的产品分类">${filters}</div>
        <span class="gallery-count">生成完成后自动出现在这里</span>
      </div>
      ${filtered.length
        ? `<section class="assets-grid">${filtered.map(myProductCard).join("")}</section>`
        : `<div class="gallery-empty">${ICONS.image}<h2>还没有生成产品</h2><p>从文生图或生成视频开始，完成后会自动出现在这里。</p></div>`}
    `;
    document.querySelectorAll("[data-product-filter]").forEach((button) => {
      button.addEventListener("click", () => {
        state.myProductFilter = button.dataset.productFilter;
        renderMyProductsView();
      });
    });
    document.querySelectorAll("[data-product-view]").forEach((button) => {
      button.addEventListener("click", () => {
        const asset = state.myProducts.find((item) => item.id === button.dataset.productView);
        if (!asset || asset.kind === "ppt") return;
        openLightbox([{
          kind: asset.kind === "video" ? "video" : "image",
          src: asset.file_url,
          poster: asset.poster_url,
          title: asset.title,
          meta: `${assetKindLabel(asset.kind)} · ${asset.category}`,
          downloadName: `华慕${assetKindLabel(asset.kind)}-${asset.id}`,
        }], 0, button);
      });
    });
  }

  async function renderMyProducts() {
    if (state.isAdmin) {
      window.location.replace("/assets");
      return;
    }
    view.innerHTML = '<div class="view-loading"><span class="spinner" aria-hidden="true"></span>正在载入我的产品…</div>';
    try {
      const data = await api("/api/my-products");
      state.myProducts = Array.isArray(data.items) ? data.items : [];
      renderMyProductsView();
      try {
        await api("/api/my-products/read", { method: "POST" });
        setMyProductsBadge(0);
      } catch (_) {
        /* the page is still usable if marking read fails */
      }
    } catch (error) {
      if (error.status !== 401) showViewError(error);
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Generated asset center                                                  */
  /* ---------------------------------------------------------------------- */

  async function loadAssets(force = false) {
    if (state.assetsLoaded && !force) return;
    const data = await api("/api/assets");
    state.assets = Array.isArray(data.items) ? data.items : [];
    state.assetsLoaded = true;
  }

  function assetKindLabel(kind) {
    return { image: "图片", video: "视频", ppt: "PPT" }[kind] || kind;
  }

  function assetFiltered() {
    if (state.assetFilter === "全部") return state.assets;
    if (state.assetFilter === "视频") return state.assets.filter((item) => item.kind === "video");
    if (state.assetFilter === "PPT") return state.assets.filter((item) => item.kind === "ppt");
    return state.assets.filter((item) => item.category === state.assetFilter);
  }

  function assetCard(asset) {
    const kind = asset.kind;
    const status = asset.status;
    const previewUrl = asset.poster_url || (kind === "image" ? asset.file_url : "");
    const fallback = kind === "video" ? ICONS.video : kind === "ppt" ? ICONS.ppt : ICONS.image;
    const visual = previewUrl
      ? `<img src="${esc(previewUrl)}" alt="${esc(asset.title)}" loading="lazy" decoding="async">`
      : `<span class="media-fallback">${fallback}</span>`;
    const canPreview = status === "completed" && kind !== "ppt";
    const canPublish = status === "completed" && !asset.published;
    const actions = [];
    if (canPreview) {
      actions.push(`<button class="btn btn-small btn-ghost" type="button" data-asset-preview="${esc(asset.id)}">${kind === "video" ? "播放" : "查看大图"}</button>`);
    }
    if (status === "completed" && kind === "ppt") {
      actions.push(`<a class="btn btn-small btn-ghost" href="${esc(asset.download_url)}" download>下载 PPT</a>`);
    }
    if (canPublish) {
      const publishLabel = kind === "video" ? "加入视频作品库" : kind === "ppt" ? "加入 PPT 作品库" : "加入图片作品库";
      actions.push(`<button class="btn btn-small btn-primary" type="button" data-asset-publish="${esc(asset.id)}">${esc(publishLabel)}</button>`);
    } else if (asset.published) {
      actions.push(`<span class="job-status is-completed">已在作品库</span>`);
    }
    const selected = state.selectedAssets.includes(asset.id);
    return `
      <article class="asset-card${selected ? " is-selected" : ""}">
        <div class="asset-media">
          ${visual}
          <label class="asset-check" aria-label="选择 ${esc(asset.title)}">
            <input type="checkbox" data-asset-check="${esc(asset.id)}"${selected ? " checked" : ""}>
          </label>
          <button class="asset-delete" type="button" data-asset-delete="${esc(asset.id)}" aria-label="删除 ${esc(asset.title)}">${ICONS.trash}</button>
          <span class="asset-kind">${esc(assetKindLabel(kind))}</span>
          <span class="job-status is-${esc(status)}">${esc(jobStatusText(status))}</span>
        </div>
        <div class="asset-body">
          <div class="work-heading">
            <h3 class="asset-title">${esc(asset.title)}</h3>
            <span class="work-rank">${esc(asset.category)}</span>
          </div>
          <p class="work-meta">${esc(asset.owner_display || asset.owner)} · ${esc(formatDate(asset.created_at))}</p>
          ${asset.error ? `<p class="asset-error">${esc(asset.error)}</p>` : ""}
          <div class="asset-actions">${actions.join("")}</div>
        </div>
      </article>`;
  }

  function updateAssetSelectionUI() {
    const count = $("asset-selected-count");
    if (count) count.textContent = String(state.selectedAssets.length);
    const publish = $("asset-batch-publish");
    if (publish) publish.disabled = state.selectedAssets.length === 0;
    const remove = $("asset-batch-delete");
    if (remove) remove.disabled = state.selectedAssets.length === 0;
    const selectAll = $("asset-select-all");
    if (selectAll) {
      const filtered = assetFiltered();
      selectAll.checked = filtered.length > 0 && filtered.every((asset) => state.selectedAssets.includes(asset.id));
      selectAll.indeterminate = filtered.some((asset) => state.selectedAssets.includes(asset.id)) && !selectAll.checked;
    }
  }

  function renderAssetsView() {
    const filtered = assetFiltered();
    const filters = ["全部", "展台设计", "室内设计", "视频", "PPT"]
      .map((name) => `<button class="filter${state.assetFilter === name ? " is-active" : ""}" type="button" data-asset-filter="${esc(name)}">${esc(name)}</button>`)
      .join("");
    view.innerHTML = `
      <section class="page-head">
        <div>
          <p class="eyebrow">GENERATED ASSETS / 生成资产</p>
          <h1>所有生成内容</h1>
          <p class="page-lead">客户与管理员生成的图片、第一视角视频和自动 PPT 都会汇总到这里，可选择加入作品库。</p>
        </div>
        <div class="head-actions">
          <span class="asset-total">${filtered.length} / ${state.assets.length} 项资产</span>
        </div>
      </section>
      <div class="filter-bar">
        <div class="filters" role="tablist" aria-label="生成资产分类">${filters}</div>
        <span class="gallery-count">生成后自动归档</span>
      </div>
      ${state.assets.length ? `
        <div class="asset-batch-bar">
          <label class="asset-select-all"><input type="checkbox" id="asset-select-all"> 全选当前</label>
          <span class="asset-selected-count">已选 <b id="asset-selected-count">${state.selectedAssets.length}</b> 项</span>
          <div class="asset-batch-actions">
            <button class="btn btn-small btn-ghost" type="button" id="asset-batch-publish"${state.selectedAssets.length ? "" : " disabled"}>批量加入作品库</button>
            <button class="btn btn-small btn-ghost" type="button" id="asset-batch-delete"${state.selectedAssets.length ? "" : " disabled"}>批量删除</button>
          </div>
        </div>` : ""}
      ${filtered.length ? `<section class="assets-grid">${filtered.map(assetCard).join("")}</section>` : `<div class="gallery-empty">${ICONS.image}<h2>还没有生成资产</h2><p>用户从文生图生成图片后，会自动出现在这里。</p></div>`}
    `;

    const selectAll = $("asset-select-all");
    if (selectAll) {
      selectAll.addEventListener("change", () => {
        const ids = filtered.map((asset) => asset.id);
        if (selectAll.checked) {
          state.selectedAssets = [...new Set([...state.selectedAssets, ...ids])];
        } else {
          state.selectedAssets = state.selectedAssets.filter((id) => !ids.includes(id));
        }
        document.querySelectorAll("[data-asset-check]").forEach((input) => {
          input.checked = state.selectedAssets.includes(input.dataset.assetCheck);
          input.closest(".asset-card")?.classList.toggle("is-selected", input.checked);
        });
        updateAssetSelectionUI();
      });
      updateAssetSelectionUI();
    }
    document.querySelectorAll("[data-asset-check]").forEach((input) => {
      input.addEventListener("change", () => {
        const id = input.dataset.assetCheck;
        if (input.checked) {
          if (!state.selectedAssets.includes(id)) state.selectedAssets.push(id);
        } else {
          state.selectedAssets = state.selectedAssets.filter((value) => value !== id);
        }
        input.closest(".asset-card")?.classList.toggle("is-selected", input.checked);
        updateAssetSelectionUI();
      });
    });
    const batchPublish = $("asset-batch-publish");
    if (batchPublish) batchPublish.addEventListener("click", openBatchPublish);
    const batchDelete = $("asset-batch-delete");
    if (batchDelete) batchDelete.addEventListener("click", () => openAssetDelete(state.selectedAssets));
    document.querySelectorAll("[data-asset-delete]").forEach((button) => {
      button.addEventListener("click", () => openAssetDelete([button.dataset.assetDelete]));
    });

    document.querySelectorAll("[data-asset-filter]").forEach((button) => {
      button.addEventListener("click", () => {
        state.assetFilter = button.dataset.assetFilter;
        renderAssetsView();
      });
    });
    document.querySelectorAll("[data-asset-preview]").forEach((button) => {
      button.addEventListener("click", () => {
        const asset = state.assets.find((item) => item.id === button.dataset.assetPreview);
        if (!asset) return;
        openLightbox([{
          kind: asset.kind === "video" ? "video" : "image",
          src: asset.file_url,
          poster: asset.poster_url,
          title: asset.title,
          meta: `${assetKindLabel(asset.kind)} · ${asset.category} · ${asset.owner_display || asset.owner}`,
          downloadName: `华慕${assetKindLabel(asset.kind)}-${asset.id}`,
        }], 0, button);
      });
    });
    document.querySelectorAll("[data-asset-publish]").forEach((button) => {
      button.addEventListener("click", () => {
        const asset = state.assets.find((item) => item.id === button.dataset.assetPublish);
        if (asset) openPublish(asset);
      });
    });
  }

  async function renderAssets() {
    if (!state.isAdmin) {
      window.location.replace("/dashboard");
      return;
    }
    view.innerHTML = '<div class="view-loading"><span class="spinner" aria-hidden="true"></span>正在载入生成资产…</div>';
    try {
      await loadAssets(true);
      renderAssetsView();
    } catch (error) {
      if (error.status !== 401) showViewError(error);
    }
  }

  function openAssetDelete(ids) {
    const unique = [...new Set(ids.filter(Boolean))];
    if (!unique.length) return;
    state.pendingAssetDeleteIds = unique;
    const first = state.assets.find((asset) => asset.id === unique[0]);
    $("asset-delete-copy").textContent = unique.length === 1
      ? `确认删除「${first?.title || "该生成资产"}」？`
      : `确认删除选中的 ${unique.length} 项生成资产？`;
    $("asset-delete-error").textContent = "";
    $("asset-delete-dialog").showModal();
  }

  async function submitAssetDelete() {
    const ids = state.pendingAssetDeleteIds;
    if (!ids.length) return;
    const button = $("asset-delete-confirm");
    const errorBox = $("asset-delete-error");
    errorBox.textContent = "";
    button.disabled = true;
    button.textContent = "删除中…";
    try {
      let data;
      if (ids.length === 1) {
        data = await api(`/api/assets/${ids[0]}`, { method: "DELETE" });
      } else {
        data = await api("/api/assets/batch-delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ids }),
        });
      }
      $("asset-delete-dialog").close();
      state.pendingAssetDeleteIds = [];
      state.selectedAssets = state.selectedAssets.filter((id) => !ids.includes(id));
      await Promise.all([loadAssets(true), loadGallery(true)]);
      renderAssetsView();
      const errors = data.errors || [];
      showToast(errors.length ? `已删除 ${ids.length - errors.length} 项，${errors.length} 项失败` : `已删除 ${ids.length} 项生成资产`, errors.length ? "error" : "success");
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = "确认删除";
    }
  }

  function openBatchPublish() {
    if (!state.selectedAssets.length) return;
    $("batch-publish-copy").textContent = `将选中的 ${state.selectedAssets.length} 项按各自名称、媒体类型和设计分类加入作品库。`;
    $("batch-publish-error").textContent = "";
    $("batch-publish-dialog").showModal();
  }

  async function submitBatchPublish() {
    if (!state.selectedAssets.length) return;
    const button = $("batch-publish-confirm");
    const errorBox = $("batch-publish-error");
    errorBox.textContent = "";
    button.disabled = true;
    button.textContent = "加入中…";
    try {
      const data = await api("/api/assets/batch-publish", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ids: state.selectedAssets,
        }),
      });
      const published = Array.isArray(data.items) ? data.items.length : 0;
      const skipped = Array.isArray(data.skipped) ? data.skipped.length : 0;
      const errors = Array.isArray(data.errors) ? data.errors : [];
      if (errors.length && !published && !skipped) {
        errorBox.textContent = errors[0].error || "批量加入失败。";
        return;
      }
      $("batch-publish-dialog").close();
      state.selectedAssets = [];
      await Promise.all([loadAssets(true), loadGallery(true)]);
      renderAssetsView();
      showToast(`已加入 ${published} 项作品并从生成资产移除${skipped ? `，跳过 ${skipped} 项已发布` : ""}${errors.length ? `，${errors.length} 项失败` : ""}`, errors.length ? "error" : "success");
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = "批量加入";
    }
  }

  function openPublish(asset) {
    state.pendingAsset = asset;
    const kindLabel = assetKindLabel(asset.kind);
    $("publish-dialog-title").textContent = `加入作品库 · ${kindLabel}`;
    $("publish-kind").textContent = kindLabel;
    $("publish-title").value = asset.title || "";
    $("publish-error").textContent = "";
    const label = $("publish-submit").querySelector(".btn-label");
    if (label) label.textContent = `加入${kindLabel}作品库`;
    $("publish-dialog").showModal();
  }

  async function submitPublish(event) {
    event.preventDefault();
    const asset = state.pendingAsset;
    if (!asset) return;
    const button = $("publish-submit");
    const label = button.querySelector(".btn-label");
    const errorBox = $("publish-error");
    errorBox.textContent = "";
    button.classList.add("is-loading");
    button.disabled = true;
    if (label) label.textContent = "加入中…";
    try {
      const data = await api(`/api/assets/${asset.id}/publish`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("publish-title").value.trim(),
        }),
      });
      $("publish-dialog").close();
      state.pendingAsset = null;
      await Promise.all([loadAssets(true), loadGallery(true)]);
      renderAssetsView();
      const kindLabel = assetKindLabel(asset.kind);
      showToast(data.already ? "该资产已经在作品库" : `已作为${kindLabel}作品加入作品库，并已从生成资产移除`);
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.classList.remove("is-loading");
      button.disabled = false;
      const pending = state.pendingAsset;
      if (label) label.textContent = pending ? `加入${assetKindLabel(pending.kind)}作品库` : "加入作品库";
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Text-to-image view                                                     */
  /* ---------------------------------------------------------------------- */

  function refSlot() {
    if (!state.ref) {
      return `
        <div class="ref-empty">
          <div>
            <strong>未选择参考作品</strong>
            <span>将完全按照空间条件生成</span>
          </div>
          <a href="/dashboard">去作品库选择</a>
        </div>`;
    }
    return `
      <div class="ref-card">
        <button class="ref-thumb" type="button" id="ref-thumb" aria-label="放大查看参考图">
          <img src="${esc(state.ref.image_url)}" alt="${esc(state.ref.title)}">
        </button>
        <div class="ref-info">
          <small>REFERENCE / 参考</small>
          <strong>${esc(state.ref.title)}</strong>
          <span>${esc(state.ref.category)}</span>
        </div>
        <button class="ref-remove" type="button" id="remove-ref" aria-label="移除参考作品">${ICONS.close}</button>
      </div>`;
  }

  function resultEmpty() {
    return `
      <div class="result-empty">
        <span class="result-empty-icon">${ICONS.sparkles}</span>
        <h2>等待生成</h2>
        <p>填写左侧空间条件。若从作品库带入参考图，智能体会沿用它的空间类型与风格线索。</p>
      </div>`;
  }

  function resultLoading() {
    return `
      <div class="result-loading">
        <span class="spinner" aria-hidden="true"></span>
        <strong>智能体正在构思</strong>
        <span>解析空间条件 · 生成提示词 · 绘制概念方案</span>
      </div>`;
  }

  function resultView() {
    const gen = state.generation;
    if (!gen) return resultEmpty();

    const engineLabel = String(gen.engine || "").startsWith("api:")
      ? "AI 图像"
      : "CONCEPT / 概念方案";
    const params = gen.params || {};
    const specs = [
      params.area ? `${params.area} m²` : "",
      params.scale || "",
      params.dimensions || "",
      params.style || "",
    ].filter(Boolean);
    const ext = (gen.image_url || "").split(".").pop() || "svg";
    const downloadName = `华慕概念方案-${gen.id}.${ext}`;
    const notice = gen.notice
      ? `<p class="result-notice">${esc(gen.notice)}</p>`
      : "";
    const reference = gen.reference
      ? `<p class="result-ref">参考作品 · ${esc(gen.reference.title)}</p>`
      : "";

    return `
      <div class="result-head">
        <span class="result-badge">${esc(engineLabel)}</span>
        <span>${esc(gen.agent_name || "文生图智能体")}</span>
      </div>
      <button class="result-media" type="button" id="result-zoom" aria-label="放大查看生成结果">
        <img src="${esc(gen.image_url)}" alt="${esc(gen.title)}" loading="lazy" decoding="async">
      </button>
      <h2 class="result-title">${esc(gen.title)}</h2>
      <div class="result-specs">${specs.map((item) => `<span>${esc(item)}</span>`).join("")}</div>
      ${reference}
      ${notice}
      <div class="result-actions">
        <a class="btn btn-primary" href="${esc(gen.image_url)}" download="${esc(downloadName)}">下载方案 ${ICONS.download}</a>
        <button class="btn btn-ghost" type="button" id="result-video">${ICONS.video} 生成视频</button>
        <button class="btn btn-ghost" type="button" id="tti-again">调整再生成</button>
      </div>
      <div class="generation-jobs" id="generation-jobs" hidden></div>
      <details class="prompt-details">
        <summary>查看智能体提示词</summary>
        <pre>${esc(gen.prompt || "")}</pre>
      </details>`;
  }

  function renderResult() {
    const card = $("tti-result");
    if (!card) return;
    card.innerHTML = resultView();
    const again = $("tti-again");
    if (again) {
      again.addEventListener("click", () => {
        $("tti-form").scrollIntoView({ behavior: "smooth", block: "start" });
        $("space-type").focus({ preventScroll: true });
      });
    }
    const resultZoom = $("result-zoom");
    if (resultZoom) {
      resultZoom.addEventListener("click", () => {
        const gen = state.generation;
        if (!gen) return;
        openLightbox([
          {
            kind: "image",
            src: gen.image_url,
            title: gen.title,
            meta: [gen.engine, gen.agent_name].filter(Boolean).join(" · "),
            downloadName: `华慕概念方案-${gen.id}.${fileExtension(gen.image_url)}`,
          },
        ], 0, resultZoom);
      });
    }
    const videoButton = $("result-video");
    if (videoButton) videoButton.addEventListener("click", openVideoConfirm);
    renderGenerationJobs();
    const jobs = state.generationJobs;
    if (jobs && ["video", "ppt"].some((key) => jobs[key]?.status === "processing")) {
      scheduleJobPoll();
    }
  }

  function openVideoDialog(request) {
    state.videoRequest = request;
    const copy = $("video-confirm-copy");
    if (copy) {
      copy.textContent = state.isAdmin
        ? "将基于当前图片制作第一视角空间漫游视频，并在后台自动生成设计提案 PPT。视频无水印，确认后任务将进入生成队列，完成后会出现在「生成资产」。"
        : "将基于当前图片制作第一视角空间漫游视频，并在后台自动生成设计提案 PPT。视频无水印，确认后任务将进入生成队列，完成后会出现在「我的产品」。";
    }
    $("video-confirm-error").textContent = "";
    const video = state.modelConfig?.models?.video;
    const note = $("video-model-note");
    if (video && !video.enabled) {
      note.textContent = "视频模型尚未配置：确认后会先生成设计提案 PPT，视频任务会标记为待接入。";
      note.hidden = false;
    } else {
      note.hidden = true;
      note.textContent = "";
    }
    $("video-confirm-dialog").showModal();
  }

  function openVideoConfirm() {
    if (!state.generation) return;
    openVideoDialog({ fromResult: true, generationId: state.generation.id });
  }

  function openToolVideoConfirm() {
    if (!state.videoSource) return;
    openVideoDialog({ fromResult: false, imageAssetId: state.videoSource.id });
  }

  async function submitVideoGeneration() {
    const request = state.videoRequest;
    if (!request) return;
    const button = $("video-confirm-submit");
    const label = button.querySelector(".btn-label");
    const errorBox = $("video-confirm-error");
    errorBox.textContent = "";
    button.classList.add("is-loading");
    button.disabled = true;
    if (label) label.textContent = "创建任务中…";
    try {
      const body = request.fromResult
        ? { generation_id: request.generationId }
        : { image_asset_id: request.imageAssetId };
      const data = await api("/api/generate/video", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      $("video-confirm-dialog").close();
      state.videoRequest = null;
      if (request.fromResult) {
        state.generationJobs = { video: data.video, ppt: data.ppt };
        saveTTIState();
        renderGenerationJobs();
        showToast(state.isAdmin ? "已创建视频与 PPT 后台任务" : "任务已提交，完成后会出现在「我的产品」");
        scheduleJobPoll();
      } else {
        state.toolNotice.video = "视频与自动 PPT 任务已提交，完成后会出现在" + (state.isAdmin ? "「生成资产」。" : "「我的产品」。");
        renderVideoTool();
        showToast(state.isAdmin ? "任务已提交，可在生成资产查看" : "任务已提交，完成后会出现在我的产品");
      }
      if (!state.isAdmin) refreshMyProductsBadge();
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      button.classList.remove("is-loading");
      button.disabled = false;
      if (label) label.textContent = "确认生成";
    }
  }

  function jobStatusText(status) {
    return {
      processing: "生成中",
      completed: "已完成",
      failed: "生成失败",
      pending: "等待中",
    }[status] || status || "";
  }

  function renderGenerationJobs() {
    const container = $("generation-jobs");
    if (!container) return;
    const jobs = state.generationJobs;
    if (!jobs) {
      container.hidden = true;
      container.innerHTML = "";
      return;
    }
    const cards = [];
    const video = jobs.video;
    if (video) {
      let action = "";
      if (video.status === "completed") {
        action = `<button class="btn btn-small btn-ghost" type="button" data-job-play="${esc(video.id)}">播放视频</button>
                  <a class="btn btn-small btn-ghost" href="${esc(video.download_url)}" download>下载</a>`;
      } else if (video.status === "failed") {
        action = `<span class="job-error">${esc(video.error || "视频生成失败")}</span>`;
      } else {
        action = `<span class="job-pending"><span class="spinner" aria-hidden="true"></span>视频生成中</span>`;
      }
      cards.push(`<div class="job-card"><div class="job-card-head"><strong>第一视角漫游视频</strong><span class="job-status is-${esc(video.status)}">${esc(jobStatusText(video.status))}</span></div><p>无水印 · 第一视角空间漫游</p>${action}</div>`);
    }
    const ppt = jobs.ppt;
    if (ppt) {
      let action = "";
      if (ppt.status === "completed") {
        action = `<a class="btn btn-small btn-ghost" href="${esc(ppt.download_url)}" download>下载设计提案 PPT</a>`;
      } else if (ppt.status === "failed") {
        action = `<span class="job-error">${esc(ppt.error || "PPT 生成失败")}</span>`;
      } else {
        action = `<span class="job-pending"><span class="spinner" aria-hidden="true"></span>PPT 自动生成中</span>`;
      }
      cards.push(`<div class="job-card"><div class="job-card-head"><strong>设计提案 PPT</strong><span class="job-status is-${esc(ppt.status)}">${esc(jobStatusText(ppt.status))}</span></div><p>设计理念 · 材料 · 报价 · 施工</p>${action}</div>`);
    }
    container.innerHTML = cards.join("");
    container.hidden = !cards.length;
    document.querySelectorAll("[data-job-play]").forEach((button) => {
      button.addEventListener("click", () => {
        const asset = state.generationJobs?.video;
        if (!asset) return;
        openLightbox([{
          kind: "video",
          src: asset.file_url,
          poster: asset.poster_url,
          title: asset.title,
          meta: "第一视角漫游视频 · 无水印",
          downloadName: `华慕漫游-${asset.id}.mp4`,
        }], 0, button);
      });
    });
    if (!state.isAdmin) refreshMyProductsBadge();
  }

  function scheduleJobPoll() {
    window.clearTimeout(state.pollTimer);
    const jobs = state.generationJobs;
    if (!jobs || !$("generation-jobs")) return;
    const pending = ["video", "ppt"].filter((key) => jobs[key] && jobs[key].status === "processing");
    if (!pending.length) return;
    state.pollTimer = window.setTimeout(async () => {
      try {
        const results = await Promise.all(pending.map((key) => api(`/api/assets/${jobs[key].id}`)));
        pending.forEach((key, index) => {
          state.generationJobs[key] = results[index].asset;
        });
        saveTTIState();
        renderGenerationJobs();
        scheduleJobPoll();
      } catch (_) {
        state.pollTimer = window.setTimeout(scheduleJobPoll, 5000);
      }
    }, 3000);
  }

  function setTTILoading(loading) {
    state.generating = loading;
    const button = $("tti-submit");
    if (!button) return;
    button.classList.toggle("is-loading", loading);
    button.disabled = loading;
    const label = button.querySelector(".btn-label");
    if (label) label.textContent = loading ? "智能体正在构思…" : "生成概念方案";
  }

  function renderTTIView() {
    const ref = state.ref;
    const space = ref?.category === "室内设计" ? "室内设计" : "展台设计";
    const purposes = ["品牌展示", "产品零售", "洽谈接待", "活动发布", "办公空间"];
    const scales = ["小型", "中型", "大型"];
    const styles = ["自然原木", "极简留白", "森林绿意", "现代东方", "工业质感"];

    view.innerHTML = `
      <section class="page-head">
        <div>
          <p class="eyebrow">TEXT TO IMAGE / 文生图</p>
          <h1>生成展陈概念方案</h1>
          <p class="page-lead">把空间的面积、规模、遮挡物和设计风格交给文生图智能体，生成可直接用于沟通的概念视觉。</p>
        </div>
        <div class="head-actions">
          <a class="btn btn-ghost" href="/dashboard">${ICONS.image} 从作品库选择</a>
        </div>
      </section>
      <div class="model-strip" id="model-strip" hidden></div>
      <div class="tti-grid">
        <form class="tti-form-card" id="tti-form" novalidate>
          <div id="ref-slot">${refSlot()}</div>
          <div class="form-grid">
            <div class="field">
              <label for="space-type">空间类型</label>
              <select id="space-type">
                ${option("展台设计", space)}
                ${option("室内设计", space)}
              </select>
            </div>
            <div class="field">
              <label for="purpose">使用目的</label>
              <select id="purpose">${purposes.map((item) => option(item, "品牌展示")).join("")}</select>
            </div>
            <div class="field">
              <label for="area">面积（m²）</label>
              <input id="area" type="number" min="0" step="1" placeholder="例如 120">
            </div>
            <div class="field">
              <label for="scale">规模</label>
              <select id="scale">${scales.map((item) => option(item, "中型")).join("")}</select>
            </div>
            <div class="field">
              <label for="dimensions">长宽尺寸</label>
              <input id="dimensions" type="text" maxlength="80" placeholder="例如 6m × 9m">
            </div>
            <div class="field">
              <label for="ceiling">层高</label>
              <input id="ceiling" type="text" maxlength="40" placeholder="例如 3.5m">
            </div>
            <div class="field">
              <label for="style">设计风格</label>
              <select id="style">${styles.map((item) => option(item, "自然原木")).join("")}</select>
            </div>
            <div class="field">
              <label for="obstructions">遮挡物</label>
              <input id="obstructions" type="text" maxlength="200" placeholder="承重柱、低梁、消防通道">
            </div>
            <div class="field field--full">
              <label for="requirements">补充需求</label>
              <textarea id="requirements" maxlength="1200" placeholder="品牌色、材质偏好、陈列重点、灯光氛围……"></textarea>
            </div>
          </div>
          <p class="form-error" id="tti-error" role="alert"></p>
          <button class="btn btn-primary tti-submit" id="tti-submit" type="submit">
            ${ICONS.sparkles}
            <span class="btn-label">生成概念方案</span>
            <span class="spinner" aria-hidden="true"></span>
          </button>
          <p class="form-note">由专属「文生图智能体」处理，仅生成展陈图像。</p>
        </form>
        <aside class="tti-result-card" id="tti-result">${resultView()}</aside>
      </div>
    `;

    const removeRef = $("remove-ref");
    if (removeRef) {
      removeRef.addEventListener("click", () => {
        state.ref = null;
        $("ref-slot").innerHTML = refSlot();
        window.history.replaceState({}, "", "/text-to-image");
      });
    }

    const refThumb = $("ref-thumb");
    if (refThumb && state.ref) {
      refThumb.addEventListener("click", () => {
        openLightbox([referenceSlide(state.ref)], 0, refThumb);
      });
    }

    $("tti-form").addEventListener("submit", submitGeneration);
    if (state.generating) {
      $("tti-result").innerHTML = resultLoading();
      setTTILoading(true);
    } else {
      renderResult();
    }
    loadModelStatus();
  }

  async function loadModelStatus() {
    const strip = $("model-strip");
    if (!strip) return;
    try {
      if (!state.modelConfig) {
        const response = await fetch("/api/config", { credentials: "same-origin" });
        if (!response.ok) return;
        state.modelConfig = await response.json();
      }
      const models = state.modelConfig.models || {};
      const llm = models.llm || {};
      const image = models.image || {};
      const llmText = llm.enabled
        ? `${esc(llm.label)} · ${esc(llm.model)}`
        : "规则引擎（未配置模型 Key）";
      const imageText = image.enabled
        ? `${esc(image.label)} · ${esc(image.model)}`
        : "未配置图像模型";
      const imageLabel = String(image.label || "");
      let hint = "";
      if (!image.enabled) {
        hint = `<em>${esc(llm.label || "对话模型")} 只负责提示词，不能直接生成图片；当前输出本地概念方案。</em>`;
      } else if (imageLabel.includes("火山方舟")) {
        hint = "<em>豆包 Seedream 需要在火山方舟控制台开通对应图像模型后才能出图。</em>";
      }
      strip.innerHTML = `
        <span><b>提示词</b>${llmText}</span>
        <span><b>出图</b>${imageText}</span>
        ${hint}
      `;
      strip.classList.toggle("is-warning", !image.enabled);
      strip.hidden = false;
    } catch (_) {
      /* keep the status hidden if configuration cannot be read */
    }
  }

  async function submitGeneration(event) {
    event.preventDefault();
    if (state.generating) return;

    window.clearTimeout(state.pollTimer);
    state.generation = null;
    state.generationJobs = null;
    saveTTIState();
    const errorBox = $("tti-error");
    errorBox.textContent = "";
    const areaRaw = $("area").value.trim();
    const area = areaRaw ? Number(areaRaw) : null;
    if (areaRaw && (!Number.isFinite(area) || area < 0)) {
      errorBox.textContent = "请输入有效的面积。";
      return;
    }

    const payload = {
      reference_id: state.ref?.id || null,
      space_type: $("space-type").value,
      purpose: $("purpose").value,
      area,
      scale: $("scale").value,
      dimensions: $("dimensions").value.trim(),
      ceiling: $("ceiling").value.trim(),
      obstructions: $("obstructions").value.trim(),
      style: $("style").value,
      requirements: $("requirements").value.trim(),
    };

    if (!state.isAdmin) {
      showToast("正在生成，完成后会出现在「我的产品」");
    }
    setTTILoading(true);
    $("tti-result").innerHTML = resultLoading();

    try {
      const data = await api("/api/generate/text-to-image", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.generation = data.generation;
      saveTTIState();
      setTTILoading(false);
      renderResult();
      if (!state.isAdmin) {
        refreshMyProductsBadge();
        showToast("已生成完成，已加入「我的产品」");
      } else {
        showToast("概念方案已生成");
      }
      if (window.matchMedia("(max-width: 1024px)").matches) {
        $("tti-result").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (error) {
      if (error.status === 401) return;
      errorBox.textContent = error.message;
      renderResult();
      setTTILoading(false);
      showToast(error.message, "error");
    }
  }

  async function renderTextToImage() {
    view.innerHTML = '<div class="view-loading"><span class="spinner" aria-hidden="true"></span>正在准备设计工作台…</div>';
    try {
      await loadGallery();
    } catch (error) {
      if (error.status === 401) return;
    }

    const refId = new URLSearchParams(window.location.search).get("ref");
    state.ref = null;
    if (refId) {
      state.ref = state.gallery.find((item) => item.id === refId) || null;
      if (!state.ref) {
        try {
          const data = await api(`/api/gallery/${encodeURIComponent(refId)}`);
          state.ref = data.item;
        } catch (_) {
          state.ref = null;
        }
      }
    }
    renderTTIView();
    if (refId && !state.ref) showToast("参考作品不存在，可直接按条件生成。", "error");
  }

  /* ---------------------------------------------------------------------- */
  /* Coming soon views                                                      */
  /* ---------------------------------------------------------------------- */

  function renderSoon(kind) {
    const config = kind === "i2v"
      ? {
          icon: ICONS.video,
          eyebrow: "IMAGE TO VIDEO",
          title: "图生视频",
          badge: "即将上线",
          copy: "把已生成的展陈概念方案延展为空间漫游视频。下一步会接入图生视频智能体。",
        }
      : {
          icon: ICONS.ppt,
          eyebrow: "PRESENTATION",
          title: "生成 PPT",
          badge: "即将上线",
          copy: "把展陈方案、空间信息与设计说明整理为可演示的提案文稿。下一步会接入 PPT 智能体。",
        };

    view.innerHTML = `
      <div class="soon-view">
        <div class="soon-card">
          <p class="eyebrow">${config.eyebrow}</p>
          <span class="soon-icon">${config.icon}</span>
          <span class="soon-badge">${config.badge}</span>
          <h1>${config.title}</h1>
          <p>${config.copy}</p>
          <a class="btn btn-primary" href="/text-to-image">先去生成方案 ${ICONS.arrow}</a>
        </div>
      </div>`;
  }

  /* ---------------------------------------------------------------------- */
  /* Shell events                                                           */
  /* ---------------------------------------------------------------------- */

  function fileExtension(url) {
    return String(url || "").split(".").pop() || "jpg";
  }

  function gallerySlide(item) {
    if ((item.media_type || "image") === "video") {
      return {
        kind: "video",
        src: item.video_url,
        poster: item.poster_url,
        title: item.title,
        meta: [item.category, item.created_by].filter(Boolean).join(" · "),
        downloadName: `华慕视频-${item.id}.${fileExtension(item.video_url)}`,
      };
    }
    return {
      kind: "image",
      src: item.image_url,
      title: item.title,
      meta: [item.category, item.created_by].filter(Boolean).join(" · "),
      downloadName: `华慕作品-${item.id}.${fileExtension(item.image_url)}`,
    };
  }

  function referenceSlide(item) {
    return {
      src: item.image_url,
      title: item.title,
      meta: item.category,
      downloadName: `参考作品-${item.id}.${fileExtension(item.image_url)}`,
    };
  }

  function renderLightbox() {
    const items = state.lightboxItems;
    if (!items.length) return;
    state.lightboxIndex = Math.max(0, Math.min(state.lightboxIndex, items.length - 1));
    const item = items[state.lightboxIndex];
    const image = $("lightbox-image");
    const video = $("lightbox-video");
    const isVideo = item.kind === "video";
    video.pause();
    video.hidden = !isVideo;
    image.hidden = isVideo;
    if (isVideo) {
      video.src = item.src || "";
      video.poster = item.poster || "";
      video.load();
    } else {
      video.removeAttribute("src");
      image.src = item.src || "";
    }
    image.alt = item.title || "";
    $("lightbox-title").textContent = item.title || "";
    $("lightbox-meta").textContent = item.meta || "";
    $("lightbox-count").textContent = `${state.lightboxIndex + 1} / ${items.length}`;

    const multiple = items.length > 1;
    $("lightbox-prev").hidden = !multiple;
    $("lightbox-next").hidden = !multiple;

    const download = $("lightbox-download");
    if (item.downloadName) {
      download.href = item.src;
      download.setAttribute("download", item.downloadName);
      download.hidden = false;
    } else {
      download.removeAttribute("href");
      download.removeAttribute("download");
      download.hidden = true;
    }
  }

  function openLightbox(items, index = 0, trigger = null) {
    if (!items.length) return;
    state.lightboxItems = items;
    state.lightboxIndex = index;
    state.lightboxTrigger = trigger;
    const dialog = $("lightbox");
    if (!dialog.open) dialog.showModal();
    document.body.classList.add("lightbox-open");
    renderLightbox();
  }

  function moveLightbox(delta) {
    const count = state.lightboxItems.length;
    if (count <= 1) return;
    state.lightboxIndex = (state.lightboxIndex + delta + count) % count;
    renderLightbox();
  }

  function bindShell() {
    $("menu-btn").addEventListener("click", () => setNavOpen(true));
    $("side-close").addEventListener("click", closeNav);
    $("sidebar-backdrop").addEventListener("click", closeNav);
    document.querySelectorAll(".side-link").forEach((link) => {
      link.addEventListener("click", () => closeNav());
    });
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && document.body.classList.contains("nav-open")) {
        closeNav();
      }
    });
    window.addEventListener("resize", () => {
      if (window.innerWidth > 1024) closeNav();
    });

    $("logout").addEventListener("click", async () => {
      const button = $("logout");
      button.disabled = true;
      try {
        await api("/api/logout", { method: "POST" });
        window.location.replace("/login");
      } catch (error) {
        if (error.status !== 401) showToast("退出失败，请稍后再试。", "error");
        button.disabled = false;
      }
    });

    document.querySelectorAll("[data-close]").forEach((button) => {
      button.addEventListener("click", () => {
        const dialog = $(button.dataset.close);
        if (dialog?.open) dialog.close();
      });
    });

    ["upload-dialog", "delete-dialog"].forEach((id) => {
      const dialog = $(id);
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog) dialog.close();
      });
    });

    $("work-files").addEventListener("change", () => {
      addUploadFiles($("work-files").files);
    });

    const drop = $("file-drop");
    ["dragenter", "dragover"].forEach((name) => {
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.add("is-dragging");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.remove("is-dragging");
      });
    });
    drop.addEventListener("drop", (event) => {
      if (event.dataTransfer.files.length) {
        addUploadFiles(event.dataTransfer.files);
      }
    });

    $("upload-form").addEventListener("submit", submitUpload);
    $("video-form").addEventListener("submit", (event) => submitMediaUpload(event, "video"));
    $("ppt-form").addEventListener("submit", (event) => submitMediaUpload(event, "ppt"));
    $("publish-form").addEventListener("submit", submitPublish);
    $("asset-delete-confirm").addEventListener("click", submitAssetDelete);
    $("batch-publish-confirm").addEventListener("click", submitBatchPublish);
    $("video-confirm-submit").addEventListener("click", submitVideoGeneration);
    $("picker-upload-form").addEventListener("submit", submitPickerUpload);
    $("delete-confirm").addEventListener("click", confirmDelete);
    $("batch-category").addEventListener("change", () => {
      if (state.uploadBusy) return;
      const value = $("batch-category").value;
      state.uploadItems.forEach((item) => {
        item.category = value;
      });
      renderUploadList();
    });
    $("batch-clear").addEventListener("click", () => {
      if (state.uploadBusy) return;
      state.uploadItems = [];
      $("work-files").value = "";
      $("upload-error").textContent = "";
      renderUploadList();
    });

    $("lightbox-prev").addEventListener("click", () => moveLightbox(-1));
    $("lightbox-next").addEventListener("click", () => moveLightbox(1));
    $("lightbox").addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        moveLightbox(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        moveLightbox(1);
      }
    });
    $("lightbox").addEventListener("click", (event) => {
      if (event.target === $("lightbox")) $("lightbox").close();
    });
    document.querySelector(".lightbox-stage").addEventListener("click", (event) => {
      if (event.target === event.currentTarget) $("lightbox").close();
    });
    $("lightbox").addEventListener("close", () => {
      document.body.classList.remove("lightbox-open");
      const video = $("lightbox-video");
      video.pause();
      video.removeAttribute("src");
      video.load();
      state.lightboxTrigger?.focus?.({ preventScroll: true });
    });

    document.addEventListener("click", (event) => {
      const link = event.target.closest("a[href]");
      if (!link || event.defaultPrevented) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (link.target && link.target !== "_self") return;
      if (link.hasAttribute("download")) return;
      const target = new URL(link.href, window.location.origin);
      if (target.origin !== window.location.origin) return;
      const path = target.pathname.replace(/\/+$/, "") || "/dashboard";
      if (!APP_PATHS.has(path)) return;
      event.preventDefault();
      navigateTo(`${target.pathname}${target.search}${target.hash}`);
    });
    window.addEventListener("popstate", () => route());
  }

  async function route() {
    const path = window.location.pathname.replace(/\/+$/, "") || "/dashboard";
    let key = "home";
    if (path.endsWith("/text-to-image")) key = "tti";
    else if (path.endsWith("/image-to-video")) key = "i2v";
    else if (path.endsWith("/ppt")) key = "ppt";
    else if (path.endsWith("/assets")) key = "assets";
    else if (path.endsWith("/my-products")) key = "myproducts";
    state.route = key;
    const meta = ROUTES[key];
    setActiveNav(meta.nav);
    setCrumb(meta.crumb);
    document.title = meta.title;
    window.scrollTo(0, 0);

    if (key === "home") await renderGallery();
    else if (key === "tti") await renderTextToImage();
    else if (key === "assets") await renderAssets();
    else if (key === "myproducts") await renderMyProducts();
    else if (key === "i2v") renderVideoTool();
    else if (key === "ppt") renderPptTool();
    else renderSoon(key);
  }

  async function boot() {
    bindShell();
    try {
      const data = await api("/api/me");
      state.user = data.user;
      state.isAdmin = data.user?.role === "admin";
      restoreTTIState();
      renderUser();
      startMyProductsBadgePoll();
      await route();
    } catch (error) {
      if (error.status !== 401) showViewError(error);
    }
  }

  boot();
})();
