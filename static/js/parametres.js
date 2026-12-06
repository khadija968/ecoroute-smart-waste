const POIDS_IDS = ["poids_remplissage", "poids_jours", "poids_type", "poids_kg"];

function majSommePoids() {
  const somme = POIDS_IDS.reduce(
    (acc, id) => acc + (parseFloat(document.getElementById(id).value) || 0),
    0
  );
  const el = document.getElementById("somme-poids");
  el.textContent = somme.toFixed(2);
  el.style.color = Math.abs(somme - 1.0) <= 0.01 ? "var(--vert)" : "var(--rouge)";
}

async function chargerParametres() {
  const data = await apiFetch("/api/parametres");
  const p = data.parametres || {};
  const d = data.depot || {};

  if (d.nom) {
    document.getElementById("depot-nom").value = d.nom;
    document.getElementById("depot-ville").value = d.ville;
    document.getElementById("depot-lat").value = d.lat;
    document.getElementById("depot-lng").value = d.lng;
  }

  [
    ...POIDS_IDS,
    "seuil_haute",
    "seuil_moyenne",
    "vitesse_moyenne_kmh",
    "rayon_ville_km",
    "co2_kg_par_litre",
  ].forEach((cle) => {
    if (p[cle] !== undefined) {
      document.getElementById(cle).value = p[cle];
    }
  });
  majSommePoids();
}

async function chargerUtilisateurs() {
  const res = await apiFetch("/api/users");
  const users = res.users || [];
  const tbody = document.getElementById("users-body");
  const moi = getStoredUser();

  tbody.innerHTML = users
    .map((u) => {
      const estMoi = moi && moi.id === u.id;
      return `
        <tr>
          <td>${u.id}</td>
          <td><strong>${escapeHtml(u.nom)}</strong></td>
          <td>${escapeHtml(u.email)}</td>
          <td>
            <select onchange="changerRole(${u.id}, this.value)" ${estMoi ? "disabled" : ""}>
              <option value="admin" ${u.role === "admin" ? "selected" : ""}>admin</option>
              <option value="operateur" ${u.role === "operateur" ? "selected" : ""}>operateur</option>
              <option value="chauffeur" ${u.role === "chauffeur" ? "selected" : ""}>chauffeur</option>
            </select>
          </td>
          <td>
            <span class="badge ${u.actif ? "badge-success" : "badge-danger"}">
              ${u.actif ? "Actif" : "Désactivé"}
            </span>
          </td>
          <td>
            ${
              estMoi
                ? "<small style='color:var(--gris)'>Votre compte</small>"
                : `<button class="btn btn-sm ${u.actif ? "btn-danger" : "btn-primary"}"
                     onclick="basculerActif(${u.id}, ${!u.actif})">
                     ${u.actif ? "Désactiver" : "Réactiver"}
                   </button>`
            }
          </td>
        </tr>
      `;
    })
    .join("");
}

async function changerRole(userId, role) {
  try {
    await apiFetch(`/api/users/${userId}`, {
      method: "PUT",
      body: JSON.stringify({ role }),
    });
    showToast("Rôle mis à jour", "success");
  } catch (err) {
    showToast(err.message, "error");
    chargerUtilisateurs();
  }
}

async function basculerActif(userId, nouvelEtat) {
  const action = nouvelEtat ? "réactiver" : "désactiver";
  if (!confirm(`Voulez-vous vraiment ${action} cet utilisateur ?`)) return;

  try {
    await apiFetch(`/api/users/${userId}`, {
      method: "PUT",
      body: JSON.stringify({ actif: nouvelEtat }),
    });
    showToast(`Utilisateur ${nouvelEtat ? "réactivé" : "désactivé"}`, "success");
    chargerUtilisateurs();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin"]);
  if (!user) return;

  POIDS_IDS.forEach((id) =>
    document.getElementById(id).addEventListener("input", majSommePoids)
  );

  try {
    await Promise.all([chargerParametres(), chargerUtilisateurs()]);
  } catch (err) {
    showToast(err.message, "error");
  }

  document.getElementById("depot-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/parametres", {
        method: "PUT",
        body: JSON.stringify({
          depot: {
            nom: document.getElementById("depot-nom").value.trim(),
            ville: document.getElementById("depot-ville").value.trim(),
            lat: parseFloat(document.getElementById("depot-lat").value),
            lng: parseFloat(document.getElementById("depot-lng").value),
          },
        }),
      });
      showToast("Dépôt enregistré", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("params-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/parametres", {
        method: "PUT",
        body: JSON.stringify({
          parametres: {
            poids_remplissage: parseFloat(document.getElementById("poids_remplissage").value),
            poids_jours: parseFloat(document.getElementById("poids_jours").value),
            poids_type: parseFloat(document.getElementById("poids_type").value),
            poids_kg: parseFloat(document.getElementById("poids_kg").value),
            seuil_haute: parseFloat(document.getElementById("seuil_haute").value),
            seuil_moyenne: parseFloat(document.getElementById("seuil_moyenne").value),
            vitesse_moyenne_kmh: parseFloat(document.getElementById("vitesse_moyenne_kmh").value),
            rayon_ville_km: parseFloat(document.getElementById("rayon_ville_km").value),
            co2_kg_par_litre: parseFloat(document.getElementById("co2_kg_par_litre").value),
          },
        }),
      });
      showToast("Règles enregistrées", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("user-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/users", {
        method: "POST",
        body: JSON.stringify({
          nom: document.getElementById("u-nom").value.trim(),
          email: document.getElementById("u-email").value.trim(),
          mot_de_passe: document.getElementById("u-mdp").value,
          role: document.getElementById("u-role").value,
        }),
      });
      e.target.reset();
      showToast("Utilisateur créé", "success");
      chargerUtilisateurs();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
});