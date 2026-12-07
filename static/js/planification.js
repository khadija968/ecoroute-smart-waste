const COULEURS_CAMIONS = [
  "#2563eb",
  "#7c3aed",
  "#059669",
  "#db2777",
  "#ea580c",
  "#0891b2",
];

let planMap = null;
let layersGroup = null;
let depotGlobal = { lat: 30.462, lng: -8.85, nom: "Dépôt Central" };
let dernierPlan = null;

function initCarte(depot) {
  depotGlobal = depot;
  planMap = L.map("plan-map").setView([depot.lat, depot.lng], 13);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap",
  }).addTo(planMap);

  layersGroup = L.layerGroup().addTo(planMap);
  dessinerDepot();

  // Correction bug d'affichage Leaflet v1
  setTimeout(() => planMap.invalidateSize(), 150);
}

function dessinerDepot() {
  const iconDepot = L.divIcon({
    className: "",
    html: `<div class="depot-pin">Dépôt</div>`,
    iconSize: [52, 24],
    iconAnchor: [26, 12],
  });
  L.marker([depotGlobal.lat, depotGlobal.lng], { icon: iconDepot })
    .bindPopup(`<strong>${escapeHtml(depotGlobal.nom)}</strong>`)
    .addTo(layersGroup);
}

function afficherSurCarte(tournees, nonCollectes) {
  layersGroup.clearLayers();
  dessinerDepot();

  const bounds = [[depotGlobal.lat, depotGlobal.lng]];

  tournees.forEach((t, idx) => {
    const couleur = COULEURS_CAMIONS[idx % COULEURS_CAMIONS.length];
    const coords = [[depotGlobal.lat, depotGlobal.lng]];

    t.points.forEach((pt) => {
      coords.push([pt.lat, pt.lng]);
      bounds.push([pt.lat, pt.lng]);

      const icon = L.divIcon({
        className: "",
        html: `<div class="order-pin" style="background:${couleur}">${pt.ordre}</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });

      L.marker([pt.lat, pt.lng], { icon })
        .bindPopup(
          `<strong>#${pt.ordre} ${escapeHtml(pt.nom)}</strong><br>` +
            `Camion : ${escapeHtml(t.camion.nom)} (Voyage ${t.voyage_num})<br>` +
            `Quantité : ${pt.kg_estime} kg | Priorité : ${escapeHtml(pt.priorite)}`
        )
        .addTo(layersGroup);
    });

    coords.push([depotGlobal.lat, depotGlobal.lng]);
    L.polyline(coords, { color: couleur, weight: 4, opacity: 0.85 }).addTo(layersGroup);
  });

  // Points non collectés en rouge
  (nonCollectes || []).forEach((pt) => {
    bounds.push([pt.lat, pt.lng]);
    L.circleMarker([pt.lat, pt.lng], {
      radius: 8,
      color: "#dc2626",
      fillColor: "#dc2626",
      fillOpacity: 0.85,
    })
      .bindPopup(
        `<strong>Non collecté : ${escapeHtml(pt.nom)}</strong><br>` +
          `Raison : ${escapeHtml(pt.raison || "Capacité insuffisante")}`
      )
      .addTo(layersGroup);
  });

  if (bounds.length > 1) {
    planMap.fitBounds(bounds, { padding: [30, 30] });
  }
}

async function telechargerCsvTournee(tourneeId) {
  try {
    const resp = await fetch(`/api/tournees/${tourneeId}/export`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!resp.ok) throw new Error("Erreur lors de l'export CSV");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `tournee_${tourneeId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin", "operateur"]);
  if (!user) return;

  try {
    const params = await apiFetch("/api/parametres");
    const depot = params.depot || depotGlobal;
    initCarte(depot);
  } catch {
    initCarte(depotGlobal);
  }

  document.getElementById("btn-calculer").addEventListener("click", async () => {
    const filtre = document.getElementById("filtre-priorites").value;
    let priorites = ["haute", "moyenne", "basse"];
    if (filtre === "haute_moyenne") priorites = ["haute", "moyenne"];
    if (filtre === "haute") priorites = ["haute"];

    const multi_voyages = document.getElementById("multi-voyages").checked;
    const routage = document.getElementById("mode-routage").value;

    const btn = document.getElementById("btn-calculer");
    btn.disabled = true;
    btn.textContent = "Calcul en cours...";

    try {
      const res = await apiFetch("/api/plan", {
        method: "POST",
        body: JSON.stringify({ multi_voyages, routage, priorites }),
      });

      dernierPlan = res;
      document.getElementById("resultat-bloc").classList.remove("hidden");
      document.getElementById("exports-box").classList.add("hidden");
      document.getElementById("btn-valider").disabled = res.tournees.length === 0;

      document.getElementById("routage-badge").textContent =
        `Routage : ${res.routage_utilise.toUpperCase()}`;

      document.getElementById("resume-plan").innerHTML = `
        <strong>Distance totale :</strong> ${res.distance_totale} km &nbsp;|&nbsp;
        <strong>CO₂ total :</strong> ${res.co2_total_kg} kg &nbsp;|&nbsp;
        <strong>Tournées :</strong> ${res.tournees.length}
      `;

   

      // Alerte non collectés
      const nonBox = document.getElementById("non-collectes-box");
      if (res.non_collectes && res.non_collectes.length > 0) {
        nonBox.innerHTML =
          `<strong>${res.non_collectes.length} point(s) non collecté(s) :</strong><br>` +
          res.non_collectes
            .map((p) => `• ${escapeHtml(p.nom)} (${p.kg_estime} kg) — ${escapeHtml(p.raison)}`)
            .join("<br>");
        nonBox.classList.remove("hidden");
      } else {
        nonBox.classList.add("hidden");
      }

      // Fiches par camion
      document.getElementById("camions-resultats").innerHTML = res.tournees
        .map((t, idx) => {
          const couleur = COULEURS_CAMIONS[idx % COULEURS_CAMIONS.length];
          const listePts = t.points
            .map((p) => `${p.ordre}. ${escapeHtml(p.nom)} (${p.kg_estime} kg)`)
            .join("<br>");
          return `
            <div class="truck-card" style="border-left: 5px solid ${couleur};">
              <div style="display:flex; justify-content:space-between; margin-bottom:6px;">
                <strong>${escapeHtml(t.camion.nom)} (Voyage ${t.voyage_num})</strong>
                <span>${t.distance_km} km • ${t.duree_min} min</span>
              </div>
              <div style="font-size:0.85rem; margin-bottom:6px;">
                Charge : ${t.charge} / ${t.camion.capacite_kg} kg (${t.taux}%) • CO₂ : ${t.co2_kg} kg
              </div>
              <div class="progress-track" style="margin-bottom:8px;">
                <div class="progress-fill" style="width:${Math.min(t.taux, 100)}%; background:${couleur};"></div>
              </div>
              <div style="font-size:0.84rem; color:#374151;">${listePts}</div>
            </div>
          `;
        })
        .join("");

      afficherSurCarte(res.tournees, res.non_collectes);
      showToast("Planification calculée", "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "▶ Calculer la planification";
    }
  });

  document.getElementById("btn-valider").addEventListener("click", async () => {
    if (!dernierPlan || !dernierPlan.tournees.length) return;
    if (!confirm("Confirmer et enregistrer ces tournées pour les chauffeurs ?")) return;

    try {
      const res = await apiFetch("/api/plan/valider", {
        method: "POST",
        body: JSON.stringify({
          algorithme: dernierPlan.algorithme,
          tournees: dernierPlan.tournees,
        }),
      });
      showToast(res.message || "Planification enregistrée", "success");
      document.getElementById("btn-valider").disabled = true;

      const exportsBox = document.getElementById("exports-box");
      exportsBox.innerHTML =
        `<strong>Exports CSV des tournées validées :</strong><div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:6px;">` +
        res.tournees
          .map(
            (t) =>
              `<button class="btn btn-secondary btn-sm" onclick="telechargerCsvTournee(${t.id})">CSV ${escapeHtml(t.camion_nom)}</button>`
          )
          .join("") +
        `</div>`;
      exportsBox.classList.remove("hidden");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
});