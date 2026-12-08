/* 华慕国际 · 登录页交互 */
(() => {
  "use strict";

  const form = document.getElementById("login-form");
  if (!form) return;

  const usernameField = document.getElementById("username-field");
  const passwordField = document.getElementById("password-field");
  const username = document.getElementById("username");
  const password = document.getElementById("password");
  const reveal = document.getElementById("reveal-password");
  const submit = document.getElementById("submit");
  const submitText = document.getElementById("submit-text");
  const quickLogin = document.getElementById("quick-login");
  const quickText = document.getElementById("quick-login-text");
  const alertBox = document.getElementById("form-alert");
  const alertText = document.getElementById("form-alert-text");

  let busy = false;
  let succeeded = false;

  function setFieldError(field, input, message) {
    const error = field.querySelector(".field-error");
    if (message) {
      field.classList.add("is-invalid");
      input.setAttribute("aria-invalid", "true");
      error.textContent = message;
    } else {
      field.classList.remove("is-invalid");
      input.removeAttribute("aria-invalid");
      error.textContent = "";
    }
  }

  function validateUsername() {
    const value = username.value.trim();
    if (!value) {
      setFieldError(usernameField, username, "请输入账号。");
      return false;
    }
    if (value.length < 2) {
      setFieldError(usernameField, username, "账号至少需要 2 个字符。");
      return false;
    }
    setFieldError(usernameField, username, "");
    return true;
  }

  function validatePassword() {
    const value = password.value;
    if (!value) {
      setFieldError(passwordField, password, "请输入密码。");
      return false;
    }
    if (value.length < 6) {
      setFieldError(passwordField, password, "密码至少需要 6 位字符。");
      return false;
    }
    setFieldError(passwordField, password, "");
    return true;
  }

  function validateForm() {
    const usernameOk = validateUsername();
    const passwordOk = validatePassword();
    if (!usernameOk) {
      username.focus();
    } else if (!passwordOk) {
      password.focus();
    }
    return usernameOk && passwordOk;
  }

  function showAlert(message) {
    alertText.textContent = message;
    alertBox.hidden = false;
  }

  function hideAlert() {
    alertBox.hidden = true;
    alertText.textContent = "";
  }

  function shake() {
    form.classList.remove("is-shaking");
    void form.offsetWidth;
    form.classList.add("is-shaking");
  }

  form.addEventListener("animationend", (event) => {
    if (event.animationName === "shake") form.classList.remove("is-shaking");
  });

  function setBusy(state, action = "password") {
    busy = state;
    submit.disabled = state;
    if (quickLogin) quickLogin.disabled = state;
    form.setAttribute("aria-busy", state ? "true" : "false");

    if (action === "quick" && quickLogin) {
      quickLogin.classList.toggle("is-loading", state);
      if (!succeeded) {
        quickText.textContent = state ? "正在进入…" : "一键登录";
      }
    } else {
      submit.classList.toggle("is-loading", state);
      if (!succeeded) submitText.textContent = state ? "登录中…" : "登录";
    }
  }

  function lockActions() {
    submit.disabled = true;
    if (quickLogin) quickLogin.disabled = true;
  }

  username.addEventListener("input", () => {
    if (usernameField.classList.contains("is-invalid")) validateUsername();
  });

  username.addEventListener("blur", () => {
    if (username.value.trim()) validateUsername();
  });

  password.addEventListener("input", () => {
    if (passwordField.classList.contains("is-invalid")) validatePassword();
  });

  password.addEventListener("blur", () => {
    if (password.value) validatePassword();
  });

  reveal.addEventListener("click", () => {
    const visible = password.type === "password";
    password.type = visible ? "text" : "password";
    reveal.classList.toggle("is-visible", visible);
    reveal.setAttribute("aria-pressed", String(visible));
    reveal.setAttribute("aria-label", visible ? "隐藏密码" : "显示密码");
    password.focus({ preventScroll: true });
    try {
      const end = password.value.length;
      password.setSelectionRange(end, end);
    } catch (_) {
      /* 部分浏览器不支持对密码框设置选区 */
    }
  });

  /* 密码登录 -------------------------------------------------------------- */

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;

    hideAlert();
    if (!validateForm()) {
      shake();
      return;
    }

    setBusy(true, "password");
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);

    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          username: username.value.trim(),
          password: password.value,
          remember: true,
        }),
        signal: controller.signal,
      });

      let data = {};
      try {
        data = await response.json();
      } catch (_) {
        /* 非 JSON 错误响应使用默认文案 */
      }

      if (!response.ok) {
        if (response.status === 401) {
          showAlert(data.detail || "账号或密码不正确。");
          setBusy(false, "password");
          shake();
          password.select();
          password.focus({ preventScroll: true });
        } else if (response.status === 429) {
          showAlert(data.detail || "尝试次数过多，请稍后再试。");
          setBusy(false, "password");
          shake();
        } else if (response.status === 422) {
          showAlert(data.detail || "请检查填写内容。");
          setBusy(false, "password");
        } else {
          showAlert(data.detail || "登录失败，请稍后重试。");
          setBusy(false, "password");
        }
        return;
      }

      succeeded = true;
      setBusy(false, "password");
      lockActions();
      submit.classList.add("is-success");
      submitText.textContent = "登录成功";
      hideAlert();

      window.setTimeout(() => {
        window.location.replace(data.redirect || "/dashboard");
      }, 420);
    } catch (error) {
      if (error && error.name === "AbortError") {
        showAlert("请求超时，请检查网络后重试。");
      } else {
        showAlert("网络连接异常，请检查网络后重试。");
      }
      setBusy(false, "password");
    } finally {
      window.clearTimeout(timeout);
    }
  });

  /* 一键登录 -------------------------------------------------------------- */

  async function loadConfig() {
    try {
      const response = await fetch("/api/config", {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!response.ok) return;
      const config = await response.json();
      if (config && config.quick_login && quickLogin && !succeeded) {
        quickLogin.hidden = false;
      }
    } catch (_) {
      /* 配置读取失败时保持按钮隐藏，普通登录仍可使用 */
    }
  }

  if (quickLogin) {
    quickLogin.addEventListener("click", async () => {
      if (busy) return;

      hideAlert();
      setBusy(true, "quick");
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), 15000);

      try {
        const response = await fetch("/api/quick-login", {
          method: "POST",
          headers: { Accept: "application/json" },
          credentials: "same-origin",
          signal: controller.signal,
        });

        let data = {};
        try {
          data = await response.json();
        } catch (_) {
          /* 非 JSON 错误响应使用默认文案 */
        }

        if (!response.ok) {
          showAlert(data.detail || "一键登录失败，请使用账号密码登录。");
          setBusy(false, "quick");
          return;
        }

        succeeded = true;
        setBusy(false, "quick");
        lockActions();
        quickLogin.classList.add("is-success");
        quickText.textContent = "登录成功";
        hideAlert();

        window.setTimeout(() => {
          window.location.replace(data.redirect || "/dashboard");
        }, 380);
      } catch (error) {
        if (error && error.name === "AbortError") {
          showAlert("请求超时，请检查网络后重试。");
        } else {
          showAlert("网络连接异常，请检查网络后重试。");
        }
        setBusy(false, "quick");
      } finally {
        window.clearTimeout(timeout);
      }
    });
  }

  loadConfig();

  if (window.matchMedia("(min-width: 981px)").matches) {
    window.setTimeout(() => username.focus({ preventScroll: true }), 450);
  }
})();
