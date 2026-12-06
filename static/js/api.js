const TOKEN_KEY = "ecoroute_token";
const USER_KEY = "ecoroute_user";

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function getStoredUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || "null");
  } catch {
    return null;
  }
}

function saveSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function showToast(message, type = "success") {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    container.className = "toast-container";
    document.body.appendChild(container);
  }
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

async function apiFetch(url, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };

  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(url, { ...options, headers });
  const data = await response.json().catch(() => ({}));

  if (response.status === 401) {
    clearSession();
    window.location.href = "/login";
    throw new Error(data.erreur || "Session expirée");
  }

  if (!response.ok) {
    throw new Error(data.erreur || `Erreur HTTP ${response.status}`);
  }

  return data;
}

async function initAuthLayout(allowedRoles = []) {
  const token = getToken();
  if (!token) {
    window.location.href = "/login";
    return null;
  }

  try {
    const res = await apiFetch("/api/auth/me");
    const user = res.user;
    saveSession(token, user);

    if (allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
      window.location.href = user.role === "chauffeur" ? "/ma-tournee" : "/dashboard";
      return null;
    }

    // Affichage infos utilisateur dans la sidebar
    const userBox = document.getElementById("sidebar-user");
    if (userBox) {
      userBox.innerHTML = `<strong>${escapeHtml(user.nom)}</strong><br><small>Rôle : ${escapeHtml(user.role)}</small>`;
    }

    // Masquer les liens selon le rôle
    document.querySelectorAll("[data-roles]").forEach((el) => {
      const roles = el.dataset.roles.split(",");
      if (!roles.includes(user.role)) {
        el.classList.add("hidden");
      }
    });

    // Lien actif dans le menu
    const currentPath = window.location.pathname;
    document.querySelectorAll(".nav-links a").forEach((a) => {
      if (a.getAttribute("href") === currentPath) {
        a.classList.add("active");
      }
    });

    return user;
  } catch {
    return null;
  }
}

async function logoutUser() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } catch {
    // Ignore si token déjà expiré
  } finally {
    clearSession();
    window.location.href = "/login";
  }
}