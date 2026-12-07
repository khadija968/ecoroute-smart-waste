let drvMap = null;
let drvLayers = null;
let tourneeActive = null;

function afficherCarteChauffeur(tournee, depot) {
  const lat0 = depot ? depot.lat : 30.462;
  const lng0 = depot ? depot.lng : -8.85;

  if (!drvMap) {
    drvMap = L.map("drv-map").setView([lat0, lng0], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap",
    }).addTo(drvMap);
    drvLayers = L.layerGroup().addTo(drvMap);
  } else {
    drvLayers.clearLayers();
  }

  const coords = [[lat0, lng0]];
  L.marker([lat0, lng0]).bindPopup("<strong>Dépôt Central</strong>").addTo(drvLayers);

  (tournee.points || []).forEach((pt) => {
    if (pt.lat == null || pt.lng == null) return;
    coords.push([pt.lat, pt.lng]);
    const couleur = pt.collecte ? "#16a34a" : "#2563eb";
    const icon = L.divIcon({
      className: "",
      html: `<div class="drv-pin" style="background:${couleur}">${pt.ordre}</div>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    });
    L.marker([pt.lat, pt.lng], { icon })
      .bindPopup(
        `<strong>#${pt.ordre} ${escapeHtml(pt.point_nom)}</strong><br>` +
          `Estimé : ${pt.kg_estime} kg`
      )
      .addTo(drvLayers);
  });

  coords.push([lat0, lng0]);
  L.polyline(coords, { color: "#16a34a", weight: 4 }).addTo(drvLayers);

  setTimeout(() => {
    drvMap.invalidateSize();
    if (coords.length > 1) drvMap.fitBounds(coords, { padding: [25, 25] });
  }, 150);
}

async function sauvegarderPoint(tourneeId, pointId) {
  const checkbox = document.getElementById(`chk-${pointId}`);
  const inputKg = document.getElementById(`kg-${pointId}`);
  const payload = { collecte: checkbox.checked };
  if (inputKg.value !== "") {
    payload.kg_reel = parseFloat(inputKg.value);
  }

  try {
    await apiFetch(`/api/tournees/${tourneeId}/points/${pointId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    showToast("Point mis à jour", "success");
    chargerMaTournee();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function chargerMaTournee() {
  try {
    const res = await apiFetch("/api/tournees/ma-tournee");
    tourneeActive = res.tournee;

    if (!tourneeActive) {
      document.getElementById("tournee-contenu").classList.add("hidden");
      document.getElementById("aucune-tournee").classList.remove("hidden");
      if (res.message) {
        document.getElementById("aucune-tournee-msg").textContent = res.message;
      }
      return;
    }

    document.getElementById("aucune-tournee").classList.add("hidden");
    document.getElementById("tournee-contenu").classList.remove("hidden");

    const pts = tourneeActive.points || [];
    const nbFaits = pts.filter((p) => p.collecte).length;

    document.getElementById("drv-camion").textContent = tourneeActive.camion_nom || "-";
    document.getElementById("drv-distance").textContent = `${tourneeActive.distance_km} km`;
    document.getElementById("drv-charge").textContent = `${tourneeActive.charge_kg} kg`;
    document.getElementById("drv-prog").textContent = `${nbFaits} / ${pts.length}`;

    document.getElementById("stops-list").innerHTML = pts
      .map(
        (p) => `
        <div class="stop-item ${p.collecte ? "done" : ""}">
          <div>
            <strong>#${p.ordre} — ${escapeHtml(p.point_nom)}</strong><br>
            <small style="color: var(--gris);">
              Estimé : ${p.kg_estime} kg | Priorité : ${escapeHtml(p.priorite)}
            </small>
          </div>
          <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
            <label style="display:flex; align-items:center; gap:5px; font-weight:600; cursor:pointer;">
              <input type="checkbox" id="chk-${p.point_id}" ${p.collecte ? "checked" : ""}
                onchange="sauvegarderPoint(${tourneeActive.id}, ${p.point_id})" />
              Collecté
            </label>
            <input type="number" step="0.5" min="0" id="kg-${p.point_id}"
              value="${p.kg_reel !== null && p.kg_reel !== undefined ? p.kg_reel : ""}"
              placeholder="Poids réel (kg)"
              style="width: 130px; padding: 6px 8px; border: 1px solid #d1d5db; border-radius: 6px;" />
            <button class="btn btn-primary btn-sm"
              onclick="sauvegarderPoint(${tourneeActive.id}, ${p.point_id})">
              OK
            </button>
          </div>
        </div>
      `
      )
      .join("");

    afficherCarteChauffeur(tourneeActive, null);
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["chauffeur", "admin"]);
  if (!user) return;

  chargerMaTournee();

  document.getElementById("btn-terminer").addEventListener("click", async () => {
    if (!tourneeActive) return;
    if (!confirm("Clôturer cette tournée maintenant ?")) return;

    try {
      await apiFetch(`/api/tournees/${tourneeActive.id}/terminer`, {
        method: "POST",
      });
      showToast("Tournée clôturée avec succès !", "success");
      chargerMaTournee();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
});