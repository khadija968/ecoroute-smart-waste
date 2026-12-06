let chartKgKm = null;
let chartCo2Taux = null;

async function chargerStats() {
  const periode = document.getElementById("periode").value;
  const debut = document.getElementById("debut").value;
  const fin = document.getElementById("fin").value;

  const params = new URLSearchParams({ periode });
  if (debut) params.append("debut", debut);
  if (fin) params.append("fin", fin);

  try {
    const data = await apiFetch(`/api/stats?${params.toString()}`);
    const r = data.resume;

    document.getElementById("stat-kg").textContent = `${r.kg_collectes} kg`;
    document.getElementById("stat-km").textContent = `${r.km_parcourus} km`;
    document.getElementById("stat-taux").textContent = `${r.taux_remplissage_moyen} %`;
    document.getElementById("stat-co2").textContent = `${r.co2_total_kg} kg`;

    const evo = data.evolution || [];
    const labels = evo.length ? evo.map((e) => e.date) : ["Aucune donnée"];

    if (chartKgKm) chartKgKm.destroy();
    chartKgKm = new Chart(document.getElementById("chart-kg-km").getContext("2d"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Kg collectés",
            data: evo.length ? evo.map((e) => e.kg_collectes) : [0],
            backgroundColor: "#16a34a",
          },
          {
            label: "Km parcourus",
            data: evo.length ? evo.map((e) => e.distance_km) : [0],
            backgroundColor: "#f59e0b",
          },
        ],
      },
      options: { responsive: true, scales: { y: { beginAtZero: true } } },
    });

    if (chartCo2Taux) chartCo2Taux.destroy();
    chartCo2Taux = new Chart(document.getElementById("chart-co2-taux").getContext("2d"), {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "CO₂ (kg)",
            data: evo.length ? evo.map((e) => e.co2_kg) : [0],
            borderColor: "#dc2626",
            backgroundColor: "rgba(220, 38, 38, 0.15)",
            tension: 0.3,
          },
          {
            label: "Taux remplissage (%)",
            data: evo.length ? evo.map((e) => e.taux_remplissage_moyen) : [0],
            borderColor: "#16a34a",
            backgroundColor: "rgba(22, 163, 74, 0.15)",
            tension: 0.3,
          },
        ],
      },
      options: { responsive: true, scales: { y: { beginAtZero: true } } },
    });
  } catch (err) {
    showToast(err.message, "error");
  }

  // Chargement de l'historique des tournées (fourni par le module Planification)
  const tbody = document.getElementById("tournees-body");
  try {
    const tParams = new URLSearchParams();
    if (debut) tParams.append("date_debut", debut);
    if (fin) tParams.append("date_fin", fin);
    const res = await apiFetch(`/api/tournees?${tParams.toString()}`);
    const tournees = res.tournees || [];

    if (tournees.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7">Aucune tournée enregistrée sur cette période.</td></tr>';
      return;
    }

    tbody.innerHTML = tournees
      .map(
        (t) => `
        <tr>
          <td>${escapeHtml((t.date || "").slice(0, 16).replace("T", " "))}</td>
          <td><strong>${escapeHtml(t.camion_nom || `Camion #${t.camion_id}`)}</strong></td>
          <td>${t.distance_km} km</td>
          <td>${t.charge_kg} kg (${t.taux_remplissage_camion}%)</td>
          <td>${t.co2_kg} kg</td>
          <td><span class="badge badge-info">${escapeHtml(t.statut)}</span></td>
          <td>
            <button class="btn btn-secondary btn-sm" onclick="voirDetailTournee(${t.id})">Détail</button>
          </td>
        </tr>
      `
      )
      .join("");
  } catch {
    tbody.innerHTML =
      '<tr><td colspan="7">L\'historique détaillé des tournées sera disponible dès l\'ajout du module Planification (Membre 3).</td></tr>';
  }
}

async function voirDetailTournee(id) {
  try {
    const res = await apiFetch(`/api/tournees/${id}`);
    const t = res.tournee || res;
    document.getElementById("tournee-detail-title").textContent =
      `Détail tournée #${t.id} — ${t.camion_nom || ""}`;
    const body = document.getElementById("tournee-detail-body");
    const pts = t.points || [];

    body.innerHTML = pts.length
      ? pts
          .map(
            (p) => `
            <tr>
              <td>${p.ordre}</td>
              <td>${escapeHtml(p.point_nom)}</td>
              <td>${p.kg_estime ?? "-"} kg</td>
              <td>${p.kg_reel !== null && p.kg_reel !== undefined ? `${p.kg_reel} kg` : "-"}</td>
              <td>${p.collecte ? "Oui" : "Non"}</td>
              <td>${escapeHtml(p.heure_passage ? p.heure_passage.slice(11, 16) : "-")}</td>
            </tr>
          `
          )
          .join("")
      : '<tr><td colspan="6">Aucun point</td></tr>';

    document.getElementById("tournee-detail-card").classList.remove("hidden");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin", "operateur"]);
  if (!user) return;

  document.getElementById("stats-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    chargerStats();
  });

  document.getElementById("btn-reset-dates").addEventListener("click", () => {
    document.getElementById("debut").value = "";
    document.getElementById("fin").value = "";
    document.getElementById("periode").value = "semaine";
    chargerStats();
  });

  chargerStats();
});