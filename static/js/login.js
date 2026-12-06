document.addEventListener("DOMContentLoaded", () => {
  const existingUser = getStoredUser();
  if (getToken() && existingUser) {
    window.location.href =
      existingUser.role === "chauffeur" ? "/ma-tournee" : "/dashboard";
    return;
  }

  const form = document.getElementById("login-form");
  const errorBox = document.getElementById("login-error");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.style.display = "none";

    const email = document.getElementById("email").value.trim();
    const mot_de_passe = document.getElementById("mot_de_passe").value;

    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, mot_de_passe }),
      });
      const data = await response.json();

      if (!response.ok) {
        errorBox.textContent = data.erreur || "Identifiants invalides";
        errorBox.style.display = "block";
        return;
      }

      saveSession(data.access_token, data.user);
      window.location.href =
        data.user.role === "chauffeur" ? "/ma-tournee" : "/dashboard";
    } catch {
      errorBox.textContent = "Impossible de joindre le serveur";
      errorBox.style.display = "block";
    }
  });
});